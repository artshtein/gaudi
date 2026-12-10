from fastapi import APIRouter

from app.legal.consents import CURRENT
from app.schemas import ConsentOut

router = APIRouter(prefix="/consents", tags=["consents"])


@router.get("/current", response_model=ConsentOut)
def current_consent() -> ConsentOut:
    c = CURRENT["pd_152fz"]
    return ConsentOut(kind=c.kind, version=c.version, title=c.title, text=c.text)
