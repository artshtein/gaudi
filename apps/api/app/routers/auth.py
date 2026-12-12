from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Cookie, Depends, Request, Response
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError

from app.core.config import get_settings
from app.core.errors import ApiError
from app.core.ratelimit import LoginLimiter
from app.core.security import (
    create_access_token,
    hash_password,
    hash_refresh_token,
    new_refresh_token,
    verify_password,
)
from app.db.models import Consent, Event, RefreshSession, User
from app.deps import ACCESS_COOKIE, DB, REFRESH_COOKIE, CurrentUser, get_limiter
from app.legal.consents import CURRENT
from app.schemas import ErrorResponse, LoginIn, RegisterIn, UserOut

router = APIRouter(prefix="/auth", tags=["auth"])
REFRESH_PATH = "/api/v1/auth"


def _client_ip(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for")
    if fwd:
        return fwd.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def _issue_session(db: DB, response: Response, user: User) -> None:
    s = get_settings()
    token, token_hash = new_refresh_token()
    db.add(
        RefreshSession(
            user_id=user.id,
            token_hash=token_hash,
            expires_at=datetime.now(UTC) + timedelta(seconds=s.refresh_ttl_seconds),
        )
    )
    for name, value, max_age, path in (
        (ACCESS_COOKIE, create_access_token(user.id), s.access_ttl_seconds, "/"),
        (REFRESH_COOKIE, token, s.refresh_ttl_seconds, REFRESH_PATH),
    ):
        response.set_cookie(
            name,
            value,
            max_age=max_age,
            path=path,
            domain=s.cookie_domain,
            secure=s.cookie_secure,
            httponly=True,
            samesite="lax",
        )


def _clear_cookies(response: Response) -> None:
    s = get_settings()
    response.delete_cookie(ACCESS_COOKIE, path="/", domain=s.cookie_domain)
    response.delete_cookie(REFRESH_COOKIE, path=REFRESH_PATH, domain=s.cookie_domain)


@router.post(
    "/register",
    status_code=201,
    response_model=UserOut,
    responses={409: {"model": ErrorResponse}, 400: {"model": ErrorResponse}},
)
def register(body: RegisterIn, request: Request, response: Response, db: DB) -> User:
    consent = CURRENT["pd_152fz"]
    if body.consent_version != consent.version:
        raise ApiError(400, "consent_outdated", "Текст согласия обновился. Обновите страницу")
    email = body.email.lower()
    if db.scalar(select(User.id).where(User.email == email)):
        raise ApiError(409, "email_taken", "Этот email уже зарегистрирован. Войдите в аккаунт")
    user = User(email=email, name=body.name, password_hash=hash_password(body.password))
    s = get_settings()
    if s.env != "production" and email in [e.lower() for e in s.dev_staff_emails]:
        user.role = "operator"
    db.add(user)
    try:
        db.flush()
    except IntegrityError:  # два запроса с одним email одновременно: второй проиграл гонку
        db.rollback()
        raise ApiError(
            409, "email_taken", "Этот email уже зарегистрирован. Войдите в аккаунт"
        ) from None
    db.add(
        Consent(user_id=user.id, kind=consent.kind, version=consent.version, ip=_client_ip(request))
    )
    db.add(Event(user_id=user.id, name="signup", props={}))
    _issue_session(db, response, user)
    db.commit()
    return user


@router.post(
    "/login",
    response_model=UserOut,
    responses={401: {"model": ErrorResponse}, 429: {"model": ErrorResponse}},
)
def login(
    body: LoginIn,
    request: Request,
    response: Response,
    db: DB,
    limiter: Annotated[LoginLimiter, Depends(get_limiter)],
) -> User:
    email = body.email.lower()
    if not limiter.ip_allowed(_client_ip(request)):
        raise ApiError(429, "too_many_attempts", "Слишком много попыток. Подождите минуту")
    if limiter.email_locked(email):
        raise ApiError(
            429, "account_locked", "Много неверных попыток подряд. Попробуйте через 15 минут"
        )
    user = db.scalar(select(User).where(User.email == email))
    if user is None or not verify_password(user.password_hash, body.password):
        limiter.register_failure(email)
        raise ApiError(401, "invalid_credentials", "Неверный email или пароль")
    limiter.reset(email)
    _issue_session(db, response, user)
    db.commit()
    return user


@router.post("/refresh", response_model=UserOut, responses={401: {"model": ErrorResponse}})
def refresh(response: Response, db: DB, gaudi_rt: Annotated[str | None, Cookie()] = None) -> User:
    now = datetime.now(UTC)
    sess = db.scalar(
        select(RefreshSession).where(
            RefreshSession.token_hash == hash_refresh_token(gaudi_rt or "")
        )
    )
    if sess is None:
        _clear_cookies(response)
        raise ApiError(401, "unauthorized", "Войдите в аккаунт")
    if sess.revoked_at is not None:
        # повторное использование старого токена: закрываем все сессии пользователя
        db.execute(
            update(RefreshSession)
            .where(RefreshSession.user_id == sess.user_id, RefreshSession.revoked_at.is_(None))
            .values(revoked_at=now)
        )
        db.commit()
        _clear_cookies(response)
        raise ApiError(401, "unauthorized", "Войдите в аккаунт")
    expires = sess.expires_at if sess.expires_at.tzinfo else sess.expires_at.replace(tzinfo=UTC)
    if expires <= now:
        _clear_cookies(response)
        raise ApiError(401, "unauthorized", "Сессия истекла. Войдите снова")
    sess.revoked_at = now
    user = db.get(User, sess.user_id)
    assert user is not None
    _issue_session(db, response, user)
    db.commit()
    return user


@router.post("/logout", status_code=204)
def logout(response: Response, db: DB, gaudi_rt: Annotated[str | None, Cookie()] = None) -> None:
    if gaudi_rt:
        sess = db.scalar(
            select(RefreshSession).where(RefreshSession.token_hash == hash_refresh_token(gaudi_rt))
        )
        if sess and sess.revoked_at is None:
            sess.revoked_at = datetime.now(UTC)
            db.commit()
    _clear_cookies(response)


@router.get("/me", response_model=UserOut, responses={401: {"model": ErrorResponse}})
def me(user: CurrentUser) -> User:
    return user
