"""偵測後處理：把邊界抓不準的實體 span 補齊。

只往「涵蓋更多」的方向調整，永遠不縮小 span：假名化多蓋幾個字無害，
少蓋一個字就是外洩。NER 對中文公司名的邊界常抓不準（抓到「宏發精密工業」
但漏掉「股份有限公司」，或反過來只抓到後綴），這一層把兩種情況都補上。
"""

from __future__ import annotations

import re

from safepaste.pipeline.models import Detection, EntityType, Span

# 公司名常見後綴，長的排前面（比對時先試最長）
ORG_SUFFIXES = [
    "股份有限公司",
    "有限責任公司",
    "有限公司",
    "企業社",
    "工作室",
    "事務所",
    "基金會",
    "合作社",
    "公司",
    "商行",
    "行號",
]

# 只由後綴組成的偵測結果（NER 只抓到「股份有限公司」）需要往左補公司主體
_LEADING_ORG_CHARS = re.compile(r"[一-鿿0-9A-Za-z&．・\-]+$")


def _extend_right(text: str, end: int) -> int:
    """span 右側緊接公司後綴時把後綴含進來。"""
    for suffix in ORG_SUFFIXES:
        if text.startswith(suffix, end):
            return end + len(suffix)
    return end


def _extend_left(text: str, start: int, end: int) -> int:
    """span 本身就是純後綴時，往左把公司主體含進來。"""
    if text[start:end] not in ORG_SUFFIXES:
        return start
    match = _LEADING_ORG_CHARS.search(text[:start])
    if not match:
        return start
    # 主體最多回溯 12 字（涵蓋「宏發精密工業」這類長度），避免吞掉整句
    body_start = max(match.start(), start - 12)
    return body_start


def expand_org_spans(detections: list[Detection], text_by_block: dict[str, str]) -> list[Detection]:
    """對 ORG 偵測補齊公司名邊界。回傳新 list，不改動輸入。"""
    result: list[Detection] = []
    for det in detections:
        if det.entity_type is not EntityType.ORG:
            result.append(det)
            continue
        text = text_by_block.get(det.block_id)
        if text is None:
            result.append(det)
            continue
        start, end = det.span.start, det.span.end
        new_end = _extend_right(text, end)
        new_start = _extend_left(text, start, new_end)
        if (new_start, new_end) == (start, end):
            result.append(det)
            continue
        result.append(
            det.model_copy(
                update={
                    "span": Span(
                        start=new_start, end=new_end, text=text[new_start:new_end]
                    )
                }
            )
        )
    return result
