"""xlsx adapter：cell 為原子單位（block_id = "{sheet_name}!{coordinate}"）。

只處理字串值 cell；數字 / 日期 / None 跳過。
公式 cell（openpyxl 預設模式下 value 以 "=" 開頭）不處理，數量記入 warnings。
合併儲存格：值只存在左上角 cell，照常處理；其餘 MergedCell 值為 None，自然跳過。
"""

from __future__ import annotations

import uuid
from pathlib import Path

from openpyxl import load_workbook

from safepaste.ingest.base import ParsedDocument
from safepaste.pipeline.models import TextBlock


class XlsxAdapter:
    formats = ("xlsx",)

    def __init__(self) -> None:
        # doc_id → 原始檔路徑（export 需重開原檔以保留格式）
        self._src_paths: dict[str, Path] = {}

    def parse(self, path: Path) -> ParsedDocument:
        wb = load_workbook(path, keep_vba=False)
        blocks: list[TextBlock] = []
        formula_count = 0
        try:
            for ws in wb.worksheets:
                for row in ws.iter_rows():
                    for cell in row:
                        value = cell.value
                        if not isinstance(value, str):
                            continue  # 數字 / 日期 / None / 合併儲存格非左上角，皆跳過
                        if value.startswith("="):
                            formula_count += 1
                            continue
                        blocks.append(
                            TextBlock(block_id=f"{ws.title}!{cell.coordinate}", text=value)
                        )
        finally:
            wb.close()
        warnings: list[str] = []
        if formula_count:
            warnings.append(f"{formula_count} 個公式儲存格未處理")
        parsed = ParsedDocument(
            doc_id=uuid.uuid4().hex[:12],
            filename=path.name,
            format="xlsx",
            can_roundtrip=True,
            blocks=blocks,
            warnings=warnings,
        )
        self._src_paths[parsed.doc_id] = path
        return parsed

    def export(
        self, parsed: ParsedDocument, plan_applied_blocks: list[TextBlock], out_path: Path
    ) -> None:
        """把替換後的 block 寫回原檔複本（字型 / 框線 / 欄寬由 openpyxl 原地保留）。

        v1 限制：export 需開啟原始檔案，因此必須由同一個 adapter 實例先 parse 過該文件。
        """
        src_path = self._src_paths.get(parsed.doc_id)
        if src_path is None:
            raise ValueError(
                f"XlsxAdapter.export 找不到 doc {parsed.doc_id} 的原始檔："
                "export 需由同一個 adapter 實例先 parse（v1 限制）"
            )
        wb = load_workbook(src_path, keep_vba=False)
        try:
            for block in plan_applied_blocks:
                sheet_name, coordinate = block.block_id.rsplit("!", 1)
                wb[sheet_name][coordinate] = block.text
            wb.save(out_path)
        finally:
            wb.close()
