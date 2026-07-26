"""長文切塊與偏移還原測試。"""

import pytest

from safepaste.detect.chunking import chunk_text, merge_chunk_detections
from safepaste.pipeline.models import Detection, DetectionSource, EntityType, Span


class TestChunkText:
    def test_short_text_single_chunk(self):
        assert chunk_text("短文。", 100, 10) == [(0, "短文。")]

    def test_boundary_aligned_to_sentence(self):
        text = "這是第一句。" * 30  # 180 字
        chunks = chunk_text(text, 50, 10)
        assert len(chunks) > 1
        for _, chunk in chunks[:-1]:
            assert chunk.endswith("。")

    def test_boundary_aligned_to_newline(self):
        text = ("第一行資料\n" * 40).rstrip("\n")
        chunks = chunk_text(text, 50, 10)
        assert len(chunks) > 1
        for _, chunk in chunks[:-1]:
            assert chunk.endswith("\n")

    def test_hard_cut_without_boundary(self):
        text = "a" * 120
        chunks = chunk_text(text, 50, 10)
        assert [offset for offset, _ in chunks] == [0, 40, 80]
        assert all(len(chunk) <= 50 for _, chunk in chunks)

    def test_offsets_map_back_to_original(self):
        text = "甲乙丙。" * 40
        chunks = chunk_text(text, 37, 8)
        for offset, chunk in chunks:
            assert text[offset : offset + len(chunk)] == chunk
        # 覆蓋到結尾且相鄰 chunk 連續（不留空洞）
        assert chunks[0][0] == 0
        assert chunks[-1][0] + len(chunks[-1][1]) == len(text)
        for (prev_off, prev_chunk), (next_off, _) in zip(chunks, chunks[1:], strict=False):
            assert next_off <= prev_off + len(prev_chunk)

    def test_invalid_args(self):
        with pytest.raises(ValueError):
            chunk_text("abc", 0, 0)
        with pytest.raises(ValueError):
            chunk_text("abc", 10, 10)


def _det(start: int, end: int, text: str, score: float = 0.9) -> Detection:
    return Detection(
        block_id="b0",
        span=Span(start=start, end=end, text=text),
        entity_type=EntityType.PERSON,
        score=score,
        source=DetectionSource.NER,
        detector_name="dict",
    )


class TestMergeChunkDetections:
    def test_offsets_mapped_to_global(self):
        full_text = "x" * 45 + "王測明" + "y" * 20
        merged = merge_chunk_detections([(0, [_det(45, 48, "王測明")])])
        assert len(merged) == 1
        span = merged[0].span
        assert (span.start, span.end) == (45, 48)
        assert full_text[span.start : span.end] == "王測明"

    def test_overlap_region_deduped(self):
        # 同一實體在兩個 chunk 的重疊區各命中一次 → 映回全文後 span 相同 → 去重
        chunk1 = (0, [_det(45, 48, "王測明", score=0.9)])
        chunk2 = (40, [_det(5, 8, "王測明", score=0.95)])
        merged = merge_chunk_detections([chunk1, chunk2])
        assert len(merged) == 1
        assert (merged[0].span.start, merged[0].span.end) == (45, 48)
        assert merged[0].score == 0.95  # 保留高分那筆

    def test_distinct_hits_kept(self):
        merged = merge_chunk_detections(
            [(0, [_det(0, 3, "王測明")]), (40, [_det(10, 13, "林測芳")])]
        )
        assert [(d.span.start, d.span.end) for d in merged] == [(0, 3), (50, 53)]
