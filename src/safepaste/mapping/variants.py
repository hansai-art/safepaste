"""名稱正規化與自動變體。"""

from __future__ import annotations

import re
import unicodedata

_LATIN_RE = re.compile(r"[A-Za-z]")


def normalize(s: str) -> str:
    """比對用正規化：NFKC、strip、latin casefold（CJK 不受影響）。"""
    return unicodedata.normalize("NFKC", s).strip().casefold()


def canonical_form(s: str) -> str:
    """儲存用正規化：NFKC + strip，保留大小寫。"""
    return unicodedata.normalize("NFKC", s).strip()


def auto_variants(canonical: str) -> list[str]:
    """自動變體：latin 全大寫 / 全小寫；中文不自動產生簡稱（v1 由人工加）。"""
    if not _LATIN_RE.search(canonical):
        return []
    out: list[str] = []
    for variant in (canonical.upper(), canonical.lower()):
        if variant != canonical and variant not in out:
            out.append(variant)
    return out
