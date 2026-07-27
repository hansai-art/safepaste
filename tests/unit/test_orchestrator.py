"""Orchestrator 測試：全 mock 走到 AWAIT_HUMAN、降級 flag、sweep 失敗 → ERROR。"""

import asyncio

from safepaste.detect.ner.base import DictionaryNerEngine
from safepaste.detect.registry import build_default_detectors
from safepaste.ingest.base import ParsedDocument
from safepaste.llm.schemas import ReviewReport
from safepaste.mapping.store import MappingStore
from safepaste.pipeline.models import (
    DetectionSource,
    EntityType,
    Stage,
    StageEvent,
    TextBlock,
)
from safepaste.pipeline.orchestrator import Orchestrator
from safepaste.pipeline.progress import ProgressBus


class FakeLlm:
    def __init__(self):
        self.calls = []

    def review(self, blocks, known_codes):
        self.calls.append((blocks, known_codes))
        return ReviewReport(model="fake", chunks=1, duration_s=0.0)


def make_doc(text: str) -> ParsedDocument:
    return ParsedDocument(
        doc_id="doc1",
        filename="test.txt",
        format="txt",
        can_roundtrip=True,
        blocks=[TextBlock(block_id="b0", text=text)],
    )


class TestFullPipeline:
    async def test_reaches_await_human(self, tmp_path):
        store = MappingStore(tmp_path / "proj" / "mapping.json")
        llm = FakeLlm()
        orch = Orchestrator(
            detectors=build_default_detectors(),
            ner_engine=DictionaryNerEngine({"王測明": EntityType.PERSON}),
            store=store,
            llm=llm,
        )
        doc = make_doc("王測明的統編是04595257，手機0912-345-678。")
        run, blocks, report = await orch.run(doc)

        assert run.stage == Stage.AWAIT_HUMAN
        assert run.error is None
        assert run.degraded_ner is False
        assert run.degraded_llm is False
        assert len(run.run_id) == 12

        text = blocks[0].text
        assert "王測明" not in text
        assert "04595257" not in text
        assert "0912-345-678" not in text
        assert "客戶A" in text
        assert "統編A" in text
        assert "手機A" in text

        assert report is not None
        assert report.model == "fake"
        assert sorted(llm.calls[0][1]) == sorted(e.code for e in store.active_entries())
        # MAP 階段已存檔
        assert (tmp_path / "proj" / "mapping.json").exists()

    async def test_stage_events_emitted_in_order(self, tmp_path):
        bus = ProgressBus()
        orch = Orchestrator(
            detectors=build_default_detectors(),
            ner_engine=DictionaryNerEngine({}),
            store=MappingStore(tmp_path / "proj" / "mapping.json"),
            llm=FakeLlm(),
            bus=bus,
        )
        await orch.run(make_doc("今天天氣很好。"))
        stages = [event.stage for event in bus.history]
        assert stages[0] == Stage.DETECT
        assert stages[-1] == Stage.AWAIT_HUMAN
        for stage in (Stage.MAP, Stage.REPLACE, Stage.SWEEP, Stage.LLM_REVIEW):
            assert stage in stages


class TestDegraded:
    async def test_no_ner_no_llm(self, tmp_path):
        orch = Orchestrator(
            detectors=build_default_detectors(),
            ner_engine=None,
            store=MappingStore(tmp_path / "proj" / "mapping.json"),
            llm=None,
        )
        run, _blocks, report = await orch.run(make_doc("今天天氣很好。"))
        assert run.stage == Stage.AWAIT_HUMAN
        assert run.degraded_ner is True
        assert run.degraded_llm is True
        assert report is None


    async def test_llm_failure_degrades_instead_of_failing_the_run(self, tmp_path):
        """第三道防線壞掉不能連累前兩道的成果。

        實測踩過：Ollama 在記憶體吃緊時逾時，整趟 run 直接 ERROR，
        使用者連已經替換好的文字都拿不到。它只加警示、不當閘門，壞了就降級。
        """

        class ExplodingLlm:
            def review(self, blocks, known_codes):
                raise RuntimeError("連不上 Ollama：timed out")

        store = MappingStore(tmp_path / "proj" / "mapping.json")
        orch = Orchestrator(
            detectors=build_default_detectors(),
            ner_engine=DictionaryNerEngine({"王測明": EntityType.PERSON}),
            store=store,
            llm=ExplodingLlm(),
        )
        run, blocks, report = await orch.run(make_doc("王測明的手機是0912-345-678。"))

        assert run.stage == Stage.AWAIT_HUMAN
        assert run.error is None
        assert run.degraded_llm is True
        assert report is None
        # 前兩道防線的成果必須完好保留
        assert "王測明" not in blocks[0].text
        assert "0912-345-678" not in blocks[0].text


class TestSweepSecondLine:
    async def test_missed_entity_is_caught_and_fixed(self, tmp_path):
        """entries 已有「林測芳」但偵測層漏抓：第二道防線補抓、替換、記錄，不讓流程失敗。

        跨文件情境（A 檔認得的公司名，B 檔 NER 漏抓）極常見，硬失敗會讓工具不可用。
        """
        store = MappingStore(tmp_path / "proj" / "mapping.json")
        entry = store.get_or_assign(
            "林測芳", EntityType.PERSON, DetectionSource.MANUAL, "doc0"
        )
        orch = Orchestrator(
            detectors=[],
            ner_engine=DictionaryNerEngine({}),
            store=store,
            llm=FakeLlm(),
        )
        run, blocks, report = await orch.run(make_doc("林測芳出席會議。"))
        assert run.stage == Stage.AWAIT_HUMAN
        assert run.error is None
        assert run.sweep_fixed == ["林測芳"]
        # 文本已被補抓替換，真名零殘留
        assert "林測芳" not in blocks[0].text
        assert entry.code in blocks[0].text
        assert report is not None

    async def test_enforce_second_pass_failure_errors(self, tmp_path, monkeypatch):
        """enforce 補抓後二掃仍髒 = 真失敗 → ERROR。"""
        from safepaste.sweep.residual import SweepError

        store = MappingStore(tmp_path / "proj" / "mapping.json")
        store.get_or_assign("林測芳", EntityType.PERSON, DetectionSource.MANUAL, "doc0")

        def always_dirty(text, entries, block_id=""):
            raise SweepError(f"enforce 替換後仍有殘留（block={block_id!r}）")

        monkeypatch.setattr("safepaste.pipeline.orchestrator.enforce", always_dirty)
        orch = Orchestrator(
            detectors=[], ner_engine=None, store=store, llm=None
        )
        run, _blocks, report = await orch.run(make_doc("林測芳出席會議。"))
        assert run.stage == Stage.ERROR
        assert run.error is not None
        assert run.finished_at is not None
        assert report is None


class TestVariantExpansionInPipeline:
    async def test_abbreviated_mention_caught_after_variant_expansion(self, tmp_path):
        """字典 NER 只認得「李佳穎」全名，文件裡「佳穎」的簡稱寫法沒被偵測層直接
        抓到；MAP 階段結束後的變體擴展會補上「佳穎」當 variant，第二道防線
        （sweep.residual.enforce）回掃時就會連簡稱一起替換掉。"""
        store = MappingStore(tmp_path / "proj" / "mapping.json")
        orch = Orchestrator(
            detectors=[],
            ner_engine=DictionaryNerEngine({"李佳穎": EntityType.PERSON}),
            store=store,
            llm=FakeLlm(),
        )
        doc = make_doc("李佳穎報告研發進度，會後佳穎向主管補充説明細節。")
        run, blocks, report = await orch.run(doc)

        assert run.stage == Stage.AWAIT_HUMAN
        assert run.error is None
        text = blocks[0].text
        assert "李佳穎" not in text
        assert "佳穎" not in text
        assert report is not None


class TestProgressBus:
    async def test_subscribe_receives_emitted_events(self):
        bus = ProgressBus()
        agen = bus.subscribe()
        task = asyncio.ensure_future(anext(agen))
        await asyncio.sleep(0)
        bus.emit(StageEvent(stage=Stage.DETECT, progress=0.5, message="測試"))
        event = await task
        assert event.stage == Stage.DETECT
        assert bus.history[-1].message == "測試"
        await agen.aclose()

    async def test_multiple_subscribers_each_get_events(self):
        bus = ProgressBus()
        gen1, gen2 = bus.subscribe(), bus.subscribe()
        task1 = asyncio.ensure_future(anext(gen1))
        task2 = asyncio.ensure_future(anext(gen2))
        await asyncio.sleep(0)
        bus.emit(StageEvent(stage=Stage.MAP))
        assert (await task1).stage == Stage.MAP
        assert (await task2).stage == Stage.MAP
        await gen1.aclose()
        await gen2.aclose()
