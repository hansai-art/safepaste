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

        return ReviewReport(
            leaks=list(leaks_by_text.values()),
            risks=list(risks_by_clue.values()),
            model=self.model,
            chunks=len(chunks),
            duration_s=time.monotonic() - start,
        )
