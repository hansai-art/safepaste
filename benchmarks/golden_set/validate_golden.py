#!/usr/bin/env python3
"""Validate benchmarks/golden_set/zh_tw_golden.jsonl.

Checks per record:
  1. line parses as JSON with required keys (id, text, entities)
  2. offsets legal, text[start:end] non-empty and not whitespace-only
  3. entities do not overlap
  4. type is one of PERSON / ORG / LOCATION
  5. id unique
  6. text length within 15-80 chars
  7. category-specific sanity: no_entity has 0 entities, multi_entity has >= 3

Prints a stats table (sentence count, per-type entity counts, category
distribution vs target) and an error list. Exits 0 only if fully clean.

Usage: python3 benchmarks/golden_set/validate_golden.py
"""
import json
import sys
from collections import Counter
from pathlib import Path

GOLDEN = Path(__file__).parent / "zh_tw_golden.jsonl"

VALID_TYPES = {"PERSON", "ORG", "LOCATION"}

# category -> (label, target sentence count)
TARGETS = {
    "org_full":             ("公司全名（含股份有限公司）", 20),
    "org_abbrev":           ("公司簡稱",                 15),
    "org_full_plus_abbrev": ("全名+簡稱同句",            5),
    "person_3char":         ("三字人名",                 15),
    "person_2char":         ("二字人名",                 5),
    "person_title_surname": ("職稱+姓",                  10),
    "person_eng_mix":       ("英文名+中文姓",            5),
    "org_mixed_lang":       ("中英混排公司",             8),
    "location":             ("台灣地名/園區",            10),
    "multi_entity":         ("多實體句（3+）",           10),
    "no_entity":            ("無實體句",                 10),
    "boundary_trap":        ("邊界陷阱",                 7),
}

MIN_LEN, MAX_LEN = 15, 80


def main():
    errors = []
    records = []
    seen_ids = set()

    if not GOLDEN.exists():
        print(f"ERROR: {GOLDEN} not found")
        return 1

    with GOLDEN.open(encoding="utf-8") as f:
        for lineno, line in enumerate(f, start=1):
            line = line.strip()
            if not line:
                continue
            # (1) JSON parse
            try:
                rec = json.loads(line)
            except json.JSONDecodeError as e:
                errors.append(f"line {lineno}: JSON parse error: {e}")
                continue

            rid = rec.get("id")
            text = rec.get("text")
            entities = rec.get("entities")
            if not isinstance(rid, str) or not rid:
                errors.append(f"line {lineno}: missing/invalid id")
                continue
            if not isinstance(text, str) or not isinstance(entities, list):
                errors.append(f"line {lineno} ({rid}): missing/invalid text or entities")
                continue

            # (5) id unique
            if rid in seen_ids:
                errors.append(f"line {lineno}: duplicate id {rid}")
            seen_ids.add(rid)

            # (6) sentence length
            if not (MIN_LEN <= len(text) <= MAX_LEN):
                errors.append(f"{rid}: text length {len(text)} outside {MIN_LEN}-{MAX_LEN}")

            spans = []
            for i, ent in enumerate(entities):
                if not isinstance(ent, dict):
                    errors.append(f"{rid}: entity[{i}] is not an object")
                    continue
                start, end, etype = ent.get("start"), ent.get("end"), ent.get("type")
                # (4) type
                if etype not in VALID_TYPES:
                    errors.append(f"{rid}: entity[{i}] invalid type {etype!r}")
                # (2) offsets
                if not (isinstance(start, int) and isinstance(end, int)):
                    errors.append(f"{rid}: entity[{i}] non-integer offsets")
                    continue
                if not (0 <= start < end <= len(text)):
                    errors.append(
                        f"{rid}: entity[{i}] illegal offsets ({start},{end}) len={len(text)}")
                    continue
                surface = text[start:end]
                if not surface.strip():
                    errors.append(f"{rid}: entity[{i}] span is empty/whitespace")
                if surface != surface.strip():
                    errors.append(
                        f"{rid}: entity[{i}] span has leading/trailing whitespace: {surface!r}")
                spans.append((start, end, etype, i))

            # (3) overlap
            spans.sort()
            for (s1, e1, _, i1), (s2, e2, _, i2) in zip(spans, spans[1:]):
                if s2 < e1:
                    errors.append(
                        f"{rid}: entity[{i1}] ({s1},{e1}) overlaps entity[{i2}] ({s2},{e2})")

            # (7) category sanity
            cat = rec.get("category")
            if cat is not None and cat not in TARGETS:
                errors.append(f"{rid}: unknown category {cat!r}")
            if cat == "no_entity" and entities:
                errors.append(f"{rid}: no_entity sentence has {len(entities)} entities")
            if cat == "multi_entity" and len(entities) < 3:
                errors.append(f"{rid}: multi_entity sentence has only {len(entities)} entities")

            records.append(rec)

    # ---- stats ----
    type_counts = Counter()
    cat_counts = Counter()
    for rec in records:
        cat_counts[rec.get("category", "(none)")] += 1
        for ent in rec.get("entities", []):
            if isinstance(ent, dict) and ent.get("type") in VALID_TYPES:
                type_counts[ent["type"]] += 1

    total_entities = sum(type_counts.values())
    print("=" * 60)
    print(f"句數: {len(records)}    實體總數: {total_entities}")
    for t in ("PERSON", "ORG", "LOCATION"):
        print(f"  {t:<9} {type_counts[t]}")
    print("-" * 60)
    print(f"{'分類':<28}{'實際':>6}{'目標':>6}  狀態")
    for cat, (label, target) in TARGETS.items():
        actual = cat_counts.get(cat, 0)
        mark = "OK" if actual == target else "MISMATCH"
        if actual != target:
            errors.append(f"category {cat}: {actual} sentences, target {target}")
        print(f"{label:<28}{actual:>6}{target:>6}  {mark}")
    unknown_cats = set(cat_counts) - set(TARGETS) - {"(none)"}
    if "(none)" in cat_counts:
        errors.append(f"{cat_counts['(none)']} records missing category field")
    for c in unknown_cats:
        pass  # already reported per-record
    print("=" * 60)

    if errors:
        print(f"\nFAIL: {len(errors)} error(s)")
        for e in errors:
            print(f"  - {e}")
        return 1
    print("\nPASS: all checks green")
    return 0


if __name__ == "__main__":
    sys.exit(main())
