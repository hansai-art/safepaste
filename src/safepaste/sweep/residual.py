"""第二道防線：對照表回掃殘留（canonical + variants 全列）。"""

from __future__ import annotations

import unicodedata

from safepaste.pipeline.models import MappingEntry, Span, SweepHit


class SweepError(RuntimeError):
    """enforce 替換後仍有殘留。"""


def _fold(s: str) -> str:
    """逐字 NFKC + casefold（僅在長度不變時採用，維持偏移對齊）：CJK 精確、latin 不分大小寫。"""
    out: list[str] = []
    for ch in s:
        folded = unicodedata.normalize("NFKC", ch).casefold()
        out.append(folded if len(folded) == 1 else ch)
    return "".join(out)


def sweep_residuals(
    text: str, entries: list[MappingEntry], block_id: str = ""
) -> list[SweepHit]:
    """掃描殘留：最長優先避免重疊重複計數；rejected entries 不掃。"""
    terms: list[tuple[str, MappingEntry]] = []
    for entry in entries:
        if entry.status == "rejected":
            continue
        for term in [entry.canonical, *entry.variants]:
            if term:
                terms.append((term, entry))
    terms.sort(key=lambda item: len(item[0]), reverse=True)

    folded_text = _fold(text)
    taken: list[tuple[int, int]] = []
    hits: list[SweepHit] = []
    for term, entry in terms:
        folded_term = _fold(term)
        idx = folded_text.find(folded_term)
        while idx != -1:
            end = idx + len(folded_term)
            if not any(idx < t_end and t_start < end for t_start, t_end in taken):
                taken.append((idx, end))
                hits.append(
                    SweepHit(
                        block_id=block_id,
                        span=Span(start=idx, end=end, text=text[idx:end]),
                        entity_id=entry.entity_id,
                        matched_variant=term,
                    )
                )
            idx = folded_text.find(folded_term, idx + 1)
    hits.sort(key=lambda h: h.span.start)
    return hits


def enforce(
    text: str, entries: list[MappingEntry], block_id: str = ""
) -> tuple[str, list[SweepHit]]:
    """殘留就地替換為對應 code，再掃一次；仍有殘留 → raise SweepError。"""
    hits = sweep_residuals(text, entries, block_id)
    if not hits:
        return text, []
    code_by_id = {entry.entity_id: entry.code for entry in entries}
    new_text = text
    for hit in sorted(hits, key=lambda h: h.span.start, reverse=True):
        new_text = new_text[: hit.span.start] + code_by_id[hit.entity_id] + new_text[hit.span.end :]
    if sweep_residuals(new_text, entries, block_id):
        raise SweepError(f"enforce 替換後仍有殘留（block={block_id!r}）")
    return new_text, hits
