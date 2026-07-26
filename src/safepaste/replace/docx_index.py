"""docx run 級文字索引：body 段落 / 表格（含巢狀）/ 每個 section 的 header footer。

設計重點：
- block_id 穩定：`body.p{n}`（body 直接子段落，依序編號，不受插入其間的表格影響）、
  `tbl{n}.r{r}.c{c}.p{p}`（表格；巢狀表格在 cell 內繼續用 `tbl{n}` 編號）、
  `sec{i}.header.p{j}` / `sec{i}.footer.p{j}`。
- 每個 block 的 char_map 對映純文字每個字元回它所在的 (run_idx, offset_in_run)；
  run 清單用 `paragraph.iter_inner_content()` 攤平，hyperlink 內的 run 也一併攤平
  （python-docx 1.2 的 `paragraph.runs` 不含 hyperlink 內的 run，但 `Run.text` setter
  只操作自己那顆 `<w:r>` 元素，不管它的父層是 `<w:p>` 還是 `<w:hyperlink>`，因此可以
  正常做格式保留的文字替換）。
- apply() 右到左套用（防禦性重排序）；同一個 run 內若有多個替換，靠右到左處理順序
  保證較早（較左）替換讀到的仍是尚未被較晚（較右）替換動過的原文字首段。

v1 已知限制：
- 垂直合併儲存格（vMerge continue）在 python-docx 會回傳與上一列相同的 cell 物件；
  這裡只用 `id(cell._tc)` 在同一列內去重（處理水平合併 gridSpan），未處理垂直合併
  跨列重複代理同一內容的狀況（未在測試範圍內，真的遇到時多個 block_id 會指向同一段
  文字，重複套用可能出錯）。
- 文字方塊（`w:txbxContent`）內文字不進索引、不可編輯，只有 `textbox_texts()` 供上層
  警示使用。
"""

from __future__ import annotations

from dataclasses import dataclass

from docx.document import Document as DocxDocument
from docx.oxml.ns import qn
from docx.table import Table
from docx.text.hyperlink import Hyperlink
from docx.text.paragraph import Paragraph
from docx.text.run import Run

from safepaste.pipeline.models import Span, TextBlock


def _leaf_runs(paragraph: Paragraph) -> list[Run]:
    """展開段落內容為扁平 run 清單，hyperlink 內的 run 攤平併入（保留可編輯能力）。"""
    runs: list[Run] = []
    for item in paragraph.iter_inner_content():
        if isinstance(item, Hyperlink):
            runs.extend(item.runs)
        else:
            runs.append(item)
    return runs


def _char_map_for(runs: list[Run]) -> list[tuple[int, int]]:
    char_map: list[tuple[int, int]] = []
    for run_idx, run in enumerate(runs):
        for offset in range(len(run.text)):
            char_map.append((run_idx, offset))
    return char_map


@dataclass
class _Block:
    runs: list[Run]
    text: str
    char_map: list[tuple[int, int]]


class DocxTextIndex:
    """docx 文件的段落級文字索引：block_id → run 清單 + char_map。"""

    def __init__(self, doc: DocxDocument) -> None:
        self.doc = doc
        self._order: list[str] = []
        self._blocks: dict[str, _Block] = {}

    @classmethod
    def build(cls, doc: DocxDocument) -> DocxTextIndex:
        index = cls(doc)
        para_i = 0
        tbl_i = 0
        for item in doc.iter_inner_content():
            if isinstance(item, Paragraph):
                index._register(f"body.p{para_i}", item)
                para_i += 1
            else:
                index._walk_table(item, f"tbl{tbl_i}")
                tbl_i += 1
        for sec_i, section in enumerate(doc.sections):
            header = section.header
            if not header.is_linked_to_previous:
                for p_i, paragraph in enumerate(header.paragraphs):
                    index._register(f"sec{sec_i}.header.p{p_i}", paragraph)
            footer = section.footer
            if not footer.is_linked_to_previous:
                for p_i, paragraph in enumerate(footer.paragraphs):
                    index._register(f"sec{sec_i}.footer.p{p_i}", paragraph)
        return index

    def _walk_table(self, table: Table, prefix: str) -> None:
        """走訪表格 row/cell；水平合併（gridSpan）造成 row.cells 重複回傳同一 cell，
        用 tc 物件身分在同一列內去重。巢狀表格遞迴以 `{cell_prefix}.tbl{n}` 編號。
        """
        for r_i, row in enumerate(table.rows):
            seen: set[int] = set()
            c_i = 0
            for cell in row.cells:
                tc_id = id(cell._tc)
                if tc_id in seen:
                    continue
                seen.add(tc_id)
                cell_prefix = f"{prefix}.r{r_i}.c{c_i}"
                for p_i, paragraph in enumerate(cell.paragraphs):
                    self._register(f"{cell_prefix}.p{p_i}", paragraph)
                for t_i, nested in enumerate(cell.tables):
                    self._walk_table(nested, f"{cell_prefix}.tbl{t_i}")
                c_i += 1

    def _register(self, block_id: str, paragraph: Paragraph) -> None:
        runs = _leaf_runs(paragraph)
        self._blocks[block_id] = _Block(
            runs=runs,
            text="".join(r.text for r in runs),
            char_map=_char_map_for(runs),
        )
        self._order.append(block_id)

    def blocks(self) -> list[TextBlock]:
        return [TextBlock(block_id=bid, text=self._blocks[bid].text) for bid in self._order]

    def apply(self, block_id: str, repls: list[tuple[Span, str]]) -> None:
        """右到左套用；span 落在 run i..j：run i 保留 [0, start_off) + 替換文字
        （沿用 run i 格式）；run i 尾段清空；中間 run 清空；run j 保留 [end_off, len)。
        套用後重建 char_map。
        """
        block = self._blocks[block_id]
        runs = block.runs
        char_map = block.char_map
        text_len = len(block.text)

        def locate(idx: int) -> tuple[int, int]:
            """字元索引 → (run_idx, offset)；idx == text_len（純插入在段落尾端）時
            指向最後一個 run 的尾端，讓 start/end 都可能落在此邊界。"""
            if idx < text_len:
                return char_map[idx]
            last = len(runs) - 1
            return (last, len(runs[last].text))

        for span, code in sorted(repls, key=lambda r: r[0].start, reverse=True):
            run_i, start_off = locate(span.start)
            run_j, end_off = locate(span.end)
            if run_i == run_j:
                cur = runs[run_i].text
                runs[run_i].text = cur[:start_off] + code + cur[end_off:]
            else:
                runs[run_i].text = runs[run_i].text[:start_off] + code
                for k in range(run_i + 1, run_j):
                    runs[k].text = ""
                runs[run_j].text = runs[run_j].text[end_off:]

        block.text = "".join(r.text for r in runs)
        block.char_map = _char_map_for(runs)


def textbox_texts(doc: DocxDocument) -> list[str]:
    """粗掃 document part XML 內所有 `w:txbxContent`，回傳每個文字方塊的純文字。

    python-docx 不支援編輯文字方塊內文字，v1 不處理，這裡只讀出來供上層加警示。
    """
    texts: list[str] = []
    for txbx in doc.element.iter(qn("w:txbxContent")):
        joined = "".join(t.text or "" for t in txbx.iter(qn("w:t")))
        if joined:
            texts.append(joined)
    return texts
