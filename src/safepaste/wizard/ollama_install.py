"""Ollama 偵測、下載安裝、啟動。

macOS：下載官方 zip 解壓到 ~/Applications（免 sudo、免拖曳），用 open -a 啟動，
讓系統走正常首次開啟流程（不動 quarantine 屬性）。任何一步失敗 → 降級為圖文指引。
"""

from __future__ import annotations

import platform
import shutil
import subprocess
import time
import zipfile
from collections.abc import Callable
from pathlib import Path

import httpx

DARWIN_ZIP_URL = "https://github.com/ollama/ollama/releases/latest/download/Ollama-darwin.zip"
WINDOWS_DOWNLOAD_PAGE = "https://ollama.com/download/windows"
ProgressCb = Callable[[float, str], None]


class OllamaInstallError(RuntimeError):
    """安裝失敗，呼叫端應降級為手動指引。"""


def find_ollama_binary() -> Path | None:
    which = shutil.which("ollama")
    if which:
        return Path(which)
    candidates = [
        Path("/opt/homebrew/bin/ollama"),
        Path("/usr/local/bin/ollama"),
        Path("/Applications/Ollama.app/Contents/Resources/ollama"),
        Path.home() / "Applications/Ollama.app/Contents/Resources/ollama",
    ]
    return next((p for p in candidates if p.exists()), None)


def is_installed() -> bool:
    return find_ollama_binary() is not None


def is_running(host: str = "http://127.0.0.1:11434") -> bool:
    try:
        return httpx.get(f"{host}/api/version", timeout=2.0).status_code == 200
    except httpx.HTTPError:
        return False


def manual_instructions() -> dict[str, str]:
    system = platform.system()
    if system == "Windows":
        return {"url": WINDOWS_DOWNLOAD_PAGE, "hint": "下載 OllamaSetup.exe 後雙擊安裝（不需系統管理員權限）"}
    return {"url": "https://ollama.com/download", "hint": "下載後解壓，把 Ollama 拖進「應用程式」資料夾"}


def install_macos(progress: ProgressCb, dest_dir: Path | None = None) -> Path:
    """下載並解壓 Ollama.app 到 ~/Applications。回傳 app 路徑。"""
    if platform.system() != "Darwin":
        raise OllamaInstallError("自動安裝目前只支援 macOS")

    apps_dir = dest_dir or (Path.home() / "Applications")
    apps_dir.mkdir(parents=True, exist_ok=True)
    zip_path = apps_dir / "Ollama-darwin.zip"

    try:
        with httpx.stream("GET", DARWIN_ZIP_URL, follow_redirects=True, timeout=120.0) as res:
            res.raise_for_status()
            total = int(res.headers.get("content-length", 0))
            done = 0
            with zip_path.open("wb") as fh:
                for chunk in res.iter_bytes(1024 * 256):
                    fh.write(chunk)
                    done += len(chunk)
                    frac = done / total if total else 0.0
                    progress(min(frac * 0.8, 0.8), f"下載 Ollama（{done // 1048576} MB）")
    except httpx.HTTPError as exc:
        raise OllamaInstallError(f"下載失敗：{exc}") from exc

    progress(0.85, "解壓縮")
    try:
        with zipfile.ZipFile(zip_path) as zf:
            zf.extractall(apps_dir)
    except (zipfile.BadZipFile, OSError) as exc:
        raise OllamaInstallError(f"解壓縮失敗：{exc}") from exc
    finally:
        zip_path.unlink(missing_ok=True)

    app_path = apps_dir / "Ollama.app"
    if not app_path.exists():
        raise OllamaInstallError("解壓後找不到 Ollama.app")
    progress(1.0, "安裝完成")
    return app_path


def start_server(progress: ProgressCb, timeout: float = 60.0) -> bool:
    """啟動 Ollama 服務並等待 API 就緒。"""
    if is_running():
        progress(1.0, "Ollama 已在執行")
        return True

    binary = find_ollama_binary()
    started = False
    if binary:
        try:
            subprocess.Popen(
                [str(binary), "serve"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
            started = True
        except OSError:
            started = False
    if not started and platform.system() == "Darwin":
        for app in (Path.home() / "Applications/Ollama.app", Path("/Applications/Ollama.app")):
            if app.exists():
                try:
                    subprocess.run(["open", "-a", str(app)], check=False, timeout=10)
                    started = True
                    break
                except (OSError, subprocess.SubprocessError):
                    continue
    if not started:
        return False

    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if is_running():
            progress(1.0, "Ollama 服務就緒")
            return True
        progress(0.5, "等待 Ollama 啟動")
        time.sleep(1.5)
    return False
