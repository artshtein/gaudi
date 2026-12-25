"""Варианты расстановки комнаты для выбора дизайнером (D-092).

Решатель и так считает несколько вариантов на комнату, в проект идёт один. Остальные уходят в
отчёт генерации с рисунком: контур комнаты, проёмы, предметы. Выбор дизайнера хранится подписью
варианта (что и где стоит): номер между прогонами может поменяться, расположение нет.
"""

import hashlib
from typing import Any

from app.generator.analyze import RoomPlan
from app.generator.checks import names
from app.generator.needs import ItemSpec
from app.generator.place import Variant
from app.generator.review import REVIEWED, TOP


def signature(v: Variant) -> str:
    parts = sorted(
        f"{p.type}:{typ}:{r.x0}:{r.y0}:{r.x1}:{r.y1}:{p.rotation}"
        for p in v.placements
        for typ, r in p.parts
    )
    return hashlib.sha256("|".join(parts).encode()).hexdigest()[:16]


def find(variants: list[Variant], wanted: str) -> int | None:
    return next((i for i, v in enumerate(variants) if signature(v) == wanted), None)


def _option(plan: RoomPlan, items: list[ItemSpec], v: Variant) -> dict[str, Any]:
    labels, r0 = names() | {"kitchen": "кухня"}, plan.rect
    dropped = [
        next((it for it in items if key in (it.id, it.alt_group)), None) for key in v.dropped
    ]
    return {
        "id": signature(v),
        "items": [
            {
                "label": labels.get(typ, labels.get(p.type, "предмет")),
                "x": r.x0 - r0.x0,
                "y": r.y0 - r0.y0,
                "w": r.w,
                "h": r.h,
            }
            for p in v.placements
            for typ, r in p.parts
        ],
        "dropped": [labels.get(it.type, it.type) for it in dropped if it],
    }


def report(
    plan: RoomPlan, items: list[ItemSpec], variants: list[Variant], chosen: int, picked: bool
) -> dict[str, Any]:
    """Комната для отчёта. Пустой словарь, если выбирать не из чего."""
    shown = list(range(min(len(variants), TOP)))
    if chosen not in shown:
        shown.append(chosen)
    if len(shown) < 2 or plan.room.type not in REVIEWED:
        return {}
    return {
        "room_id": plan.room.id,
        "name": plan.room.name,
        "w": plan.rect.w,
        "h": plan.rect.h,
        "gaps": [
            {
                "side": g.side,
                "start": g.t0,
                "end": g.t1,
                "kind": "window" if g.kind == "window" else "door",
            }
            for g in plan.gaps
        ],
        "chosen": signature(variants[chosen]),
        "picked": picked,
        "options": [_option(plan, items, variants[i]) for i in shown],
    }
