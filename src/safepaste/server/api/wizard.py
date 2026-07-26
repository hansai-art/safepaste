from fastapi import APIRouter

from safepaste.server.schemas import WizardAdvanceRequest, WizardStatusResponse
from safepaste.wizard.machine import get_machine

router = APIRouter(tags=["wizard"])


@router.get("/wizard/status")
def status() -> WizardStatusResponse:
    return WizardStatusResponse(**get_machine().status())


@router.post("/wizard/advance")
def advance(req: WizardAdvanceRequest) -> WizardStatusResponse:
    return WizardStatusResponse(**get_machine().advance(req.action, req.payload))
