from fastapi import APIRouter

from safepaste.server.schemas import CreateProjectRequest, ProjectSummary
from safepaste.server.state import get_state

router = APIRouter(tags=["projects"])


@router.get("/projects")
def list_projects() -> list[ProjectSummary]:
    state = get_state()
    return [
        ProjectSummary(
            project_id=p.project_id,
            name=p.name,
            entry_count=len(p.store.active_entries()),
            document_count=len(p.documents),
        )
        for p in state.projects.values()
    ]


@router.post("/projects")
def create_project(req: CreateProjectRequest) -> ProjectSummary:
    project = get_state().create_project(req.name)
    return ProjectSummary(project_id=project.project_id, name=project.name)
