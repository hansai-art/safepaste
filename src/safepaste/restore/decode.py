"""代碼還原：AI 回覆貼回後把代碼換回真名。"""

from __future__ import annotations

import re

from pydantic import BaseModel, Field

from safepaste.constants import CODE_PREFIXES
from safepaste.pipeline.models import MappingEntry


class RestoreReport(BaseModel):
    replaced_counts: dict[str, int] = Field(default_factory=dict)
    unknown_code_warnings: list[str] = Field(default_factory=list)


def restore_text(text: str, entries: list[MappingEntry]) -> tuple[str, RestoreReport]:
    """只還原 approved + pending 的代碼（rejected 不還原）；最長代碼優先（客戶AA 先於 客戶A）。"""
    usable = {e.code: e.canonical for e in entries if e.status != "rejected"}
    counts: dict[str, int] = {}
    restored = text
    if usable:
        codes = sorted(usable, key=len, reverse=True)
        pattern = re.compile("(?:" + "|".join(re.escape(c) for c in codes) + ")(?![A-Z])")

        def _sub(match: re.Match[str]) -> str:
            code = match.group()
            counts[code] = counts.get(code, 0) + 1
            return usable[code]

        restored = pattern.sub(_sub, text)

    known_codes = {e.code for e in entries}
    prefixes = sorted(set(CODE_PREFIXES.values()), key=len, reverse=True)
    scan = re.compile("(?:" + "|".join(re.escape(p) for p in prefixes) + ")[A-Z]{1,3}(?![A-Z])")
    warnings: list[str] = []
    for match in scan.finditer(text):
        candidate = match.group()
        if candidate not in known_codes and candidate not in warnings:
            warnings.append(candidate)
    return restored, RestoreReport(replaced_counts=counts, unknown_code_warnings=warnings)
