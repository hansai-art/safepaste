"""洩漏量測：跑真正的管線，直接檢查敏感字串有沒有留在輸出裡。

為什麼要跟 run_hard_benchmark.py 分開存在：

那支量的是「偵測層的 span 有沒有對上標準答案」，這對評估模型有用，但它回答不了
使用者真正要問的問題 —— 「這份文件貼給雲端 AI 之後，會不會外洩」。兩者會分歧：

  1. 偵測層只找到一次，但同一個字串在文件裡出現三次。span 比對算兩次漏抓，可是
     第二道防線的 sweep_residuals 會把 canonical 的每一次出現都掃掉，實際零外洩。
  2. 「高雄軟體園區」被抓成 ORG「高雄軟體園區辦公室」。type 對不上，span 比對算漏，
     但那段文字實際上被蓋掉了，沒有外洩。

所以這支不做 span 比對。它跑完整管線（偵測 → 建對照 → 變體擴展 → 替換 → 回掃），
拿到最終輸出文字，然後對每一個標準答案問一句：這個字串還在不在？在就是外洩。

不接 LLM（第三道防線只提示不替換，對「有沒有外洩」沒有影響），所以結果是確定性的。

用法：uv run python benchmarks/run_leak_benchmark.py [--engines gliner,both]
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import tempfile
import time
from collections import defaultdict
from pathlib import Path

from safepaste.detect.registry import build_default_detectors
from safepaste.ingest.base import ParsedDocument
from safepaste.mapping.store import MappingStore
from safepaste.pipeline.models import TextBlock
from safepaste.pipeline.orchestrator import Orchestrator

ROOT = Path(__file__).resolve().parent.parent
HARD_SET = ROOT / "benchmarks" / "hard_set" / "hard_documents.jsonl"
RESULTS = ROOT / "benchmarks" / "leak_results.md"


def load_docs() -> list[dict]:
    return [
        json.loads(line)
        for line in HARD_SET.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def build_engine(choice: str):
    from safepaste.detect.ner.gliner_onnx import GlinerOnnxEngine

    gliner = GlinerOnnxEngine()
    if not gliner.is_available():
        return None
    if choice != "both":
        return gliner
    from safepaste.detect.ner.ckip_hf import CkipHfEngine
    from safepaste.detect.ner.composite import CompositeNerEngine

    ckip = CkipHfEngine()
    if not ckip.is_available():
        print("CKIP 權重未就緒，退回只用 GLiNER")
        return gliner
    return CompositeNerEngine([gliner, ckip])


async def leaks_for_doc(doc: dict, engine, llm=None) -> tuple[list[dict], str, list[str]]:
    """回傳 (仍然外洩的標準答案清單, 替換後全文, 第三道防線回報的漏網字串)。"""
    store = MappingStore(Path(tempfile.mkdtemp()) / "mapping.json")
    parsed = ParsedDocument(
        doc_id=doc["doc_id"],
        filename=f"{doc['doc_id']}.txt",
        format="txt",
        can_roundtrip=True,
        blocks=[TextBlock(block_id="b0", text=doc["text"])],
    )
    orch = Orchestrator(
        detectors=build_default_detectors(), ner_engine=engine, store=store, llm=llm
    )
    run, blocks, report = await orch.run(parsed)
    # 管線遇到 LLM 失敗會降級跳過（第三道防線只加警示、不當閘門），這對產品是對的，
    # 但對量測是災難：靜悄悄的逾時會被記成「一個都沒指出來」，把成績寫低。
    if llm is not None and run.degraded_llm:
        raise RuntimeError(f"{doc['doc_id']}：第三道防線降級了，這批數字不能採信")
    out = "".join(b.text for b in blocks)

    leaked = []
    for gold in doc["entities"]:
        surface = doc["text"][gold["start"] : gold["end"]]
        if surface in out:
            leaked.append({**gold, "surface": surface})
    reported = [leak.text for leak in report.leaks] if report else []
    return leaked, out, reported


def measure(engine, docs: list[dict], llm=None) -> dict:
    start = time.monotonic()
    total = leaked_total = 0
    # 第三道防線的成績：殘留字串它指出了幾個，以及回報裡有多少是雜訊
    llm_caught: list[dict] = []
    llm_missed: list[dict] = []
    llm_noise: list[dict] = []
    by_type: dict[str, dict[str, int]] = defaultdict(lambda: {"n": 0, "leaked": 0})
    group_rows: list[dict] = []
    leaked_rows: list[dict] = []

    for doc in docs:
        leaked, _out, reported = asyncio.run(leaks_for_doc(doc, engine, llm))
        leaked_keys = {(g["start"], g["end"]) for g in leaked}

        if llm is not None:
            hit_by_report: set[str] = set()
            for g in leaked:
                surface = g["surface"]
                # 指到就算：模型回報的字串可能帶上下文，只要包住殘留字串就算指認成功
                match = next((r for r in reported if surface in r), None)
                row = {"doc_id": doc["doc_id"], "text": surface, "type": g["type"]}
                if match is None:
                    llm_missed.append(row)
                else:
                    hit_by_report.add(match)
                    llm_caught.append({**row, "reported_as": match})
            llm_noise.extend(
                {"doc_id": doc["doc_id"], "text": r}
                for r in reported
                if r not in hit_by_report
            )

        groups: dict[str, list[dict]] = defaultdict(list)
        for gold in doc["entities"]:
            total += 1
            by_type[gold["type"]]["n"] += 1
            if (gold["start"], gold["end"]) in leaked_keys:
                leaked_total += 1
                by_type[gold["type"]]["leaked"] += 1
            gid = gold.get("entity_group")
            if gid:
                groups[gid].append(gold)

        for gid, mentions in groups.items():
            bad = [m for m in mentions if (m["start"], m["end"]) in leaked_keys]
            group_rows.append(
                {
                    "doc_id": doc["doc_id"],
                    "group": gid,
                    "clean": not bad,
                    "mentions": [
                        {
                            "text": doc["text"][m["start"] : m["end"]],
                            "leaked": (m["start"], m["end"]) in leaked_keys,
                        }
                        for m in mentions
                    ],
                }
            )
        leaked_rows.extend(
            {"doc_id": doc["doc_id"], "text": g["surface"], "type": g["type"]} for g in leaked
        )

    clean_groups = sum(1 for r in group_rows if r["clean"])
    return {
        "engine": engine.display_name,
        "elapsed": time.monotonic() - start,
        "total": total,
        "leaked": leaked_total,
        "by_type": dict(by_type),
        "clean_groups": clean_groups,
        "n_groups": len(group_rows),
        "leaked_rows": leaked_rows,
        "dirty_groups": [r for r in group_rows if not r["clean"]],
        "llm": None
        if llm is None
        else {
            "model": getattr(llm, "model", "?"),
            "caught": llm_caught,
            "missed": llm_missed,
            "noise": llm_noise,
        },
    }


def section(res: dict, docs: list[dict]) -> list[str]:
    out: list[str] = []
    out.append(f"## {res['engine']}")
    out.append("")
    out.append(f"{len(docs)} 份文件　耗時 {res['elapsed']:.1f} 秒")
    out.append("")
    out.append("| 指標 | 數值 |")
    out.append("|---|---|")
    kept = res["total"] - res["leaked"]
    out.append(f"| 敏感字串未外洩率 | **{kept / res['total']:.1%}**（{kept}/{res['total']}） |")
    out.append(
        f"| 每個人 / 公司完全未外洩 | **{res['clean_groups'] / res['n_groups']:.1%}**"
        f"（{res['clean_groups']}/{res['n_groups']}） |"
    )
    out.append(f"| 平均每份文件仍外洩 | {res['leaked'] / len(docs):.1f} 處 |")
    out.append("")
    out.append("| 類型 | 標註數 | 仍外洩 | 未外洩率 |")
    out.append("|---|---|---|---|")
    for etype, s in sorted(res["by_type"].items(), key=lambda kv: -kv[1]["n"]):
        rate = (s["n"] - s["leaked"]) / s["n"] if s["n"] else 1.0
        out.append(f"| {etype} | {s['n']} | {s['leaked']} | {rate:.1%} |")
    out.append("")
    out.append("仍然外洩的字串（人工複核真正要抓的東西）：")
    out.append("")
    if not res["leaked_rows"]:
        out.append("（無）")
    else:
        out.append("| 文件 | 字串 | 類型 |")
        out.append("|---|---|---|")
        for row in res["leaked_rows"]:
            out.append(f"| {row['doc_id']} | {row['text']} | {row['type']} |")
    out.append("")
    if res["dirty_groups"]:
        out.append("| 文件 | group | 各種指稱（✗ = 仍外洩） |")
        out.append("|---|---|---|")
        for r in res["dirty_groups"]:
            ms = "、".join(f"{'✗' if m['leaked'] else '✓'}「{m['text']}」" for m in r["mentions"])
            out.append(f"| {r['doc_id']} | {r['group']} | {ms} |")
        out.append("")

    llm = res["llm"]
    if llm is not None:
        n_leak = len(llm["caught"]) + len(llm["missed"])
        rate = len(llm["caught"]) / n_leak if n_leak else 1.0
        out.append(f"### 第三道防線（{llm['model']}）")
        out.append("")
        out.append(
            "第三道防線只提示不替換，所以它的成績不是「擋掉多少」，而是"
            "「上面那些殘留，它有沒有指給人看」。"
        )
        out.append("")
        out.append(f"- 殘留字串指認率：**{rate:.0%}**（{len(llm['caught'])}/{n_leak}）")
        out.append(f"- 另外回報 {len(llm['noise'])} 筆非殘留項目（複核者要多看的雜訊）")
        out.append("")
        if llm["caught"]:
            out.append("指認成功：")
            for row in llm["caught"]:
                out.append(f"- {row['doc_id']} 「{row['text']}」→ 回報為 `{row['reported_as']}`")
            out.append("")
        if llm["missed"]:
            out.append("沒指出來：")
            for row in llm["missed"]:
                out.append(f"- {row['doc_id']} 「{row['text']}」（{row['type']}）")
            out.append("")
        if llm["noise"]:
            out.append("雜訊：")
            for row in llm["noise"]:
                out.append(f"- {row['doc_id']} `{row['text']}`")
            out.append("")
    return out


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--engines", default="gliner,both")
    parser.add_argument(
        "--llm",
        action="store_true",
        help="同時跑第三道防線，量它對殘留的指認率（需 Ollama；只跑第一個設定）",
    )
    args = parser.parse_args()

    llm = None
    if args.llm:
        from safepaste.server.engines import build_llm_reviewer

        llm = build_llm_reviewer()
        if llm is None:
            print("Ollama 未就緒或模型未安裝，無法量第三道防線")
            return 1

    docs = load_docs()
    results = []
    for index, choice in enumerate([c.strip() for c in args.engines.split(",") if c.strip()]):
        engine = build_engine(choice)
        if engine is None:
            print("NER 權重未就緒，先跑安裝精靈或 scripts/gliner_smoke.py")
            return 1
        print(f"跑 {engine.display_name} …")
        # 第三道防線只量第一個設定。兩個理由：
        # 一是覆蓋率高的設定殘留只剩 1 個，「指認率 1/1」這種分母沒有意義；
        # 二是 8 GB 機器上同時扛 GLiNER + CKIP + Ollama 會讓 Ollama 逾時，整批數字報廢。
        results.append(measure(engine, docs, llm if index == 0 else None))

    out: list[str] = []
    out.append("# 洩漏量測結果（跑真正的管線，檢查輸出文字有沒有殘留）")
    out.append("")
    out.append(
        "與 [hard_results.md](hard_results.md) 不同：那支量偵測層的 span 準不準，"
        "這支量「貼給雲端 AI 之後會不會外洩」。判定方式是跑完整管線拿到替換後的文字，"
        "再問每個標準答案的原字串還在不在。詳細理由見 `run_leak_benchmark.py` 檔頭。"
    )
    out.append("")
    if len(results) > 1:
        out.append("## 對照")
        out.append("")
        out.append("| 設定 | 字串未外洩率 | 每人 / 公司完全未外洩 |")
        out.append("|---|---|---|")
        for r in results:
            kept = r["total"] - r["leaked"]
            out.append(
                f"| {r['engine']} | {kept / r['total']:.1%} |"
                f" {r['clean_groups'] / r['n_groups']:.1%} |"
            )
        out.append("")
    for r in results:
        out.extend(section(r, docs))

    RESULTS.write_text("\n".join(out) + "\n", encoding="utf-8")
    print(f"\n寫入 {RESULTS.relative_to(ROOT)}")
    for r in results:
        kept = r["total"] - r["leaked"]
        print(
            f"  {r['engine']}: 未外洩 {kept / r['total']:.1%}"
            f"（{kept}/{r['total']}）　每人完全未外洩"
            f" {r['clean_groups'] / r['n_groups']:.1%}"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
