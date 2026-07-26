"""pdf adapter：只進不出（PDF 不寫回，匯出走 .txt）。

抽取策略：先用 pdfplumber 逐頁抽文字；品質不佳（(cid: 亂碼、CJK 比例過低、
全空）時 fallback 到 pypdfium2。兩者皆空視為掃描檔，回傳空 blocks + warning。
"""

from __future__ import annotations

import re
import uuid
from pathlib import Path

from safepaste.ingest.base import ParsedDocument
from safepaste.pipeline.models import TextBlock

SCANNED_PDF_WARNING = (
    "此 PDF 沒有可抽取的文字層（可能為掃描檔）。請先用其他工具轉成文字或 .docx。"
)

# 檔案大小低於此值時，抽不到字視為「本來就沒內容」，不觸發 low-CJK fallback 判斷。
_FILE_SIZE_CONTENT_HINT = 4096
_CJK_RATIO_THRESHOLD = 0.05

_BLOCK_ID_RE = re.compile(r"p(\d+)")

# CJK 統一表意文字（含擴充 A）、全形標點、注音。v1 以常用區段為準。
_CJK_RANGES = (
    (0x3400, 0x4DBF),
    (0x4E00, 0x9FFF),
    (0x3000, 0x303F),
    (0xFF00, 0xFFEF),
    (0x3100, 0x312F),
)

# CJK 部首補充 + 康熙部首。正常中文行文幾乎不會出現這兩個區段的字元；
# 一旦出現，幾乎都是 pdfminer/pdfplumber 對某些字型（實測含 Chromium 「列印為 PDF」
# 輸出）的 ToUnicode 對照錯誤，會把「工/文/一/頁/人/手/行/身」等常用字
# 誤判成外觀相似的部首字元（如「⼯/⽂/⼀/⾴/⼈/⼿/⾏/⾝」），
# 屬於靜默資料損毀，CJK 比例檢查抓不到（損毀字元占比通常很低），需獨立判斷。
_SUSPECT_RADICAL_RANGES = (
    (0x2E80, 0x2EFF),  # CJK Radicals Supplement
    (0x2F00, 0x2FDF),  # Kangxi Radicals
)


def _is_cjk(ch: str) -> bool:
    code = ord(ch)
    return any(lo <= code <= hi for lo, hi in _CJK_RANGES)


def _is_suspect_radical(ch: str) -> bool:
    code = ord(ch)
    return any(lo <= code <= hi for lo, hi in _SUSPECT_RADICAL_RANGES)


def _quality_issue(page_texts: list[str], file_size: int) -> str | None:
    """回傳品質問題描述；None = 品質可接受。"""
    joined = "".join(page_texts)
    non_ws = "".join(joined.split())
    if not non_ws:
        return "全文空"
    if "(cid:" in joined:
        return "含 (cid:N) 亂碼（字型缺 ToUnicode 對照）"
    radical_chars = sorted({ch for ch in non_ws if _is_suspect_radical(ch)})
    if radical_chars:
        return f"含疑似字型對照錯誤的部首字元（{''.join(radical_chars)}）"
    cjk_count = sum(1 for ch in non_ws if _is_cjk(ch))
    if cjk_count / len(non_ws) < _CJK_RATIO_THRESHOLD and file_size > _FILE_SIZE_CONTENT_HINT:
        return f"CJK 比例過低（{cjk_count}/{len(non_ws)}）"
    return None


def _extract_pdfplumber(path: Path) -> list[str]:
    import pdfplumber

    with pdfplumber.open(path) as pdf:
        return [page.extract_text() or "" for page in pdf.pages]


def _extract_pypdfium2(path: Path) -> list[str]:
    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument(path)
    try:
        texts: list[str] = []
        for page in pdf:
            textpage = page.get_textpage()
            try:
                texts.append(textpage.get_text_range() or "")
            finally:
                textpage.close()
                page.close()
        return texts
    finally:
        pdf.close()


def _is_empty(page_texts: list[str]) -> bool:
    return not "".join(page_texts).strip()


class PdfAdapter:
    formats = ("pdf",)

    def parse(self, path: Path) -> ParsedDocument:
        file_size = path.stat().st_size
        warnings: list[str] = []

        try:
            page_texts = _extract_pdfplumber(path)
            plumber_issue = _quality_issue(page_texts, file_size)
        except Exception as exc:  # noqa: BLE001 - 抽取失敗一律走 fallback
            page_texts = []
            plumber_issue = f"pdfplumber 開檔失敗（{type(exc).__name__}）"

        engine = "pdfplumber"
        if plumber_issue is not None:
            try:
                fallback_texts = _extract_pypdfium2(path)
            except Exception as exc:  # noqa: BLE001
                fallback_texts = []
                warnings.append(f"pypdfium2 fallback 失敗（{type(exc).__name__}）")
            if not _is_empty(fallback_texts):
                engine = "pypdfium2"
                page_texts = fallback_texts
                warnings.append(f"pdfplumber 抽取品質不佳（{plumber_issue}），改用 pypdfium2 重抽")
            elif _is_empty(page_texts):
                # 兩個引擎都抽不到字 → 視為掃描檔
                return ParsedDocument(
                    doc_id=uuid.uuid4().hex[:12],
                    filename=path.name,
                    format="pdf",
                    can_roundtrip=False,
                    blocks=[],
                    warnings=[SCANNED_PDF_WARNING],
                )
            else:
                warnings.append(
                    f"pdfplumber 抽取品質可能不佳（{plumber_issue}），"
                    "pypdfium2 亦無更好結果，沿用 pdfplumber 輸出"
                )

        warnings.append(f"文字抽取引擎：{engine}。PDF 不支援寫回，匯出將為 .txt 純文字。")
        blocks = [
            TextBlock(block_id=f"p{page_no}", text=text)
            for page_no, text in enumerate(page_texts, start=1)
        ]
        return ParsedDocument(
            doc_id=uuid.uuid4().hex[:12],
            filename=path.name,
            format="pdf",
            can_roundtrip=False,
            blocks=blocks,
            warnings=warnings,
        )

    def export(
        self, parsed: ParsedDocument, plan_applied_blocks: list[TextBlock], out_path: Path
    ) -> None:
        """假名化後的 blocks 以「--- 第 N 頁 ---」分隔寫成 UTF-8 純文字。"""
        parts: list[str] = []
        for index, block in enumerate(plan_applied_blocks, start=1):
            match = _BLOCK_ID_RE.fullmatch(block.block_id)
            page_no = int(match.group(1)) if match else index
            parts.append(f"--- 第 {page_no} 頁 ---\n{block.text.rstrip()}\n")
        out_path.write_text("\n".join(parts), encoding="utf-8")
