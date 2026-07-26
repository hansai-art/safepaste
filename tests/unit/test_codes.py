"""代碼配發測試：序列、碰撞跳號、override 唯一性。"""

import pytest

from safepaste.mapping.codes import CodeAllocator
from safepaste.mapping.store import MappingStore
from safepaste.pipeline.models import DetectionSource, EntityType


class TestCodeAllocator:
    def test_sequence_a_to_z_to_aa(self):
        allocator = CodeAllocator(set(), lambda _s: False)
        codes = [allocator.next_code(EntityType.PERSON) for _ in range(28)]
        assert codes[0] == "客戶A"
        assert codes[25] == "客戶Z"
        assert codes[26] == "客戶AA"
        assert codes[27] == "客戶AB"

    def test_prefix_by_entity_type(self):
        allocator = CodeAllocator(set(), lambda _s: False)
        assert allocator.next_code(EntityType.ORG) == "公司A"
        assert allocator.next_code(EntityType.MOBILE_TW) == "手機A"

    def test_corpus_collision_skipped(self):
        allocator = CodeAllocator(set(), lambda code: code == "客戶A")
        assert allocator.next_code(EntityType.PERSON) == "客戶B"

    def test_used_codes_skipped(self):
        allocator = CodeAllocator({"客戶A", "客戶B"}, lambda _s: False)
        assert allocator.next_code(EntityType.PERSON) == "客戶C"


class TestOverrideCodeUniqueness:
    def test_override_conflict_raises(self, tmp_path):
        store = MappingStore(tmp_path / "proj" / "mapping.json")
        entry_a = store.get_or_assign("王測明", EntityType.PERSON, DetectionSource.NER, "d1")
        entry_b = store.get_or_assign("林測芳", EntityType.PERSON, DetectionSource.NER, "d1")
        with pytest.raises(ValueError):
            store.override_code(entry_b.entity_id, entry_a.code)

    def test_override_then_allocator_skips(self, tmp_path):
        store = MappingStore(tmp_path / "proj" / "mapping.json")
        entry = store.get_or_assign("王測明", EntityType.PERSON, DetectionSource.NER, "d1")
        store.override_code(entry.entity_id, "客戶B")
        assert entry.code == "客戶B"
        # 下一個配發不得撞到 override 過的代碼
        entry2 = store.get_or_assign("林測芳", EntityType.PERSON, DetectionSource.NER, "d1")
        assert entry2.code != "客戶B"
