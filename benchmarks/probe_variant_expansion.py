#!/usr/bin/env python3
"""量測探針（唯讀）：中文簡稱變體自動擴展對困難測試集的救回效果。

**這是量測腳本，不是實作**。`src/safepaste/mapping/variants.py::auto_variants()`
目前明講「中文不自動產生簡稱（v1 由人工加）」，第二道防線
（`src/safepaste/sweep/residual.py::enforce`）因此接不住「林經理」「佳穎」這類
非全名寫法。本腳本不改動任何 `src/` 檔案，只在記憶體中模擬「如果 auto_variants
支援中文簡稱／職稱＋姓／暱稱／英文名拆解，第二道防線的殘留回掃能救回多少」。

流程：
    1. 對 `benchmarks/hard_set/hard_documents.jsonl` 的每份文件，重用
       `run_hard_benchmark.py` 既有的 `combined` 設定管線（regex + GLiNER +
       expand_org_spans + resolve_overlaps）拿到第一道防線偵測結果（= 現況）。
    2. 對每個 PERSON / ORG 偵測結果，依規格產生候選變體（姓+職稱、名、小/老+姓、
       拉丁字詞拆分；公司名去法律後綴 + 業別尾綴，逐層都算候選）。
    3. 套用五條安全過濾（長度 ≥2、必須出現在原文、不得等於任何已偵測 canonical、
       同文件內候選字串唯一、不得是另一實體 canonical 的子字串）。
    4. 通過過濾的候選字串，在原文中找出所有「不與現有偵測 span 重疊」的出現位置，
       視為第二道防線新補上的偵測，與第一道防線結果 `resolve_overlaps()` 合併。
    5. 用 `run_hard_benchmark.py` 既有的 `score_and_hits` / `group_coverage` /
       `prf` 對「現況」與「加上變體擴展」兩組評分並列比較；同時逐筆列出
       17 筆原始殘留裡誰被救回、誰救不回（附原因），以及變體擴展新引入的假陽性。

用法：
    uv run python benchmarks/probe_variant_expansion.py
"""

from __future__ import annotations

import importlib.util
import re
import time
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from safepaste.pipeline.models import Detection, DetectionSource, EntityType, Span

ROOT = Path(__file__).resolve().parent.parent
HARD_SET = ROOT / "benchmarks" / "hard_set" / "hard_documents.jsonl"

# ---- 重用 run_hard_benchmark.py 既有的管線組法與評分函式（唯讀 import，不修改該檔）----
_spec = importlib.util.spec_from_file_location(
    "run_hard_benchmark", ROOT / "benchmarks" / "run_hard_benchmark.py"
)
assert _spec is not None and _spec.loader is not None
_rhb = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_rhb)

# ==================== 假想演算法：候選變體產生規則 ====================

_LATIN_RE = re.compile(r"[A-Za-z]")

DOUBLE_SURNAMES = ["歐陽", "司馬", "上官", "諸葛"]

TITLES = [
    "經理", "副理", "協理", "總經理", "執行長", "董事長", "總監", "主任",
    "課長", "組長", "專員", "工程師", "顧問", "律師", "會計師", "醫師",
    "老師", "教授", "先生", "小姐", "女士", "總", "董",
]

LEGAL_SUFFIXES = [
    "股份有限公司", "有限責任公司", "有限公司", "企業社", "商行",
    "工作室", "事務所", "基金會", "股份公司", "協會",
]

SECTOR_SUFFIXES = [
    "營造", "科技", "資訊", "國際", "貿易", "實業", "企業", "精密",
    "工業", "電子", "生技", "投資", "開發", "建設", "顧問",
]


def _surname(name: str) -> str:
    for ds in DOUBLE_SURNAMES:
        if name.startswith(ds):
            return ds
    return name[:1]


def person_variant_candidates(canonical: str) -> list[tuple[str, str]]:
    """回傳 [(candidate, rule), ...]，不做長度/存在性過濾（過濾在呼叫端統一做）。"""
    out: list[tuple[str, str]] = []
    if _LATIN_RE.search(canonical):
        for token in canonical.split():
            if token:
                out.append((token, "latin_split"))
        return out
    if not (2 <= len(canonical) <= 4):
        return out
    surname = _surname(canonical)
    given = canonical[len(surname) :]
    for title in TITLES:
        out.append((surname + title, f"title_surname:{title}"))
    if len(given) >= 2:
        out.append((given, "given_name"))
    out.append(("小" + surname, "xiao_surname"))
    out.append(("老" + surname, "lao_surname"))
    return out


def org_variant_candidates(canonical: str) -> list[tuple[str, str]]:
    """公司名逐層去後綴，每一層中間結果都算候選（含 rule 標記去掉的後綴）。"""
    out: list[tuple[str, str]] = []
    current = canonical
    changed = True
    while changed:
        changed = False
        for suf in LEGAL_SUFFIXES:
            if current.endswith(suf) and len(current) > len(suf):
                current = current[: -len(suf)]
                out.append((current, f"legal_suffix:-{suf}"))
                changed = True
                break
    changed = True
    while changed:
        changed = False
        for suf in SECTOR_SUFFIXES:
            if current.endswith(suf) and len(current) > len(suf):
                current = current[: -len(suf)]
                out.append((current, f"sector_suffix:-{suf}"))
                changed = True
                break
    return out


def raw_candidates_for(det: Detection, text: str) -> list[tuple[str, str]]:
    surface = text[det.span.start : det.span.end]
    if det.entity_type == EntityType.PERSON:
        return person_variant_candidates(surface)
    if det.entity_type == EntityType.ORG:
        return org_variant_candidates(surface)
    return []


# ==================== 五條安全過濾 + 佔位產生 ====================


@dataclass
class CandidateRecord:
    entity_idx: int
    source_canonical: str
    entity_type: str
    candidate: str
    rule: str
    status: str  # accepted / rejected_len / rejected_not_in_text / rejected_equals_canonical
    # / rejected_collision / rejected_substr_of_other
    new_spans: list[tuple[int, int]] = field(default_factory=list)  # 通過重疊過濾、真正新增的位置


def find_all(text: str, sub: str) -> list[tuple[int, int]]:
    spans = []
    start = 0
    while True:
        idx = text.find(sub, start)
        if idx == -1:
            break
        spans.append((idx, idx + len(sub)))
        start = idx + 1
    return spans


def _span_overlaps(a: tuple[int, int], b_start: int, b_end: int) -> bool:
    return a[0] < b_end and b_start < a[1]


def expand_with_variants(
    doc_id: str, text: str, baseline_preds: list[Detection]
) -> tuple[list[Detection], list[CandidateRecord]]:
    """對第一道防線結果做變體擴展模擬。回傳 (新增偵測, 全部候選的稽核紀錄)。"""
    detected_texts = [text[d.span.start : d.span.end] for d in baseline_preds]

    raw: dict[int, list[tuple[str, str]]] = {}
    for i, det in enumerate(baseline_preds):
        seen: dict[str, str] = {}
        for cand, rule in raw_candidates_for(det, text):
            seen.setdefault(cand, rule)
        raw[i] = list(seen.items())

    records: list[CandidateRecord] = []

    # 過濾 1-3：長度 >=2 / 出現在原文 / 不等於任何已偵測 canonical
    stage1: dict[int, list[tuple[str, str]]] = defaultdict(list)
    for i, cands in raw.items():
        det = baseline_preds[i]
        src = detected_texts[i]
        for cand, rule in cands:
            if len(cand) < 2:
                records.append(
                    CandidateRecord(i, src, det.entity_type.value, cand, rule, "rejected_len")
                )
                continue
            if cand not in text:
                records.append(
                    CandidateRecord(
                        i, src, det.entity_type.value, cand, rule, "rejected_not_in_text"
                    )
                )
                continue
            if cand in detected_texts:
                records.append(
                    CandidateRecord(
                        i, src, det.entity_type.value, cand, rule, "rejected_equals_canonical"
                    )
                )
                continue
            stage1[i].append((cand, rule))

    # 過濾 4：同文件唯一性 — 兩個以上不同實體產生同一候選字串 → 全部丟棄
    owners: dict[str, set[int]] = defaultdict(set)
    for i, cands in stage1.items():
        for cand, _rule in cands:
            owners[cand].add(i)
    collided = {c for c, o in owners.items() if len(o) > 1}

    stage2: dict[int, list[tuple[str, str]]] = defaultdict(list)
    for i, cands in stage1.items():
        det = baseline_preds[i]
        src = detected_texts[i]
        for cand, rule in cands:
            if cand in collided:
                records.append(
                    CandidateRecord(i, src, det.entity_type.value, cand, rule, "rejected_collision")
                )
                continue
            stage2[i].append((cand, rule))

    # 過濾 5：不得是另一個已偵測實體 canonical 的子字串（排除自己）
    final: dict[int, list[tuple[str, str]]] = defaultdict(list)
    for i, cands in stage2.items():
        det = baseline_preds[i]
        src = detected_texts[i]
        for cand, rule in cands:
            is_substr_of_other = any(
                j != i and cand in other for j, other in enumerate(detected_texts)
            )
            if is_substr_of_other:
                records.append(
                    CandidateRecord(
                        i, src, det.entity_type.value, cand, rule, "rejected_substr_of_other"
                    )
                )
                continue
            final[i].append((cand, rule))

    # 找出現位置，剔除與現有偵測（任何 type）重疊者，其餘視為新增偵測
    new_dets: list[Detection] = []
    for i, cands in final.items():
        det = baseline_preds[i]
        src = detected_texts[i]
        for cand, rule in cands:
            rec = CandidateRecord(i, src, det.entity_type.value, cand, rule, "accepted")
            for s, e in find_all(text, cand):
                overlaps_baseline = any(
                    _span_overlaps((s, e), d.span.start, d.span.end) for d in baseline_preds
                )
                if overlaps_baseline:
                    continue
                rec.new_spans.append((s, e))
                new_dets.append(
                    Detection(
                        block_id=doc_id,
                        span=Span(start=s, end=e, text=text[s:e]),
                        entity_type=det.entity_type,
                        score=1.0,
                        source=DetectionSource.SWEEP,
                        detector_name="variant_probe",
                    )
                )
            records.append(rec)

    return new_dets, records


# ==================== 供報告用：預測層級的命中細節（鏡射 score_and_hits 演算法）====================


def score_with_pred_detail(
    gold: list[dict], preds: list[Detection]
) -> list[tuple[Detection, int | None]]:
    """與 run_hard_benchmark.score_and_hits 相同的貪婪比對演算法，但額外回傳每筆
    prediction 對應到哪個 gold index（None = 沒命中 / FP）。只用於本探針的報告，
    正式指標一律用 _rhb.score_and_hits。"""
    used: set[int] = set()
    detail: list[tuple[Detection, int | None]] = []
    for det in preds:
        etype = det.entity_type.value
        hit_idx = None
        for i, g in enumerate(gold):
            if i in used or g["type"] != etype:
                continue
            if det.span.start < g["end"] and g["start"] < det.span.end:
                hit_idx = i
                break
        if hit_idx is not None:
            used.add(hit_idx)
        detail.append((det, hit_idx))
    return detail


SURFACE_LABELS = _rhb.SURFACE_LABELS


def main() -> int:
    docs = _rhb.load_docs()
    detectors = _rhb.build_default_detectors()
    ner_engine = _rhb.GlinerOnnxEngine()
    ner_ready = ner_engine.is_available()
    if not ner_ready:
        print("警告：GLiNER 模型未就緒，量測結果不具參考價值")

    baseline_stats: dict[str, dict[str, int]] = defaultdict(lambda: {"tp": 0, "fp": 0, "fn": 0})
    variant_stats: dict[str, dict[str, int]] = defaultdict(lambda: {"tp": 0, "fp": 0, "fn": 0})
    baseline_group_flags: list[bool] = []
    variant_group_flags: list[bool] = []

    total_entities = sum(len(d["entities"]) for d in docs)
    total_groups = sum(len({e["entity_group"] for e in d["entities"]}) for d in docs)

    rescued: list[dict] = []
    still_missing: list[dict] = []
    new_false_positives: list[dict] = []

    all_records: dict[str, list[CandidateRecord]] = {}

    start_t = time.monotonic()
    for doc in docs:
        doc_id, text, gold = doc["doc_id"], doc["text"], doc["entities"]

        baseline_preds = _rhb.run_pipeline(doc_id, text, detectors, ner_engine if ner_ready else None, "combined")
        base_stats, base_hits, _ = _rhb.score_and_hits(gold, baseline_preds)
        _rhb.merge_stats(baseline_stats, base_stats)
        base_cov = _rhb.group_coverage(gold, base_hits)
        baseline_group_flags.extend(base_cov.values())

        new_dets, records = expand_with_variants(doc_id, text, baseline_preds)
        all_records[doc_id] = records

        combined_preds = _rhb.resolve_overlaps(list(baseline_preds) + list(new_dets))
        var_stats, var_hits, _ = _rhb.score_and_hits(gold, combined_preds)
        _rhb.merge_stats(variant_stats, var_stats)
        var_cov = _rhb.group_coverage(gold, var_hits)
        variant_group_flags.extend(var_cov.values())

        # 逐筆對照 baseline 殘留：救回 / 救不回
        new_det_id_meta: dict[int, dict] = {}
        for rec in records:
            for s, e in rec.new_spans:
                new_det_id_meta[(s, e)] = {
                    "candidate": rec.candidate,
                    "rule": rec.rule,
                    "source_canonical": rec.source_canonical,
                }

        for i, g in enumerate(gold):
            if base_hits[i]:
                continue  # 這筆本來就有抓到，不是殘留
            entry = {
                "doc_id": doc_id,
                "type": g["type"],
                "surface": g["surface"],
                "text": text[g["start"] : g["end"]],
                "entity_group": g["entity_group"],
                "start": g["start"],
                "end": g["end"],
            }
            if var_hits[i]:
                # 找出是哪個新增偵測救回的
                matches = [
                    meta
                    for (s, e), meta in new_det_id_meta.items()
                    if s < g["end"] and g["start"] < e
                ]
                entry["rescued_by"] = matches
                rescued.append(entry)
            else:
                # 分析救不回的原因：是否同 group 有任何 baseline 偵測
                # （用來分辨「完全沒偵測到」vs「規則沒生出這個字串」）
                group_has_baseline_member = any(
                    other["entity_group"] == g["entity_group"]
                    and base_hits[j]
                    for j, other in enumerate(gold)
                )
                exact_text = entry["text"]
                same_doc_records_for_text = [r for r in records if r.candidate == exact_text]
                if not group_has_baseline_member:
                    reason = "entity_group 內所有成員都沒被第一道防線偵測到，沒有 canonical 可展開變體"
                elif same_doc_records_for_text:
                    reasons = sorted({r.status for r in same_doc_records_for_text})
                    reason = f"候選字串「{exact_text}」有被規則生出，但被過濾：{', '.join(reasons)}"
                elif exact_text in {
                    text[baseline_preds[j].span.start : baseline_preds[j].span.end]
                    for j in range(len(baseline_preds))
                }:
                    reason = "與同 group 已偵測到的全名字串完全相同（同一全名的第二次出現），不屬於「自動生成變體」範圍；若走完整 entity 解析合併成單一 MappingEntry，既有 canonical 掃描即可覆蓋，不需要 auto_variants"
                else:
                    reason = "目前規則（姓+職稱／名／小老+姓／拉丁拆分／公司後綴）沒有涵蓋這個寫法"
                entry["reason"] = reason
                still_missing.append(entry)

        # 新假陽性：combined_preds 裡源自 variant_probe 的偵測，在 score_with_pred_detail 下沒命中任何 gold
        detail = score_with_pred_detail(gold, combined_preds)
        for det, hit_idx in detail:
            if det.detector_name != "variant_probe":
                continue
            if hit_idx is not None:
                continue
            meta = new_det_id_meta.get((det.span.start, det.span.end), {})
            new_false_positives.append(
                {
                    "doc_id": doc_id,
                    "text": text[det.span.start : det.span.end],
                    "span": (det.span.start, det.span.end),
                    "entity_type": det.entity_type.value,
                    "candidate": meta.get("candidate", "?"),
                    "rule": meta.get("rule", "?"),
                    "source_canonical": meta.get("source_canonical", "?"),
                }
            )

    elapsed = time.monotonic() - start_t

    # ==================== 輸出 ====================
    print("=" * 78)
    print("量測探針：中文簡稱變體自動擴展 — 對困難測試集殘留的救回效果")
    print("=" * 78)
    print(f"GLiNER 就緒：{ner_ready}　耗時 {elapsed:.1f} 秒　({len(docs)} 份文件)")
    print()

    p0, r0, f0 = _rhb.prf(*(_rhb.total_of(baseline_stats)[k] for k in ("tp", "fp", "fn")))
    p1, r1, f1 = _rhb.prf(*(_rhb.total_of(variant_stats)[k] for k in ("tp", "fp", "fn")))
    g0 = sum(baseline_group_flags) / len(baseline_group_flags) if baseline_group_flags else 0.0
    g1 = sum(variant_group_flags) / len(variant_group_flags) if variant_group_flags else 0.0

    print("---- 對照表 ----")
    print(f"{'設定':<20}{'Precision':>10}{'Recall':>10}{'F1':>10}{'group 完全覆蓋率':>22}")
    print(
        f"{'現況（第一道防線）':<18}{p0:>10.3f}{r0:>10.3f}{f0:>10.3f}"
        f"{g0:>14.1%}（{sum(baseline_group_flags)}/{len(baseline_group_flags)}）"
    )
    print(
        f"{'加上變體擴展':<20}{p1:>10.3f}{r1:>10.3f}{f1:>10.3f}"
        f"{g1:>14.1%}（{sum(variant_group_flags)}/{len(variant_group_flags)}）"
    )
    print()
    total0 = _rhb.total_of(baseline_stats)
    total1 = _rhb.total_of(variant_stats)
    print(
        f"TP/FP/FN　現況: {total0['tp']}/{total0['fp']}/{total0['fn']}　"
        f"加上變體擴展: {total1['tp']}/{total1['fp']}/{total1['fn']}"
    )
    print(f"（原始殘留 = {total_entities - total0['tp']} 筆，共 {total_groups} 個 entity_group）")
    print()

    print("=" * 78)
    print(f"1) 救回清單（原本 17 筆殘留裡，{len(rescued)} 筆被變體擴展救回）")
    print("=" * 78)
    for r in rescued:
        by = r.get("rescued_by") or []
        by_str = "; ".join(
            f"candidate=「{m['candidate']}」rule={m['rule']} (source canonical=「{m['source_canonical']}」)"
            for m in by
        )
        print(
            f"[{r['doc_id']}] 「{r['text']}」({SURFACE_LABELS.get(r['surface'], r['surface'])}, "
            f"{r['entity_group']}) 救回 <- {by_str}"
        )
    print()

    print("=" * 78)
    print(f"2) 救不回清單（{len(still_missing)} 筆）")
    print("=" * 78)
    for r in still_missing:
        print(
            f"[{r['doc_id']}] 「{r['text']}」({SURFACE_LABELS.get(r['surface'], r['surface'])}, "
            f"{r['entity_group']})：{r['reason']}"
        )
    print()

    print("=" * 78)
    print(f"3) 變體擴展新引入的假陽性（{len(new_false_positives)} 筆）")
    print("=" * 78)
    if not new_false_positives:
        print("（無）")
    for fp in new_false_positives:
        print(
            f"[{fp['doc_id']}] 字串「{fp['text']}」span={fp['span']} type={fp['entity_type']} "
            f"<- candidate=「{fp['candidate']}」rule={fp['rule']} "
            f"source_canonical=「{fp['source_canonical']}」"
        )
    print()

    # 過濾統計（給判斷用：每條過濾規則實際擋下多少候選）
    filter_hits: dict[str, int] = defaultdict(int)
    total_raw_candidates = 0
    for records in all_records.values():
        for rec in records:
            total_raw_candidates += 1
            filter_hits[rec.status] += 1
    print("=" * 78)
    print("4) 候選變體產生 / 過濾統計（全部文件合計）")
    print("=" * 78)
    print(f"總共產生候選（含重複規則、去重後每實體每字串算一次）：{total_raw_candidates}")
    for status in (
        "accepted",
        "rejected_len",
        "rejected_not_in_text",
        "rejected_equals_canonical",
        "rejected_collision",
        "rejected_substr_of_other",
    ):
        print(f"  {status:<28} {filter_hits.get(status, 0)}")
    accepted_total = filter_hits.get("accepted", 0)
    new_span_total = sum(len(rec.new_spans) for recs in all_records.values() for rec in recs)
    print(f"通過五條過濾、且找到「非重疊」新出現位置的候選數：{accepted_total} 個候選字串 → {new_span_total} 個新 span")
    print()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
