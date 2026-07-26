"""端到端 roundtrip：docx → 假名化 → 匯出零殘留 → 格式保留 → 表格 / header 皆替換。

流程比照 scripts/e2e_roundtrip.py（txt 版）：Orchestrator 跑完整 detect/map/replace/
sweep，再走 DocumentAdapter.export() protocol（DocxAdapter 內部用 diff 還原變動區間，
交給 apply_plan_to_docx 做 run 級格式保留替換）。

fixture 由 scripts/make_fixtures_docx.py 產生（先跑過一次並 commit 產物）。
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest
from docx import Document

from safepaste.detect.ner.base import DictionaryNerEngine
from safepaste.detect.registry import build_default_detectors
from safepaste.ingest.docx import DocxAdapter
from safepaste.mapping.store import MappingStore
from safepaste.pipeline.models import EntityType, Stage
from safepaste.pipeline.orchestrator import Orchestrator
from safepaste.replace.docx_index import DocxTextIndex

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT / "tests" / "fixtures" / "synthetic_zh.docx"
ENTITIES_JSON = ROOT / "tests" / "fixtures" / "synthetic_zh.entities.json"

pytestmark = pytest.mark.skipif(
    not FIXTURE.exists(),
    reason="先跑 uv run python scripts/make_fixtures_docx.py 產生 fixture",
)


def test_roundtrip_docx(tmp_path):
    entities_raw = json.loads(ENTITIES_JSON.read_text(encoding="utf-8"))
    entities = {name: EntityType(etype) for name, etype in entities_raw.items()}

    store = MappingStore(tmp_path / "mapping.json")
    adapter = DocxAdapter()
    doc = adapter.parse(FIXTURE)
    assert doc.can_roundtrip is True
    assert doc.warnings == []  # fixture 沒有文字方塊

    orch = Orchestrator(
        detectors=build_default_detectors(),
        ner_engine=DictionaryNerEngine(entities),
        store=store,
        llm=None,
    )
    run, blocks, _report = asyncio.run(orch.run(doc))
    assert run.stage == Stage.AWAIT_HUMAN, f"pipeline 未完成：{run.stage}（{run.error}）"

    for entry in store.active_entries():
        store.set_status(entry.entity_id, "approved")
    store.save()
    entries = store.approved_entries()
    assert entries, "沒有任何 mapping entry"

    out_path = tmp_path / "synthetic_zh.pseudonymized.docx"
    adapter.export(doc, blocks, out_path)

    reparsed = DocxTextIndex.build(Document(str(out_path)))
    result_blocks = reparsed.blocks()
    full_text = "\n".join(b.text for b in result_blocks)
    by_id = {b.block_id: b.text for b in result_blocks}

    # (1) 逐實體零殘留
    for entry in entries:
        for term in [entry.canonical, *entry.variants]:
            assert term not in full_text, f"匯出檔殘留原文：{term}"

    # (3) 表格與 header 也被替換（先確認殘留為 0，這裡再確認確實原本存在的位置變了）
    assert "宏發精密" not in by_id["tbl0.r1.c1.p0"]
    assert by_id["tbl0.r1.c1.p0"] != ""
    assert "宏發精密工業股份有限公司" not in by_id["sec0.header.p0"]
    assert by_id["sec0.header.p0"] != ""

    # (2) 粗體仍粗體：body.p1 原本是「資訊部經理」+ 粗體「林測芳」+「協同執行。」
    reopened_plain = Document(str(out_path))
    p1_runs = reopened_plain.paragraphs[1].runs
    assert p1_runs[0].text == "資訊部經理"
    bold_run = next(r for r in p1_runs if r.bold is True)
    assert bold_run.text not in ("", "林測芳")  # 已被替換成代碼，且仍保有 bold
    assert p1_runs[-1].text == "協同執行。"

    # 紅色 run 仍是紅色
    p2_runs = reopened_plain.paragraphs[2].runs
    red_run = next(r for r in p2_runs if r.font.color and r.font.color.rgb is not None)
    assert str(red_run.font.color.rgb) == "FF0000"
    assert red_run.text not in ("", "陳測宏")
