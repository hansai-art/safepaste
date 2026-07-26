"""複核頁資料與實體動作（第四道防線的後端）。"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException

from safepaste.pipeline.models import Detection, DetectionSource, EntityType, Span
from safepaste.replace.plain import apply_plain
from safepaste.server.schemas import (
    EntityActionRequest,
    LlmLeakItem,
    LlmRiskItem,
    ManualDetectionRequest,
    ReviewData,
)
from safepaste.server.segments import build_block_segments
from safepaste.server.state import DocumentState, ProjectState, get_state

router = APIRouter(tags=["review"])

_SEVERITY_ORDER = {"high": 0, "medium": 1, "low": 2}


def _require_doc(project_id: str, doc_id: str) -> tuple[ProjectState, DocumentState]:
    project = get_state().get_project(project_id)
    if project is None or doc_id not in project.documents:
        raise HTTPException(404, "找不到文件")
    return project, project.documents[doc_id]


def build_review_data(project: ProjectState, doc_id: str) -> ReviewData:
    doc_state = project.documents[doc_id]
    entries = project.store.active_entries()
    report = doc_state.report

    leak_texts = [leak.text for leak in report.leaks] if report else []
    # 複核頁看原文（判斷偵測對不對、有沒有漏）；替換後內容在匯出頁呈現
    blocks, located = build_block_segments(doc_state.parsed.blocks, entries, leak_texts)

    leaks = [
        LlmLeakItem(
            text=leak.text,
            reason=leak.reason,
            suggested_type=leak.suggested_type,
            located=leak.text in located,
        )
        for leak in (report.leaks if report else [])
    ]
    risks = sorted(
        (
            LlmRiskItem(clue=r.clue, inference=r.inference, severity=r.severity)
            for r in (report.risks if report else [])
        ),
        key=lambda r: _SEVERITY_ORDER.get(r.severity, 3),
    )
    run = doc_state.run
    return ReviewData(
        doc_id=doc_id,
        blocks=blocks,
        entries=entries,
        llm_leaks=leaks,
        llm_risks=risks,
        degraded_ner=bool(run and run.degraded_ner),
        degraded_llm=bool(run and run.degraded_llm),
        sweep_fixed=list(run.sweep_fixed) if run else [],
        pending_count=project.store.pending_count(),
    )


@router.get("/projects/{project_id}/documents/{doc_id}/review")
def get_review(project_id: str, doc_id: str) -> ReviewData:
    project, _ = _require_doc(project_id, doc_id)
    return build_review_data(project, doc_id)


@router.post("/projects/{project_id}/entities/{entity_id}/action")
def entity_action(
    project_id: str, entity_id: str, req: EntityActionRequest, doc_id: str
) -> ReviewData:
    project, _ = _require_doc(project_id, doc_id)
    store = project.store
    try:
        if req.action == "approve":
            store.set_status(entity_id, "approved")
        elif req.action == "reject":
            store.set_status(entity_id, "rejected")
        elif req.action == "override_code":
            if not req.value:
                raise HTTPException(400, "缺少新代碼")
            store.override_code(entity_id, req.value)
        elif req.action == "add_variant":
            if not req.value:
                raise HTTPException(400, "缺少別名")
            store.add_variant(entity_id, req.value)
        elif req.action == "remove_variant":
            if not req.value:
                raise HTTPException(400, "缺少別名")
            store.remove_variant(entity_id, req.value)
        else:
            raise HTTPException(400, f"未知動作：{req.action}")
    except KeyError as exc:
        raise HTTPException(404, "找不到實體") from exc
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    store.save()
    return build_review_data(project, doc_id)


@router.post("/projects/{project_id}/documents/{doc_id}/manual")
def manual_detection(
    project_id: str, doc_id: str, req: ManualDetectionRequest
) -> ReviewData:
    """人工補標：對假名化後文本選取的字串建立新實體並就地替換。"""
    project, doc_state = _require_doc(project_id, doc_id)
    target = next(
        (b for b in doc_state.pseudonymized if b.block_id == req.block_id), None
    )
    if target is None:
        raise HTTPException(404, "找不到區塊")
    if not (0 <= req.start < req.end <= len(target.text)):
        raise HTTPException(400, "選取範圍無效")

    selected = target.text[req.start : req.end]
    if not selected.strip():
        raise HTTPException(400, "選取內容為空白")

    entry = project.store.get_or_assign(
        selected, req.entity_type, DetectionSource.MANUAL, doc_id
    )
    # 全文所有出現位置一併替換（人工標一次，全域生效）
    for i, block in enumerate(doc_state.pseudonymized):
        if selected not in block.text:
            continue
        repls = []
        start = block.text.find(selected)
        while start != -1:
            repls.append(
                (
                    Span(start=start, end=start + len(selected), text=selected),
                    entry.code,
                )
            )
            start = block.text.find(selected, start + len(selected))
        repls.sort(key=lambda r: r[0].start, reverse=True)
        doc_state.pseudonymized[i] = block.model_copy(
            update={"text": apply_plain(block.text, repls)}
        )
    project.store.save()
    return build_review_data(project, doc_id)


__all__ = ["router", "build_review_data", "Detection", "EntityType"]
