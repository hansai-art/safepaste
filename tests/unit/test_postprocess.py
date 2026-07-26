"""ORG span 邊界補齊：只擴大不縮小。"""

from safepaste.detect.postprocess import expand_org_spans
from safepaste.pipeline.models import Detection, DetectionSource, EntityType, Span


def _det(text: str, start: int, end: int, etype=EntityType.ORG) -> Detection:
    return Detection(
        block_id="b0",
        span=Span(start=start, end=end, text=text[start:end]),
        entity_type=etype,
        score=0.7,
        source=DetectionSource.NER,
        detector_name="test",
    )


class TestExtendRight:
    def test_adds_company_suffix(self):
        text = "宏發精密工業股份有限公司的報價"
        out = expand_org_spans([_det(text, 0, 6)], {"b0": text})
        assert out[0].span.text == "宏發精密工業股份有限公司"

    def test_adds_short_suffix(self):
        text = "立詠科技公司來電"
        out = expand_org_spans([_det(text, 0, 4)], {"b0": text})
        assert out[0].span.text == "立詠科技公司"

    def test_no_suffix_unchanged(self):
        text = "宏發精密的報價"
        out = expand_org_spans([_det(text, 0, 4)], {"b0": text})
        assert out[0].span.text == "宏發精密"


class TestExtendLeft:
    def test_suffix_only_detection_grabs_body(self):
        text = "宏發精密工業股份有限公司"
        out = expand_org_spans([_det(text, 6, 12)], {"b0": text})
        assert out[0].span.text == "宏發精密工業股份有限公司"

    def test_body_capped_at_12_chars(self):
        text = "這份文件提到很多很多很多很多很多資訊的股份有限公司"
        det = _det(text, text.index("股份有限公司"), len(text))
        out = expand_org_spans([det], {"b0": text})
        assert len(out[0].span.text) <= 18
        assert out[0].span.text.endswith("股份有限公司")


class TestSafety:
    def test_non_org_untouched(self):
        text = "王小明公司"
        out = expand_org_spans([_det(text, 0, 3, EntityType.PERSON)], {"b0": text})
        assert out[0].span.text == "王小明"

    def test_never_shrinks(self):
        text = "宏發精密工業股份有限公司"
        original = _det(text, 0, 12)
        out = expand_org_spans([original], {"b0": text})
        assert out[0].span.start <= original.span.start
        assert out[0].span.end >= original.span.end

    def test_missing_block_text_is_passthrough(self):
        text = "立詠科技公司"
        out = expand_org_spans([_det(text, 0, 4)], {})
        assert out[0].span.text == "立詠科技"

    def test_span_text_stays_consistent(self):
        text = "宏發精密工業股份有限公司與立詠科技公司簽約"
        out = expand_org_spans([_det(text, 0, 6), _det(text, 13, 17)], {"b0": text})
        for det in out:
            assert det.span.text == text[det.span.start : det.span.end]
