"""Статусы проекта (SPEC 4.3) и шаг, на который ведёт фронт."""

from dataclasses import dataclass
from enum import StrEnum


class ProjectStatus(StrEnum):
    draft = "draft"
    plan_pending = "plan_pending"
    plan_recognizing = "plan_recognizing"
    plan_review = "plan_review"
    plan_confirmed = "plan_confirmed"
    brief_in_progress = "brief_in_progress"
    brief_done = "brief_done"
    tz_review = "tz_review"
    tz_confirmed = "tz_confirmed"
    concept_selection = "concept_selection"
    concept_selected = "concept_selected"
    order_queued = "order_queued"


ORDER = list(ProjectStatus)

STEPS = ["План", "Анкета", "ТЗ", "Концепция", "Проект"]


@dataclass(frozen=True)
class StepInfo:
    index: int  # 1..5
    total: int
    key: str  # plan|brief|tz|concepts|finish
    label: str
    route: str  # путь относительно /app/p/{id}/
    status_label: str


_MAP: dict[ProjectStatus, tuple[int, str, str, str]] = {
    ProjectStatus.draft: (1, "plan", "plan", "Нужен план квартиры"),
    ProjectStatus.plan_pending: (1, "plan", "plan", "Ждём план квартиры"),
    ProjectStatus.plan_recognizing: (1, "plan", "plan/processing", "Распознаём план"),
    ProjectStatus.plan_review: (1, "plan", "plan/review", "Проверьте план"),
    ProjectStatus.plan_confirmed: (2, "brief", "brief", "План готов, впереди анкета"),
    ProjectStatus.brief_in_progress: (2, "brief", "brief", "Заполняете анкету"),
    ProjectStatus.brief_done: (3, "tz", "tz", "Проверяем ваши пожелания"),
    ProjectStatus.tz_review: (3, "tz", "tz", "Проверьте техническое задание"),
    ProjectStatus.tz_confirmed: (4, "concepts", "concepts", "Выберите концепцию"),
    ProjectStatus.concept_selection: (4, "concepts", "concepts", "Выберите концепцию"),
    ProjectStatus.concept_selected: (5, "finish", "finish", "Всё готово к созданию проекта"),
    ProjectStatus.order_queued: (5, "finish", "order", "Команда готовит ваш проект"),
}


def step_for(status: ProjectStatus | str) -> StepInfo:
    st = ProjectStatus(status)
    index, key, route, label = _MAP[st]
    return StepInfo(
        index=index,
        total=len(STEPS),
        key=key,
        label=STEPS[index - 1],
        route=route,
        status_label=label,
    )


# подписи для команды (админка, воронка); клиентские в _MAP обращаются к клиенту на «вы»
ADMIN_LABELS: dict[ProjectStatus, str] = {
    ProjectStatus.draft: "Черновик",
    ProjectStatus.plan_pending: "Ждём план",
    ProjectStatus.plan_recognizing: "Распознаётся план",
    ProjectStatus.plan_review: "План у клиента на проверке",
    ProjectStatus.plan_confirmed: "План подтверждён",
    ProjectStatus.brief_in_progress: "Заполняет анкету",
    ProjectStatus.brief_done: "Анкета заполнена",
    ProjectStatus.tz_review: "ТЗ у клиента на проверке",
    ProjectStatus.tz_confirmed: "ТЗ подтверждено",
    ProjectStatus.concept_selection: "Выбирает концепцию",
    ProjectStatus.concept_selected: "Концепция выбрана",
    ProjectStatus.order_queued: "Заказ создан",
}
