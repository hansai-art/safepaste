"""對本機 UI 截圖，產出 README 與教學手冊用的圖片。

用法：uv run python scripts/screenshots.py [--port 8699]
會自己起一個 server（mock 模式渲染有資料的畫面），截完關掉。
"""

from __future__ import annotations

import argparse
import subprocess
import sys
import time
from pathlib import Path

import httpx
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "docs" / "images"

SHOTS = [
    ("01-home", "#/home?mock=1", "首頁：拖檔案進來"),
    ("02-wizard", "#/wizard?mock=1", "安裝精靈：明列會下載什麼"),
    ("03-review", "#/review/mockdoc?mock=1", "複核頁：標紅逐項核可"),
    ("04-export", "#/export/mockdoc?mock=1", "匯出頁：複製給雲端 AI"),
    ("05-restore", "#/restore?mock=1", "還原頁：貼回 AI 回覆"),
    ("06-settings", "#/settings?mock=1", "設定頁：引擎與模型"),
]


def wait_server(url: str, timeout: float = 30.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            if httpx.get(f"{url}/api/health", timeout=2.0).status_code == 200:
                return True
        except httpx.HTTPError:
            pass
        time.sleep(0.4)
    return False


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8699)
    parser.add_argument("--keep-server", action="store_true")
    args = parser.parse_args()

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    url = f"http://127.0.0.1:{args.port}"

    proc = subprocess.Popen(
        [sys.executable, "-m", "safepaste.cli", "--no-browser", "--port", str(args.port)],
        cwd=ROOT,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        if not wait_server(url):
            print("ERROR: server 沒起來", file=sys.stderr)
            return 1

        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            page = browser.new_page(viewport={"width": 1440, "height": 960}, device_scale_factor=2)
            for name, route, label in SHOTS:
                page.goto(f"{url}/{route}", wait_until="networkidle")
                page.wait_for_timeout(900)
                out = OUT_DIR / f"{name}.png"
                page.screenshot(path=str(out))
                print(f"OK {out.relative_to(ROOT)}  ({label})")
            browser.close()
    finally:
        if not args.keep_server:
            proc.terminate()
            proc.wait(timeout=10)

    count = len(list(OUT_DIR.glob("*.png")))
    print(f"SHOTS={count}")
    return 0 if count >= len(SHOTS) else 1


if __name__ == "__main__":
    raise SystemExit(main())
