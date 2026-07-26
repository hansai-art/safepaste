"""把假名化後的 block 切成前端可直接渲染的 segments（前端零偏移運算）。"""

from __future__ import annotations

from safepaste.pipeline.models import MappingEntry, TextBlock
from safepaste.server.schemas import BlockSegments, Segment


def _mark_spans(text: str, needles: list[tuple[str, str, str]]) -> list[tuple[int, int, str, str]]:
    """在 text 中找出 needles 的所有出現位置。

    needles: [(字串, kind, entity_id)]，長字串優先，避免「客戶A」蓋掉「客戶AA」。
    回傳 [(start, end, kind, entity_id)]，已排序且不重疊。
    """
    spans: list[tuple[int, int, str, str]] = []
    taken = [False] * len(text)
    for needle, kind, entity_id in sorted(needles, key=lambda n: -len(n[0])):
        if not needle:
            continue
        start = text.find(needle)
        while start != -1:
            end = start + len(needle)
            if not any(taken[start:end]):
                spans.append((start, end, kind, entity_id))
                for i in range(start, end):
                    taken[i] = True
            start = text.find(needle, start + 1)
    return sorted(spans)


def build_block_segments(
    blocks: list[TextBlock],
    entries: list[MappingEntry],
    leak_texts: list[str] | None = None,
) -> tuple[list[BlockSegments], set[str]]:
    """回傳 (每 block 的 segments, 成功定位的 leak 文字集合)。"""
    leak_texts = leak_texts or []
    needles: list[tuple[str, str, str]] = [
        (entry.code, "approved" if entry.status == "approved" else "pending", entry.entity_id)
        for entry in entries
        if entry.status != "rejected"
    ]
    needles += [(text, "llm_leak", "") for text in leak_texts]

    located: set[str] = set()
    result: list[BlockSegments] = []
    for block in blocks:
        spans = _mark_spans(block.text, needles)
        segments: list[Segment] = []
        cursor = 0
        for start, end, kind, entity_id in spans:
            if start > cursor:
                segments.append(Segment(text=block.text[cursor:start]))
            piece = block.text[start:end]
            segments.append(
                Segment(text=piece, entity_id=entity_id or None, kind=kind)
            )
            if kind == "llm_leak":
                located.add(piece)
            cursor = end
        if cursor < len(block.text):
            segments.append(Segment(text=block.text[cursor:]))
        result.append(BlockSegments(block_id=block.block_id, segments=segments))
    return result, located
