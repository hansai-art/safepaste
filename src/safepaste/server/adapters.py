"""副檔名 → DocumentAdapter 對照。

docx / xlsx / pdf adapter 採延遲載入：模組尚未就緒時該格式視為不支援，
其餘格式照常運作（避免單一格式缺席讓整個 server 起不來）。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from safepaste.ingest.base import DocumentAdapter
from safepaste.ingest.txt import TxtAdapter

_SUFFIX_FORMAT = {
    ".txt": "txt",
    ".md": "md",
    ".docx": "docx",
    ".xlsx": "xlsx",
    ".pdf": "pdf",
}


def _load(module: str, cls: str) -> Any | None:
    try:
        mod = __import__(module, fromlist=[cls])
        return getattr(mod, cls)()
    except (ImportError, AttributeError):
        return None


def get_adapter(filename: str) -> DocumentAdapter | None:
    suffix = Path(filename).suffix.lower()
    if suffix in (".txt", ".md"):
        return TxtAdapter()
    if suffix == ".docx":
        return _load("safepaste.ingest.docx", "DocxAdapter")
    if suffix == ".xlsx":
        return _load("safepaste.ingest.xlsx", "XlsxAdapter")
    if suffix == ".pdf":
        return _load("safepaste.ingest.pdf", "PdfAdapter")
    return None


def format_of(filename: str) -> str:
    return _SUFFIX_FORMAT.get(Path(filename).suffix.lower(), "unknown")


def supported_suffixes() -> list[str]:
    return [s for s in _SUFFIX_FORMAT if get_adapter(f"x{s}") is not None]
