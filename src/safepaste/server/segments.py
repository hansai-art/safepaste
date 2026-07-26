"""把文件切成前端可直接渲染的 segments（前端零偏移運算）。

複核頁顯示的是**原文 + 標記**，不是替換後文本：人工複核的任務是判斷
「這個偵測對不對、有沒有漏掉」，看著原文才做得到。替換後的實際內容
由匯出頁呈現（那裡才是「AI 會看到什麼」）。
"""

from __future__ import annotations

from safepaste.mapping.variants import normalize
from safepaste.pipeline.models import MappingEntry, TextBlock
from safepaste.server.schemas import BlockSegments, Segment


def _find_all(text: str, needle: str) -> list[int]:
    """找出 needle 的所有出現位置（CJK 精確；latin 走正規化比對）。"""
    if not needle:
        return []
    positions: list[int] = []
    start = text.find(needle)
    while start != -1:
        positions.append(start)
        start = text.find(needle, start + 1)
    if positions or not needle.isascii():
        return positions
    # latin：大小寫與全半形不敏感
    lowered = normalize(text)
    target = normalize(needle)
    start = lowered.find(target)
    while start != -1 and len(lowered) == len(text):
        positions.append(start)
        start = lowered.find(target, start + 1)
    return positions


def _mark_spans(text: str, needles: list[tuple[str, str, str]]) -> list[tuple[int, int, str, str]]:
    """在 text 中標出 needles。

    needles: [(字串, kind, entity_id)]。長字串優先，避免「台積」蓋掉「台積電」。
    回傳排序後、互不重疊的 [(start, end, kind, entity_id)]。
    """
    spans: list[tuple[int, int, str, str]] = []
    taken = [False] * len(text)
    for needle, kind, entity_id in sorted(needles, key=lambda n: -len(n[0])):
        for start in _find_all(text, needle):
            end = start + len(needle)
            if end <= len(text) and not any(taken[start:end]):
                spans.append((start, end, kind, entity_id))
                for i in range(start, end):
                    taken[i] = True
    return sorted(spans)


def build_block_segments(
    blocks: list[TextBlock],
    entries: list[MappingEntry],
    leak_texts: list[str] | None = None,
) -> tuple[list[BlockSegments], set[str]]:
    """由原文 blocks 與 mapping 建 segments。

    回傳 (每 block 的 segments, 成功定位的 LLM 漏網文字集合)。
    """
    leak_texts = leak_texts or []
    needles: list[tuple[str, str, str]] = []
    for entry in entries:
        if entry.status == "rejected":
            continue
        kind = "approved" if entry.status == "approved" else "pending"
        for text in [entry.canonical, *entry.variants]:
            needles.append((text, kind, entry.entity_id))
        # 代碼本身也標（文件若已含代碼樣式，或看的是替換後文本時仍成立）
        needles.append((entry.code, kind, entry.entity_id))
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
            segments.append(Segment(text=piece, entity_id=entity_id or None, kind=kind))
            if kind == "llm_leak":
                located.add(piece)
            cursor = end
        if cursor < len(block.text):
            segments.append(Segment(text=block.text[cursor:]))
        result.append(BlockSegments(block_id=block.block_id, segments=segments))
    return result, located
