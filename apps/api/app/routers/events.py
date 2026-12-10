import json

from fastapi import APIRouter

from app.core.errors import ApiError
from app.db.models import Event
from app.deps import DB, CurrentUser, owned_project
from app.domain.events import ALLOWED_EVENTS, MAX_PROPS_BYTES, SERVER_ONLY_EVENTS
from app.schemas import ErrorResponse, EventIn

router = APIRouter(prefix="/events", tags=["events"])


@router.post("", status_code=202, responses={400: {"model": ErrorResponse}})
def track(body: EventIn, user: CurrentUser, db: DB) -> None:
    if body.name not in ALLOWED_EVENTS or body.name in SERVER_ONLY_EVENTS:
        raise ApiError(400, "unknown_event", f"Событие {body.name} не принимается")
    if len(json.dumps(body.props, ensure_ascii=False)) > MAX_PROPS_BYTES:
        raise ApiError(400, "props_too_large", "Слишком большие props")
    if body.project_id:
        owned_project(db, user, body.project_id)
    db.add(Event(user_id=user.id, project_id=body.project_id, name=body.name, props=body.props))
    db.commit()
