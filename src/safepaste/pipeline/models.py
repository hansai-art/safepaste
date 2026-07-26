"""全案共同資料模型（凍結契約）。

所有層（detect / mapping / replace / sweep / llm / restore / server）共用這裡的型別。
變更此檔需 orchestrator 核准，並同步檢查所有 import 端。
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, Field


class EntityType(StrEnum):
    PERSON = "PERSON"
    ORG = "ORG"
    LOCATION = "LOCATION"
    TW_NATIONAL_ID = "TW_NATIONAL_ID"
    TW_UBN = "TW_UBN"  # 統一編號
    MOBILE_TW = "MOBILE_TW"
    LANDLINE_TW = "LANDLINE_TW"
    EMAIL = "EMAIL"
    CREDIT_CARD = "CREDIT_CARD"
    BANK_ACCOUNT = "BANK_ACCOUNT"


class DetectionSource(StrEnum):
    REGEX = "regex"
    NER = "ner"
    LLM = "llm"
    MANUAL = "manual"
    SWEEP = "sweep"


class Span(BaseModel):
    """Block 內字元偏移（半開區間 [start, end)）。text 為原文切片，供驗證。"""

    start: int
    end: int
    text: str


class Detection(BaseModel):
    block_id: str
    span: Span
    entity_type: EntityType
    score: float = Field(ge=0.0, le=1.0)
    source: DetectionSource
    detector_name: str
    checksum_valid: bool | None = None


class SweepHit(BaseModel):
    """第二道防線：對照表回掃命中。"""

    block_id: str
    span: Span
    entity_id: str
    matched_variant: str


class TextBlock(BaseModel):
    """文件解析後的最小文字單位（段落 / cell / 頁）。"""

    block_id: str
    text: str


class Stage(StrEnum):
    PARSE = "parse"
    DETECT = "detect"
    MAP = "map"
    REPLACE = "replace"
    SWEEP = "sweep"
    LLM_REVIEW = "llm_review"
    AWAIT_HUMAN = "await_human"
    DONE = "done"
    ERROR = "error"


class StageEvent(BaseModel):
    stage: Stage
    progress: float = Field(ge=0.0, le=1.0, default=0.0)
    message: str = ""


class PipelineRun(BaseModel):
    run_id: str
    project_id: str
    doc_id: str
    stage: Stage
    degraded_ner: bool = False
    degraded_llm: bool = False
    # 第二道防線補抓到、且已就地替換的殘留：偵測層漏抓的證據，UI 需警示
    sweep_fixed: list[str] = Field(default_factory=list)
    error: str | None = None
    started_at: datetime
    finished_at: datetime | None = None


class MappingEntry(BaseModel):
    entity_id: str
    canonical: str
    variants: list[str] = Field(default_factory=list)
    code: str
    entity_type: EntityType
    sources: list[DetectionSource] = Field(default_factory=list)
    status: Literal["pending", "approved", "rejected"] = "pending"
    documents: list[str] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class MappingFile(BaseModel):
    schema_version: int = 1
    project_id: str
    code_prefix_overrides: dict[str, str] = Field(default_factory=dict)
    entries: list[MappingEntry] = Field(default_factory=list)
