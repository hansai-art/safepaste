#!/usr/bin/env python3
"""擬真困難測試集評測：量測假名化工具在接近真實商業文件條件下的 recall 缺口。

golden set（`benchmarks/golden_set/zh_tw_golden.jsonl`）是 120 句獨立短句，測不出真實客戶
文件（長文、表格、簡稱、暱稱、職稱變體、間接指稱）的難度。這支腳本對
`benchmarks/hard_set/hard_documents.jsonl`（5-8 份完整擬真商業文件）跑**完整偵測管線**
（regex detectors + GLiNER NER + `expand_org_spans` 邊界補齊 + `resolve_overlaps` 重疊消解，
與 `pipeline/orchestrator.py` 的 DETECT 階段相同順序），量測：

1. 實體層級 recall / precision（分 type，寬鬆評分：與標準答案重疊即算命中）
2. entity_group 層級的「完全覆蓋率」：同一人 / 公司的所有指稱（全名／簡稱／暱稱／
   職稱+姓／英文名）是否全部被抓到，這是實際安全性指標：漏掉「小陳」等於
   王小陳這個人的身分洩漏，即使「王小陳」全名那次有被抓到也沒用。
3. 殘留分析：列出所有漏抓的實體原文，依 type 分組
4. 對照：只有 regex（無 NER）／只有 NER／兩者合併 三種設定的數字，證明分層的價值

用法：
    uv run python benchmarks/run_hard_benchmark.py

輸出：`benchmarks/hard_results.md`
"""

from __future__ import annotations

import json
import time
from collections import defaultdict
from pathlib import Path

from safepaste.detect.base import resolve_overlaps
from safepaste.detect.ner.gliner_onnx import GlinerOnnxEngine
from safepaste.detect.postprocess import expand_org_spans
from safepaste.detect.registry import build_default_detectors
from safepaste.pipeline.models import Detection, EntityType

ROOT = Path(__file__).resolve().parent.parent
HARD_SET = ROOT / "benchmarks" / "hard_set" / "hard_documents.jsonl"
RESULTS = ROOT / "benchmarks" / "hard_results.md"

ALL_TYPES = [
    EntityType.PERSON,
    EntityType.ORG,
    EntityType.LOCATION,
    EntityType.TW_UBN,
    EntityType.TW_NATIONAL_ID,
    EntityType.MOBILE_TW,
    EntityType.LANDLINE_TW,
    EntityType.EMAIL,
]

SETTINGS = ("regex_only", "ner_only", "combined")
SETTING_LABELS = {
    "regex_only": "只有 regex（無 NER）",
    "ner_only": "只有 NER（無 regex）",
    "combined": "合併（regex + NER，正式管線設定）",
}


def load_docs() -> list[dict]:
    return [
        json.loads(line)
        for line in HARD_SET.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def run_pipeline(
    doc_id: str,
    text: str,
    detectors: list,
    ner_engine: GlinerOnnxEngine | None,
    setting: str,
) -> list[Detection]:
    """跑單一設定下的偵測管線：detectors / NER → expand_org_spans → resolve_overlaps。

    與 `Orchestrator.run` 的 DETECT 階段同順序（此處整份文件視為單一 block）。
    """
    dets: list[Detection] = []
    if setting in ("regex_only", "combined"):
        for detector in detectors:
            dets.extend(detector.detect(doc_id, text))
    if setting in ("ner_only", "combined") and ner_engine is not None:
        dets.extend(ner_engine.predict(doc_id, text))
    dets = expand_org_spans(dets, {doc_id: text})
    return resolve_overlaps(dets)


def score_and_hits(
    gold: list[dict], preds: list[Detection]
) -> tuple[dict[str, dict[str, int]], list[bool], list[Detection]]:
    """回傳 (per-type tp/fp/fn, 每個 gold entity 是否被命中, 假陽性明細)。

    寬鬆評分：type 相同且 span 重疊即算命中。逐一預測掃描未用過的 gold（依序），
    命中就佔用該 gold（避免同一實體被多筆重疊預測灌水成多個 TP）；
    未被佔用的 gold 記為該 type 的 FN，同時作為殘留分析與 group 覆蓋率計算的依據。

    假陽性要逐筆回傳而不是只給總數：那是人工複核（第四道防線）要多看幾眼的東西，
    只給一個數字沒辦法判斷是「無害的泛稱部門名」還是「規則設計壞掉到處誤配」。
    """
    stats: dict[str, dict[str, int]] = defaultdict(lambda: {"tp": 0, "fp": 0, "fn": 0})
    used: set[int] = set()
    false_positives: list[Detection] = []
    for det in preds:
        etype = det.entity_type.value
        hit_idx = None
        for i, g in enumerate(gold):
            if i in used or g["type"] != etype:
                continue
            if det.span.start < g["end"] and g["start"] < det.span.end:
                hit_idx = i
                break
        if hit_idx is None:
            stats[etype]["fp"] += 1
            false_positives.append(det)
        else:
            used.add(hit_idx)
            stats[etype]["tp"] += 1
    hits = [i in used for i in range(len(gold))]
    for i, g in enumerate(gold):
        if not hits[i]:
            stats[g["type"]]["fn"] += 1
    return stats, hits, false_positives


def group_coverage(gold: list[dict], hits: list[bool]) -> dict[str, bool]:
    """每個 entity_group 是否「完全覆蓋」（組內所有指稱都被命中）。"""
    groups: dict[str, list[int]] = defaultdict(list)
    for i, g in enumerate(gold):
        groups[g["entity_group"]].append(i)
    return {gid: all(hits[i] for i in idxs) for gid, idxs in groups.items()}


def prf(tp: int, fp: int, fn: int) -> tuple[float, float, float]:
    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    f = 2 * p * r / (p + r) if p + r else 0.0
    return p, r, f


def merge_stats(
    acc: dict[str, dict[str, int]], stats: dict[str, dict[str, int]]
) -> None:
    for etype, s in stats.items():
        for key in ("tp", "fp", "fn"):
            acc[etype][key] += s[key]


def total_of(acc: dict[str, dict[str, int]]) -> dict[str, int]:
    total = {"tp": 0, "fp": 0, "fn": 0}
    for s in acc.values():
        for key in total:
            total[key] += s[key]
    return total


def overall_table(acc: dict[str, dict[str, int]], types: list[EntityType]) -> str:
    lines = ["| 類型 | Precision | Recall | F1 | TP | FP | FN |", "|---|---|---|---|---|---|---|"]
    for etype in types:
        s = acc.get(etype.value, {"tp": 0, "fp": 0, "fn": 0})
        p, r, f = prf(s["tp"], s["fp"], s["fn"])
        lines.append(
            f"| {etype.value} | {p:.3f} | {r:.3f} | **{f:.3f}** | {s['tp']} | {s['fp']} | {s['fn']} |"
        )
    total = total_of(acc)
    p, r, f = prf(total["tp"], total["fp"], total["fn"])
    lines.append(
        f"| **全部** | {p:.3f} | {r:.3f} | **{f:.3f}** | {total['tp']} | {total['fp']} | {total['fn']} |"
    )
    return "\n".join(lines)


SURFACE_LABELS = {
    "full": "全名",
    "abbrev": "簡稱",
    "nickname": "暱稱",
    "title_surname": "職稱+姓",
    "honorific": "敬稱+姓",
    "eng_given": "純英文名",
    "eng_mix": "英文名+中文姓",
}


def main() -> int:
    docs = load_docs()
    detectors = build_default_detectors()
    ner_engine = GlinerOnnxEngine()
    ner_ready = ner_engine.is_available()
    if not ner_ready:
        print("警告：GLiNER 模型未就緒，ner_only / combined 設定將等同 regex_only")

    total_entities = sum(len(d["entities"]) for d in docs)
    total_groups = sum(len({e["entity_group"] for e in d["entities"]}) for d in docs)
    type_dist: dict[str, int] = defaultdict(int)
    surface_dist: dict[str, int] = defaultdict(int)
    for d in docs:
        for e in d["entities"]:
            type_dist[e["type"]] += 1
            surface_dist[e["surface"]] += 1

    # setting -> per-type tp/fp/fn（跨全部文件累加）
    setting_stats: dict[str, dict[str, dict[str, int]]] = {
        s: defaultdict(lambda: {"tp": 0, "fp": 0, "fn": 0}) for s in SETTINGS
    }
    # setting -> [群組是否完全覆蓋, ...]（跨全部文件）
    setting_group_flags: dict[str, list[bool]] = {s: [] for s in SETTINGS}
    # per-document 記錄（僅 combined 設定，供 per-doc 表與殘留分析用）
    per_doc_combined: list[dict] = []
    # 殘留清單（combined 設定）
    residuals: list[dict] = []
    # 未完全覆蓋的 group 明細（combined 設定）
    uncovered_groups: list[dict] = []
    # 假陽性明細（combined 設定）：人工複核多出來的雜訊，要看得到才知道值不值得
    false_positives: list[dict] = []

    start = time.monotonic()
    for doc in docs:
        doc_id, text, gold = doc["doc_id"], doc["text"], doc["entities"]
        doc_hits: dict[str, list[bool]] = {}
        for setting in SETTINGS:
            preds = run_pipeline(doc_id, text, detectors, ner_engine if ner_ready else None, setting)
            stats, hits, fps = score_and_hits(gold, preds)
            merge_stats(setting_stats[setting], stats)
            doc_hits[setting] = hits
            cov = group_coverage(gold, hits)
            setting_group_flags[setting].extend(cov.values())
            if setting == "combined":
                false_positives.extend(
                    {
                        "doc_id": doc_id,
                        "text": det.span.text,
                        "type": det.entity_type.value,
                        "detector": det.detector_name,
                    }
                    for det in fps
                )

        combined_hits = doc_hits["combined"]
        cov_combined = group_coverage(gold, combined_hits)
        n_groups = len(cov_combined)
        n_covered = sum(cov_combined.values())
        tp = sum(combined_hits)
        recall = tp / len(gold) if gold else 1.0
        per_doc_combined.append(
            {
                "doc_id": doc_id,
                "title": doc["title"],
                "chars": len(text),
                "entities": len(gold),
                "recall": recall,
                "groups": n_groups,
                "groups_covered": n_covered,
                "group_rate": n_covered / n_groups if n_groups else 1.0,
            }
        )

        for i, g in enumerate(gold):
            if not combined_hits[i]:
                residuals.append(
                    {
                        "doc_id": doc_id,
                        "type": g["type"],
                        "surface": g["surface"],
                        "text": text[g["start"] : g["end"]],
                        "entity_group": g["entity_group"],
                    }
                )

        groups_idx: dict[str, list[int]] = defaultdict(list)
        for i, g in enumerate(gold):
            groups_idx[g["entity_group"]].append(i)
        for gid, idxs in groups_idx.items():
            if not cov_combined[gid]:
                mentions = [
                    {
                        "text": text[gold[i]["start"] : gold[i]["end"]],
                        "surface": gold[i]["surface"],
                        "type": gold[i]["type"],
                        "hit": combined_hits[i],
                    }
                    for i in idxs
                ]
                uncovered_groups.append({"doc_id": doc_id, "entity_group": gid, "mentions": mentions})

    elapsed = time.monotonic() - start

    # ---- 殘留分析：依 type 分組彙整 ----
    residual_by_type: dict[str, list[dict]] = defaultdict(list)
    for r in residuals:
        residual_by_type[r["type"]].append(r)

    residual_by_surface: dict[str, int] = defaultdict(int)
    for r in residuals:
        residual_by_surface[r["surface"]] += 1

    # ---- 組報告 ----
    out: list[str] = []
    out.append("# 擬真困難測試集 Benchmark 結果")
    out.append("")
    out.append(
        f"資料集：`benchmarks/hard_set/hard_documents.jsonl`"
        f"（{len(docs)} 份完整虛構繁中商業文件、{total_entities} 個實體標註、"
        f"{total_groups} 個 entity_group，全部為虛構內容）"
    )
    out.append("")
    out.append(
        "與 `golden_set`（120 句獨立短句）不同，這裡的文件是 400-1200 字的完整長文，"
        "含會議紀錄／合約摘要／報價單／email 往來串／內部備忘錄／財報摘要／客訴紀錄，"
        "刻意包含簡稱、暱稱、職稱+姓、英文名+中文姓、間接指稱等真實客戶文件常見難點。"
    )
    out.append("")
    out.append("**Type 分布**")
    out.append("")
    out.append("| Type | 數量 |")
    out.append("|---|---|")
    for etype in ALL_TYPES:
        out.append(f"| {etype.value} | {type_dist.get(etype.value, 0)} |")
    out.append("")
    out.append("**寫法（surface）分布**（同一實體的多種指稱都各自計入）")
    out.append("")
    out.append("| 寫法 | 數量 |")
    out.append("|---|---|")
    for key, label in SURFACE_LABELS.items():
        out.append(f"| {label}（{key}） | {surface_dist.get(key, 0)} |")
    out.append("")
    out.append(
        "評分方式：**實體層級**採寬鬆評分（type 相同且 span 與標準答案重疊即算命中），"
        "與 `run_ner_benchmark.py` 一致。**entity_group 層級**採「完全覆蓋率」："
        "一個人／公司的所有指稱都被抓到才算成功，只要漏掉其中一種寫法（如暱稱），"
        "這個人的身分就仍可能被反推出來：這是比單一實體 recall 更貼近實際安全性的指標。"
    )
    out.append("")

    out.append("## 三種設定對照（證明分層的價值）")
    out.append("")
    out.append(
        "| 設定 | Precision | Recall | F1 | entity_group 完全覆蓋率 |"
        "\n|---|---|---|---|---|"
    )
    for setting in SETTINGS:
        total = total_of(setting_stats[setting])
        p, r, f = prf(total["tp"], total["fp"], total["fn"])
        flags = setting_group_flags[setting]
        group_rate = sum(flags) / len(flags) if flags else 0.0
        out.append(
            f"| {SETTING_LABELS[setting]} | {p:.3f} | {r:.3f} | **{f:.3f}** | "
            f"{group_rate:.1%}（{sum(flags)}/{len(flags)}） |"
        )
    out.append("")
    if not ner_ready:
        out.append("（GLiNER 模型未就緒，ner_only 與 combined 欄位僅反映 regex 結果，不具參考價值）")
        out.append("")

    out.append("## Combined 設定：per-type 詳表（寬鬆評分）")
    out.append("")
    out.append(overall_table(setting_stats["combined"], ALL_TYPES))
    out.append("")

    out.append("### 附：regex-only / ner-only per-type 詳表（供對照）")
    out.append("")
    out.append("**只有 regex**")
    out.append("")
    out.append(overall_table(setting_stats["regex_only"], ALL_TYPES))
    out.append("")
    out.append("**只有 NER**")
    out.append("")
    out.append(overall_table(setting_stats["ner_only"], ALL_TYPES))
    out.append("")

    out.append("## Per-document 明細（combined 設定）")
    out.append("")
    out.append(
        "| 文件 | 標題 | 字數 | 實體數 | 實體 Recall | entity_group 完全覆蓋 |"
        "\n|---|---|---|---|---|---|"
    )
    for d in per_doc_combined:
        out.append(
            f"| {d['doc_id']} | {d['title']} | {d['chars']} | {d['entities']} | "
            f"{d['recall']:.1%} | {d['group_rate']:.1%}（{d['groups_covered']}/{d['groups']}） |"
        )
    out.append("")

    out.append("## 殘留分析：漏抓實體清單（combined 設定，依 type 分組）")
    out.append("")
    if not residuals:
        out.append("無殘留：combined 設定在本測試集上 recall 100%。")
    else:
        out.append(f"共 {len(residuals)} 個實體漏抓，佔全部實體 {len(residuals) / total_entities:.1%}。")
        out.append("")
        out.append("**依寫法分布**（哪一種寫法最容易漏）")
        out.append("")
        out.append("| 寫法 | 漏抓數 |")
        out.append("|---|---|")
        for key, label in SURFACE_LABELS.items():
            n = residual_by_surface.get(key, 0)
            if n:
                out.append(f"| {label}（{key}） | {n} |")
        out.append("")
        for etype in ALL_TYPES:
            items = residual_by_type.get(etype.value, [])
            if not items:
                continue
            out.append(f"### {etype.value}（漏抓 {len(items)} 筆）")
            out.append("")
            out.append("| 文件 | 原文 | 寫法 | entity_group |")
            out.append("|---|---|---|---|")
            for it in items:
                out.append(
                    f"| {it['doc_id']} | `{it['text']}` | "
                    f"{SURFACE_LABELS.get(it['surface'], it['surface'])} | {it['entity_group']} |"
                )
            out.append("")

    out.append("## 未完全覆蓋的 entity_group（combined 設定，最貼近實際洩漏風險）")
    out.append("")
    if not uncovered_groups:
        out.append("無：所有 entity_group 都被完全覆蓋（該人／該公司的所有指稱都有被抓到）。")
    else:
        out.append(
            f"共 {len(uncovered_groups)} 個 group 未完全覆蓋"
            f"（{len(uncovered_groups)}/{total_groups} = "
            f"{len(uncovered_groups) / total_groups:.1%}）：只要其中一種寫法沒被蓋住，"
            "這個人／公司在假名化後的文件裡仍可能被指認出來。"
        )
        out.append("")
        out.append("| 文件 | entity_group | 組內所有指稱（✓=命中／✗=漏抓） |")
        out.append("|---|---|---|")
        for ug in uncovered_groups:
            mention_str = "、".join(
                f"{'✓' if m['hit'] else '✗'}「{m['text']}」({SURFACE_LABELS.get(m['surface'], m['surface'])})"
                for m in ug["mentions"]
            )
            out.append(f"| {ug['doc_id']} | {ug['entity_group']} | {mention_str} |")
        out.append("")

    out.append("## 假陽性清單（combined 設定）")
    out.append("")
    out.append(
        "被標成敏感、但標準答案裡沒有的字串。這些不影響安全性（多蓋幾個字而已），"
        "但會變成第四道防線多看幾眼的雜訊，所以要逐筆看得到：如果都是泛稱部門名這類"
        "無害誤判就算了，如果同一個字串到處誤配，那是規則設計壞掉。"
    )
    out.append("")
    if not false_positives:
        out.append("（無）")
    else:
        counts: dict[str, int] = defaultdict(int)
        for fp in false_positives:
            counts[fp["text"]] += 1
        out.append(f"共 {len(false_positives)} 筆，去重後 {len(counts)} 個不同字串。")
        out.append("")
        out.append("| 字串 | 次數 | 類型 | 來源 | 出現文件 |")
        out.append("|---|---|---|---|---|")
        seen: dict[str, dict] = {}
        for fp in false_positives:
            seen.setdefault(fp["text"], {"type": fp["type"], "detector": fp["detector"], "docs": []})
            seen[fp["text"]]["docs"].append(fp["doc_id"])
        for text, info in sorted(seen.items(), key=lambda kv: -counts[kv[0]]):
            docs_str = "、".join(sorted(set(info["docs"])))
            out.append(
                f"| {text} | {counts[text]} | {info['type']} | {info['detector']} | {docs_str} |"
            )
    out.append("")

    out.append("## 執行資訊")
    out.append("")
    out.append(
        f"GLiNER 就緒：{ner_ready}　三種設定合計耗時 {elapsed:.1f} 秒"
        f"（{len(docs)} 份文件 × 3 種設定）"
    )
    out.append("")

    RESULTS.write_text("\n".join(out), encoding="utf-8")
    print(f"寫入 {RESULTS.relative_to(ROOT)}")

    combined_total = total_of(setting_stats["combined"])
    p, r, f = prf(combined_total["tp"], combined_total["fp"], combined_total["fn"])
    flags = setting_group_flags["combined"]
    group_rate = sum(flags) / len(flags) if flags else 0.0
    print(f"combined：實體 recall={r:.3f} precision={p:.3f} F1={f:.3f}")
    print(f"combined：entity_group 完全覆蓋率={group_rate:.1%}（{sum(flags)}/{len(flags)}）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
