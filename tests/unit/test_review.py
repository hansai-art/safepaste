"""OllamaReviewer 測試：fake client 注入，驗證分塊合併、去重、代碼過濾、容錯。"""

from __future__ import annotations

from safepaste.llm.ollama_client import OllamaStructuredError
from safepaste.llm.prompts import LlmLeakItem, LlmReviewPayload, LlmRiskItem
from safepaste.llm.review import OllamaReviewer
from safepaste.pipeline.models import EntityType, TextBlock


class FakeClient:
    """依呼叫順序回傳 payloads 佇列（可混 Exception 實例）；用盡後重複最後一個。"""

    def __init__(self, payloads):
        self.payloads = list(payloads)
        self._last = self.payloads[-1] if self.payloads else None
        self.calls: list[dict] = []

    def chat_structured(self, model, system, user, schema, temperature=0.0):
        self.calls.append({"model": model, "system": system, "user": user})
        item = self.payloads.pop(0) if self.payloads else self._last
        if isinstance(item, Exception):
            raise item
        return item


def _blocks(text: str) -> list[TextBlock]:
    return [TextBlock(block_id="b0", text=text)]


class TestBasic:
    def test_single_chunk_merges_leaks_and_risks(self):
        payload = LlmReviewPayload(
            leaks=[LlmLeakItem(text="王小明", reason="疑似殘留人名", suggested_type="PERSON")],
            risks=[LlmRiskItem(clue="全台唯一做XX的公司", inference="可反推公司身分", severity="high")],
        )
        client = FakeClient([payload])
        reviewer = OllamaReviewer(client, "fake-model")

        report = reviewer.review(_blocks("客戶A是王小明，公司B..."), known_codes=["客戶A", "公司B"])

        assert report.model == "fake-model"
        assert report.chunks == 1
        assert report.duration_s >= 0
        assert len(report.leaks) == 1
        assert report.leaks[0].text == "王小明"
        assert report.leaks[0].suggested_type == EntityType.PERSON
        assert len(report.risks) == 1
        assert report.risks[0].severity == "high"

    def test_known_code_and_code_pattern_filtered(self):
        payload = LlmReviewPayload(
            leaks=[
                LlmLeakItem(text="客戶A", reason="其實是代碼本身", suggested_type=None),
                LlmLeakItem(text="公司ZZ", reason="長得像代碼樣式", suggested_type=None),
                LlmLeakItem(text="王小明", reason="真的漏網", suggested_type="PERSON"),
            ],
            risks=[],
        )
        client = FakeClient([payload])
        reviewer = OllamaReviewer(client, "fake-model")

        report = reviewer.review(_blocks("some text"), known_codes=["客戶A"])

        assert [leak.text for leak in report.leaks] == ["王小明"]

    def test_invalid_suggested_type_becomes_none(self):
        payload = LlmReviewPayload(
            leaks=[LlmLeakItem(text="王小明", reason="x", suggested_type="NOT_A_TYPE")],
            risks=[],
        )
        client = FakeClient([payload])
        reviewer = OllamaReviewer(client, "fake-model")
        report = reviewer.review(_blocks("text"), known_codes=[])
        assert report.leaks[0].suggested_type is None


class TestNonEntityRejection:
    """小模型會回整句、整行表格、含代碼的句子（實測 phi4-mini 雜訊 34 筆的主要來源）。

    這些不是漏網指認，拿去原文也定位不到，只會稀釋複核者的注意力，所以在程式碼擋掉。
    """

    def test_sentence_and_row_and_code_bearing_are_dropped(self):
        payload = LlmReviewPayload(
            leaks=[
                LlmLeakItem(text="案件編號：CS-2026-3312", reason="整行欄位", suggested_type=None),
                LlmLeakItem(text="本約總價金為新台幣三百八十萬元整，", reason="整句", suggested_type=None),
                LlmLeakItem(text="聯絡人 | 偉成", reason="整格表格", suggested_type="PERSON"),
                LlmLeakItem(text="由客戶A負責本案", reason="含已置換代碼", suggested_type=None),
                LlmLeakItem(text="偉成", reason="只有名沒有姓", suggested_type="PERSON"),
            ],
            risks=[],
        )
        client = FakeClient([payload])
        reviewer = OllamaReviewer(client, "fake-model")

        report = reviewer.review(_blocks("由客戶A負責本案"), known_codes=["客戶A"])

        assert [leak.text for leak in report.leaks] == ["偉成"]

    def test_over_long_text_dropped(self):
        payload = LlmReviewPayload(
            leaks=[LlmLeakItem(text="甲" * 41, reason="整段", suggested_type=None)],
            risks=[],
        )
        reviewer = OllamaReviewer(FakeClient([payload]), "fake-model")
        assert reviewer.review(_blocks("text"), known_codes=[]).leaks == []

    def test_legitimate_long_entities_survive(self):
        """公司全名與 email 是合法的長字串，不能被長度或標點守門誤殺。"""
        payload = LlmReviewPayload(
            leaks=[
                LlmLeakItem(text="昌隆國際企業股份有限公司", reason="公司全名", suggested_type="ORG"),
                LlmLeakItem(text="chang.long@example.com.tw", reason="信箱", suggested_type="EMAIL"),
                LlmLeakItem(text="采風國際貿易有限公司（采風）", reason="全稱加簡稱", suggested_type="ORG"),
            ],
            risks=[],
        )
        reviewer = OllamaReviewer(FakeClient([payload]), "fake-model")
        report = reviewer.review(_blocks("text"), known_codes=[])
        assert len(report.leaks) == 3


class TestChunkingAndDedup:
    def test_multiple_chunks_dedup_across_chunks(self):
        payload1 = LlmReviewPayload(
            leaks=[LlmLeakItem(text="王小明", reason="a", suggested_type="PERSON")],
            risks=[LlmRiskItem(clue="獨特事件", inference="可反推", severity="medium")],
        )
        payload2 = LlmReviewPayload(
            leaks=[LlmLeakItem(text="王小明", reason="b", suggested_type="PERSON")],
            risks=[LlmRiskItem(clue="獨特事件", inference="可反推2", severity="high")],
        )
        client = FakeClient([payload1, payload2])
        reviewer = OllamaReviewer(client, "fake-model")

        long_text = "甲乙丙。" * 3000  # 遠超過 6000 字，強制分塊
        report = reviewer.review(_blocks(long_text), known_codes=[])

        assert report.chunks >= 2
        assert len(client.calls) == report.chunks
        assert len(report.leaks) == 1  # text 相同 → 去重
        assert len(report.risks) == 1  # clue 相同 → 去重，保留第一筆
        assert report.risks[0].inference == "可反推"


class TestFaultTolerance:
    def test_chunk_failure_is_skipped_not_fatal(self):
        payload_ok = LlmReviewPayload(
            leaks=[LlmLeakItem(text="王小明", reason="ok", suggested_type="PERSON")],
            risks=[],
        )
        client = FakeClient([OllamaStructuredError("bad json"), payload_ok])
        reviewer = OllamaReviewer(client, "fake-model")

        long_text = "甲乙丙。" * 3000
        report = reviewer.review(_blocks(long_text), known_codes=[])

        assert report.chunks >= 2
        assert len(client.calls) == report.chunks
        assert len(report.leaks) == 1


class TestEmptyInput:
    def test_empty_blocks(self):
        payload = LlmReviewPayload(leaks=[], risks=[])
        client = FakeClient([payload])
        reviewer = OllamaReviewer(client, "fake-model")
        report = reviewer.review([], known_codes=[])
        assert report.chunks == 1  # chunk_text("") -> 一個空 chunk
        assert report.leaks == []
        assert report.risks == []
