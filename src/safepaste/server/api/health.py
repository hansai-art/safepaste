from fastapi import APIRouter

from safepaste import __version__
from safepaste.server.schemas import HealthResponse

router = APIRouter(tags=["health"])


@router.get("/health")
def health() -> HealthResponse:
    return HealthResponse(version=__version__)
