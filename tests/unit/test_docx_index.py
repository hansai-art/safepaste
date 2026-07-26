"""DocxTextIndex 8 個邊界：橫跨多 run、整個 run、壓 run 邊界、同 run 兩實體、
空 run、hyperlink、表格 cell、header/footer。每個測試自建最小 docx 文件以精準控制
run 切分，不依賴共用 fixture（fixture 供 e2e roundtrip 用真實文件結構）。
"""

from __future__ import annotations

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.text.paragraph import Paragraph

from safepaste.pipeline.models import Span
from safepaste.replace.docx_index import DocxTextIndex, textbox_texts


def _doc_with_runs(*texts: str) -> tuple[Document, Paragraph]:
    doc = Document()
    paragraph = doc.add_paragraph()
    for text in texts:
        paragraph.add_run(text)
    return doc, paragraph


def _add_hyperlink(paragraph: Paragraph, text: str, url: str, bold: bool = False):
    """python-docx 無內建 add_hyperlink，手動組 `<w:hyperlink>` 子樹（標準作法）。"""
    part = paragraph.part
    r_id = part.relate_to(
        url,
        "http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink",
        is_external=True,
    )
    hyperlink = OxmlElement("w:hyperlink")
    hyperlink.set(qn("r:id"), r_id)
    run_el = OxmlElement("w:r")
    if bold:
        rpr = OxmlElement("w:rPr")
        rpr.append(OxmlElement("w:b"))
        run_el.append(rpr)
    t_el = OxmlElement("w:t")
    t_el.text = text
    run_el.append(t_el)
    hyperlink.append(run_el)
    paragraph._p.append(hyperlink)
    return hyperlink


def _replace_first(index: DocxTextIndex, block_id: str, entity: str, code: str) -> None:
    block = next(b for b in index.blocks() if b.block_id == block_id)
    start = block.text.index(entity)
    span = Span(start=start, end=start + len(entity), text=entity)
    index.apply(block_id, [(span, code)])


def _char_map_len(index: DocxTextIndex, block_id: str) -> int:
    """char_map 是內部實作細節（TextBlock 契約凍結、無此欄位），白箱讀 _blocks 驗證長度不變式。"""
    return len(index._blocks[block_id].char_map)


class TestSpansMultipleRuns:
    def test_entity_spans_three_runs_preserves_surrounding_text(self):
        # r0="您好，" r1="先王"（實體從此 run 中段開始）r2="測"（完全在實體內）
        # r3="明先生"（實體在此 run 中段結束）
        doc, paragraph = _doc_with_runs("您好，", "先王", "測", "明先生")
        index = DocxTextIndex.build(doc)
        block = index.blocks()[0]
        assert block.text == "您好，先王測明先生"
        assert _char_map_len(index, block.block_id) == len(block.text)

        _replace_first(index, block.block_id, "王測明", "客戶AA")

        new_block = index.blocks()[0]
        assert new_block.text == "您好，先客戶AA先生"
        run_texts = [r.text for r in paragraph.runs]
        assert run_texts == ["您好，", "先客戶AA", "", "先生"]


class TestEntityIsWholeRun:
    def test_whole_bold_run_replaced_stays_bold(self):
        doc, paragraph = _doc_with_runs("資訊部經理", "林測芳", "協同執行。")
        paragraph.runs[1].bold = True
        index = DocxTextIndex.build(doc)
        block = index.blocks()[0]

        _replace_first(index, block.block_id, "林測芳", "客戶AB")

        assert index.blocks()[0].text == "資訊部經理客戶AB協同執行。"
        assert paragraph.runs[1].text == "客戶AB"
        assert paragraph.runs[1].bold is True
        assert paragraph.runs[0].bold is not True
        assert paragraph.runs[2].bold is not True


class TestSqueezedRunBoundary:
    def test_entity_exactly_fills_two_adjacent_runs(self):
        # 實體「王測明」剛好等於 r1+r2 全部內容，兩端都沒有多餘字元（壓邊界：
        # start_off=0、end_off=len(run) 兩端都貼齊 run 邊界）。
        doc, paragraph = _doc_with_runs("開頭：", "王測", "明", "：結尾")
        index = DocxTextIndex.build(doc)
        block = index.blocks()[0]
        assert block.text == "開頭：王測明：結尾"

        _replace_first(index, block.block_id, "王測明", "客戶AC")

        assert index.blocks()[0].text == "開頭：客戶AC：結尾"
        run_texts = [r.text for r in paragraph.runs]
        # run1 拿到 prefix("")+code；run2 被壓成完全空字串（尾段全被消耗）
        assert run_texts == ["開頭：", "客戶AC", "", "：結尾"]


class TestTwoEntitiesSameRun:
    def test_two_entities_within_one_run_both_replaced_in_order(self):
        doc, paragraph = _doc_with_runs("以下二人：", "王測明與林測芳", "。")
        index = DocxTextIndex.build(doc)
        block = index.blocks()[0]

        wang_start = block.text.index("王測明")
        lin_start = block.text.index("林測芳")
        repls = [
            (Span(start=wang_start, end=wang_start + 3, text="王測明"), "客戶AD"),
            (Span(start=lin_start, end=lin_start + 3, text="林測芳"), "客戶AE"),
        ]
        index.apply(block.block_id, repls)

        assert index.blocks()[0].text == "以下二人：客戶AD與客戶AE。"
        assert paragraph.runs[1].text == "客戶AD與客戶AE"


class TestEmptyRun:
    def test_empty_run_does_not_break_char_map_or_apply(self):
        doc, paragraph = _doc_with_runs("", "您好，", "", "王測明", "", "敬啟")
        index = DocxTextIndex.build(doc)
        block = index.blocks()[0]
        assert block.text == "您好，王測明敬啟"
        assert _char_map_len(index, block.block_id) == len(block.text)

        _replace_first(index, block.block_id, "王測明", "客戶AF")

        assert index.blocks()[0].text == "您好，客戶AF敬啟"
        run_texts = [r.text for r in paragraph.runs]
        assert run_texts == ["", "您好，", "", "客戶AF", "", "敬啟"]


class TestHyperlinkRun:
    def test_hyperlink_text_included_and_replaceable_with_format_preserved(self):
        doc = Document()
        paragraph = doc.add_paragraph()
        paragraph.add_run("請聯絡：")
        _add_hyperlink(paragraph, "林測芳", "https://example.com/contact", bold=True)
        paragraph.add_run("（承辦人）。")

        index = DocxTextIndex.build(doc)
        block = index.blocks()[0]
        assert block.text == "請聯絡：林測芳（承辦人）。"

        _replace_first(index, block.block_id, "林測芳", "客戶AG")

        new_block = index.blocks()[0]
        assert new_block.text == "請聯絡：客戶AG（承辦人）。"
        hyperlink = paragraph.hyperlinks[0]
        assert hyperlink.runs[0].text == "客戶AG"
        assert hyperlink.runs[0].bold is True
        assert hyperlink.address == "https://example.com/contact"


class TestTableCell:
    def test_entity_inside_table_cell_paragraph(self):
        doc = Document()
        table = doc.add_table(rows=1, cols=2)
        table.cell(0, 0).paragraphs[0].add_run("簡稱")
        table.cell(0, 1).paragraphs[0].add_run("宏發精密")

        index = DocxTextIndex.build(doc)
        block_ids = {b.block_id: b.text for b in index.blocks()}
        assert block_ids["tbl0.r0.c0.p0"] == "簡稱"
        assert block_ids["tbl0.r0.c1.p0"] == "宏發精密"

        _replace_first(index, "tbl0.r0.c1.p0", "宏發精密", "公司AA")
        updated = {b.block_id: b.text for b in index.blocks()}
        assert updated["tbl0.r0.c1.p0"] == "公司AA"
        assert table.cell(0, 1).paragraphs[0].runs[0].text == "公司AA"


class TestHeaderFooter:
    def test_entities_in_header_and_footer_paragraphs(self):
        doc = Document()
        doc.add_paragraph("本文內容")
        section = doc.sections[0]
        section.header.is_linked_to_previous = False
        section.header.paragraphs[0].add_run("宏發精密工業股份有限公司")
        section.footer.is_linked_to_previous = False
        section.footer.paragraphs[0].add_run("陳測宏 製表")

        index = DocxTextIndex.build(doc)
        block_ids = {b.block_id: b.text for b in index.blocks()}
        assert block_ids["sec0.header.p0"] == "宏發精密工業股份有限公司"
        assert block_ids["sec0.footer.p0"] == "陳測宏 製表"

        _replace_first(index, "sec0.header.p0", "宏發精密工業股份有限公司", "公司AB")
        _replace_first(index, "sec0.footer.p0", "陳測宏", "客戶AH")

        updated = {b.block_id: b.text for b in index.blocks()}
        assert updated["sec0.header.p0"] == "公司AB"
        assert updated["sec0.footer.p0"] == "客戶AH 製表"


class TestTextboxTexts:
    def test_detects_txbxcontent_text(self):
        doc = Document()
        body = doc.element.body
        txbx = OxmlElement("w:txbxContent")
        p_el = OxmlElement("w:p")
        r_el = OxmlElement("w:r")
        t_el = OxmlElement("w:t")
        t_el.text = "文字方塊內容 王測明"
        r_el.append(t_el)
        p_el.append(r_el)
        txbx.append(p_el)
        body.append(txbx)

        boxes = textbox_texts(doc)
        assert boxes == ["文字方塊內容 王測明"]

    def test_no_textbox_returns_empty(self):
        doc = Document()
        doc.add_paragraph("普通段落")
        assert textbox_texts(doc) == []
