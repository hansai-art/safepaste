"""apply_plan_to_docx 測試：右到左多替換、格式繼承、char_map 重建。

fixture 由 scripts/make_fixtures_docx.py 產生（先跑過一次並 commit 產物）。
"""

from __future__ import annotations

from pathlib import Path

import pytest
from docx import Document

from safepaste.pipeline.models import Span
from safepaste.replace.docx_index import DocxTextIndex
from safepaste.replace.docx_replace import apply_plan_to_docx
from safepaste.replace.plan import ReplacementPlan

FIXTURES_DIR = Path(__file__).resolve().parents[1] / "fixtures"
FIXTURE_PATH = FIXTURES_DIR / "synthetic_zh.docx"

pytestmark = pytest.mark.skipif(
    not FIXTURE_PATH.exists(),
    reason="先跑 uv run python scripts/make_fixtures_docx.py 產生 fixture",
)


def _span_for(text: str, entity: str) -> Span:
    start = text.index(entity)
    return Span(start=start, end=start + len(entity), text=entity)


class TestMultiReplaceRightToLeft:
    def test_three_entities_in_one_block_replaced_correctly(self, tmp_path):
        doc = Document(str(FIXTURE_PATH))
        index = DocxTextIndex.build(doc)
        block = next(b for b in index.blocks() if b.block_id == "body.p3")
        ubn, mobile, email = "24565463", "0912-345-678", "test.user@example.com"
        assert ubn in block.text
        assert mobile in block.text
        assert email in block.text

        plan = ReplacementPlan(doc_id="test")
        # 刻意用非右到左順序放進 by_block，驗證 apply_plan_to_docx 會自行重排序套用。
        plan.by_block["body.p3"] = [
            (_span_for(block.text, ubn), "統編AA"),
            (_span_for(block.text, email), "信箱AA"),
            (_span_for(block.text, mobile), "手機AA"),
        ]
        out_path = tmp_path / "out_multi.docx"
        apply_plan_to_docx(FIXTURE_PATH, plan, out_path)

        result = DocxTextIndex.build(Document(str(out_path)))
        result_block = next(b for b in result.blocks() if b.block_id == "body.p3")
        assert result_block.text == "公司統編：統編AA，聯絡手機：手機AA，電子信箱：信箱AA"

    def test_original_fixture_file_untouched(self, tmp_path):
        before = FIXTURE_PATH.read_bytes()
        doc = Document(str(FIXTURE_PATH))
        index = DocxTextIndex.build(doc)
        block = next(b for b in index.blocks() if b.block_id == "body.p0")
        plan = ReplacementPlan(doc_id="test")
        plan.by_block["body.p0"] = [(_span_for(block.text, "王測明"), "客戶XX")]
        apply_plan_to_docx(FIXTURE_PATH, plan, tmp_path / "out.docx")
        assert FIXTURE_PATH.read_bytes() == before


class TestFormatInheritance:
    def test_bold_run_replacement_stays_bold(self, tmp_path):
        doc = Document(str(FIXTURE_PATH))
        index = DocxTextIndex.build(doc)
        block = next(b for b in index.blocks() if b.block_id == "body.p1")
        plan = ReplacementPlan(doc_id="test")
        plan.by_block["body.p1"] = [(_span_for(block.text, "林測芳"), "客戶XX")]
        out_path = tmp_path / "out_bold.docx"
        apply_plan_to_docx(FIXTURE_PATH, plan, out_path)

        reopened = Document(str(out_path))
        target_run = next(r for r in reopened.paragraphs[1].runs if r.text == "客戶XX")
        assert target_run.bold is True

    def test_red_run_replacement_stays_red(self, tmp_path):
        doc = Document(str(FIXTURE_PATH))
        index = DocxTextIndex.build(doc)
        block = next(b for b in index.blocks() if b.block_id == "body.p2")
        plan = ReplacementPlan(doc_id="test")
        plan.by_block["body.p2"] = [(_span_for(block.text, "陳測宏"), "客戶YY")]
        out_path = tmp_path / "out_red.docx"
        apply_plan_to_docx(FIXTURE_PATH, plan, out_path)

        reopened = Document(str(out_path))
        target_run = next(r for r in reopened.paragraphs[2].runs if r.text == "客戶YY")
        assert str(target_run.font.color.rgb) == "FF0000"

    def test_surrounding_plain_runs_unaffected(self, tmp_path):
        doc = Document(str(FIXTURE_PATH))
        index = DocxTextIndex.build(doc)
        block = next(b for b in index.blocks() if b.block_id == "body.p1")
        plan = ReplacementPlan(doc_id="test")
        plan.by_block["body.p1"] = [(_span_for(block.text, "林測芳"), "客戶XX")]
        out_path = tmp_path / "out_plain.docx"
        apply_plan_to_docx(FIXTURE_PATH, plan, out_path)

        reopened = Document(str(out_path))
        runs = reopened.paragraphs[1].runs
        assert runs[0].text == "資訊部經理"
        assert runs[0].bold is not True
        assert runs[-1].text == "協同執行。"
        assert runs[-1].bold is not True


class TestCharMapRebuild:
    def test_second_apply_after_first_does_not_crash(self, tmp_path):
        doc = Document(str(FIXTURE_PATH))
        index = DocxTextIndex.build(doc)
        block_id = "body.p0"
        first = next(b for b in index.blocks() if b.block_id == block_id)
        index.apply(block_id, [(_span_for(first.text, "王測明"), "客戶ZZ")])

        second = next(b for b in index.blocks() if b.block_id == block_id)
        assert second.text == "本案由營運長客戶ZZ主導。"

        # 再套一次替換，必須用「重建後」的 char_map / text 算 offset，不會用到舊的。
        index.apply(block_id, [(_span_for(second.text, "客戶ZZ"), "CODEFINAL")])
        third = next(b for b in index.blocks() if b.block_id == block_id)
        assert third.text == "本案由營運長CODEFINAL主導。"

    def test_missing_block_raises(self, tmp_path):
        plan = ReplacementPlan(doc_id="test")
        plan.by_block["not.a.real.block"] = [(Span(start=0, end=1, text="x"), "y")]
        out_path = tmp_path / "out_missing.docx"
        with pytest.raises(ValueError, match="不存在"):
            apply_plan_to_docx(FIXTURE_PATH, plan, out_path)
