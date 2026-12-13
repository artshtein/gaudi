import uuid
from typing import Annotated

from fastapi import Cookie, Depends, Request
from sqlalchemy.orm import Session

from app.core.errors import ApiError, not_found
from app.core.ratelimit import LoginLimiter
from app.core.security import decode_access_token
from app.db.base import get_db
from app.db.models import Project, User

ACCESS_COOKIE = "gaudi_at"
REFRESH_COOKIE = "gaudi_rt"

DB = Annotated[Session, Depends(get_db)]


def current_user(db: DB, gaudi_at: Annotated[str | None, Cookie()] = None) -> User:
    user_id = decode_access_token(gaudi_at) if gaudi_at else None
    user = db.get(User, user_id) if user_id else None
    if user is None:
        raise ApiError(401, "unauthorized", "Войдите в аккаунт")
    return user


CurrentUser = Annotated[User, Depends(current_user)]


def get_limiter(request: Request) -> LoginLimiter:
    return request.app.state.limiter


def owned_project(db: Session, user: User, project_id: uuid.UUID, *, lock: bool = False) -> Project:
    """Проект текущего пользователя. Чужой и архивный отвечают 404, а не 403."""
    p = db.get(Project, project_id, with_for_update=lock)
    if p is None or p.user_id != user.id or p.archived_at is not None:
        raise not_found("Проект не найден")
    return p
