"""pdf ingest 測試：只進不出、品質 fallback、掃描檔情境、export 分頁格式。

fixture 由 scripts/make_fixtures_pdf.py 產生（Playwright headless Chromium，
先跑過一次並 commit 產物）。
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from safepaste.ingest.pdf import SCANNED_PDF_WARNING, PdfAdapter

FIXTURES_DIR = Path(__file__).resolve().parents[1] / "fixtures"
FIXTURE_PATH = FIXTURES_DIR / "synthetic_zh.pdf"
TXT_PATH = FIXTURES_DIR / "synthetic_zh.txt"
ENTITIES_PATH = FIXTURES_DIR / "synthetic_zh.entities.json"

pytestmark = pytest.mark.skipif(
    not FIXTURE_PATH.exists(),
    reason="先跑 uv run python scripts/make_fixtures_pdf.py 產生 fixture（需要 Playwright chromium）",
)

# 康熙部首 + CJK 部首補充：正常行文不該出現，出現代表字型對照錯誤（見 pdf.py 註解）。
_SUSPECT_RADICAL_RANGES = ((0x2E80, 0x2EFF), (0x2F00, 0x2FDF))


def _has_suspect_radical(text: str) -> bool:
    return any(any(lo <= ord(ch) <= hi for lo, hi in _SUSPECT_RADICAL_RANGES) for ch in text)


def _aligned_values() -> dict[str, str]:
    txt = TXT_PATH.read_text(encoding="utf-8")
    ubn = re.search(r"統編：(\d+)", txt).group(1)
    email = re.search(r"信箱：(\S+)", txt).group(1)
    return {"ubn": ubn, "email": email}


def _org_name() -> str:
    entities = json.loads(ENTITIES_PATH.read_text(encoding="utf-8"))
    return next(name for name, etype in entities.items() if etype == "ORG" and "股份" in name)


class TestPdfParse:
    def test_at_least_two_page_blocks(self):
        parsed = PdfAdapter().parse(FIXTURE_PATH)
        assert len(parsed.blocks) >= 2
        assert parsed.blocks[0].block_id == "p1"
        assert parsed.blocks[1].block_id == "p2"

    def test_can_roundtrip_false(self):
        parsed = PdfAdapter().parse(FIXTURE_PATH)
        assert parsed.can_roundtrip is False
        assert parsed.format == "pdf"

    def test_known_entities_present_in_extracted_text(self):
        parsed = PdfAdapter().parse(FIXTURE_PATH)
        joined = "\n".join(b.text for b in parsed.blocks)
        aligned = _aligned_values()
        org = _org_name()
        assert org in joined
        assert aligned["ubn"] in joined
        assert aligned["email"] in joined

    def test_no_cid_gibberish_no_replacement_char_no_font_mismap(self):
        parsed = PdfAdapter().parse(FIXTURE_PATH)
        for block in parsed.blocks:
            assert "(cid:" not in block.text
            assert "�" not in block.text
            assert not _has_suspect_radical(block.text), (
                f"{block.block_id} 含疑似字型對照錯誤的部首字元：{block.text!r}"
            )

    def test_warnings_mention_extraction_engine(self):
        parsed = PdfAdapter().parse(FIXTURE_PATH)
        assert any("文字抽取引擎" in w for w in parsed.warnings)


class TestPdfExport:
    def test_export_has_page_separators_and_content(self, tmp_path):
        adapter = PdfAdapter()
        parsed = adapter.parse(FIXTURE_PATH)
        out_path = tmp_path / "out.txt"
        adapter.export(parsed, parsed.blocks, out_path)

        text = out_path.read_text(encoding="utf-8")
        assert "--- 第 1 頁 ---" in text
        assert "--- 第 2 頁 ---" in text
        assert _org_name() in text
        assert _aligned_values()["ubn"] in text
        # 行數需 >1（不能整段壓成一行）
        assert len(text.splitlines()) > 5


class TestPdfScannedDocument:
    def test_blank_pdf_returns_scanned_warning(self, tmp_path):
        pypdfium2 = pytest.importorskip("pypdfium2")
        pdf = pypdfium2.PdfDocument.new()
        pdf.new_page(200, 200)
        blank_path = tmp_path / "blank.pdf"
        pdf.save(str(blank_path))

        parsed = PdfAdapter().parse(blank_path)
        assert parsed.blocks == []
        assert parsed.can_roundtrip is False
        assert parsed.warnings == [SCANNED_PDF_WARNING]
