"""Run 狀態查詢與 SSE 進度串流。"""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse

from safepaste.pipeline.models import PipelineRun, Stage
from safepaste.server.schemas import RunStatusResponse
from safepaste.server.state import RunState, get_state

router = APIRouter(tags=["runs"])

_TERMINAL = {Stage.AWAIT_HUMAN, Stage.DONE, Stage.ERROR}


def _placeholder_run(run_state: RunState) -> PipelineRun:
    return PipelineRun(
        run_id=run_state.run_id,
        project_id=run_state.project_id,
        doc_id=run_state.doc_id,
        stage=run_state.stage,
        started_at=datetime.now(UTC),
    )


@router.get("/runs/{run_id}")
def run_status(run_id: str) -> RunStatusResponse:
    run_state = get_state().runs.get(run_id)
    if run_state is None:
        raise HTTPException(404, "找不到執行紀錄")
    event = run_state.last_event()
    run = run_state.run or _placeholder_run(run_state)
    if run_state.error:
        run.stage = Stage.ERROR
        run.error = run_state.error
    return RunStatusResponse(
        run=run,
        stage=run.stage,
        progress=event.progress if event else 0.0,
        message=run_state.error or (event.message if event else ""),
    )


@router.get("/runs/{run_id}/events")
async def run_events(run_id: str) -> StreamingResponse:
    run_state = get_state().runs.get(run_id)
    if run_state is None:
        raise HTTPException(404, "找不到執行紀錄")

    async def stream():
        seen = 0
        for event in list(run_state.bus.history):
            seen += 1
            yield f"data: {event.model_dump_json()}\n\n"
        if run_state.stage in _TERMINAL:
            yield f"data: {json.dumps({'stage': run_state.stage.value, 'done': True})}\n\n"
            return
        # 已完成的事件用 history 補齊，之後輪詢 history 新增部分（避免與 bus 訂閱競態）
        while True:
            await asyncio.sleep(0.25)
            history = list(run_state.bus.history)
            while seen < len(history):
                event = history[seen]
                seen += 1
                yield f"data: {event.model_dump_json()}\n\n"
            if run_state.stage in _TERMINAL or run_state.error:
                break
        yield f"data: {json.dumps({'stage': run_state.stage.value, 'done': True})}\n\n"

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
