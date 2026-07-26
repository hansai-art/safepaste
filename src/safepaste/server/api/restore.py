"""還原：把 AI 回覆裡的代碼換回真名（100% 程式碼，不經 LLM）。"""

from fastapi import APIRouter, HTTPException

from safepaste.restore.decode import restore_text
from safepaste.server.schemas import RestoreRequest, RestoreResponse
from safepaste.server.state import get_state

router = APIRouter(tags=["restore"])


@router.post("/restore")
def restore(req: RestoreRequest) -> RestoreResponse:
    project = get_state().get_project(req.project_id)
    if project is None:
        raise HTTPException(404, "找不到專案")
    text, report = restore_text(req.text, project.store.active_entries())
    return RestoreResponse(
        restored_text=text,
        replaced_counts=report.replaced_counts,
        unknown_code_warnings=report.unknown_code_warnings,
    )
