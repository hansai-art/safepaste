"""xlsx 替換：開原檔、逐 block 對 cell 值套 apply_plain、存檔（格式原地保留）。"""

from __future__ import annotations

from pathlib import Path

from safepaste.replace.plain import apply_plain
from safepaste.replace.plan import ReplacementPlan


def apply_plan_to_xlsx(src_path: Path, plan: ReplacementPlan, out_path: Path) -> None:
    """block_id 格式 = "{sheet_name}!{coordinate}"（與 XlsxAdapter.parse 一致）。

    防禦性跳過：非字串 cell（數字 / 日期 / None）與公式 cell（"=" 開頭）
    即使出現在 plan 也不動；plan 指向不存在的工作表則報錯。
    """
    from openpyxl import load_workbook

    wb = load_workbook(src_path, keep_vba=False)
    try:
        for block_id, repls in plan.by_block.items():
            sheet_name, coordinate = block_id.rsplit("!", 1)
            if sheet_name not in wb.sheetnames:
                raise ValueError(f"plan block「{block_id}」指向不存在的工作表：{sheet_name}")
            cell = wb[sheet_name][coordinate]
            value = cell.value
            if not isinstance(value, str) or value.startswith("="):
                continue
            cell.value = apply_plain(value, repls)
        wb.save(out_path)
    finally:
        wb.close()
