"""mapping.json 儲存層：查詢、指派、狀態管理、原子寫入。"""

from __future__ import annotations

import os
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

from safepaste.mapping.codes import CodeAllocator
from safepaste.mapping.variants import auto_variants, canonical_form, normalize
from safepaste.pipeline.models import DetectionSource, EntityType, MappingEntry, MappingFile

_SUPPORTED_SCHEMA = 1
_STATUSES = ("pending", "approved", "rejected")


class MappingStore:
    def __init__(
        self,
        path: Path | str,
        project_id: str | None = None,
        corpus_contains: Callable[[str], bool] | None = None,
    ) -> None:
        self.path = Path(path)
        if self.path.exists():
            data = MappingFile.model_validate_json(self.path.read_text(encoding="utf-8"))
            if data.schema_version != _SUPPORTED_SCHEMA:
                raise ValueError(f"不支援的 mapping schema_version：{data.schema_version}")
            self.data = data
        else:
            self.data = MappingFile(project_id=project_id or self.path.parent.name)
        self._allocator = CodeAllocator(
            {entry.code for entry in self.data.entries},
            corpus_contains or (lambda _s: False),
        )

    @property
    def project_id(self) -> str:
        return self.data.project_id

    # -- 查詢 -------------------------------------------------------------

    def _get(self, entity_id: str) -> MappingEntry:
        for entry in self.data.entries:
            if entry.entity_id == entity_id:
                return entry
        raise KeyError(f"找不到 entry：{entity_id}")

    def find_by_text(self, text: str) -> MappingEntry | None:
        """NFKC 正規化後比對 canonical + variants。"""
        norm = normalize(text)
        for entry in self.data.entries:
            if normalize(entry.canonical) == norm:
                return entry
            if any(normalize(v) == norm for v in entry.variants):
                return entry
        return None

    def active_entries(self) -> list[MappingEntry]:
        return [e for e in self.data.entries if e.status != "rejected"]

    def approved_entries(self) -> list[MappingEntry]:
        return [e for e in self.data.entries if e.status == "approved"]

    def pending_count(self) -> int:
        return sum(1 for e in self.data.entries if e.status == "pending")

    # -- 寫入 -------------------------------------------------------------

    def get_or_assign(
        self, text: str, etype: EntityType, source: DetectionSource, doc_id: str
    ) -> MappingEntry:
        """命中舊 entry 就補 doc_id / source（去重）；否則新建 status=pending。"""
        now = datetime.now(UTC)
        entry = self.find_by_text(text)
        if entry is not None:
            if doc_id not in entry.documents:
                entry.documents.append(doc_id)
            if source not in entry.sources:
                entry.sources.append(source)
            entry.updated_at = now
            return entry
        canonical = canonical_form(text)
        entry = MappingEntry(
            entity_id=uuid.uuid4().hex[:12],
            canonical=canonical,
            variants=auto_variants(canonical),
            code=self._allocator.next_code(etype),
            entity_type=etype,
            sources=[source],
            status="pending",
            documents=[doc_id],
            created_at=now,
            updated_at=now,
        )
        self.data.entries.append(entry)
        return entry

    def add_variant(self, entity_id: str, variant: str) -> MappingEntry:
        """加變體前檢查不撞其他 entry 的 canonical / variants。"""
        target = self._get(entity_id)
        norm = normalize(variant)
        for entry in self.data.entries:
            if entry.entity_id == entity_id:
                continue
            if normalize(entry.canonical) == norm or any(
                normalize(v) == norm for v in entry.variants
            ):
                raise ValueError(f"變體「{variant}」與 entry {entry.entity_id} 衝突")
        if normalize(target.canonical) != norm and variant not in target.variants:
            target.variants.append(variant)
            target.updated_at = datetime.now(UTC)
        return target

    def remove_variant(self, entity_id: str, variant: str) -> MappingEntry:
        """移除一個變體。自動產生的變體可能掛錯（把職稱當人名之類），複核者要能只
        拿掉那一條，而不是為了它把整個實體拒絕掉、連真名的遮蔽一起失去。"""
        target = self._get(entity_id)
        norm = normalize(variant)
        remaining = [v for v in target.variants if normalize(v) != norm]
        if len(remaining) == len(target.variants):
            raise ValueError(f"找不到變體「{variant}」")
        target.variants = remaining
        target.updated_at = datetime.now(UTC)
        return target

    def set_status(self, entity_id: str, status: str) -> MappingEntry:
        if status not in _STATUSES:
            raise ValueError(f"非法 status：{status}")
        entry = self._get(entity_id)
        entry.status = status  # type: ignore[assignment]
        entry.updated_at = datetime.now(UTC)
        return entry

    def override_code(self, entity_id: str, code: str) -> MappingEntry:
        entry = self._get(entity_id)
        for other in self.data.entries:
            if other.entity_id != entity_id and other.code == code:
                raise ValueError(f"代碼「{code}」已被 entry {other.entity_id} 使用")
        entry.code = code
        entry.updated_at = datetime.now(UTC)
        self._allocator.used_codes.add(code)
        return entry

    # -- 持久化 -----------------------------------------------------------

    def save(self) -> None:
        """原子寫：tmp + os.replace。"""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name(self.path.name + ".tmp")
        tmp.write_text(self.data.model_dump_json(indent=2), encoding="utf-8")
        os.replace(tmp, self.path)
