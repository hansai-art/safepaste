"""FastAPI app factory。"""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from safepaste import __version__
from safepaste.server.api import (
    documents,
    export,
    health,
    projects,
    restore,
    review,
    runs,
    settings,
    wizard,
)

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"


def create_app() -> FastAPI:
    app = FastAPI(title="安心貼 safepaste", version=__version__)

    for module in (
        health,
        projects,
        documents,
        runs,
        review,
        export,
        restore,
        settings,
        wizard,
    ):
        app.include_router(module.router, prefix="/api")

    if STATIC_DIR.exists():
        app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="static")

    return app
