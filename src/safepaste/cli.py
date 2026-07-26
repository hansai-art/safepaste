"""CLI 入口：起本機 server 並開瀏覽器。"""

from __future__ import annotations

import argparse
import threading
import webbrowser

import uvicorn

from safepaste import __version__
from safepaste.config import get_config


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="safepaste",
        description="安心貼 safepaste：本地文件假名化工具（先安心貼，再上雲端 AI）",
    )
    parser.add_argument("--port", type=int, default=None)
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--dev", action="store_true", help="開發模式（reload）")
    parser.add_argument("--version", action="version", version=f"safepaste {__version__}")
    args = parser.parse_args()

    config = get_config()
    config.ensure_dirs()
    port = args.port or config.port
    url = f"http://127.0.0.1:{port}"

    if not args.no_browser:
        threading.Timer(1.2, webbrowser.open, args=(url,)).start()

    uvicorn.run(
        "safepaste.server.app:create_app",
        factory=True,
        host="127.0.0.1",
        port=port,
        reload=args.dev,
        log_level="info",
    )


if __name__ == "__main__":
    main()
