"""管線協調器：DETECT → MAP → REPLACE → SWEEP → LLM_REVIEW → AWAIT_HUMAN。"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Protocol

from safepaste.detect.base import Detector, resolve_overlaps
from safepaste.detect.chunking import chunk_text, merge_chunk_detections
from safepaste.detect.ner.base import NerEngine
from safepaste.detect.postprocess import expand_org_spans
from safepaste.ingest.base import ParsedDocument
from safepaste.llm.schemas import ReviewReport
from safepaste.mapping.expand import expand_variants_in_document
from safepaste.mapping.store import MappingStore
from safepaste.pipeline.models import (
    Detection,
    PipelineRun,
    Stage,
    StageEvent,
    TextBlock,
)
from safepaste.pipeline.progress import ProgressBus
from safepaste.replace.plain import pseudonymize_blocks
from safepaste.replace.plan import build_replacement_plan
from safepaste.sweep.residual import SweepError, enforce

log = logging.getLogger(__name__)

_CHUNK_MAX = 512
_CHUNK_OVERLAP = 50


class LlmReviewer(Protocol):
    def review(self, blocks: list[TextBlock], known_codes: list[str]) -> ReviewReport: ...


class Orchestrator:
    def __init__(
        self,
        detectors: Sequence[Detector],
        ner_engine: NerEngine | None,
        store: MappingStore,
        llm: LlmReviewer | None,
        bus: ProgressBus | None = None,
    ) -> None:
        self.detectors = list(detectors)
        self.ner_engine = ner_engine
        self.store = store
        self.llm = llm
        self.bus = bus or ProgressBus()

    def _emit(self, stage: Stage, progress: float = 0.0, message: str = "") -> None:
        self.bus.emit(StageEvent(stage=stage, progress=progress, message=message))

    def _ner_detect(self, block: TextBlock) -> list[Detection]:
        engine = self.ner_engine
        if engine is None:
            return []
        if len(block.text) <= _CHUNK_MAX:
            return engine.predict(block.block_id, block.text)
        per_chunk = [
            (offset, engine.predict(block.block_id, chunk))
            for offset, chunk in chunk_text(block.text, _CHUNK_MAX, _CHUNK_OVERLAP)
        ]
        return merge_chunk_detections(per_chunk)

    async def run(
        self, doc: ParsedDocument
    ) -> tuple[PipelineRun, list[TextBlock], ReviewReport | None]:
        run = PipelineRun(
            run_id=uuid.uuid4().hex[:12],
            project_id=self.store.project_id,
            doc_id=doc.doc_id,
            stage=Stage.DETECT,
            started_at=datetime.now(UTC),
        )
        blocks: list[TextBlock] = list(doc.blocks)
        try:
            # DETECT：全部 detectors + NER（長文先 chunk）→ 重疊消解
            self._emit(Stage.DETECT, 0.0, "規則與 NER 偵測")
            detections: list[Detection] = []
            for block in doc.blocks:
                for detector in self.detectors:
                    detections.extend(detector.detect(block.block_id, block.text))
                detections.extend(self._ner_detect(block))
            if self.ner_engine is None:
                run.degraded_ner = True
            detections = expand_org_spans(
                detections, {b.block_id: b.text for b in doc.blocks}
            )
            detections = resolve_overlaps(detections)
            self._emit(Stage.DETECT, 1.0, f"偵測到 {len(detections)} 筆")

            # MAP：指派代碼
            run.stage = Stage.MAP
            self._emit(Stage.MAP, 0.0, "指派代碼")
            plan, entries = build_replacement_plan(detections, self.store, doc.doc_id)
            self.store.save()
            self._emit(Stage.MAP, 1.0, f"對照表涉及 {len(entries)} 筆")

            # 中文簡稱變體擴展：在 REPLACE/SWEEP 之前，對 active entries 補上
            # 「姓+職稱」「名」「小/老+姓」「公司去尾綴」等候選變體，讓第二道
            # 防線（sweep.residual.enforce）的回掃接得住非全名寫法。
            added_variants = expand_variants_in_document(self.store, doc.blocks)
            if added_variants:
                self.store.save()
            self._emit(Stage.MAP, 1.0, f"變體擴展新增 {len(added_variants)} 筆候選")

            # REPLACE：右到左套用
            run.stage = Stage.REPLACE
            self._emit(Stage.REPLACE, 0.0, "套用替換")
            blocks = pseudonymize_blocks(doc.blocks, plan)
            self._emit(Stage.REPLACE, 1.0, "替換完成")

            # SWEEP：每 block enforce。補抓到的殘留已就地替換（第二道防線的職責），
            # 記錄下來供 UI 警示；enforce 二掃仍髒才是真失敗（raise SweepError）。
            run.stage = Stage.SWEEP
            self._emit(Stage.SWEEP, 0.0, "回掃殘留")
            active = self.store.active_entries()
            swept: list[TextBlock] = []
            fixed: list[str] = []
            for block in blocks:
                new_text, hits = enforce(block.text, active, block_id=block.block_id)
                fixed.extend(hit.matched_variant for hit in hits)
                swept.append(TextBlock(block_id=block.block_id, text=new_text))
            blocks = swept
            run.sweep_fixed = sorted(set(fixed))
            if run.sweep_fixed:
                self._emit(Stage.SWEEP, 1.0, f"補抓 {len(run.sweep_fixed)} 處偵測漏網")
            else:
                self._emit(Stage.SWEEP, 1.0, "無殘留")
        except SweepError as exc:
            run.stage = Stage.ERROR
            run.error = str(exc)
            run.finished_at = datetime.now(UTC)
            self._emit(Stage.ERROR, 1.0, str(exc))
            return run, blocks, None

        # LLM_REVIEW：無本地 LLM 則降級跳過
        run.stage = Stage.LLM_REVIEW
        report: ReviewReport | None = None
        if self.llm is None:
            run.degraded_llm = True
            self._emit(Stage.LLM_REVIEW, 1.0, "略過（無本地 LLM）")
        else:
            self._emit(Stage.LLM_REVIEW, 0.0, "本地 LLM 複核")
            known_codes = [entry.code for entry in self.store.active_entries()]
            try:
                report = self.llm.review(blocks, known_codes)
            except Exception as exc:
                # 第三道防線只加警示、不當閘門，所以它壞掉不能讓整份文件分析失敗：
                # 前兩道防線已經替換完、回掃完，第四道防線（人）也還在。
                # 實測就踩到：Ollama 在記憶體吃緊時逾時，一個 timeout 讓整趟 run 直接 ERROR，
                # 使用者失去的是已經做好的替換結果，而不只是失去建議。
                run.degraded_llm = True
                log.warning("LLM 複核失敗，降級跳過：%s", exc)
                self._emit(Stage.LLM_REVIEW, 1.0, f"複核失敗，已跳過：{exc}")
            else:
                self._emit(Stage.LLM_REVIEW, 1.0, f"複核完成：{len(report.leaks)} 疑似殘留")

        # AWAIT_HUMAN：等待人工複核
        run.stage = Stage.AWAIT_HUMAN
        self._emit(Stage.AWAIT_HUMAN, 0.0, "等待人工複核")
        return run, blocks, report
