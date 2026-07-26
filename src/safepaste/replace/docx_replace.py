"""docx 替換：開原檔、build index、逐 block 套用（格式保留）、存檔。"""

from __future__ import annotations

from pathlib import Path

from docx import Document

from safepaste.replace.docx_index import DocxTextIndex
from safepaste.replace.plan import ReplacementPlan


def apply_plan_to_docx(src_path: Path, plan: ReplacementPlan, out_path: Path) -> None:
    """block_id 格式與 DocxTextIndex.build 一致；plan 指向不存在的 block 即報錯。"""
    doc = Document(str(src_path))
    index = DocxTextIndex.build(doc)
    known_blocks = {block.block_id for block in index.blocks()}
    for block_id, repls in plan.by_block.items():
        if block_id not in known_blocks:
            raise ValueError(f"plan block「{block_id}」在文件索引中不存在")
        index.apply(block_id, repls)
    doc.save(str(out_path))
