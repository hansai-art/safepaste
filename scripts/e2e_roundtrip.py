"""端到端 roundtrip：txt → 假名化 → 匯出零殘留 → 模擬 AI 回覆 → 還原全數回來。

用法：uv run python scripts/e2e_roundtrip.py --fixture tests/fixtures/synthetic_zh.txt
任何 assert 失敗即 exit 1；成功末行印 RESIDUAL=0 RESTORED=1.0。
"""

from __future__ import annotations

import argparse
import asyncio
import json
import tempfile
from pathlib import Path

from safepaste.detect.ner.base import DictionaryNerEngine
from safepaste.detect.registry import build_default_detectors
from safepaste.ingest.txt import TxtAdapter
from safepaste.mapping.store import MappingStore
from safepaste.pipeline.models import EntityType, Stage
from safepaste.pipeline.orchestrator import Orchestrator
from safepaste.restore.decode import restore_text


def simulate_ai_reply(codes: list[str]) -> str:
    """把每個代碼揉進新句子，並變動前後標點（模擬 AI 改寫）。"""
    lines = ["以下為分析結論："]
    for i, code in enumerate(codes):
        lines.append(f"{i + 1}. 關於「{code}」：建議{code}持續追蹤（{code}）！")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="e2e roundtrip 驗證")
    parser.add_argument("--fixture", required=True, help="synthetic_zh.txt 路徑")
    args = parser.parse_args()

    fixture = Path(args.fixture)
    entities_raw = json.loads(
        fixture.with_suffix(".entities.json").read_text(encoding="utf-8")
    )
    entities = {name: EntityType(etype) for name, etype in entities_raw.items()}

    with tempfile.TemporaryDirectory() as tmp:
        store = MappingStore(Path(tmp) / "e2e" / "mapping.json")
        adapter = TxtAdapter()
        doc = adapter.parse(fixture)

        orch = Orchestrator(
            detectors=build_default_detectors(),
            ner_engine=DictionaryNerEngine(entities),
            store=store,
            llm=None,
        )
        run, blocks, _report = asyncio.run(orch.run(doc))
        assert run.stage == Stage.AWAIT_HUMAN, f"pipeline 未完成：{run.stage}（{run.error}）"

        # approve 全部 entries
        for entry in store.active_entries():
            store.set_status(entry.entity_id, "approved")
        store.save()
        entries = store.approved_entries()
        assert entries, "沒有任何 mapping entry"

        # 匯出並逐 entry 驗證原文零殘留
        out_path = Path(tmp) / "synthetic_zh.pseudonymized.txt"
        adapter.export(doc, blocks, out_path)
        exported = out_path.read_text(encoding="utf-8")
        for entry in entries:
            for term in [entry.canonical, *entry.variants]:
                assert term not in exported, f"匯出檔殘留原文：{term}"

        # 模擬 AI 回覆 → 還原
        ai_reply = simulate_ai_reply([entry.code for entry in entries])
        restored, report = restore_text(ai_reply, entries)
        for entry in entries:
            assert entry.canonical in restored, f"未還原：{entry.canonical}（{entry.code}）"
        for entry in entries:
            assert entry.code not in restored, f"還原後代碼殘留：{entry.code}"
        assert not report.unknown_code_warnings, f"未知代碼：{report.unknown_code_warnings}"
        assert sum(report.replaced_counts.values()) == len(entries) * 3

    print("RESIDUAL=0 RESTORED=1.0")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
