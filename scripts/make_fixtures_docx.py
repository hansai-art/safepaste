"""產生 tests/fixtures/synthetic_zh.docx，實體對照 synthetic_zh.entities.json。

跑一次後把產物 commit。所有公司 / 人名 / 地址皆為虛構；統編由 checksums.py 演算法
迭代生成合法檢查碼後寫死進檔案。

刻意包含以下邊界情境（供 test_roundtrip_docx.py 端到端驗證）：
- 實體被拆在 2 個 run（add_run 兩次）：body.p0 的「王測明」
- 整個 run 粗體的實體：body.p1 的「林測芳」
- 紅色 run 內的實體：body.p2 的「陳測宏」
- 含統編 / 手機 / email 的段落：body.p3
- 表格 cell 內的實體：tbl0.r1.c1 的「宏發精密」
- header 內的實體：sec0.header.p0 的「宏發精密工業股份有限公司」
"""

from __future__ import annotations

from pathlib import Path

from docx import Document
from docx.shared import RGBColor

from safepaste.detect.regex.checksums import validate_ubn

FIXTURES_DIR = Path(__file__).resolve().parent.parent / "tests" / "fixtures"
OUT_PATH = FIXTURES_DIR / "synthetic_zh.docx"


def _with_check_digit(prefix: str) -> str:
    """迭代 0-9 找出讓 validate_ubn 通過的檢查碼。"""
    for digit in "0123456789":
        candidate = prefix + digit
        if validate_ubn(candidate):
            return candidate
    raise ValueError(f"找不到合法統編檢查碼：{prefix}")


def build_docx(out_path: Path, ubn: str) -> None:
    doc = Document()

    # body.p0：實體「王測明」被拆在 2 個 run
    p0 = doc.add_paragraph()
    p0.add_run("本案由營運長")
    p0.add_run("王測")
    p0.add_run("明")
    p0.add_run("主導。")

    # body.p1：實體「林測芳」= 整個 run，設為粗體
    p1 = doc.add_paragraph()
    p1.add_run("資訊部經理")
    bold_run = p1.add_run("林測芳")
    bold_run.bold = True
    p1.add_run("協同執行。")

    # body.p2：實體「陳測宏」在紅色 run 內
    p2 = doc.add_paragraph()
    p2.add_run("行政專員")
    red_run = p2.add_run("陳測宏")
    red_run.font.color.rgb = RGBColor(0xFF, 0x00, 0x00)
    p2.add_run("負責文件彙整。")

    # body.p3：統編 / 手機 / email 各一
    doc.add_paragraph(
        f"公司統編：{ubn}，聯絡手機：0912-345-678，電子信箱：test.user@example.com"
    )

    # body.p4：地點實體（額外覆蓋，非必要邊界但貼近真實備忘錄）
    doc.add_paragraph("登記地址：測隆工業區創新路 88 號")

    # tbl0：表格 cell 內的實體「宏發精密」
    table = doc.add_table(rows=2, cols=2)
    table.cell(0, 0).paragraphs[0].add_run("項目")
    table.cell(0, 1).paragraphs[0].add_run("內容")
    table.cell(1, 0).paragraphs[0].add_run("簡稱")
    table.cell(1, 1).paragraphs[0].add_run("宏發精密")

    # header：實體「宏發精密工業股份有限公司」
    section = doc.sections[0]
    header = section.header
    header.is_linked_to_previous = False
    header.paragraphs[0].add_run("宏發精密工業股份有限公司")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(out_path))


def main() -> int:
    ubn = _with_check_digit("2456546")
    build_docx(OUT_PATH, ubn)
    print(f"wrote {OUT_PATH}（ubn={ubn}）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
