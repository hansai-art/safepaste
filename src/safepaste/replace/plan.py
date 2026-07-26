"""偵測結果 → 替換計畫（每 block 按 start 降冪 = 右到左套用）。"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol

from pydantic import BaseModel, Field

from safepaste.pipeline.models import Detection, DetectionSource, EntityType, MappingEntry, Span


class _Store(Protocol):
    """避免直接依賴 mapping 層的最小介面。"""

    def get_or_assign(
        self, text: str, etype: EntityType, source: DetectionSource, doc_id: str
    ) -> MappingEntry: ...


class ReplacementPlan(BaseModel):
    doc_id: str
    by_block: dict[str, list[tuple[Span, str]]] = Field(default_factory=dict)


def build_replacement_plan(
    detections: Sequence[Detection], store: _Store, doc_id: str
) -> tuple[ReplacementPlan, list[MappingEntry]]:
    """對每個 detection 指派代碼，產出右到左替換計畫與涉及的 entries（依首次出現排序）。"""
    plan = ReplacementPlan(doc_id=doc_id)
    entries: dict[str, MappingEntry] = {}
    for det in detections:
        entry = store.get_or_assign(det.span.text, det.entity_type, det.source, doc_id)
        entries.setdefault(entry.entity_id, entry)
        plan.by_block.setdefault(det.block_id, []).append((det.span, entry.code))
    for repls in plan.by_block.values():
        repls.sort(key=lambda r: r[0].start, reverse=True)
    return plan, list(entries.values())
