"""繁中 NER benchmark：跑 golden set，輸出 per-type P/R/F1 表格。

用法：
    uv run python benchmarks/run_ner_benchmark.py                # 只跑 GLiNER
    uv run python benchmarks/run_ner_benchmark.py --engines gliner,ckip,both

引擎 both = GLiNER 與 CKIP 聯集（CompositeNerEngine），對應設定裡的「加開 CKIP」。

結果寫入 benchmarks/results.md。決策規則見 benchmarks/README.md。
"""

from __future__ import annotations

import argparse
import json
import time
from collections import defaultdict
from pathlib import Path

from safepaste.detect.postprocess import expand_org_spans
from safepaste.pipeline.models import Detection, EntityType

ROOT = Path(__file__).resolve().parent.parent
GOLDEN = ROOT / "benchmarks" / "golden_set" / "zh_tw_golden.jsonl"
RESULTS = ROOT / "benchmarks" / "results.md"

TYPES = [EntityType.PERSON, EntityType.ORG, EntityType.LOCATION]


def load_golden() -> list[dict]:
    return [json.loads(line) for line in GOLDEN.read_text(encoding="utf-8").splitlines() if line.strip()]


def load_engine(name: str):
    if name == "gliner":
        from safepaste.detect.ner.gliner_onnx import GlinerOnnxEngine

        return GlinerOnnxEngine()
    if name == "ckip":
        from safepaste.detect.ner.ckip_hf import CkipHfEngine

        return CkipHfEngine()
    if name == "both":
        from safepaste.detect.ner.ckip_hf import CkipHfEngine
        from safepaste.detect.ner.composite import CompositeNerEngine
        from safepaste.detect.ner.gliner_onnx import GlinerOnnxEngine

        return CompositeNerEngine([GlinerOnnxEngine(), CkipHfEngine()])
    raise SystemExit(f"未知引擎：{name}")


def score(
    gold: list[tuple[int, int, str]], pred: list[Detection], strict: bool
) -> dict[str, dict[str, int]]:
    """回傳 per-type 的 tp/fp/fn。strict=精確 span，非 strict=重疊即算命中。"""
    stats: dict[str, dict[str, int]] = defaultdict(lambda: {"tp": 0, "fp": 0, "fn": 0})
    used = set()
    for det in pred:
        etype = det.entity_type.value
        hit = None
        for i, (gs, ge, gt) in enumerate(gold):
            if i in used or gt != etype:
                continue
            if strict:
                if det.span.start == gs and det.span.end == ge:
                    hit = i
                    break
            elif det.span.start < ge and gs < det.span.end:
                hit = i
                break
        if hit is None:
            stats[etype]["fp"] += 1
        else:
            used.add(hit)
            stats[etype]["tp"] += 1
    for i, (_gs, _ge, gt) in enumerate(gold):
        if i not in used:
            stats[gt]["fn"] += 1
    return stats


def prf(tp: int, fp: int, fn: int) -> tuple[float, float, float]:
    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    f = 2 * p * r / (p + r) if p + r else 0.0
    return p, r, f


def run_engine(name: str, rows: list[dict]) -> dict:
    engine = load_engine(name)
    if not engine.is_available():
        print(f"SKIP {name}：權重未就緒")
        return {}
    strict_acc: dict[str, dict[str, int]] = defaultdict(lambda: {"tp": 0, "fp": 0, "fn": 0})
    loose_acc: dict[str, dict[str, int]] = defaultdict(lambda: {"tp": 0, "fp": 0, "fn": 0})
    start = time.monotonic()
    for row in rows:
        gold = [(e["start"], e["end"], e["type"]) for e in row["entities"]]
        raw = [d for d in engine.predict(row["id"], row["text"]) if d.entity_type in TYPES]
        # 與正式管線一致：套用 ORG 邊界補齊後處理
        pred = expand_org_spans(raw, {row["id"]: row["text"]})
        for acc, strict in ((strict_acc, True), (loose_acc, False)):
            for etype, s in score(gold, pred, strict).items():
                for key in ("tp", "fp", "fn"):
                    acc[etype][key] += s[key]
    elapsed = time.monotonic() - start
    return {
        "engine": name,
        "display": engine.display_name,
        "license": engine.license,
        "strict": dict(strict_acc),
        "loose": dict(loose_acc),
        "seconds": elapsed,
        "per_sentence_ms": elapsed / len(rows) * 1000,
    }


def table(result: dict, key: str) -> str:
    lines = ["| 類型 | Precision | Recall | F1 | TP | FP | FN |", "|---|---|---|---|---|---|---|"]
    total = {"tp": 0, "fp": 0, "fn": 0}
    for etype in TYPES:
        s = result[key].get(etype.value, {"tp": 0, "fp": 0, "fn": 0})
        p, r, f = prf(s["tp"], s["fp"], s["fn"])
        lines.append(
            f"| {etype.value} | {p:.3f} | {r:.3f} | **{f:.3f}** | {s['tp']} | {s['fp']} | {s['fn']} |"
        )
        for k in total:
            total[k] += s[k]
    p, r, f = prf(total["tp"], total["fp"], total["fn"])
    lines.append(
        f"| **全部** | {p:.3f} | {r:.3f} | **{f:.3f}** | {total['tp']} | {total['fp']} | {total['fn']} |"
    )
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--engines", default="gliner")
    args = parser.parse_args()

    rows = load_golden()
    print(f"golden set：{len(rows)} 句、{sum(len(r['entities']) for r in rows)} 實體")

    results = [r for name in args.engines.split(",") if (r := run_engine(name.strip(), rows))]
    if not results:
        print("沒有可用引擎")
        return 1

    out = [
        "# 繁中 NER Benchmark 結果",
        "",
        f"資料集：`benchmarks/golden_set/zh_tw_golden.jsonl`（{len(rows)} 句、"
        f"{sum(len(r['entities']) for r in rows)} 實體，全部為虛構內容）",
        "",
        "評分方式兩種：**嚴格**（span 邊界完全一致）與**寬鬆**（與標準答案重疊即算命中）。",
        "寬鬆分數比較貼近實務：假名化只要蓋住實體就有效，多蓋一兩個字不影響安全性。",
        "",
    ]
    for result in results:
        out += [
            f"## {result['display']}",
            "",
            f"授權：{result['license']}　平均每句 {result['per_sentence_ms']:.0f} ms"
            f"（CPU，共 {result['seconds']:.1f} 秒）",
            "",
            "**嚴格（span 完全一致）**",
            "",
            table(result, "strict"),
            "",
            "**寬鬆（重疊即命中）**",
            "",
            table(result, "loose"),
            "",
        ]
    RESULTS.write_text("\n".join(out), encoding="utf-8")
    print(f"寫入 {RESULTS.relative_to(ROOT)}")
    for result in results:
        s = result["loose"]
        org = s.get("ORG", {"tp": 0, "fp": 0, "fn": 0})
        _p, _r, f = prf(org["tp"], org["fp"], org["fn"])
        print(f"{result['engine']}: ORG 寬鬆 F1 = {f:.3f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
