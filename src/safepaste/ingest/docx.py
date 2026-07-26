"""docx adapter：段落 / 表格 / header footer 為 block；文字方塊只警示不處理。"""

from __future__ import annotations

import difflib
import uuid
from pathlib import Path

from docx import Document

from safepaste.ingest.base import ParsedDocument
from safepaste.pipeline.models import Span, TextBlock
from safepaste.replace.docx_index import DocxTextIndex, textbox_texts
from safepaste.replace.docx_replace import apply_plan_to_docx
from safepaste.replace.plan import ReplacementPlan

_TEXTBOX_PREVIEW_LEN = 50


def _diff_spans(original: str, final: str) -> list[tuple[Span, str]]:
    """用 SequenceMatcher 還原 original → final 的變動區間（右到左排序）。

    v1 近似：DocumentAdapter.export protocol 只給前後全文（無原始 Span），只能用文字
    diff 還原變動區間再交給 apply_plan_to_docx 做格式保留替換。若替換碼文字恰與段落
    其餘文字有重疊子字串，SequenceMatcher 理論上可能切出非預期的區間邊界；正式 pipeline
    應直接用 build_replacement_plan 產生的真實 ReplacementPlan 呼叫
    apply_plan_to_docx，避免這層近似。
    """
    matcher = difflib.SequenceMatcher(None, original, final, autojunk=False)
    repls: list[tuple[Span, str]] = []
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            continue
        repls.append((Span(start=i1, end=i2, text=original[i1:i2]), final[j1:j2]))
    repls.sort(key=lambda r: r[0].start, reverse=True)
    return repls


class DocxAdapter:
    formats = ("docx",)

    def __init__(self) -> None:
        # doc_id → 原始檔路徑（export 需重開原檔以保留格式，比照 XlsxAdapter）
        self._src_paths: dict[str, Path] = {}

    def parse(self, path: Path) -> ParsedDocument:
        doc = Document(str(path))
        index = DocxTextIndex.build(doc)
        warnings: list[str] = []
        boxes = textbox_texts(doc)
        if boxes:
            preview = boxes[0][:_TEXTBOX_PREVIEW_LEN]
            warnings.append(f"偵測到文字方塊內容，此區不會被處理：{preview}")
        parsed = ParsedDocument(
            doc_id=uuid.uuid4().hex[:12],
            filename=path.name,
            format="docx",
            can_roundtrip=True,
            blocks=index.blocks(),
            warnings=warnings,
        )
        self._src_paths[parsed.doc_id] = path
        return parsed

    def export(
        self, parsed: ParsedDocument, plan_applied_blocks: list[TextBlock], out_path: Path
    ) -> None:
        """protocol 只給替換前後全文；用 diff 還原逐 block 變動區間，交給
        apply_plan_to_docx 在原檔上做 run 級格式保留替換。

        v1 限制：export 需由同一個 adapter 實例先 parse 過該文件（同 XlsxAdapter）。
        """
        src_path = self._src_paths.get(parsed.doc_id)
        if src_path is None:
            raise ValueError(
                f"DocxAdapter.export 找不到 doc {parsed.doc_id} 的原始檔："
                "export 需由同一個 adapter 實例先 parse（v1 限制）"
            )
        original_by_id = {block.block_id: block.text for block in parsed.blocks}
        plan = ReplacementPlan(doc_id=parsed.doc_id)
        for block in plan_applied_blocks:
            original = original_by_id.get(block.block_id, "")
            if original == block.text:
                continue
            repls = _diff_spans(original, block.text)
            if repls:
                plan.by_block[block.block_id] = repls
        apply_plan_to_docx(src_path, plan, out_path)
