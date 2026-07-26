"""伺服器狀態：專案、已解析文件、pipeline run 結果。

單機工具，狀態存記憶體 + mapping 落盤（MappingStore 自行持久化）。
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from pathlib import Path

from safepaste.config import get_config
from safepaste.ingest.base import ParsedDocument
from safepaste.llm.schemas import ReviewReport
from safepaste.mapping.store import MappingStore
from safepaste.pipeline.models import PipelineRun, Stage, StageEvent, TextBlock
from safepaste.pipeline.progress import ProgressBus


@dataclass
class DocumentState:
    parsed: ParsedDocument
    source_path: Path
    pseudonymized: list[TextBlock] = field(default_factory=list)
    report: ReviewReport | None = None
    run: PipelineRun | None = None


@dataclass
class RunState:
    run_id: str
    project_id: str
    doc_id: str
    bus: ProgressBus
    run: PipelineRun | None = None
    error: str | None = None

    @property
    def stage(self) -> Stage:
        if self.error:
            return Stage.ERROR
        if self.run is not None:
            return self.run.stage
        return Stage.PARSE

    def last_event(self) -> StageEvent | None:
        return self.bus.history[-1] if self.bus.history else None


@dataclass
class ProjectState:
    project_id: str
    name: str
    store: MappingStore
    documents: dict[str, DocumentState] = field(default_factory=dict)


class AppState:
    """全應用狀態容器。"""

    def __init__(self) -> None:
        self.projects: dict[str, ProjectState] = {}
        self.runs: dict[str, RunState] = {}
        self.downloads: dict[str, Path] = {}
        self._load_existing_projects()

    def _load_existing_projects(self) -> None:
        config = get_config()
        if not config.projects_dir.exists():
            return
        for path in sorted(config.projects_dir.iterdir()):
            mapping = path / "mapping.json"
            if path.is_dir() and mapping.exists():
                self.projects[path.name] = ProjectState(
                    project_id=path.name,
                    name=path.name,
                    store=MappingStore(mapping),
                )

    def create_project(self, name: str) -> ProjectState:
        project_id = uuid.uuid4().hex[:12]
        config = get_config()
        project = ProjectState(
            project_id=project_id,
            name=name or project_id,
            store=MappingStore(config.mapping_path(project_id)),
        )
        project.store.save()
        self.projects[project_id] = project
        return project

    def get_project(self, project_id: str) -> ProjectState | None:
        return self.projects.get(project_id)

    def upload_dir(self, project_id: str) -> Path:
        path = get_config().project_dir(project_id) / "uploads"
        path.mkdir(parents=True, exist_ok=True)
        return path


_state: AppState | None = None


def get_state() -> AppState:
    global _state
    if _state is None:
        _state = AppState()
    return _state


def reset_state() -> None:
    """測試用：清空狀態。"""
    global _state
    _state = None
