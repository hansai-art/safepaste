"""純文字替換：右到左套用，偏移不失效。"""

from __future__ import annotations

from safepaste.pipeline.models import Span, TextBlock
from safepaste.replace.plan import ReplacementPlan


def apply_plain(text: str, repls: list[tuple[Span, str]]) -> str:
    """右到左套用替換（防禦性重排序，不信任輸入順序）。"""
    out = text
    for span, code in sorted(repls, key=lambda r: r[0].start, reverse=True):
        out = out[: span.start] + code + out[span.end :]
    return out


def pseudonymize_blocks(blocks: list[TextBlock], plan: ReplacementPlan) -> list[TextBlock]:
    return [
        TextBlock(
            block_id=block.block_id,
            text=apply_plain(block.text, plan.by_block.get(block.block_id, [])),
        )
        for block in blocks
    ]
