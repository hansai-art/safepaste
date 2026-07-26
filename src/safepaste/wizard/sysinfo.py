"""系統檢查：RAM、磁碟、平台。用標準庫，不加依賴。"""

from __future__ import annotations

import platform
import shutil
import subprocess
from pathlib import Path

from safepaste.constants import LLM_MODEL_BY_RAM


def total_ram_gb() -> int:
    if platform.system() == "Darwin":
        try:
            out = subprocess.run(
                ["sysctl", "-n", "hw.memsize"], capture_output=True, text=True, timeout=5
            )
            if out.returncode == 0 and out.stdout.strip().isdigit():
                return int(out.stdout.strip()) // (1024**3)
        except (OSError, subprocess.SubprocessError):
            pass
    try:
        import os

        return (os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")) // (1024**3)
    except (ValueError, OSError, AttributeError):
        return 0


def free_disk_gb(path: Path | None = None) -> int:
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
