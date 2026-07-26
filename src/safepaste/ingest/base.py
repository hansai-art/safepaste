"""文件 adapter 契約。"""

from __future__ import annotations

from pathlib import Path
from typing import Protocol

from pydantic import BaseModel, Field

from safepaste.pipeline.models import TextBlock


class ParsedDocument(BaseModel):
    doc_id: str
    filename: str
    format: str
    can_roundtrip: bool
    blocks: list[TextBlock] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class DocumentAdapter(Protocol):
    def parse(self, path: Path) -> ParsedDocument: ...

    def export(
        self, parsed: ParsedDocument, plan_applied_blocks: list[TextBlock], out_path: Path
    ) -> None: ...
