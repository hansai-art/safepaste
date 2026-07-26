"""e2e：subprocess 跑 roundtrip 腳本，驗證末行輸出。"""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_roundtrip_txt():
    fixture = ROOT / "tests" / "fixtures" / "synthetic_zh.txt"
    assert fixture.exists(), "先跑 scripts/make_fixtures.py 產生 fixture"
    result = subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts" / "e2e_roundtrip.py"),
            "--fixture",
            str(fixture),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
    assert result.stdout.strip().splitlines()[-1] == "RESIDUAL=0 RESTORED=1.0"
