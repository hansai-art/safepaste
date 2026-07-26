"""GLiNER ONNX 引擎測試。

全檔標 `model`：需要 `~/.safepaste/models/gliner_multi-v2.1` 下的權重，CI 不跑。
本機執行：`uv run pytest tests/unit/test_gliner_engine.py -m model -q`
"""

from __future__ import annotations

import pytest

from safepaste.detect.ner.assets import missing_gliner_assets
from safepaste.detect.ner.gliner_onnx import GlinerOnnxEngine, split_words
from safepaste.pipeline.models import DetectionSource, EntityType

pytestmark = pytest.mark.model

SENTENCE_PERSON_ORG = "王小明在宏發精密工業股份有限公司上班。"
SENTENCE_PERSON_LOCATION = "請聯絡林經理，地址是新竹科學園區。"
SENTENCE_NO_ENTITY = "本季營收成長百分之十二。"


@pytest.fixture(scope="module")
def long_text() -> str:
    paragraph = (
        "王小明在宏發精密工業股份有限公司上班，"
        "他負責的專案由林經理督導，辦公室位於新竹科學園區。"
        "本季營收成長，團隊持續擴編，並與台北的合作夥伴洽談新的委外案。"
    )
    text = "\n".join(paragraph for _ in range(8))
    assert len(text) > 500
    return text


@pytest.fixture(scope="module")
def engine() -> GlinerOnnxEngine:
    """整個模組共用一個引擎：session 載入約十餘秒，不重複付這個成本。"""
    missing = missing_gliner_assets()
    if missing:
        pytest.skip(f"GLiNER 權重不齊全，缺：{', '.join(missing)}")
    instance = GlinerOnnxEngine()
    instance.predict("warmup", "測試")
    return instance


def assert_offsets_consistent(detections, text: str) -> None:
    """每個 span 的 start/end MUST 是原文字元偏移，且切片等於 span.text。"""
    for det in detections:
        span = det.span
        assert 0 <= span.start < span.end <= len(text)
        assert span.text == text[span.start : span.end]


class TestEngineMetadata:
    def test_protocol_attributes(self, engine):
        assert engine.engine_id == "gliner"
        assert engine.license == "Apache-2.0"
        assert engine.display_name
        assert engine.download_size_mb > 0

    def test_is_available_true_when_assets_present(self, engine):
        assert engine.is_available() is True

    def test_ensure_installed_is_idempotent(self, engine):
        engine.ensure_installed()
        assert engine.is_available() is True


class TestPredict:
    def test_person_and_org_detected(self, engine):
        detections = engine.predict("b1", SENTENCE_PERSON_ORG)
        types = [d.entity_type for d in detections]
        assert types.count(EntityType.PERSON) >= 1
        assert types.count(EntityType.ORG) >= 1

    def test_person_and_org_span_text(self, engine):
        detections = engine.predict("b1", SENTENCE_PERSON_ORG)
        by_type = {d.entity_type: d.span.text for d in detections}
        assert by_type[EntityType.PERSON] == "王小明"
        assert by_type[EntityType.ORG] == "宏發精密工業股份有限公司"

    def test_offsets_are_original_char_offsets(self, engine):
        detections = engine.predict("b1", SENTENCE_PERSON_ORG)
        assert detections
        assert_offsets_consistent(detections, SENTENCE_PERSON_ORG)
        person = next(d for d in detections if d.entity_type == EntityType.PERSON)
        assert (person.span.start, person.span.end) == (0, 3)

    def test_detection_envelope_fields(self, engine):
        detections = engine.predict("blk-42", SENTENCE_PERSON_ORG)
        assert detections
        for det in detections:
            assert det.block_id == "blk-42"
            assert det.source is DetectionSource.NER
            assert det.detector_name == "gliner"
            assert 0.0 <= det.score <= 1.0

    def test_person_and_location_detected(self, engine):
        detections = engine.predict("b2", SENTENCE_PERSON_LOCATION)
        assert_offsets_consistent(detections, SENTENCE_PERSON_LOCATION)
        types = {d.entity_type for d in detections}
        assert EntityType.PERSON in types
        assert EntityType.LOCATION in types

    def test_sentence_without_entities_is_quiet(self, engine):
        detections = engine.predict("b3", SENTENCE_NO_ENTITY)
        # 零偵測，或至少分數不高於門檻附近（不得出現高信心誤報）
        assert all(d.score < 0.6 for d in detections), [
            (d.span.text, d.entity_type.value, d.score) for d in detections
        ]

    def test_empty_text_returns_nothing(self, engine):
        assert engine.predict("b4", "") == []
        assert engine.predict("b4", "   \n  ") == []

    def test_threshold_filters_low_confidence(self, engine):
        strict = GlinerOnnxEngine(threshold=0.99)
        strict._session, strict._tokenizer = engine._ensure_session()
        assert strict.predict("b5", SENTENCE_PERSON_LOCATION) == []

    def test_custom_labels_map(self, engine):
        only_person = GlinerOnnxEngine(labels_map={"person": EntityType.PERSON})
        only_person._session, only_person._tokenizer = only_person._ensure_session()
        detections = only_person.predict("b6", SENTENCE_PERSON_ORG)
        assert detections
        assert {d.entity_type for d in detections} == {EntityType.PERSON}


class TestLongTextChunking:
    """>500 字會走 chunk_text + merge_chunk_detections，偏移要映回全文且不重複。"""

    def test_offsets_map_back_to_full_text(self, engine, long_text):
        detections = engine.predict("long", long_text)
        assert detections
        assert_offsets_consistent(detections, long_text)

    def test_detections_span_beyond_first_chunk(self, engine, long_text):
        detections = engine.predict("long", long_text)
        assert max(d.span.end for d in detections) > 500

    def test_no_duplicate_spans_from_overlap(self, engine, long_text):
        detections = engine.predict("long", long_text)
        keys = [(d.span.start, d.span.end, d.entity_type) for d in detections]
        assert len(keys) == len(set(keys))

    def test_results_sorted_by_offset(self, engine, long_text):
        detections = engine.predict("long", long_text)
        starts = [d.span.start for d in detections]
        assert starts == sorted(starts)

    def test_known_entities_recur_across_chunks(self, engine, long_text):
        detections = engine.predict("long", long_text)
        orgs = [d.span.text for d in detections if d.entity_type == EntityType.ORG]
        assert orgs.count("宏發精密工業股份有限公司") >= 2


class TestWordSplitter:
    """切詞是偏移正確性的地基：CJK 逐字成詞，其餘沿用 upstream whitespace 規則。"""

    def test_cjk_split_per_character(self):
        words = split_words("王小明在")
        assert [w.text for w in words] == ["王", "小", "明", "在"]
        assert [(w.start, w.end) for w in words] == [(0, 1), (1, 2), (2, 3), (3, 4)]

    def test_latin_kept_whole(self):
        words = split_words("John Smith works")
        assert [w.text for w in words] == ["John", "Smith", "works"]

    def test_mixed_script_offsets(self):
        text = "他用 ChatGPT 寫程式。"
        words = split_words(text)
        assert all(text[w.start : w.end] == w.text for w in words)
        assert "ChatGPT" in [w.text for w in words]

    def test_punctuation_is_its_own_word(self):
        words = split_words("好。")
        assert [w.text for w in words] == ["好", "。"]
