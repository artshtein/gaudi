"""Контекст генерации: всё, что листам нужно знать о заказе, в разобранном виде."""

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from app.domain.apartment.geometry import recompute, total_area_m2
from app.domain.apartment.model import ApartmentModel
from app.domain.brief.state import plan_vars
from app.generator.design import DesignModel


@dataclass
class PlanContext:
    """Только квартира: хватает обмерному плану до анкеты и заказа."""

    model: ApartmentModel

    @property
    def area_m2(self) -> float:
        return total_area_m2(self.model)


@dataclass
class Context(PlanContext):
    package: dict[str, Any]
    plan: dict[str, Any]
    profile: dict[str, Any]
    concept: dict[str, Any]
    design: DesignModel
    code: str  # номер проекта в штампе
    date: str  # дд.мм.гггг

    @property
    def flat_label(self) -> str:
        n = int(self.plan.get("rooms_count") or 0)
        return "Квартира-студия" if n == 0 else f"{n}-комнатная квартира"


def make_context(package: dict[str, Any], design: DesignModel) -> Context:
    model = recompute(ApartmentModel.model_validate(package["apartment"]["model"]))
    created = package.get("created_at")
    date = datetime.fromisoformat(created).strftime("%d.%m.%Y") if created else ""
    return Context(
        package=package,
        model=model,
        plan=plan_vars(model),
        profile=package["brief_profile"]["effective"],
        concept=package.get("concept") or {},
        design=design,
        code=design.order_id.replace("-", "")[:8].upper(),
        date=date,
    )
