"""Подбор концепций (SPEC 5.7)."""

import uuid
from typing import Any

from fastapi import APIRouter
from sqlalchemy import select

from app.core.errors import ApiError
from app.db.models import Concept, ConceptSelection, Event, Project
from app.deps import DB, CurrentUser, owned_project
from app.domain.brief.config import load_config
from app.domain.concepts import pick, rank
from app.domain.project_status import ProjectStatus as S
from app.schemas import ConceptOut, ConceptsOut, ErrorResponse, SelectConceptIn
from app.services.projects import ensure_not_ordered, idx, latest_profile
from app.services.tz import effective_profile

router = APIRouter(prefix="/projects/{project_id}/concepts", tags=["concepts"])
ERR: dict[int | str, dict[str, Any]] = {
    404: {"model": ErrorResponse},
    409: {"model": ErrorResponse},
    422: {"model": ErrorResponse},
}
MAX_ROUNDS = 3  # первая тройка и ещё две по «Не нравится ни одна»


def _library(db: DB) -> list[dict[str, Any]]:
    return [
        c.data for c in db.scalars(select(Concept).where(Concept.active).order_by(Concept.slug))
    ]


def _rounds(db: DB, p: Project, version: int) -> list[ConceptSelection]:
    return list(
        db.scalars(
            select(ConceptSelection)
            .where(ConceptSelection.project_id == p.id, ConceptSelection.profile_version == version)
            .order_by(ConceptSelection.round)
        )
    )


def _ranked(db: DB, p: Project) -> tuple[int, list[dict]]:
    prof = latest_profile(db, p.id)
    if prof is None or prof.confirmed_at is None or idx(p.status) < idx(S.tz_confirmed):
        raise ApiError(409, "tz_not_confirmed", "Сначала подтвердите техническое задание")
    _, eff = effective_profile(db, p)
    palette = {c["id"]: c["hex"] for c in load_config()["palette"]}
    return prof.version, rank(_library(db), eff, palette)


def _new_round(db: DB, p: Project, version: int, ranked: list[dict], n: int) -> ConceptSelection:
    seen = {s for r in _rounds(db, p, version) for s in r.offered}
    chosen = pick(ranked, seen)
    if not chosen:
        raise ApiError(409, "no_more_concepts", "Других концепций пока нет")
    row = ConceptSelection(
        project_id=p.id,
        profile_version=version,
        round=n,
        offered=[r["slug"] for r in chosen],
    )
    db.add(row)
    db.flush()
    return row


def _out(db: DB, p: Project, version: int, ranked: list[dict]) -> ConceptsOut:
    rounds = _rounds(db, p, version)
    cur = rounds[-1]
    lib = {c["slug"]: c for c in _library(db)}
    why = {r["slug"]: r["why"] for r in ranked}
    chosen = next((r.chosen_slug for r in rounds if r.chosen_slug), None)
    return ConceptsOut(
        round=cur.round,
        rounds_left=MAX_ROUNDS - cur.round,
        offered=[ConceptOut(**lib[s], why=why.get(s, [])) for s in cur.offered if s in lib],
        chosen_slug=chosen,
        chosen=ConceptOut(**lib[chosen], why=why.get(chosen, [])) if chosen in lib else None,
    )


@router.get("", responses=ERR)
def get_concepts(project_id: uuid.UUID, user: CurrentUser, db: DB) -> ConceptsOut:
    p = owned_project(db, user, project_id)
    version, ranked = _ranked(db, p)
    if not _rounds(db, p, version):
        _new_round(db, p, version, ranked, 1)
    if p.status == S.tz_confirmed:
        p.status = S.concept_selection
    db.commit()
    return _out(db, p, version, ranked)


@router.post("/more", responses=ERR)
def more_concepts(project_id: uuid.UUID, user: CurrentUser, db: DB) -> ConceptsOut:
    p = owned_project(db, user, project_id)
    ensure_not_ordered(p)
    version, ranked = _ranked(db, p)
    rounds = _rounds(db, p, version)
    n = (rounds[-1].round if rounds else 0) + 1
    if n > MAX_ROUNDS:
        raise ApiError(
            409, "no_more_rounds", "Мы показали все подходящие варианты. Уточните стиль в анкете"
        )
    _new_round(db, p, version, ranked, n)
    db.add(Event(user_id=user.id, project_id=p.id, name="concepts_more", props={"round": n}))
    db.commit()
    return _out(db, p, version, ranked)


@router.post("/select", responses=ERR)
def select_concept(
    project_id: uuid.UUID, body: SelectConceptIn, user: CurrentUser, db: DB
) -> ConceptsOut:
    p = owned_project(db, user, project_id, lock=True)
    ensure_not_ordered(p)
    version, ranked = _ranked(db, p)
    rounds = _rounds(db, p, version)
    target = next((r for r in rounds if body.slug in r.offered), None)
    if target is None:
        raise ApiError(422, "concept_not_offered", "Эту концепцию мы вам не предлагали")
    for r in rounds:
        r.chosen_slug = body.slug if r is target else None
    p.status = S.concept_selected
    db.add(
        Event(user_id=user.id, project_id=p.id, name="concept_selected", props={"slug": body.slug})
    )
    db.commit()
    return _out(db, p, version, ranked)
