"""文件上傳與 pipeline 觸發。"""

from __future__ import annotations

import asyncio
import logging
import uuid

from fastapi import APIRouter, HTTPException, UploadFile

from safepaste.pipeline.orchestrator import Orchestrator
from safepaste.pipeline.progress import ProgressBus
from safepaste.server.adapters import format_of, get_adapter, supported_suffixes
from safepaste.server.engines import build_detectors, build_llm_reviewer, build_ner_engine
from safepaste.server.schemas import UploadResponse
from safepaste.server.state import DocumentState, RunState, get_state

log = logging.getLogger(__name__)
router = APIRouter(tags=["documents"])


@router.post("/projects/{project_id}/documents")
async def upload(project_id: str, file: UploadFile) -> UploadResponse:
    state = get_state()
    project = state.get_project(project_id)
    if project is None:
        raise HTTPException(404, "找不到專案")

    filename = file.filename or "untitled"
    adapter = get_adapter(filename)
    if adapter is None:
        raise HTTPException(
            400, f"不支援的檔案格式。目前支援：{'、'.join(supported_suffixes())}"
        )

    doc_id = uuid.uuid4().hex[:12]
    dest = state.upload_dir(project_id) / f"{doc_id}_{filename}"
    dest.write_bytes(await file.read())

    try:
        parsed = adapter.parse(dest)
    except Exception as exc:  # noqa: BLE001 - 任何解析失敗都要變成可讀訊息
        log.exception("解析失敗 %s", filename)
        raise HTTPException(400, f"檔案解析失敗：{exc}") from exc

    parsed.doc_id = doc_id
    parsed.filename = filename
    project.documents[doc_id] = DocumentState(parsed=parsed, source_path=dest)
    return UploadResponse(
        doc_id=doc_id,
        filename=filename,
        format=format_of(filename),
        can_roundtrip=parsed.can_roundtrip,
        block_count=len(parsed.blocks),
        warnings=parsed.warnings,
    )


@router.post("/projects/{project_id}/documents/{doc_id}/run")
async def start_run(project_id: str, doc_id: str) -> dict[str, str]:
    state = get_state()
    project = state.get_project(project_id)
    if project is None or doc_id not in project.documents:
        raise HTTPException(404, "找不到文件")

    doc_state = project.documents[doc_id]
    bus = ProgressBus()
    run_id = uuid.uuid4().hex[:12]
    run_state = RunState(run_id=run_id, project_id=project_id, doc_id=doc_id, bus=bus)
    state.runs[run_id] = run_state

    orch = Orchestrator(
        detectors=build_detectors(),
        ner_engine=build_ner_engine(),
        store=project.store,
        llm=build_llm_reviewer(),
        bus=bus,
    )

    async def _run() -> None:
        try:
            run, blocks, report = await orch.run(doc_state.parsed)
            doc_state.pseudonymized = blocks
            doc_state.report = report
            doc_state.run = run
            run_state.run = run
        except Exception as exc:  # noqa: BLE001 - 背景任務不可讓例外消失
            log.exception("pipeline 失敗")
            run_state.error = str(exc)

    asyncio.create_task(_run())
    return {"run_id": run_id}
