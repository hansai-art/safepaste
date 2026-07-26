"""正規式 recognizer：pattern 命中 → checksum 驗證 → context 加權。"""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence

from safepaste.pipeline.models import Detection, DetectionSource, EntityType, Span

_CONTEXT_WINDOW = 30


class PatternRecognizer:
    """單一實體型別的正規式偵測器。

    - validate 存在時：命中先跑 validate，False 直接丟棄；True 則 checksum_valid=True
      且 score 拉到 0.99。
    - context_words：命中位置前後 30 字內含任一 context word 時 score +0.1（上限 1.0）。
    - require_context=True：無 context 命中一律丟棄（高誤報 pattern 用，如銀行帳號）。
    """

    def __init__(
        self,
        name: str,
        entity_type: EntityType,
        patterns: list[tuple[str, float]],
        validate: Callable[[str], bool] | None = None,
        context_words: Sequence[str] = (),
        require_context: bool = False,
    ) -> None:
        self.name = name
        self.entity_type = entity_type
        self.patterns = [(re.compile(pattern), score) for pattern, score in patterns]
        self.validate = validate
        self.context_words = tuple(context_words)
        self.require_context = require_context

    def _has_context(self, text: str, start: int, end: int) -> bool:
        window = text[max(0, start - _CONTEXT_WINDOW) : min(len(text), end + _CONTEXT_WINDOW)]
        return any(word in window for word in self.context_words)

    def detect(self, block_id: str, text: str) -> list[Detection]:
        out: list[Detection] = []
        for pattern, base_score in self.patterns:
            for match in pattern.finditer(text):
                score = base_score
                checksum_valid: bool | None = None
                if self.validate is not None:
                    if not self.validate(match.group()):
                        continue
                    checksum_valid = True
                    score = max(score, 0.99)
                has_context = self._has_context(text, match.start(), match.end())
                if self.require_context and not has_context:
                    continue
                if has_context:
                    score = min(score + 0.1, 1.0)
                out.append(
                    Detection(
                        block_id=block_id,
                        span=Span(start=match.start(), end=match.end(), text=match.group()),
                        entity_type=self.entity_type,
                        score=score,
                        source=DetectionSource.REGEX,
                        detector_name=self.name,
                        checksum_valid=checksum_valid,
                    )
                )
        return out
