"""產生合成 fixture：synthetic_zh.pdf。

用 Playwright headless Chromium 把繁中 HTML render 成 PDF（sync API）。
跑一次後把產物 commit。統編 / 手機 / 信箱從 synthetic_zh.txt 用 regex 抽取，
人名 / 公司名 / 地點從 synthetic_zh.entities.json 讀取，確保與 txt / xlsx fixture 對齊。

兩頁以上，第二頁用 CSS `page-break-before: always` 切頁，
供 tests/unit/test_pdf_ingest.py 驗證 ≥2 頁 block。
"""

from __future__ import annotations

import json
import re
from pathlib import Path

FIXTURES_DIR = Path(__file__).resolve().parent.parent / "tests" / "fixtures"
TXT_PATH = FIXTURES_DIR / "synthetic_zh.txt"
ENTITIES_PATH = FIXTURES_DIR / "synthetic_zh.entities.json"
OUT_PATH = FIXTURES_DIR / "synthetic_zh.pdf"


def _extract_aligned_values(txt: str) -> dict[str, str]:
    ubn_match = re.search(r"統編：(\d+)", txt)
    tw_id_match = re.search(r"身分證字號 ([A-Z]\d{9})", txt)
    mobiles = re.findall(r"手機：([\d\-]+)", txt)
    email_match = re.search(r"信箱：(\S+)", txt)
    if not ubn_match or not tw_id_match or len(mobiles) < 2 or not email_match:
        raise ValueError("synthetic_zh.txt 缺少預期欄位，先確認 make_fixtures.py 有跑過")
    return {
        "ubn": ubn_match.group(1),
        "tw_id": tw_id_match.group(1),
        "mobile_wang": mobiles[0],
        "mobile_lin": mobiles[1],
        "email_wang": email_match.group(1),
    }


def build_html(org: str, wang: str, lin: str, chen: str, location: str, v: dict[str, str]) -> str:
    return f"""<!doctype html>
<html lang="zh-Hant">
<head>
<meta charset="utf-8">
<style>
  body {{ font-family: "PingFang TC", "Microsoft JhengHei", sans-serif; font-size: 16px; }}
  .page2 {{ page-break-before: always; }}
  h1 {{ font-size: 20px; }}
</style>
</head>
<body>
<div class="page1">
  <h1>{org} 供應商合約附函（第一頁）</h1>
  <p>文件編號：HF-CONTRACT-2026-031</p>
  <p>統一編號：{v["ubn"]}</p>
  <p>聯絡人：{wang}（營運長）手機：{v["mobile_wang"]}</p>
  <p>信箱：{v["email_wang"]}</p>
  <p>本合約由{org}與雲端 AI 服務供應商共同簽署，作為導入評估依據。</p>
</div>
<div class="page2">
  <h1>{org}（第二頁：廠房與人員資訊）</h1>
  <p>登記地址：{location}創新路 88 號</p>
  <p>資訊部經理：{lin} 手機：{v["mobile_lin"]}</p>
  <p>行政專員：{chen} 身分證字號：{v["tw_id"]}</p>
  <p>本頁內容僅供內部使用，請勿外流。</p>
</div>
</body>
</html>"""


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
    wang, lin, chen = people[0], people[1], people[2]
    location = next(name for name, etype in entities.items() if etype == "LOCATION")

    html = build_html(org, wang, lin, chen, location, aligned)

    from playwright.sync_api import sync_playwright

    FIXTURES_DIR.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page = browser.new_page()
            page.set_content(html)
            page.pdf(path=str(OUT_PATH), format="A4", print_background=True)
        finally:
            browser.close()

    print(f"wrote {OUT_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
