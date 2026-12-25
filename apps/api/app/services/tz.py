"""ТЗ проекта: конфликты, решения, действующий профиль (SPEC 5.6)."""

from dataclasses import dataclass
from typing import Any

from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.db.models import Apartment, BriefProfile, Project
from app.domain.apartment.geometry import recompute
from app.domain.apartment.model import ApartmentModel
from app.domain.brief import realism, tz
from app.domain.brief.profile_patch import apply_patch
from app.domain.brief.state import plan_vars
from app.services import notes
from app.services.projects import brief_answers, confirmed_apartment, latest_profile


@dataclass
class TzState:
    profile_row: BriefProfile
    apartment: Apartment
    conflicts: list[dict[str, Any]]  # с полем chosen
    effective: dict[str, Any]
    sections: list[dict[str, Any]]
    text: str

    @property
    def unresolved(self) -> list[str]:
        return [c["id"] for c in self.conflicts if c["level"] == "conflict" and not c["chosen"]]


def require_inputs(db: Session, p: Project) -> tuple[BriefProfile, Apartment]:
    ans = brief_answers(db, p.id)
    prof = latest_profile(db, p.id)
    if ans is None or ans.completed_at is None or prof is None:
        raise ApiError(409, "brief_not_done", "Сначала заполните анкету")
    apt = confirmed_apartment(db, p.id)
    if apt is None:
        raise ApiError(409, "plan_not_confirmed", "Сначала подтвердите план квартиры")
    return prof, apt


def evaluate(db: Session, p: Project) -> TzState:
    prof, apt = require_inputs(db, p)
    model = recompute(ApartmentModel.model_validate(apt.model))
    plan = plan_vars(model)
    conflicts = realism.check(prof.profile, model, plan)
    choices: dict[str, str] = dict(prof.resolutions or {})
    effective = notes.with_items(prof)
    decided: list[dict[str, str]] = []
    for c in conflicts:
        opt = next((o for o in c["options"] if o["id"] == choices.get(c["id"])), None)
        c["chosen"] = opt["id"] if opt else None
        if opt:
            effective = apply_patch(effective, opt["patch"])
            decided.append({"title": c["title"], "label": opt["label"]})
    sections = tz.build(effective, decided)
    return TzState(prof, apt, conflicts, effective, sections, tz.to_text(sections))


def persist(st: TzState) -> None:
    row = st.profile_row
    row.conflicts = st.conflicts
    row.tz = st.sections
    row.tz_text = st.text
    row.apartment_version = st.apartment.version


def effective_profile(db: Session, p: Project) -> tuple[BriefProfile, dict[str, Any]]:
    st = evaluate(db, p)
    return st.profile_row, st.effective
