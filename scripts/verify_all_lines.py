"""四道防線全開的實機驗證：真 NER + 真本地 LLM，跑一份真實 .docx。

用法：uv run python scripts/verify_all_lines.py
需要：GLiNER 權重就緒、Ollama 執行中且已 pull 模型。缺任一項會誠實印出降級狀態。
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

from safepaste.ingest.docx import DocxAdapter
from safepaste.mapping.store import MappingStore
from safepaste.pipeline.orchestrator import Orchestrator
from safepaste.server.engines import build_detectors, build_llm_reviewer, build_ner_engine
from safepaste.sweep.residual import sweep_residuals

ROOT = Path(__file__).resolve().parent.parent
FIXTURE = ROOT / "tests" / "fixtures" / "synthetic_zh.docx"


async def main() -> int:
    if not FIXTURE.exists():
        print("先跑 scripts/make_fixtures_docx.py")
        return 1

    print("=" * 60)
    print("四道防線實機驗證")
    print("=" * 60)

    ner = build_ner_engine()
    llm = build_llm_reviewer()
    print(f"防線 1 規則：{len(build_detectors())} 組 recognizer")
    print(f"防線 1 模型：{ner.display_name if ner else '未啟用（降級）'}")
    print(f"防線 3 複核：{'已啟用' if llm else '未啟用（降級）'}")
    print()

    store = MappingStore(ROOT / ".verify" / "mapping.json")
    parsed = DocxAdapter().parse(FIXTURE)
    print(f"文件：{FIXTURE.name}，{len(parsed.blocks)} 個區塊")
    if parsed.warnings:
        for warning in parsed.warnings:
            print(f"  ⚠ {warning}")

    orch = Orchestrator(
        detectors=build_detectors(), ner_engine=ner, store=store, llm=llm
    )
    run, blocks, report = await orch.run(parsed)

    print(f"\n階段：{run.stage.value}")
    if run.error:
        print(f"錯誤：{run.error}")
        return 1

    entries = store.active_entries()
    print(f"\n防線 1 偵測到 {len(entries)} 個實體：")
    for entry in entries[:12]:
        sources = "/".join(s.value for s in entry.sources)
        print(f"  {entry.canonical!r} → {entry.code}  [{entry.entity_type.value}, {sources}]")
    if len(entries) > 12:
        print(f"  ...另外 {len(entries) - 12} 個")

    print(f"\n防線 2 回掃補抓：{len(run.sweep_fixed)} 處")
    for name in run.sweep_fixed:
        print(f"  補抓 {name!r}")

    if report:
        print(f"\n防線 3 本地 LLM（{report.model}，{report.chunks} 塊，{report.duration_s:.1f}s）：")
        print(f"  疑似漏網 {len(report.leaks)} 筆")
        for leak in report.leaks[:5]:
            print(f"    {leak.text!r}：{leak.reason}")
        print(f"  再識別風險 {len(report.risks)} 筆")
        for risk in report.risks[:5]:
            print(f"    [{risk.severity}] {risk.clue}：{risk.inference}")
    else:
        print("\n防線 3：未啟用")

    print("\n防線 4：等待人工複核（此腳本自動核可以完成驗證）")
    for entry in entries:
        store.set_status(entry.entity_id, "approved")

    # 最終安全斷言：替換後文本不得含任何真名或變體
    final_text = "\n".join(b.text for b in blocks)
    residual = sweep_residuals(final_text, store.active_entries())
    print(f"\n最終殘留檢查：{len(residual)} 處")
    if residual:
        for hit in residual:
            print(f"  殘留 {hit.matched_variant!r}")
        print("\nFAIL")
        return 1

    print("\n替換後文本節錄：")
    for block in blocks[:4]:
        if block.text.strip():
            print(f"  {block.text[:70]}")

    print(f"\nRESIDUAL=0 ENTITIES={len(entries)} SWEEP_FIXED={len(run.sweep_fixed)}")
    print("PASS")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
