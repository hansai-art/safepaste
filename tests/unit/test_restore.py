"""代碼還原測試：最長優先、標點變化、未知代碼警告、rejected 不還原。"""

from datetime import UTC, datetime

from safepaste.pipeline.models import EntityType, MappingEntry
from safepaste.restore.decode import restore_text


def make_entry(code: str, canonical: str, status: str = "approved") -> MappingEntry:
    now = datetime.now(UTC)
    return MappingEntry(
        entity_id=f"id-{code}",
        canonical=canonical,
        code=code,
        entity_type=EntityType.PERSON,
        status=status,  # type: ignore[arg-type]
        created_at=now,
        updated_at=now,
    )


ENTRIES = [
    make_entry("客戶A", "王小明", status="approved"),
    make_entry("客戶AA", "林大華", status="pending"),
    make_entry("客戶B", "陳被拒", status="rejected"),
]


class TestRestoreText:
    def test_longest_code_first(self):
        restored, report = restore_text("請 客戶AA 與客戶A確認。", ENTRIES)
        assert restored == "請 林大華 與王小明確認。"
        assert report.replaced_counts == {"客戶AA": 1, "客戶A": 1}

    def test_pending_also_restored(self):
        restored, _ = restore_text("客戶AA負責。", ENTRIES)
        assert restored == "林大華負責。"

    def test_ai_rewritten_punctuation_still_restored(self):
        # AI 改寫過的句子：代碼前後標點變化仍可還原
        text = "結論：（客戶A）同意。建議「客戶AA」複查！客戶A：再議…"
        restored, report = restore_text(text, ENTRIES)
        assert "王小明" in restored
        assert "林大華" in restored
        assert "客戶A" not in restored
        assert report.replaced_counts == {"客戶A": 2, "客戶AA": 1}

    def test_unknown_code_warned_not_replaced(self):
        restored, report = restore_text("客戶C 尚未建檔。", ENTRIES)
        assert "客戶C" in restored
        assert report.unknown_code_warnings == ["客戶C"]

    def test_rejected_code_not_restored_no_warning(self):
        restored, report = restore_text("客戶B來訪。", ENTRIES)
        assert restored == "客戶B來訪。"
        assert "客戶B" not in report.replaced_counts
        assert report.unknown_code_warnings == []

    def test_no_entries(self):
        restored, report = restore_text("空對照表：客戶A。", [])
        assert restored == "空對照表：客戶A。"
        assert report.replaced_counts == {}
        assert report.unknown_code_warnings == ["客戶A"]
