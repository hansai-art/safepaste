"""應用設定與 ~/.safepaste 目錄佈局的唯一真相。"""

from __future__ import annotations

from pathlib import Path

from pydantic_settings import BaseSettings


class AppConfig(BaseSettings):
    model_config = {"env_prefix": "SAFEPASTE_"}

    home: Path = Path.home() / ".safepaste"
    port: int = 8632
    ollama_host: str = "http://127.0.0.1:11434"

    @property
    def projects_dir(self) -> Path:
        return self.home / "projects"

    @property
    def models_dir(self) -> Path:
        return self.home / "models"

    @property
    def wizard_state_path(self) -> Path:
        return self.home / "wizard.json"

    def project_dir(self, project_id: str) -> Path:
        return self.projects_dir / project_id

    def mapping_path(self, project_id: str) -> Path:
        return self.project_dir(project_id) / "mapping.json"

    def ensure_dirs(self) -> None:
        self.projects_dir.mkdir(parents=True, exist_ok=True)
        self.models_dir.mkdir(parents=True, exist_ok=True)


_config: AppConfig | None = None


def get_config() -> AppConfig:
    global _config
    if _config is None:
        _config = AppConfig()
    return _config


def set_config(config: AppConfig) -> None:
    """測試用：注入 tmp_path 版設定。"""
    global _config
    _config = config
