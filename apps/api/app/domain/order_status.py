"""Статусы заказа и допустимые переходы (docs/GENERATOR.md 7, план G7).

queued → generating → review → approved → delivered, плюс failed и cancelled. Статус меняют только
воркер генерации и действия сотрудника, и только через move.
"""

from enum import StrEnum
from typing import Protocol

from app.core.errors import ApiError


class OrderStatus(StrEnum):
    queued = "queued"
    generating = "generating"
    review = "review"
    approved = "approved"
    delivered = "delivered"
    failed = "failed"
    cancelled = "cancelled"


S = OrderStatus
NEXT: dict[OrderStatus, set[OrderStatus]] = {
    S.queued: {S.generating, S.failed, S.cancelled},
    S.generating: {S.generating, S.review, S.failed, S.cancelled},
    S.review: {S.generating, S.approved, S.cancelled},
    S.approved: {S.generating, S.delivered, S.cancelled},
    # перегенерация упала: прошлую версию можно выдать (одобрение проверит, что она есть)
    S.failed: {S.generating, S.approved, S.cancelled},
    S.delivered: set(),  # правки после выдачи не входят в продукт (SPEC 3)
    S.cancelled: set(),
}
LABELS = {
    S.queued: "В очереди",
    S.generating: "Генерируется",
    S.review: "На проверке",
    S.approved: "Одобрен",
    S.delivered: "Выдан клиенту",
    S.failed: "Ошибка генерации",
    S.cancelled: "Отменён",
}


class HasStatus(Protocol):
    status: str


def move(order: HasStatus, to: str) -> None:
    """Меняет статус или поднимает 409 bad_transition."""
    try:
        cur, nxt = OrderStatus(order.status), OrderStatus(to)
    except ValueError:
        raise ApiError(409, "bad_transition", "Такого статуса заказа нет") from None
    if nxt not in NEXT[cur]:
        raise ApiError(
            409,
            "bad_transition",
            f"Заказ «{LABELS[cur].lower()}», перевести в «{LABELS[nxt].lower()}» нельзя",
        )
    order.status = nxt.value
