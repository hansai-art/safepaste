"""代碼配發：前綴 + A..Z → AA → AB…，避開已用代碼與語料中已存在的字串。"""

from __future__ import annotations

from collections.abc import Callable, Iterator

from safepaste.constants import CODE_PREFIXES
from safepaste.pipeline.models import EntityType


def _suffixes() -> Iterator[str]:
    """A..Z → AA → AB → …（Excel 欄位式無界序列）。"""
    n = 0
    while True:
        n += 1
        k, suffix = n, ""
        while k:
            k, r = divmod(k - 1, 26)
            suffix = chr(ord("A") + r) + suffix
        yield suffix


class CodeAllocator:
    def __init__(self, used_codes: set[str], corpus_contains: Callable[[str], bool]) -> None:
        self.used_codes = set(used_codes)
        self.corpus_contains = corpus_contains
        self._iters: dict[EntityType, Iterator[str]] = {}

    def next_code(self, etype: EntityType) -> str:
        prefix = CODE_PREFIXES[etype]
        it = self._iters.setdefault(etype, _suffixes())
        while True:
            code = prefix + next(it)
            if code in self.used_codes or self.corpus_contains(code):
                continue
            self.used_codes.add(code)
            return code
