"""偵測器註冊表：組出預設清單。"""

from __future__ import annotations

from huaming.detect.base import Detector
from huaming.detect.regex.patterns_tw import build_tw_recognizers


def build_default_detectors() -> list[Detector]:
    return list(build_tw_recognizers())
