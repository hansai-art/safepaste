"""LLM 複核回傳契約（M1 凍結；M3b 實作 client）。"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from safepaste.pipeline.models import EntityType


class LeakFinding(BaseModel):
    text: str
    reason: str
    suggested_type: EntityType | None = None


class RiskFinding(BaseModel):
    clue: str
    inference: str
    severity: Literal["low", "medium", "high"]


class ReviewReport(BaseModel):
    leaks: list[LeakFinding] = Field(default_factory=list)
    risks: list[RiskFinding] = Field(default_factory=list)
    model: str = ""
    chunks: int = 0
    duration_s: float = 0.0
