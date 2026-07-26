"""xlsx ingest / replace 測試：cell 為原子單位、公式跳過、合併儲存格、往返零殘留。

fixture 由 scripts/make_fixtures_xlsx.py 產生（先跑過一次並 commit 產物）。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from openpyxl import load_workbook

from safepaste.detect.base import resolve_overlaps
from safepaste.detect.ner.base import DictionaryNerEngine
from safepaste.detect.registry import build_default_detectors
from safepaste.ingest.xlsx import XlsxAdapter
from safepaste.mapping.store import MappingStore
from safepaste.pipeline.models import Detection, EntityType, MappingEntry
from safepaste.replace.plain import pseudonymize_blocks
from safepaste.replace.plan import ReplacementPlan, build_replacement_plan
from safepaste.replace.xlsx_replace import apply_plan_to_xlsx

FIXTURES_DIR = Path(__file__).resolve().parents[1] / "fixtures"
FIXTURE_PATH = FIXTURES_DIR / "synthetic_zh.xlsx"
ENTITIES_PATH = FIXTURES_DIR / "synthetic_zh.entities.json"

pytestmark = pytest.mark.skipif(
    not FIXTURE_PATH.exists(),
    reason="先跑 uv run python scripts/make_fixtures_xlsx.py 產生 fixture",
)


def _load_entities() -> dict[str, EntityType]:
    raw = json.loads(ENTITIES_PATH.read_text(encoding="utf-8"))
    return {name: EntityType(etype) for name, etype in raw.items()}


def _detect_all(blocks, entities: dict[str, EntityType]) -> list[Detection]:
    detectors = build_default_detectors()
    ner = DictionaryNerEngine(entities)
    detections: list[Detection] = []
    for block in blocks:
        for detector in detectors:
            detections.extend(detector.detect(block.block_id, block.text))
        detections.extend(ner.predict(block.block_id, block.text))
    return resolve_overlaps(detections)


def _build_plan(parsed, tmp_path: Path) -> tuple[ReplacementPlan, list[MappingEntry]]:
    entities = _load_entities()
    detections = _detect_all(parsed.blocks, entities)
    store = MappingStore(tmp_path / "mapping.json")
    return build_replacement_plan(detections, store, parsed.doc_id)


class TestXlsxParse:
    def test_block_count_and_known_cells(self):
        parsed = XlsxAdapter().parse(FIXTURE_PATH)
        by_id = {b.block_id: b.text for b in parsed.blocks}
        assert len(parsed.blocks) == 21
        assert by_id["客戶清單!A2"] == "宏發精密工業股份有限公司"
        assert by_id["客戶清單!B2"] == "王測明"
        assert by_id["客戶清單!C2"] == "24565463"
        assert by_id["客戶清單!D2"] == "0912-345-678"
        assert by_id["備註!B2"] == "測隆工業區創新路 88 號"

    def test_block_id_format_is_sheet_bang_coordinate(self):
        parsed = XlsxAdapter().parse(FIXTURE_PATH)
        for block in parsed.blocks:
            assert "!" in block.block_id
            sheet_name, coordinate = block.block_id.rsplit("!", 1)
            assert sheet_name in ("客戶清單", "備註")
            assert coordinate[0].isalpha()

    def test_formula_cell_skipped_with_warning(self):
        parsed = XlsxAdapter().parse(FIXTURE_PATH)
        block_ids = {b.block_id for b in parsed.blocks}
        assert "客戶清單!F4" not in block_ids
        assert parsed.warnings == ["1 個公式儲存格未處理"]

    def test_numeric_cells_skipped(self):
        parsed = XlsxAdapter().parse(FIXTURE_PATH)
        block_ids = {b.block_id for b in parsed.blocks}
        assert "客戶清單!F2" not in block_ids
        assert "客戶清單!F3" not in block_ids
        assert "備註!B3" not in block_ids

    def test_merged_cell_only_top_left_is_block(self):
        parsed = XlsxAdapter().parse(FIXTURE_PATH)
        by_id = {b.block_id: b.text for b in parsed.blocks}
        assert by_id["客戶清單!A2"] == "宏發精密工業股份有限公司"
        assert "客戶清單!A3" not in by_id

    def test_can_roundtrip_true(self):
        parsed = XlsxAdapter().parse(FIXTURE_PATH)
        assert parsed.can_roundtrip is True
        assert parsed.format == "xlsx"


class TestXlsxReplaceRoundtrip:
    def _assert_clean(self, out_path: Path, entries: list[MappingEntry]) -> None:
        wb = load_workbook(out_path)
        try:
            for ws in wb.worksheets:
                for row in ws.iter_rows():
                    for cell in row:
                        value = cell.value
                        if not isinstance(value, str):
                            continue
                        for entry in entries:
                            for term in [entry.canonical, *entry.variants]:
                                assert term not in value, (
                                    f"殘留原文 {term!r} in {ws.title}!{cell.coordinate}"
                                )
            ws1 = wb["客戶清單"]
            assert ws1["F2"].value == 1000000
            assert ws1["F3"].value == 850000
            assert ws1["F4"].value == "=SUM(F2:F3)"
            assert wb["備註"]["B3"].value == 2026
        finally:
            wb.close()

    def test_apply_plan_to_xlsx_zero_residual(self, tmp_path):
        parsed = XlsxAdapter().parse(FIXTURE_PATH)
        plan, entries = _build_plan(parsed, tmp_path)
        assert entries, "應偵測到至少一筆實體"

        out_path = tmp_path / "out_apply_plan.xlsx"
        apply_plan_to_xlsx(FIXTURE_PATH, plan, out_path)
        self._assert_clean(out_path, entries)

    def test_adapter_export_zero_residual(self, tmp_path):
        adapter = XlsxAdapter()
        parsed = adapter.parse(FIXTURE_PATH)
        plan, entries = _build_plan(parsed, tmp_path)
        assert entries, "應偵測到至少一筆實體"

        pseudonymized = pseudonymize_blocks(parsed.blocks, plan)
        out_path = tmp_path / "out_adapter_export.xlsx"
        adapter.export(parsed, pseudonymized, out_path)
        self._assert_clean(out_path, entries)

    def test_known_entities_detected(self, tmp_path):
        parsed = XlsxAdapter().parse(FIXTURE_PATH)
        plan, entries = _build_plan(parsed, tmp_path)
        canonicals = {entry.canonical for entry in entries}
        assert "宏發精密工業股份有限公司" in canonicals
        assert "王測明" in canonicals
        assert "24565463" in canonicals
        assert "0912-345-678" in canonicals
