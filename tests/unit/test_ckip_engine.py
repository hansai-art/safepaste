"""CKIP BERT 中文 NER 引擎測試。

全檔標 `model`：需要 `~/.safepaste/models/ckip-bert-base-chinese-ner` 下的權重，
且需要 `uv sync --extra ckip` 裝好 transformers/torch，CI 不跑。
本機執行：`uv run pytest tests/unit/test_ckip_engine.py -m model -q`
"""

from __future__ import annotations

import sys

import pytest

from safepaste.detect.ner.ckip_hf import CHUNK_MAX_CHARS, CkipHfEngine
from safepaste.pipeline.models import DetectionSource, EntityType

pytestmark = pytest.mark.model

SENTENCE_PERSON_ORG = "王小明在宏發精密工業股份有限公司上班。"
SENTENCE_PERSON_LOCATION = "請聯絡林經理，地址是新竹科學園區。"
SENTENCE_NO_ENTITY = "本季營收成長百分之十二。"

#: 16 句不同企業/人名的長文本（不是同一段落重複貼上），刻意超過 CHUNK_MAX_CHARS
#: 觸發切塊：同一份 CKIP 權重在「同一段落逐字重複」的病態輸入下會出現嚴重的
#: BIOES 序列崩壞（實測 8 次重複後同一個「新竹科學園區」6 個字被拆成 8 種不同
#: 破碎片段，score 仍是 1.0，屬模型在重複輸入下的已知弱點，非本引擎 decode
#: 邏輯的 bug）。用有變化的句子組成長文本，才能同時驗證「切塊 + 偏移合併」
#: 邏輯正確，又不被模型對重複輸入的固有弱點汙染斷言。
LONG_TEXT_SENTENCES = [
    "王小明在宏發精密工業股份有限公司上班，辦公室位於新竹科學園區。",
    "林經理上週前往台北出差，拜訪了立詠科技股份有限公司的採購團隊。",
    "陳美玲負責昶盛電子股份有限公司的財務報表審核工作。",
    "睿騰資訊股份有限公司近期在高雄設立了新的資料中心。",
    "傑陞機械股份有限公司通過品質管理系統驗證，總部設於台中。",
    "張大偉再度拜訪宏發精密工業股份有限公司，討論下一季的合作計畫。",
    "本季營收成長，團隊持續擴編，並與台北的合作夥伴洽談新的委外案。",
    "會議紀錄顯示，宏發精密工業股份有限公司同意延長採購合約一年。",
    "技術長黃志明表示，睿騰資訊股份有限公司將擴大在新竹科學園區的投資。",
    "財報公布後，立詠科技股份有限公司股價於台北股市小幅上揚。",
    "業務經理吳建成本月將前往台南拜訪傑陞機械股份有限公司的新客戶。",
    "昶盛電子股份有限公司宣布與宏發精密工業股份有限公司簽署策略聯盟。",
    "新竹科學園區管理局公布最新一期廠商進駐名單，共計十五家企業入區。",
    "董事長林淑芬強調，公司今年將持續深耕高雄與台中兩大生產基地。",
    "睿騰資訊股份有限公司的技術團隊上週於新竹科學園區舉辦成果發表會。",
    "立詠科技股份有限公司財務長李國華表示第三季獲利優於預期。",
]


@pytest.fixture(scope="module")
def long_text() -> str:
    text = "".join(LONG_TEXT_SENTENCES)
    assert len(text) > CHUNK_MAX_CHARS
    return text


@pytest.fixture(scope="module")
def engine() -> CkipHfEngine:
    """整個模組共用一個引擎：model 載入需讀 ~388 MB 權重，不重複付這個成本。"""
    instance = CkipHfEngine()
    if not instance.is_available():
        pytest.skip("CKIP 權重未就緒或 transformers/torch 未安裝，先跑 ensure_installed()")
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
        assert engine.engine_id == "ckip"
        assert engine.license == "GPL-3.0"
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
            assert det.detector_name == "ckip"
            assert 0.0 <= det.score <= 1.0

    def test_person_and_location_detected(self, engine):
        detections = engine.predict("b2", SENTENCE_PERSON_LOCATION)
        assert_offsets_consistent(detections, SENTENCE_PERSON_LOCATION)
        types = {d.entity_type for d in detections}
        assert EntityType.PERSON in types
        assert EntityType.LOCATION in types

    def test_only_three_types_ever_returned(self, engine):
        """OntoNotes 18 類中，非 PERSON/ORG/GPE/LOC/FAC 的一律丟棄（不映射就沒有 Detection）。"""
        for text in (SENTENCE_PERSON_ORG, SENTENCE_PERSON_LOCATION, SENTENCE_NO_ENTITY):
            detections = engine.predict("bx", text)
            assert all(
                d.entity_type in (EntityType.PERSON, EntityType.ORG, EntityType.LOCATION)
                for d in detections
            )

    def test_sentence_without_target_entities_returns_nothing(self, engine):
        """句子只含 CARDINAL/PERCENT（基數/百分比），這兩類不在我們要的三類內，應為空。"""
        detections = engine.predict("b3", SENTENCE_NO_ENTITY)
        assert detections == []

    def test_empty_text_returns_nothing(self, engine):
        assert engine.predict("b4", "") == []
        assert engine.predict("b4", "   \n  ") == []


class TestLongTextChunking:
    """>CHUNK_MAX_CHARS 會走 chunk_text + merge_chunk_detections，偏移要映回全文且不重複。"""

    def test_offsets_map_back_to_full_text(self, engine, long_text):
        detections = engine.predict("long", long_text)
        assert detections
        assert_offsets_consistent(detections, long_text)

    def test_detections_span_beyond_first_chunk(self, engine, long_text):
        detections = engine.predict("long", long_text)
        assert max(d.span.end for d in detections) > CHUNK_MAX_CHARS

    def test_no_duplicate_spans_from_overlap(self, engine, long_text):
        detections = engine.predict("long", long_text)
        keys = [(d.span.start, d.span.end, d.entity_type) for d in detections]
        assert len(keys) == len(set(keys))

    def test_results_sorted_by_offset(self, engine, long_text):
        detections = engine.predict("long", long_text)
        starts = [d.span.start for d in detections]
        assert starts == sorted(starts)

    def test_known_entity_recurs_across_chunk_boundary(self, engine, long_text):
        detections = engine.predict("long", long_text)
        orgs = [d.span.text for d in detections if d.entity_type == EntityType.ORG]
        assert orgs.count("宏發精密工業股份有限公司") >= 2


class TestAvailabilityWithoutTransformers:
    def test_is_available_false_when_transformers_not_importable(self, monkeypatch):
        """模擬 transformers 未安裝：sys.modules 塞 None 會讓 import 拋 ImportError。"""
        monkeypatch.setitem(sys.modules, "transformers", None)
        assert CkipHfEngine().is_available() is False

    def test_is_available_false_when_torch_not_importable(self, monkeypatch):
        monkeypatch.setitem(sys.modules, "torch", None)
        assert CkipHfEngine().is_available() is False
