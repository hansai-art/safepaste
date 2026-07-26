"""MappingStore 測試：冪等、變體命中、跨 doc、round-trip、原子寫。"""

import pytest

from safepaste.mapping.store import MappingStore
from safepaste.pipeline.models import DetectionSource, EntityType


@pytest.fixture
def store(tmp_path):
    return MappingStore(tmp_path / "proj" / "mapping.json")


class TestGetOrAssign:
    def test_idempotent(self, store):
        first = store.get_or_assign("王測明", EntityType.PERSON, DetectionSource.NER, "d1")
        second = store.get_or_assign("王測明", EntityType.PERSON, DetectionSource.NER, "d1")
        assert first.entity_id == second.entity_id
        assert first.code == second.code
        assert len(store.data.entries) == 1
        assert second.documents == ["d1"]
        assert second.sources == [DetectionSource.NER]

    def test_new_entry_is_pending(self, store):
        entry = store.get_or_assign("王測明", EntityType.PERSON, DetectionSource.NER, "d1")
        assert entry.status == "pending"
        assert store.pending_count() == 1

    def test_variant_hits_same_entry(self, store):
        entry = store.get_or_assign("台灣積體電路製造", EntityType.ORG, DetectionSource.NER, "d1")
        store.add_variant(entry.entity_id, "台積電")
        hit = store.get_or_assign("台積電", EntityType.ORG, DetectionSource.NER, "d2")
        assert hit.entity_id == entry.entity_id
        assert len(store.data.entries) == 1

    def test_latin_auto_variant_hits_same_entry(self, store):
        entry = store.get_or_assign("Acme Corp", EntityType.ORG, DetectionSource.NER, "d1")
        assert "ACME CORP" in entry.variants
        hit = store.get_or_assign("acme corp", EntityType.ORG, DetectionSource.NER, "d1")
        assert hit.entity_id == entry.entity_id

    def test_cross_doc_same_code(self, store):
        first = store.get_or_assign("王測明", EntityType.PERSON, DetectionSource.NER, "d1")
        second = store.get_or_assign("王測明", EntityType.PERSON, DetectionSource.REGEX, "d2")
        assert second.code == first.code
        assert second.documents == ["d1", "d2"]
        assert set(second.sources) == {DetectionSource.NER, DetectionSource.REGEX}


class TestAddVariant:
    def test_conflict_with_other_entry_raises(self, store):
        store.get_or_assign("王測明", EntityType.PERSON, DetectionSource.NER, "d1")
        other = store.get_or_assign("林測芳", EntityType.PERSON, DetectionSource.NER, "d1")
        with pytest.raises(ValueError):
            store.add_variant(other.entity_id, "王測明")


class TestRemoveVariant:
    def test_removes_only_the_named_variant(self, store):
        entry = store.get_or_assign("林測芳", EntityType.PERSON, DetectionSource.NER, "d1")
        store.add_variant(entry.entity_id, "林經理")
        store.add_variant(entry.entity_id, "測芳")

        after = store.remove_variant(entry.entity_id, "林經理")

        assert after.variants == ["測芳"]
        assert after.canonical == "林測芳"
        assert after.status == "pending"

    def test_unknown_variant_raises(self, store):
        entry = store.get_or_assign("林測芳", EntityType.PERSON, DetectionSource.NER, "d1")
        with pytest.raises(ValueError):
            store.remove_variant(entry.entity_id, "沒有這條")

    def test_removed_variant_stops_being_swept(self, store):
        """移掉錯誤別名後，回掃就不該再蓋它 — 否則複核者的決定等於沒作用。"""
        from safepaste.sweep.residual import sweep_residuals

        entry = store.get_or_assign("黃測賢", EntityType.PERSON, DetectionSource.NER, "d1")
        store.add_variant(entry.entity_id, "主管")
        text = "部門主管會議由黃測賢主持。"
        assert any(h.matched_variant == "主管" for h in sweep_residuals(text, store.active_entries()))

        store.remove_variant(entry.entity_id, "主管")

        hits = sweep_residuals(text, store.active_entries())
        assert [h.matched_variant for h in hits] == ["黃測賢"]


class TestStatus:
    def test_status_filters(self, store):
        a = store.get_or_assign("王測明", EntityType.PERSON, DetectionSource.NER, "d1")
        b = store.get_or_assign("林測芳", EntityType.PERSON, DetectionSource.NER, "d1")
        store.set_status(a.entity_id, "approved")
        store.set_status(b.entity_id, "rejected")
        assert [e.entity_id for e in store.approved_entries()] == [a.entity_id]
        assert [e.entity_id for e in store.active_entries()] == [a.entity_id]
        assert store.pending_count() == 0

    def test_invalid_status_raises(self, store):
        entry = store.get_or_assign("王測明", EntityType.PERSON, DetectionSource.NER, "d1")
        with pytest.raises(ValueError):
            store.set_status(entry.entity_id, "banana")


class TestPersistence:
    def test_save_load_round_trip(self, tmp_path):
        path = tmp_path / "proj" / "mapping.json"
        store = MappingStore(path)
        entry = store.get_or_assign("王測明", EntityType.PERSON, DetectionSource.NER, "d1")
        store.set_status(entry.entity_id, "approved")
        store.save()

        reloaded = MappingStore(path)
        assert reloaded.project_id == "proj"
        assert len(reloaded.data.entries) == 1
        loaded = reloaded.data.entries[0]
        assert loaded.canonical == "王測明"
        assert loaded.code == entry.code
        assert loaded.status == "approved"
        # 重新載入後配發不得撞舊代碼
        entry2 = reloaded.get_or_assign("林測芳", EntityType.PERSON, DetectionSource.NER, "d2")
        assert entry2.code != entry.code

    def test_atomic_write_cleans_tmp(self, tmp_path):
        path = tmp_path / "proj" / "mapping.json"
        store = MappingStore(path)
        store.get_or_assign("王測明", EntityType.PERSON, DetectionSource.NER, "d1")
        store.save()
        assert path.exists()
        assert list(path.parent.glob("*.tmp")) == []

    def test_unsupported_schema_version_raises(self, tmp_path):
        path = tmp_path / "proj" / "mapping.json"
        path.parent.mkdir(parents=True)
        path.write_text(
            '{"schema_version": 99, "project_id": "proj", "entries": []}', encoding="utf-8"
        )
        with pytest.raises(ValueError):
            MappingStore(path)
