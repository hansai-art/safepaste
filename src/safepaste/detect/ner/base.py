"""NER 引擎協定（M3 實作真引擎）與字典比對引擎（測試 / e2e 用）。"""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol

from safepaste.pipeline.models import Detection, DetectionSource, EntityType, Span

ProgressCallback = Callable[[float, str], None]


class NerEngine(Protocol):
    """NER 引擎最小介面：可用性檢查、安裝、預測。"""

    engine_id: str
    display_name: str
    license: str
    download_size_mb: int

    def is_available(self) -> bool: ...

    def ensure_installed(self, progress_cb: ProgressCallback | None = None) -> None: ...

    def predict(self, block_id: str, text: str) -> list[Detection]: ...


class DictionaryNerEngine:
    """以字典精確比對做偵測：零下載、供測試與 e2e 腳本用。"""

    engine_id = "dict"
    display_name = "字典比對引擎"
    license = "MIT"
    download_size_mb = 0

    def __init__(self, entries: dict[str, EntityType]) -> None:
        self.entries = dict(entries)

    def is_available(self) -> bool:
        return True

    def ensure_installed(self, progress_cb: ProgressCallback | None = None) -> None:
        return None

    def predict(self, block_id: str, text: str) -> list[Detection]:
        out: list[Detection] = []
        for term, etype in self.entries.items():
            if not term:
                continue
            start = text.find(term)
            while start != -1:
                out.append(
                    Detection(
                        block_id=block_id,
                        span=Span(start=start, end=start + len(term), text=term),
                        entity_type=etype,
                        score=0.9,
                        source=DetectionSource.NER,
                        detector_name="dict",
                    )
                )
                start = text.find(term, start + 1)
        out.sort(key=lambda d: (d.span.start, d.span.end))
        return out
