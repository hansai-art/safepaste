"""聯集 NER 引擎：合併規則、授權宣告、單一引擎失敗時的容錯。"""

from __future__ import annotations

import pytest

from safepaste.detect.ner.base import DictionaryNerEngine
from safepaste.detect.ner.composite import CompositeNerEngine
from safepaste.pipeline.models import Detection, DetectionSource, EntityType, Span


def _fake(engine_id: str, *, license: str = "MIT", size: int = 10, available: bool = True):
    class _Fake:
        def __init__(self) -> None:
            self.engine_id = engine_id
            self.display_name = engine_id.upper()
            self.license = license
            self.download_size_mb = size
            self.installed_with: list[float] = []

        def is_available(self) -> bool:
            return available

        def ensure_installed(self, progress_cb=None) -> None:
            if progress_cb:
                progress_cb(0.5, f"{engine_id} 下載中")

        def predict(self, block_id: str, text: str) -> list[Detection]:
            return []

    return _Fake()


def _det(start: int, end: int, text: str, etype=EntityType.ORG, score=0.9) -> Detection:
    return Detection(
        block_id="b1",
        span=Span(start=start, end=end, text=text),
        entity_type=etype,
        score=score,
        source=DetectionSource.NER,
        detector_name="fake",
    )


class TestUnion:
    def test_merges_both_engines(self):
        """兩個引擎各抓到不同實體，聯集要兩個都留下。"""
        a = DictionaryNerEngine({"王小明": EntityType.PERSON})
        b = DictionaryNerEngine({"宏發精密": EntityType.ORG})
        engine = CompositeNerEngine([a, b])

        out = engine.predict("b1", "王小明任職於宏發精密")

        assert {d.span.text for d in out} == {"王小明", "宏發精密"}

    def test_longer_span_wins_on_overlap(self):
        """重疊時取蓋得比較多的那個：遮蔽任務要往多蓋的方向倒。"""

        class _Short:
            engine_id, display_name, license, download_size_mb = "s", "S", "MIT", 0

            def is_available(self):
                return True

            def ensure_installed(self, progress_cb=None):
                return None

            def predict(self, block_id, text):
                return [_det(0, 4, "宏發精密")]

        class _Long:
            engine_id, display_name, license, download_size_mb = "l", "L", "MIT", 0

            def is_available(self):
                return True

            def ensure_installed(self, progress_cb=None):
                return None

            def predict(self, block_id, text):
                return [_det(0, 12, "宏發精密股份有限公司")]

        out = CompositeNerEngine([_Short(), _Long()]).predict("b1", "宏發精密股份有限公司")

        assert len(out) == 1
        assert out[0].span.end == 12

    def test_result_is_sorted(self):
        a = DictionaryNerEngine({"乙公司": EntityType.ORG})
        b = DictionaryNerEngine({"甲公司": EntityType.ORG})
        out = CompositeNerEngine([a, b]).predict("b1", "甲公司與乙公司")
        assert [d.span.start for d in out] == sorted(d.span.start for d in out)


class TestDeclaredMetadata:
    def test_license_takes_most_restrictive(self):
        """對外宣告的授權必須是使用者實際受拘束的那個，不能報喜不報憂。"""
        engine = CompositeNerEngine([_fake("gliner", license="Apache-2.0"), _fake("ckip", license="GPL-3.0")])
        assert engine.license == "GPL-3.0"

    def test_license_unknown_ranks_most_restrictive(self):
        engine = CompositeNerEngine([_fake("a", license="MIT"), _fake("b", license="某未知授權")])
        assert engine.license == "某未知授權"

    def test_size_is_sum(self):
        engine = CompositeNerEngine([_fake("a", size=553), _fake("b", size=401)])
        assert engine.download_size_mb == 954

    def test_display_name_lists_members(self):
        engine = CompositeNerEngine([_fake("a"), _fake("b")])
        assert engine.display_name == "A + B（聯集）"

    def test_rejects_empty(self):
        with pytest.raises(ValueError):
            CompositeNerEngine([])


class TestAvailability:
    def test_available_if_any_member_is(self):
        engine = CompositeNerEngine([_fake("a", available=False), _fake("b", available=True)])
        assert engine.is_available() is True

    def test_unavailable_only_when_all_are(self):
        engine = CompositeNerEngine([_fake("a", available=False), _fake("b", available=False)])
        assert engine.is_available() is False

    def test_skips_unavailable_member(self):
        class _Unavailable:
            engine_id, display_name, license, download_size_mb = "u", "U", "MIT", 0

            def is_available(self):
                return False

            def ensure_installed(self, progress_cb=None):
                return None

            def predict(self, block_id, text):
                raise AssertionError("不可用的引擎不該被呼叫")

        good = DictionaryNerEngine({"王小明": EntityType.PERSON})
        out = CompositeNerEngine([_Unavailable(), good]).predict("b1", "王小明")
        assert len(out) == 1

    def test_ensure_installed_scales_progress(self):
        seen: list[float] = []
        engine = CompositeNerEngine([_fake("a"), _fake("b")])
        engine.ensure_installed(lambda frac, msg: seen.append(frac))
        # 兩個引擎各回報 0.5，換算成整體應是 0.25 與 0.75
        assert seen == [0.25, 0.75]


class TestFaultTolerance:
    def _boom(self):
        class _Boom:
            engine_id, display_name, license, download_size_mb = "boom", "BOOM", "MIT", 0

            def is_available(self):
                return True

            def ensure_installed(self, progress_cb=None):
                return None

            def predict(self, block_id, text):
                raise RuntimeError("模型爆了")

        return _Boom()

    def test_one_engine_failing_does_not_lose_the_other(self, caplog):
        """一個引擎爆掉不能讓整份文件變零偵測 — 那是無聲降級成什麼都沒遮。"""
        good = DictionaryNerEngine({"王小明": EntityType.PERSON})
        engine = CompositeNerEngine([self._boom(), good])

        out = engine.predict("b1", "王小明任職")

        assert [d.span.text for d in out] == ["王小明"]
        assert "boom" in caplog.text

    def test_all_engines_failing_raises(self):
        """全部失敗就必須拋錯，不能回空清單假裝這份文件很乾淨。"""
        engine = CompositeNerEngine([self._boom(), self._boom()])
        with pytest.raises(RuntimeError, match="模型爆了"):
            engine.predict("b1", "王小明任職")

    def test_all_unavailable_returns_empty_without_raising(self):
        """沒有引擎跑過也沒有錯誤可報時回空清單；上層由 is_available() 擋。"""
        engine = CompositeNerEngine([_fake("a", available=False)])
        assert engine.predict("b1", "王小明") == []
