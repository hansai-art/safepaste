"""LLM 複核（第三道防線）：分塊呼叫本地 Ollama，合併去重、過濾已知代碼。

只做「找漏網 + 風險評估」，不參與替換與還原（見 pipeline/orchestrator.py 的 LlmReviewer protocol）。
"""

from __future__ import annotations

import logging
import re
import time

from safepaste.constants import CODE_PREFIXES
from safepaste.detect.chunking import chunk_text
from safepaste.llm.ollama_client import OllamaClient, OllamaStructuredError
from safepaste.llm.prompts import (
    REVIEW_SYSTEM_PROMPT,
    LlmReviewPayload,
    build_review_user_prompt,
)
from safepaste.llm.schemas import LeakFinding, ReviewReport, RiskFinding
from safepaste.pipeline.models import EntityType, TextBlock

logger = logging.getLogger(__name__)

_CHUNK_MAX = 6000
_CHUNK_OVERLAP = 200

_CODE_PATTERN = re.compile(
    "^(?:" + "|".join(re.escape(prefix) for prefix in CODE_PREFIXES.values()) + r")[A-Z]+$"
)


def _looks_like_code(text: str, known_codes: set[str]) -> bool:
    """text 本身是已知代碼，或長得像代碼樣式（前綴 + A..Z 序列）→ 視為代碼，非漏網。"""
    return text in known_codes or bool(_CODE_PATTERN.match(text))


# 一個實體片段不會超過這個長度；最長的合法情況是 email 與公司全名。
# 超過就代表模型回的是整句或整段，那不是可以拿去定位的漏網指認。
_MAX_LEAK_LEN = 40

# 人名與公司名裡面不會有中文句讀。出現就代表模型回的是整行欄位（「案件編號：CS-2026-3312」）
# 或整句（「本約總價金為新台幣三百八十萬元整，」），這兩種在實測雜訊裡佔一半。
# 全形括號故意不列入：公司名偶爾寫成「采風國際貿易有限公司（采風）」，那還是有效指認。
_SENTENCE_PUNCT = "，。；：、？！"


def _reject_reason(text: str, known_codes: set[str]) -> str | None:
    """回傳丟棄原因，None 表示保留。

    提示詞已經明講「只填名字本身、不要回報含代碼的字串」，小模型照樣不遵守：
    實測 phi4-mini 回了整行表格、整句、以及一堆含有已置換代碼的句子。
    所以這裡用程式碼把關，理由與第二道防線相同：模型講的話要驗證，不能直接採信。
    """
    if any(code in text for code in known_codes):
        # 含有代碼 = 模型指的是已經換好的東西，不是漏網
        return "contains_code"
    if "\n" in text or "|" in text:
        return "row_or_multiline"
    if any(ch in text for ch in _SENTENCE_PUNCT):
        return "sentence_punct"
    if len(text) > _MAX_LEAK_LEN:
        return "too_long"
    return None


def _to_entity_type(value: str | None) -> EntityType | None:
    if value is None:
        return None
    try:
        return EntityType(value)
    except ValueError:
        return None


class OllamaReviewer:
    """LlmReviewer 實作：injected OllamaClient + 指定模型名。"""

    def __init__(self, client: OllamaClient, model: str) -> None:
        self.client = client
        self.model = model

    def review(self, blocks: list[TextBlock], known_codes: list[str]) -> ReviewReport:
        start = time.monotonic()
        full_text = "".join(block.text for block in blocks)
        chunks = chunk_text(full_text, _CHUNK_MAX, _CHUNK_OVERLAP)
        known_code_set = set(known_codes)

        leaks_by_text: dict[str, LeakFinding] = {}
        risks_by_clue: dict[str, RiskFinding] = {}
        dropped: dict[str, int] = {}

        for _offset, chunk in chunks:
            user_prompt = build_review_user_prompt(chunk, known_codes)
            try:
                payload = self.client.chat_structured(
                    model=self.model,
                    system=REVIEW_SYSTEM_PROMPT,
                    user=user_prompt,
                    schema=LlmReviewPayload,
                )
            except OllamaStructuredError:
                logger.warning(
                    "LLM 複核：一個 chunk 輸出不是合法 JSON，略過該 chunk（model=%s）",
                    self.model,
                )
                continue

            for leak in payload.leaks:
                if _looks_like_code(leak.text, known_code_set):
                    continue
                reason = _reject_reason(leak.text, known_code_set)
                if reason is not None:
                    dropped[reason] = dropped.get(reason, 0) + 1
                    continue
                if leak.text in leaks_by_text:
                    continue
                leaks_by_text[leak.text] = LeakFinding(
                    text=leak.text,
                    reason=leak.reason,
                    suggested_type=_to_entity_type(leak.suggested_type),
                )

            for risk in payload.risks:
                if risk.clue in risks_by_clue:
                    continue
                risks_by_clue[risk.clue] = RiskFinding(
                    clue=risk.clue,
                    inference=risk.inference,
                    severity=risk.severity,
                )

        if dropped:
            logger.info(
                "LLM 複核：丟棄 %d 筆非實體回報（%s，model=%s）",
                sum(dropped.values()),
                "、".join(f"{k}×{v}" for k, v in sorted(dropped.items())),
                self.model,
            )

        return ReviewReport(
            leaks=list(leaks_by_text.values()),
            risks=list(risks_by_clue.values()),
            model=self.model,
            chunks=len(chunks),
            duration_s=time.monotonic() - start,
        )
