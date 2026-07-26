"""系統檢查：RAM、磁碟、平台。用標準庫，不加依賴。"""

from __future__ import annotations

import ctypes
import platform
import shutil
import subprocess
from pathlib import Path

from safepaste.constants import LLM_MODEL_BY_RAM


class _MemoryStatusEx(ctypes.Structure):
    """對應 Win32 MEMORYSTATUSEX，只在 Windows 上真正被呼叫。"""

    _fields_ = [
        ("dwLength", ctypes.c_ulong),
        ("dwMemoryLoad", ctypes.c_ulong),
        ("ullTotalPhys", ctypes.c_ulonglong),
        ("ullAvailPhys", ctypes.c_ulonglong),
        ("ullTotalPageFile", ctypes.c_ulonglong),
        ("ullAvailPageFile", ctypes.c_ulonglong),
        ("ullTotalVirtual", ctypes.c_ulonglong),
        ("ullAvailVirtual", ctypes.c_ulonglong),
        ("sullAvailExtendedVirtual", ctypes.c_ulonglong),
    ]


def _windows_total_ram_gb() -> int:
    """用 GlobalMemoryStatusEx（Win32 API）取得實體記憶體，標準庫 ctypes 呼叫，免加依賴。"""
    stat = _MemoryStatusEx()
    stat.dwLength = ctypes.sizeof(_MemoryStatusEx)
    ptr = ctypes.pointer(stat)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ptr)  # type: ignore[attr-defined]
    return int(stat.ullTotalPhys) // (1024**3)


def total_ram_gb() -> int:
    system = platform.system()
    if system == "Darwin":
        try:
            out = subprocess.run(
                ["sysctl", "-n", "hw.memsize"], capture_output=True, text=True, timeout=5
            )
            if out.returncode == 0 and out.stdout.strip().isdigit():
                return int(out.stdout.strip()) // (1024**3)
        except (OSError, subprocess.SubprocessError):
            pass
    elif system == "Windows":
        try:
            return _windows_total_ram_gb()
        except (OSError, ValueError, AttributeError):
            return 0
    try:
        import os

        return (os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")) // (1024**3)
    except (ValueError, OSError, AttributeError):
        return 0


def free_disk_gb(path: Path | None = None) -> int:
    # Path.home() 在 Windows 上讀 USERPROFILE 環境變數，跨平台可用；
    # shutil.disk_usage 本身也是跨平台標準庫函式。
    target = path or Path.home()
    try:
        return shutil.disk_usage(target).free // (1024**3)
    except OSError:
        return 0


def recommend_llm_model(ram_gb: int | None = None) -> str:
    ram = total_ram_gb() if ram_gb is None else ram_gb
    for min_gb, model in LLM_MODEL_BY_RAM:
        if ram >= min_gb:
            return model
    return LLM_MODEL_BY_RAM[-1][1]


def system_report() -> dict[str, str]:
    ram = total_ram_gb()
    disk = free_disk_gb()
    model = recommend_llm_model(ram)
    return {
        "platform": platform.system(),
        "arch": platform.machine(),
        "ram_gb": str(ram),
        "free_disk_gb": str(disk),
        "recommended_model": model,
        "disk_warning": "1" if disk < 12 else "0",
    }
