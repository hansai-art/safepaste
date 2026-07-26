"""匯出：pending 未清或仍有殘留一律擋下（第二與第四道防線的硬閘門）。"""

from __future__ import annotations

import uuid
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, PlainTextResponse

from safepaste.server.adapters import get_adapter
from safepaste.server.schemas import ExportResponse
from safepaste.server.state import get_state
from safepaste.sweep.residual import sweep_residuals

router = APIRouter(tags=["export"])


def _guard(project, doc_state) -> None:
    if project.store.pending_count() > 0:
        raise HTTPException(409, "還有未核可的實體，請先完成人工複核")
    entries = project.store.active_entries()
    residual = [
        hit
        for block in doc_state.pseudonymized
        for hit in sweep_residuals(block.text, entries, block.block_id)
    ]
    if residual:
        names = "、".join(sorted({h.matched_variant for h in residual}))
        raise HTTPException(409, f"偵測到未替換的敏感資訊，已擋下匯出：{names}")


@router.get("/projects/{project_id}/documents/{doc_id}/text")
def export_text(project_id: str, doc_id: str) -> PlainTextResponse:
    state = get_state()
    project = state.get_project(project_id)
    if project is None or doc_id not in project.documents:
        raise HTTPException(404, "找不到文件")
    doc_state = project.documents[doc_id]
    _guard(project, doc_state)
    return PlainTextResponse("\n".join(b.text for b in doc_state.pseudonymized))


@router.post("/projects/{project_id}/documents/{doc_id}/export")
def export_file(project_id: str, doc_id: str) -> ExportResponse:
    state = get_state()
    project = state.get_project(project_id)
    if project is None or doc_id not in project.documents:
        raise HTTPException(404, "找不到文件")
    doc_state = project.documents[doc_id]
    _guard(project, doc_state)

    parsed = doc_state.parsed
    adapter = get_adapter(parsed.filename)
    if adapter is None:
        raise HTTPException(400, "此格式不支援匯出")

    stem = Path(parsed.filename).stem
    suffix = Path(parsed.filename).suffix.lower()
    out_suffix = suffix if parsed.can_roundtrip else ".txt"
    out_dir = state.upload_dir(project_id)
    out_path = out_dir / f"{doc_id}_masked_{stem}{out_suffix}"

    try:
        adapter.export(parsed, doc_state.pseudonymized, out_path)
    except Exception as exc:  # noqa: BLE001 - 匯出失敗要變成可讀訊息
        raise HTTPException(500, f"匯出失敗：{exc}") from exc

    token = uuid.uuid4().hex[:16]
    state.downloads[token] = out_path
    return ExportResponse(download_url=f"/api/downloads/{token}", residual_count=0)


@router.get("/downloads/{token}")
def download(token: str) -> FileResponse:
    path = get_state().downloads.get(token)
    if path is None or not path.exists():
        raise HTTPException(404, "下載連結已失效")
    return FileResponse(path, filename=path.name)
