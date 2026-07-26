"""Ollama 偵測、下載安裝、啟動。

macOS：下載官方 zip 解壓到 ~/Applications（免 sudo、免拖曳），用 open -a 啟動，
讓系統走正常首次開啟流程（不動 quarantine 屬性）。任何一步失敗 → 降級為圖文指引。

Windows：下載官方 OllamaSetup.exe，用 subprocess.Popen 啟動安裝程式視窗，
讓使用者自己點過安裝精靈（互動、非靜默）。

    查證依據（2026-07-27）：
    - 官方文件 https://docs.ollama.com/windows 只記載可用
      `OllamaSetup.exe /DIR="d:\\some\\location"` 自訂安裝路徑，並明確說「installs in
      your account without requiring Administrator rights」；沒有任何段落記載
      `/SILENT` `/VERYSILENT` 等靜默安裝參數。
    - 安裝程式本身是 Inno Setup 產物（因為支援 Inno Setup 標準的 `/DIR=` 參數），Inno
      Setup 框架本身理論上通用支援 `/SILENT` `/VERYSILENT`，但 GitHub issue
      https://github.com/ollama/ollama/issues/7969（"Administrative / silent
      install is borked"）回報：即使用這些旗標做系統管理員情境安裝，也會出現「檔案裝到
      Program Files，但登錄檔與開始選單項目仍侷限在使用者範圍」的已知未解 bug。
    - 結論（本專案沒有 Windows 機器可實測）：不使用任何靜默參數。啟動安裝程式讓使用者
      自己按過精靈是唯一經得起查證的路徑；用靜默旗標省一次點擊，換來的是「看起來裝完
      但實際上壞掉」且我們測不出來的風險，不值得。

Linux：官方沒有一鍵圖形安裝程式，只提供 shell script。給出官方一行安裝指令，
不嘗試自動代為執行（curl | sh 涉及是否需要 root 因散布版而異，交給使用者自己跑更安全）。
"""

from __future__ import annotations

import os
import platform
import shutil
import subprocess
import time
import zipfile
from collections.abc import Callable
from pathlib import Path

import httpx

DARWIN_ZIP_URL = "https://github.com/ollama/ollama/releases/latest/download/Ollama-darwin.zip"
WINDOWS_SETUP_URL = "https://github.com/ollama/ollama/releases/latest/download/OllamaSetup.exe"
WINDOWS_DOWNLOAD_PAGE = "https://ollama.com/download/windows"
LINUX_DOWNLOAD_PAGE = "https://ollama.com/download/linux"
LINUX_INSTALL_CMD = "curl -fsSL https://ollama.com/install.sh | sh"
WINDOWS_INSTALL_LAUNCHED_MSG = "安裝視窗已開啟，請完成安裝精靈後回來按「我裝好了」"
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
    local_appdata = os.environ.get("LOCALAPPDATA")
    if local_appdata:
        candidates.append(Path(local_appdata) / "Programs" / "Ollama" / "ollama.exe")
    program_files = os.environ.get("ProgramFiles")
    if program_files:
        candidates.append(Path(program_files) / "Ollama" / "ollama.exe")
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
    if system == "Linux":
        return {"url": LINUX_DOWNLOAD_PAGE, "hint": f"開終端機執行：{LINUX_INSTALL_CMD}"}
    return {"url": "https://ollama.com/download", "hint": "下載後解壓，把 Ollama 拖進「應用程式」資料夾"}


def install_macos(progress: ProgressCb, dest_dir: Path | None = None) -> Path:
    """下載並解壓 Ollama.app 到 ~/Applications。回傳 app 路徑。"""
    if platform.system() != "Darwin":
        raise OllamaInstallError("此函式只支援 macOS")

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


def install_windows(progress: ProgressCb, dest_dir: Path | None = None) -> Path:
    """下載官方 OllamaSetup.exe 並啟動互動安裝程式（非靜默，見模組頂端查證說明）。

    回傳下載到本機的安裝程式路徑，**不是**最終安裝路徑：Windows 沒有經查證可信的
    靜默安裝管道，函式只負責下載並開啟安裝視窗，實際「裝完了沒」由呼叫端在使用者
    按下「我裝好了」時，用 `is_installed()` / `find_ollama_binary()` 重新偵測。
    """
    if platform.system() != "Windows":
        raise OllamaInstallError("此函式只支援 Windows")

    tmp_dir = dest_dir or Path(os.environ.get("TEMP", str(Path.home() / "AppData" / "Local" / "Temp")))
    tmp_dir.mkdir(parents=True, exist_ok=True)
    exe_path = tmp_dir / "OllamaSetup.exe"

    try:
        with httpx.stream("GET", WINDOWS_SETUP_URL, follow_redirects=True, timeout=120.0) as res:
            res.raise_for_status()
            total = int(res.headers.get("content-length", 0))
            done = 0
            with exe_path.open("wb") as fh:
                for chunk in res.iter_bytes(1024 * 256):
                    fh.write(chunk)
                    done += len(chunk)
                    frac = done / total if total else 0.0
                    progress(min(frac * 0.8, 0.8), f"下載 Ollama（{done // 1048576} MB）")
    except httpx.HTTPError as exc:
        raise OllamaInstallError(f"下載失敗：{exc}") from exc

    progress(0.9, "啟動安裝程式")
    try:
        # 不加任何靜默旗標：查證結論見模組頂端註解。不需要系統管理員權限。
        subprocess.Popen([str(exe_path)], close_fds=True)
    except OSError as exc:
        raise OllamaInstallError(f"啟動安裝程式失敗：{exc}") from exc

    progress(1.0, WINDOWS_INSTALL_LAUNCHED_MSG)
    return exe_path


def install(progress: ProgressCb, dest_dir: Path | None = None) -> Path:
    """依平台分派安裝方式。

    macOS：完整自動安裝（下載+解壓），回傳時 Ollama.app 已經可用。
    Windows：下載並開啟互動安裝視窗，回傳時使用者還沒點完精靈，呼叫端需等待確認。
    其他平台：沒有自動安裝管道，丟出明確錯誤與官方安裝指令。
    """
    system = platform.system()
    if system == "Darwin":
        return install_macos(progress, dest_dir)
    if system == "Windows":
        return install_windows(progress, dest_dir)
    raise OllamaInstallError(f"自動安裝不支援 {system}，請自行執行：{LINUX_INSTALL_CMD}")


def start_server(progress: ProgressCb, timeout: float = 60.0) -> bool:
    """啟動 Ollama 服務並等待 API 就緒。"""
    if is_running():
        progress(1.0, "Ollama 已在執行")
        return True

    binary = find_ollama_binary()
    started = False
    if binary:
        try:
            popen_kwargs: dict[str, object] = {
                "stdout": subprocess.DEVNULL,
                "stderr": subprocess.DEVNULL,
            }
            if platform.system() == "Windows":
                # 只在 Windows 上存在；其他平台用 getattr 保護避免 AttributeError。
                popen_kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            else:
                popen_kwargs["start_new_session"] = True
            subprocess.Popen([str(binary), "serve"], **popen_kwargs)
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
