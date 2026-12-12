"""Каталог-заглушка (D-002, план G6, задача 2): исполнение позиций в трёх ценовых уровнях.

Файл packages/catalog/catalog.yaml. Цен и брендов нет; лист 29 показывает, как может быть сделана
каждая позиция в эконом, стандарте и премиуме.
"""

import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from app.core.config import get_settings
from app.generator.design import DesignModel, Tiers

APPLIANCES = (
    "kitchen_sink",
    "kitchen_hob",
    "kitchen_fridge",
    "kitchen_dishwasher",
    "kitchen_washer",
)
DASH = "—"


@lru_cache
def load() -> dict[str, Any]:
    path = Path(get_settings().packages_dir) / "catalog" / "catalog.yaml"
    data: dict[str, Any] = yaml.safe_load(path.read_text())
    return data


def key_for(furniture_type: str) -> str:
    """Модули кухни без техники сворачиваются в одну позицию «кухонный гарнитур»."""
    if furniture_type.startswith("kitchen_") and furniture_type not in APPLIANCES:
        return "kitchen"
    return furniture_type


def entry(section: str, key: str) -> dict[str, str]:
    got = load()[section].get(key)
    if got is None:
        return {"name": key, "budget": DASH, "mid": DASH, "premium": DASH}
    return {k: str(got.get(k, DASH)) for k in ("name", "budget", "mid", "premium")}


def tiers(section: str, key: str) -> Tiers:
    e = entry(section, key)
    return Tiers(budget=e["budget"], mid=e["mid"], premium=e["premium"])


def fill(design: DesignModel) -> None:
    """Исполнение по уровням каждому предмету мебели."""
    for f in design.furniture:
        f.tiers = tiers("furniture", key_for(f.type))


@dataclass
class Row:
    key: str
    name: str
    size: str
    count: int
    rooms: list[str]
    budget: str
    mid: str
    premium: str


def rows(design: DesignModel, room_names: dict[str, str]) -> list[Row]:
    """Строки спецификации: одинаковые предметы одного типоразмера одной строкой, кухня одной
    строкой на гарнитур с общей длиной, светильники по видам."""
    out: dict[tuple[str, str], Row] = {}

    def add(section: str, key: str, size: str, rid: str, n: int = 1) -> None:
        r = out.get((key, size))
        if r is None:
            e = entry(section, key)
            r = out[(key, size)] = Row(
                key, e["name"], size, 0, [], e["budget"], e["mid"], e["premium"]
            )
        r.count += n
        name = room_names.get(rid, rid)
        if name not in r.rooms:
            r.rooms.append(name)

    kitchen_room = ""
    for f in design.furniture:
        k = key_for(f.type)
        if k == "kitchen":
            kitchen_room = f.room_id
            continue
        add("furniture", k, f"{f.size.w}×{f.size.d}×{f.size.h}", f.room_id)
    if kitchen_room:  # длина гарнитура по модулям нижнего ряда, с техникой
        length = sum(m.w for m in design.kitchen.run) if design.kitchen else 0
        add("furniture", "kitchen", f"длина {length}" if length else "", kitchen_room)
    for x in design.electric.lights:
        add("lights", x.kind, "", x.room_id)
    order = list(load()["furniture"]) + list(load()["lights"])
    return sorted(
        out.values(),
        key=lambda r: (
            order.index(r.key) if r.key in order else len(order),
            [int(n) for n in re.findall(r"\d+", r.size)],  # 800× раньше 1200×
        ),
    )
