"""產生合成 fixture：synthetic_zh.xlsx。

跑一次後把產物 commit。統編 / 手機 / 信箱從 synthetic_zh.txt 用 regex 抽取，
確保跨格式（txt / xlsx / pdf）測試同一批合成實體時數值一致；
人名 / 公司名 / 地點從 synthetic_zh.entities.json 讀取，不寫死。

版面（供 tests/unit/test_xlsx.py 對照）：
- 工作表「客戶清單」：A2:A3 合併儲存格（公司名）、F 欄數字（年度採購額）、
  F4 = "=SUM(F2:F3)" 公式。
- 工作表「備註」：純文字 + 一個數字 cell。
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from openpyxl import Workbook

FIXTURES_DIR = Path(__file__).resolve().parent.parent / "tests" / "fixtures"
TXT_PATH = FIXTURES_DIR / "synthetic_zh.txt"
ENTITIES_PATH = FIXTURES_DIR / "synthetic_zh.entities.json"
OUT_PATH = FIXTURES_DIR / "synthetic_zh.xlsx"


def _extract_aligned_values(txt: str) -> dict[str, object]:
    ubn_match = re.search(r"統編：(\d+)", txt)
    mobiles = re.findall(r"手機：([\d\-]+)", txt)
    email_match = re.search(r"信箱：(\S+)", txt)
    if not ubn_match or len(mobiles) < 2 or not email_match:
        raise ValueError("synthetic_zh.txt 缺少預期的統編 / 手機 / 信箱，先確認 make_fixtures.py 有跑過")
    return {
        "ubn": ubn_match.group(1),
        "mobile_wang": mobiles[0],
        "mobile_lin": mobiles[1],
        "email_wang": email_match.group(1),
    }


def main() -> int:
    if not TXT_PATH.exists() or not ENTITIES_PATH.exists():
        raise SystemExit(
            "先跑 uv run python scripts/make_fixtures.py 產生 synthetic_zh.txt / .entities.json"
        )
    txt = TXT_PATH.read_text(encoding="utf-8")
    entities = json.loads(ENTITIES_PATH.read_text(encoding="utf-8"))
    aligned = _extract_aligned_values(txt)

    org = next(name for name, etype in entities.items() if etype == "ORG" and "股份" in name)
    people = [name for name, etype in entities.items() if etype == "PERSON"]
    wang, lin = people[0], people[1]
    location = next(name for name, etype in entities.items() if etype == "LOCATION")

    wb = Workbook()

    ws1 = wb.active
    ws1.title = "客戶清單"
    ws1.append(["公司", "聯絡人", "統一編號", "手機", "Email", "年度採購額(元)"])
    ws1.append([org, wang, aligned["ubn"], aligned["mobile_wang"], aligned["email_wang"], 1000000])
    ws1.append([None, lin, aligned["ubn"], aligned["mobile_lin"], "lin.fang@example.com.tw", 850000])
    ws1.append([None, "合計", None, None, None, "=SUM(F2:F3)"])
    ws1.merge_cells("A2:A3")

    ws2 = wb.create_sheet("備註")
    ws2.append(["文件編號", "HF-MEMO-2026-031"])
    ws2.append(["登記地址", f"{location}創新路 88 號"])
    ws2.append(["年度", 2026])

    FIXTURES_DIR.mkdir(parents=True, exist_ok=True)
    wb.save(OUT_PATH)
    print(f"wrote {OUT_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
