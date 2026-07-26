"""txt / md adapter：整檔一個 block；編碼偵測 UTF-8 → UTF-8-BOM → Big5（cp950）。"""

from __future__ import annotations

import uuid
from pathlib import Path

from safepaste.ingest.base import ParsedDocument
from safepaste.pipeline.models import TextBlock


class TxtAdapter:
    formats = ("txt", "md")

    def parse(self, path: Path) -> ParsedDocument:
        raw = path.read_bytes()
        warnings: list[str] = []
        if raw.startswith(b"\xef\xbb\xbf"):
            text = raw.decode("utf-8-sig")
            warnings.append("偵測到 UTF-8 BOM，已自動移除")
        else:
            try:
                text = raw.decode("utf-8")
            except UnicodeDecodeError:
                try:
                    text = raw.decode("cp950")
                    warnings.append("以 Big5（cp950）解碼")
                except UnicodeDecodeError as exc:
                    raise ValueError(
                        f"無法解碼 {path.name}：不是 UTF-8 / UTF-8-BOM / Big5（cp950）"
                    ) from exc
        suffix = path.suffix.lstrip(".").lower()
        return ParsedDocument(
            doc_id=uuid.uuid4().hex[:12],
            filename=path.name,
            format=suffix if suffix in self.formats else "txt",
            can_roundtrip=True,
            blocks=[TextBlock(block_id="b0", text=text)],
            warnings=warnings,
        )

    def export(
        self, parsed: ParsedDocument, plan_applied_blocks: list[TextBlock], out_path: Path
    ) -> None:
        out_path.write_text("".join(b.text for b in plan_applied_blocks), encoding="utf-8")
