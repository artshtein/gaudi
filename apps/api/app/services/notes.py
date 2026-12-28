"""«Что мы упустили» → пункты ТЗ (SPEC 5.6, P1).

Экран ТЗ открывается сразу со словами клиента, разбор идёт отдельным запросом. Результат лежит в
brief_profiles.notes с хешем текста: пока текст тот же, модель второй раз не вызывается, даже если
анкету завершили заново. Сбой, таймаут и LLM_PROVIDER=none оставляют исходный текст.
"""

import copy
import logging
import time
from typing import Any, Literal

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.models import BriefProfile, MeasurerRequest, Project, User
from app.domain.brief.notes import SYSTEM, NotesAnswer, accepted, text_hash
from app.domain.project_status import ProjectStatus
from app.llm.client import LlmClient
from app.llm.mask import mask, unmask
from app.llm.store import DbStore
from app.services.projects import latest_profile

log = logging.getLogger(__name__)
Status = Literal["none", "pending", "running", "parsed", "source"]
TRANSPORT: httpx.BaseTransport | None = None  # в тестах подменный


def source(row: BriefProfile) -> str:
    return str((row.profile.get("notes") or {}).get("free_text") or "").strip()


def _current(row: BriefProfile) -> dict[str, Any]:
    """Разбор именно этого текста, иначе пусто."""
    n = row.notes or {}
    return n if n.get("hash") == text_hash(source(row)) else {}


def items(row: BriefProfile) -> list[str]:
    n = _current(row)
    return list(n.get("items") or []) if n.get("status") == "parsed" else []


def status(p: Project, row: BriefProfile) -> Status:
    if not source(row):
        return "none"
    n = _current(row)
    if n.get("status") == "parsed":
        return "parsed"
    s = get_settings()
    if n.get("status") == "running" and time.time() - n["started_at"] < s.llm_notes_timeout_s + 10:
        return "running"
    # подтверждённое или заказанное ТЗ задним числом не меняем
    done = row.confirmed_at is not None or p.status == ProjectStatus.order_queued
    return "source" if n or done or s.llm_provider == "none" else "pending"


def with_items(row: BriefProfile) -> dict[str, Any]:
    """Профиль с пунктами. Без пунктов возвращается сам профиль."""
    got = items(row)
    if not got:
        return row.profile
    out = copy.deepcopy(row.profile)
    out["notes"]["free_text_structured"] = got
    return out


def carry(prev: BriefProfile | None, profile: dict[str, Any]) -> dict[str, Any] | None:
    """Разбор для новой версии профиля: пункты, если текст тот же, иначе только расход токенов."""
    if prev is None or not prev.notes:
        return None
    text = str((profile.get("notes") or {}).get("free_text") or "").strip()
    if prev.notes.get("hash") == text_hash(text):
        return dict(prev.notes)
    return {"tokens": prev.notes.get("tokens", 0)}


def edit(row: BriefProfile, new: list[str]) -> bool:
    """Пункты от клиента. False, если ничего не изменилось."""
    clean = [i for i in new if i]
    if clean == items(row):
        return False
    row.notes = {**(row.notes or {}), "items": clean}
    return True


def _personal(db: Session, p: Project, user: User) -> tuple[list[str], list[str]]:
    """Имена и адреса, которые мы знаем о клиенте: их прячем в тексте наверняка."""
    asked = db.scalars(select(MeasurerRequest.address).where(MeasurerRequest.project_id == p.id))
    return [user.name], [a for a in [p.address, *asked] if a]


class _ShortStore(DbStore):
    """Журнал, который не держит соединение с базой, пока модель думает (до 20 с)."""

    def get(self, key: str) -> dict[str, Any] | None:
        found = super().get(key)
        self.db.commit()
        return found


def _ask(db: Session, p: Project, user: User, text: str, used: int) -> tuple[list[str], int]:
    s = get_settings()
    masked, labels = mask(text, *_personal(db, p, user))
    llm = LlmClient(s, _ShortStore(db), transport=TRANSPORT, deadline_s=s.llm_notes_timeout_s)
    llm.used_tokens = used  # бюджет общий на все правки текста в проекте
    answer = llm.ask("tz_notes", "fast", SYSTEM, {"text": masked}, NotesAnswer)
    got = [unmask(i, labels) for i in accepted(answer, masked)] if answer else []
    return [i for i in got if i], llm.used_tokens


def parse(db: Session, p: Project, user: User) -> None:
    """Один вызов модели на текст. Блокировка держится только на отметках до и после вызова."""
    db.rollback()
    db.refresh(p, with_for_update=True)
    row = latest_profile(db, p.id)
    if row is None or status(p, row) != "pending":
        db.rollback()
        return
    text = source(row)
    used = int((row.notes or {}).get("tokens", 0))
    mark = {"hash": text_hash(text), "items": [], "started_at": time.time(), "tokens": used}
    row.notes = {**mark, "status": "running"}
    db.commit()

    got: list[str] = []
    try:
        got, used = _ask(db, p, user, text, used)
        db.commit()  # журнал вызова
    except Exception:  # разбор необязательный, путь клиента он не ломает
        log.exception("tz_notes: разбор не удался")
        db.rollback()

    db.expire_all()
    db.refresh(p, with_for_update=True)
    row = latest_profile(db, p.id)
    if row is None:
        db.rollback()
        return
    notes = row.notes or {}
    if notes.get("hash") == mark["hash"] and notes.get("status") == "running":
        # пока модель думала, клиент мог подтвердить ТЗ: подтверждённое не меняем
        fits = got and row.confirmed_at is None
        row.notes = {
            **mark,
            "items": got if fits else [],
            "tokens": used,
            "status": "parsed" if fits else "failed",
        }
    else:
        row.notes = {**notes, "tokens": max(used, int(notes.get("tokens", 0)))}
    db.commit()
