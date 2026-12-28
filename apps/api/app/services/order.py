"""Сборка OrderPackage v1 (SPEC 4.4). Без имени, email и адреса клиента: пакет уйдёт генератору."""

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.db.models import Concept, ConceptSelection, Design, Order, Project
from app.domain.concepts import with_collages
from app.services.projects import brief_answers
from app.services.tz import TzState, evaluate

PACKAGE_VERSION = "1.0"


def chosen_concept(db: Session, p: Project, profile_version: int) -> dict[str, Any]:
    slug = db.scalar(
        select(ConceptSelection.chosen_slug).where(
            ConceptSelection.project_id == p.id,
            ConceptSelection.profile_version == profile_version,
            ConceptSelection.chosen_slug.is_not(None),
        )
    )
    row = db.scalar(select(Concept).where(Concept.slug == slug)) if slug else None
    if row is None:
        raise ApiError(409, "concept_not_selected", "Сначала выберите концепцию")
    return with_collages(row.data) if "collages" not in row.data else row.data


def ready_state(db: Session, p: Project) -> tuple[TzState, dict[str, Any]]:
    st = evaluate(db, p)
    if st.profile_row.confirmed_at is None:
        raise ApiError(409, "tz_not_confirmed", "Сначала подтвердите техническое задание")
    return st, chosen_concept(db, p, st.profile_row.version)


def build_package(db: Session, p: Project) -> dict[str, Any]:
    st, concept = ready_state(db, p)
    ans = brief_answers(db, p.id)
    prof = st.profile_row
    return {
        "package_version": PACKAGE_VERSION,
        "project_id": str(p.id),
        "created_at": datetime.now(UTC).isoformat(),
        "apartment": {"version": st.apartment.version, "model": st.apartment.model},
        "brief_profile": {
            "version": prof.version,
            "profile": prof.profile,
            "effective": st.effective,
        },
        "brief_answers_raw": ans.answers if ans else {},
        "conflict_resolutions": [
            {
                "conflict_id": c["id"],
                "level": c["level"],
                "title": c["title"],
                "option_id": c["chosen"],
                "label": next((o["label"] for o in c["options"] if o["id"] == c["chosen"]), None),
            }
            for c in st.conflicts
        ],
        "tz_sections": st.sections,
        "tz_text": st.text,
        "concept": concept,
        "client": {"user_id": str(p.user_id), "city": p.city},
    }


def delivered_design(db: Session, o: Order) -> Design | None:
    """Последняя одобренная версия: её видит клиент (PDF, 3D)."""
    return db.scalar(
        select(Design)
        .where(Design.order_id == o.id, Design.status == "approved")
        .order_by(Design.version.desc())
    )
