"""長文切塊與偏移還原（NER 引擎輸入長度受限時用）。"""

from __future__ import annotations

from safepaste.pipeline.models import Detection, Span


def chunk_text(text: str, max_chars: int, overlap: int) -> list[tuple[int, str]]:
    """切成 (offset, chunk)。邊界對齊至換行或句號，找不到就硬切；相鄰 chunk 重疊 overlap 字。"""
    if max_chars <= 0:
        raise ValueError("max_chars 必須 > 0")
    if overlap < 0 or overlap >= max_chars:
        raise ValueError("overlap 必須在 [0, max_chars) 之間")
    if len(text) <= max_chars:
        return [(0, text)]
    chunks: list[tuple[int, str]] = []
    start = 0
    while start < len(text):
        end = min(start + max_chars, len(text))
        if end < len(text):
            cut = max(text.rfind("\n", start + 1, end), text.rfind("。", start + 1, end))
            if cut > start:
                end = cut + 1
        chunks.append((start, text[start:end]))
        if end >= len(text):
            break
        start = max(end - overlap, start + 1)
    return chunks


def merge_chunk_detections(dets_per_chunk: list[tuple[int, list[Detection]]]) -> list[Detection]:
    """chunk 內偏移映回全文並去重（重疊區的重複命中保留高分那筆）。"""
    merged: dict[tuple[str, int, int, str], Detection] = {}
    for offset, dets in dets_per_chunk:
        for det in dets:
            span = Span(start=det.span.start + offset, end=det.span.end + offset, text=det.span.text)
            candidate = det.model_copy(update={"span": span})
            key = (det.block_id, span.start, span.end, det.entity_type.value)
            current = merged.get(key)
            if current is None or candidate.score > current.score:
                merged[key] = candidate
    return sorted(merged.values(), key=lambda d: (d.block_id, d.span.start, d.span.end))
