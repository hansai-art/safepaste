"""Live Ollama 測試（需要本機 Ollama 在 127.0.0.1:11434 跑著，且 phi4-mini 已 pull）。

誠實分離「機制正確」與「模型品質」：
- test_simple_schema_returns_valid_object / test_review_runs_and_returns_valid_report
  只驗證「跑得通、輸出合法」（嚴格 assert）。
- test_review_catches_leaked_email 驗證「有沒有抓到漏網 email」，
  標 xfail(strict=False)：小模型品質不保證，抓不到不算機制壞掉。
"""

from __future__ import annotations

import pytest
from pydantic import BaseModel

from safepaste.llm.ollama_client import OllamaClient
from safepaste.llm.review import OllamaReviewer
from safepaste.pipeline.models import TextBlock

pytestmark = pytest.mark.live

_MODEL = "phi4-mini"

_LEAKY_TEXT = (
    "客戶A是本案窗口，任職於公司B。\n"
    "如有問題請聯絡 wang.tester@hongfa-fake.tw，我們會盡快回覆。\n"
    "客戶A的統編為統編A，手機為手機A。"
)


class _Sample(BaseModel):
    answer: str


class TestChatStructuredLive:
    def test_simple_schema_returns_valid_object(self):
        client = OllamaClient()
        result = client.chat_structured(
            model=_MODEL,
            system="你是測試用助理，只回傳符合 schema 的 JSON，不要輸出其他文字。",
            user="請把 answer 欄位設為字串 'ok'。",
            schema=_Sample,
        )
        assert isinstance(result, _Sample)
        assert isinstance(result.answer, str)
        assert result.answer != ""


class TestReviewLive:
    @staticmethod
    def _run_review():
        client = OllamaClient()
        reviewer = OllamaReviewer(client, _MODEL)
        blocks = [TextBlock(block_id="b0", text=_LEAKY_TEXT)]
        return reviewer.review(blocks, known_codes=["客戶A", "公司B", "統編A", "手機A"])

    def test_review_runs_and_returns_valid_report(self):
        report = self._run_review()
        assert report.model == _MODEL
        assert report.chunks >= 1
        assert report.duration_s >= 0
        assert isinstance(report.leaks, list)
        assert isinstance(report.risks, list)

    @pytest.mark.xfail(strict=False, reason="小模型品質不保證，僅驗證機制不驗證抓取率")
    def test_review_catches_leaked_email(self):
        report = self._run_review()
        assert any("wang.tester@hongfa-fake.tw" in leak.text for leak in report.leaks)
