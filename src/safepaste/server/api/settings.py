import json
from pathlib import Path

from fastapi import APIRouter, HTTPException

from safepaste.server.engines import get_settings, update_settings
from safepaste.server.schemas import SettingsResponse

router = APIRouter(tags=["settings"])

I18N_DIR = Path(__file__).resolve().parent.parent.parent / "i18n"


@router.get("/settings")
def read_settings() -> SettingsResponse:
    return SettingsResponse(**get_settings())


@router.post("/settings")
def write_settings(patch: dict) -> SettingsResponse:
    return SettingsResponse(**update_settings(patch))


@router.get("/i18n/{lang}")
def read_i18n(lang: str) -> dict:
    path = I18N_DIR / f"{lang}.json"
    if not path.exists():
        raise HTTPException(404, f"找不到語言：{lang}")
    return json.loads(path.read_text(encoding="utf-8"))
