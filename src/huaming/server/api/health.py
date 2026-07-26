from fastapi import APIRouter

from huaming import __version__
from huaming.server.schemas import HealthResponse

router = APIRouter(tags=["health"])


@router.get("/health")
def health() -> HealthResponse:
    return HealthResponse(version=__version__)
