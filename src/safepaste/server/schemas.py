"""API request/response 契約（前後端共同契約，M0 凍結初版）。

只有 M5-5a owner 可改動；改動須通知前端 owner。
"""

from __future__ import annotations

from pydantic import BaseModel, Field

from safepaste.pipeline.models import (
    Detection,
    EntityType,
    MappingEntry,
    PipelineRun,
    Stage,
)


class HealthResponse(BaseModel):
    status: str = "ok"
    version: str


class ProjectSummary(BaseModel):
    project_id: str
    name: str
    entry_count: int = 0
    document_count: int = 0


class CreateProjectRequest(BaseModel):
    name: str


class UploadResponse(BaseModel):
    doc_id: str
    filename: str
    format: str
    can_roundtrip: bool
    block_count: int
    warnings: list[str] = Field(default_factory=list)


class RunStatusResponse(BaseModel):
    run: PipelineRun
    stage: Stage
    progress: float = 0.0
    message: str = ""


class Segment(BaseModel):
    """複核頁渲染單位：server 端切好，前端零偏移運算。"""

    text: str
    entity_id: str | None = None
    kind: str = "plain"  # plain | pending | approved | llm_leak | llm_risk


class BlockSegments(BaseModel):
    block_id: str
    segments: list[Segment]


class LlmLeakItem(BaseModel):
    text: str
    reason: str
    suggested_type: EntityType | None = None
    located: bool = True


class LlmRiskItem(BaseModel):
    clue: str
    inference: str
    severity: str  # low | medium | high


class ReviewData(BaseModel):
    doc_id: str
    blocks: list[BlockSegments]
    entries: list[MappingEntry]
    llm_leaks: list[LlmLeakItem] = Field(default_factory=list)
    llm_risks: list[LlmRiskItem] = Field(default_factory=list)
    degraded_ner: bool = False
    degraded_llm: bool = False
    # 第二道防線補抓到的字串：偵測層漏抓的直接證據，複核者看到就該把這份文件看得更仔細
    sweep_fixed: list[str] = Field(default_factory=list)
    pending_count: int = 0


class EntityActionRequest(BaseModel):
    action: str  # approve | reject | override_code | add_variant
    value: str | None = None


class ManualDetectionRequest(BaseModel):
    block_id: str
    start: int
    end: int
    entity_type: EntityType


class ExportResponse(BaseModel):
    download_url: str
    residual_count: int = 0


class RestoreRequest(BaseModel):
    project_id: str
    text: str


class RestoreResponse(BaseModel):
    restored_text: str
    replaced_counts: dict[str, int] = Field(default_factory=dict)
    unknown_code_warnings: list[str] = Field(default_factory=list)


class WizardStatusResponse(BaseModel):
    state: str
    progress: float = 0.0
    message: str = ""
    actions: list[str] = Field(default_factory=list)
    degraded_llm: bool = False
    detail: dict[str, str] = Field(default_factory=dict)


class WizardAdvanceRequest(BaseModel):
    action: str
    payload: dict[str, str] = Field(default_factory=dict)


class SettingsResponse(BaseModel):
    ner_engine: str
    llm_model: str
    llm_enabled: bool
    person_prefix: str
    language: str = "zh_TW"


class ManualReviewSummary(BaseModel):
    doc_id: str
    detections: list[Detection]
