"""文件內變體擴展：把 name_variant_candidates() 產生的候選過濾後寫回 store。

第二道防線（sweep/residual.py::enforce）只回掃 canonical + 既有 variants；
中文簡稱（「林經理」「佳穎」之類）若沒先被寫成 variant，回掃也接不住。這裡在
MAP 階段結束、REPLACE/SWEEP 開始前跑一次：對每個 active entry 產生候選，
套用安全過濾，過關的才用 store.add_variant() 寫入。
"""

from __future__ import annotations

from collections import defaultdict

from safepaste.mapping.store import MappingStore
from safepaste.mapping.variants import name_variant_candidates, normalize
from safepaste.pipeline.models import TextBlock


def expand_variants_in_document(
    store: MappingStore, blocks: list[TextBlock]
) -> list[str]:
    """回傳實際加進去的變體字串清單（供 log / 測試用）。

    安全過濾（依序，每條都對應一組測試）：
    1. 候選長度 >= 2
    2. 候選必須確實出現在文件全文裡（blocks 接起來比對）
    3. 候選不得等於任何 active entry 的 canonical
    4. 候選不得等於該 entry 自己已有的 variant（去重）
    5. 碰撞：同一候選由兩個以上不同 entity 產生 -> 對全部相關 entity 都丟棄
    6. 候選不得是另一個 active entry canonical 的子字串
    """
    full_text = "".join(block.text for block in blocks)
    entries = store.active_entries()
    canonical_norms = {normalize(entry.canonical) for entry in entries}

    # 過濾 1-4：逐 entry 獨立套用
    stage1: dict[str, list[str]] = {}
    for entry in entries:
        own_variant_norms = {normalize(v) for v in entry.variants}
        survivors: list[str] = []
        seen_norms: set[str] = set()
        for cand in name_variant_candidates(entry.canonical, entry.entity_type):
            if len(cand) < 2:  # 過濾 1
                continue
            if cand not in full_text:  # 過濾 2
                continue
            norm_cand = normalize(cand)
            if norm_cand in canonical_norms:  # 過濾 3
                continue
            if norm_cand in own_variant_norms:  # 過濾 4
                continue
            if norm_cand in seen_norms:  # 同一 entry 內部去重
                continue
            seen_norms.add(norm_cand)
            survivors.append(cand)
        stage1[entry.entity_id] = survivors

    # 過濾 5：碰撞 — 同一候選（正規化後）由 >=2 個不同 entity 產生 -> 全部丟棄
    owners: dict[str, set[str]] = defaultdict(set)
    for entity_id, cands in stage1.items():
        for cand in cands:
            owners[normalize(cand)].add(entity_id)
    collided = {norm for norm, ids in owners.items() if len(ids) > 1}

    stage2: dict[str, list[str]] = {
        entity_id: [c for c in cands if normalize(c) not in collided]
        for entity_id, cands in stage1.items()
    }

    # 過濾 6：不得是另一個 active entry canonical 的子字串
    added: list[str] = []
    for entry in entries:
        other_canonicals = [
            other.canonical for other in entries if other.entity_id != entry.entity_id
        ]
        for cand in stage2.get(entry.entity_id, []):
            if any(cand in other for other in other_canonicals):
                continue
            try:
                store.add_variant(entry.entity_id, cand)
            except ValueError:
                # 防禦性網：極少數情況下候選會撞到「別的 entity 這輪沒重新產生、
                # 但先前已存在」的 variant（store.add_variant 本身的衝突檢查）。
                # 靜默跳過，不讓整條 pipeline 因為變體擴展失敗。
                continue
            added.append(cand)
    return added
