"""偵測層共同協定與重疊消解。"""

from __future__ import annotations

from typing import Protocol

from safepaste.pipeline.models import Detection


class Detector(Protocol):
    """所有偵測器（regex / NER / manual）的最小介面。"""

    name: str

    def detect(self, block_id: str, text: str) -> list[Detection]: ...


def resolve_overlaps(dets: list[Detection]) -> list[Detection]:
    """重疊 span 取捨：checksum_valid=True > 較長 span > 較高 score。

    完全相同 span 且同 entity_type 先去重（保留高分）。回傳依 (block_id, start) 排序。
    """
    best: dict[tuple[str, int, int, str], Detection] = {}
    for det in dets:
        key = (det.block_id, det.span.start, det.span.end, det.entity_type.value)
        current = best.get(key)
        if current is None or det.score > current.score:
            best[key] = det

    def _priority(det: Detection) -> tuple[int, int, float]:
        return (
            1 if det.checksum_valid else 0,
            det.span.end - det.span.start,
            det.score,
        )

    chosen: list[Detection] = []
    for det in sorted(best.values(), key=_priority, reverse=True):
        overlapped = any(
            c.block_id == det.block_id and det.span.start < c.span.end and c.span.start < det.span.end
            for c in chosen
        )
        if not overlapped:
            chosen.append(det)
    chosen.sort(key=lambda d: (d.block_id, d.span.start, d.span.end))
    return chosen
