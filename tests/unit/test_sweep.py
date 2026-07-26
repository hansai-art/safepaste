"""第二道防線測試：最長優先、變體命中、enforce、rejected 不掃。"""

from datetime import UTC, datetime

import pytest

from safepaste.pipeline.models import EntityType, MappingEntry
from safepaste.sweep.residual import SweepError, enforce, sweep_residuals


def make_entry(
    entity_id: str,
    canonical: str,
    code: str,
    variants: list[str] | None = None,
    status: str = "pending",
) -> MappingEntry:
    now = datetime.now(UTC)
    return MappingEntry(
        entity_id=entity_id,
        canonical=canonical,
        variants=variants or [],
        code=code,
        entity_type=EntityType.ORG,
        status=status,  # type: ignore[arg-type]
        created_at=now,
        updated_at=now,
    )


class TestSweepResiduals:
    def test_longest_first_no_double_count(self):
        # 全名內含簡稱（前綴重疊）：全名優先，內嵌簡稱不重複計數；獨立簡稱另計
        entry = make_entry("e1", "宏發精密工業股份有限公司", "公司A", variants=["宏發精密"])
        text = "宏發精密工業股份有限公司（以下簡稱宏發精密）如附件。"
        hits = sweep_residuals(text, [entry])
        assert len(hits) == 2
        assert hits[0].matched_variant == "宏發精密工業股份有限公司"
        assert (hits[0].span.start, hits[0].span.end) == (0, 12)
        assert hits[1].matched_variant == "宏發精密"
        assert text[hits[1].span.start : hits[1].span.end] == "宏發精密"

    def test_variant_residual_caught(self):
        entry = make_entry("e1", "台灣積體電路製造", "公司A", variants=["台積電"])
        hits = sweep_residuals("聽說台積電要擴廠。", [entry])
        assert len(hits) == 1
        assert hits[0].entity_id == "e1"
        assert hits[0].matched_variant == "台積電"

    def test_latin_case_insensitive(self):
        entry = make_entry("e1", "OpenAI", "公司A")
        hits = sweep_residuals("與 openai 的合作案。", [entry])
        assert len(hits) == 1
        assert hits[0].span.text == "openai"

    def test_rejected_not_swept(self):
        entry = make_entry("e1", "台積電", "公司A", status="rejected")
        assert sweep_residuals("台積電擴廠。", [entry]) == []

    def test_block_id_attached(self):
        entry = make_entry("e1", "台積電", "公司A")
        hits = sweep_residuals("台積電。", [entry], block_id="b7")
        assert hits[0].block_id == "b7"


class TestEnforce:
    def test_replaces_and_rescan_clean(self):
        entry = make_entry("e1", "台灣積體電路製造", "公司A", variants=["台積電"])
        new_text, hits = enforce("台灣積體電路製造宣布，台積電擴廠。", [entry])
        assert new_text == "公司A宣布，公司A擴廠。"
        assert len(hits) == 2

    def test_clean_text_untouched(self):
        entry = make_entry("e1", "台積電", "公司A")
        new_text, hits = enforce("今天天氣很好。", [entry])
        assert new_text == "今天天氣很好。"
        assert hits == []

    def test_rejected_not_enforced(self):
        entry = make_entry("e1", "台積電", "公司A", status="rejected")
        new_text, hits = enforce("台積電擴廠。", [entry])
        assert new_text == "台積電擴廠。"
        assert hits == []

    def test_unfixable_residual_raises(self):
        # 惡意構造：替換後的代碼本身仍會命中另一 entry 的 canonical → 掃不乾淨
        looping = make_entry("e1", "測試甲", "測試甲乙")
        with pytest.raises(SweepError):
            enforce("內文提到測試甲。", [looping])
