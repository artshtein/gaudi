"""Проверки модели (SPEC 4.2). Ошибка блокирует «План верный», предупреждение нет."""

import itertools
from dataclasses import asdict, dataclass
from math import hypot
from typing import Literal

from shapely.geometry import LineString, Polygon
from shapely.geometry import Point as SPoint
from shapely.ops import unary_union

from app.domain.apartment.geometry import SNAP_MM, total_area_m2, wall_length
from app.domain.apartment.model import ApartmentModel, Wall


@dataclass
class Issue:
    level: Literal["error", "warning"]
    code: str
    message: str
    element_id: str | None = None

    def dict(self) -> dict:
        return asdict(self)


def _endpoints(w: Wall):
    return [(w.start.x, w.start.y), (w.end.x, w.end.y)]


def validate(m: ApartmentModel) -> list[Issue]:
    out: list[Issue] = []
    walls = {w.id: w for w in m.walls}

    if not m.walls:
        return [Issue("error", "no_walls", "На плане нет стен")]

    # стены и связность
    lines = {w.id: LineString(_endpoints(w)) for w in m.walls}
    for w in m.walls:
        if not 50 <= w.thickness <= 800:
            out.append(
                Issue(
                    "error", "wall_thickness", f"Толщина стены {w.thickness} мм вне 50-800 мм", w.id
                )
            )
        if wall_length(w) < 100:
            out.append(Issue("error", "wall_short", "Стена короче 10 см", w.id))
        for x, y in _endpoints(w):
            p = SPoint(x, y)
            touching = [o for oid, o in lines.items() if oid != w.id and o.distance(p) <= SNAP_MM]
            if not touching:
                out.append(
                    Issue("error", "wall_dangling", "Конец стены ни с чем не соединён", w.id)
                )
                break

    # проёмы
    by_wall: dict[str, list] = {}
    for o in m.openings:
        ow = walls.get(o.wall_id)
        if ow is None:
            out.append(Issue("error", "opening_no_wall", "Проём не стоит на стене", o.id))
            continue
        length = wall_length(ow)
        if o.offset < 50 or o.offset + o.width > length - 50:
            out.append(
                Issue(
                    "error",
                    "opening_outside",
                    "Проём выходит за стену или стоит вплотную к углу",
                    o.id,
                )
            )
        if o.type in ("window", "balcony_door") and ow.kind != "exterior":
            out.append(
                Issue(
                    "error", "window_interior", "Окно можно ставить только на наружную стену", o.id
                )
            )
        if o.type == "door" and not 600 <= o.width <= 1200:
            out.append(
                Issue("error", "door_width", f"Ширина двери {o.width} мм вне 600-1200 мм", o.id)
            )
        if o.type == "window" and not 400 <= o.width <= 3000:
            out.append(
                Issue("error", "window_width", f"Ширина окна {o.width} мм вне 400-3000 мм", o.id)
            )
        by_wall.setdefault(o.wall_id, []).append(o)
    for ops in by_wall.values():
        ops.sort(key=lambda o: o.offset)
        for a, b in itertools.pairwise(ops):
            if a.offset + a.width > b.offset:
                out.append(Issue("error", "opening_overlap", "Проёмы на стене пересекаются", b.id))

    # помещения
    polys: dict[str, Polygon] = {}
    for r in m.rooms:
        poly = Polygon([(p.x, p.y) for p in r.polygon])
        if not poly.is_valid:
            out.append(Issue("error", "room_invalid", f"Контур «{r.name}» самопересекается", r.id))
            continue
        polys[r.id] = poly
    ids = list(polys)
    for i, a in enumerate(ids):
        for b in ids[i + 1 :]:
            if polys[a].intersection(polys[b]).area > 50_000:  # больше 0,05 м² по осям
                out.append(
                    Issue("error", "rooms_overlap", "Помещения накладываются друг на друга", b)
                )
    if polys:
        outline = unary_union(list(lines.values())).convex_hull.buffer(SNAP_MM)
        for rid, poly in polys.items():
            if not outline.contains(poly):
                out.append(
                    Issue("error", "room_outside", "Помещение выходит за контур квартиры", rid)
                )
    if not m.rooms:
        out.append(Issue("error", "no_rooms", "Не найдено ни одного помещения"))

    # предупреждения
    if m.meta.declared_area_m2:
        total = total_area_m2(m)
        diff = abs(total - m.meta.declared_area_m2) / m.meta.declared_area_m2
        if diff > 0.03:
            out.append(
                Issue(
                    "warning",
                    "area_mismatch",
                    f"Сумма площадей {total} м² отличается от заявленной "
                    f"{m.meta.declared_area_m2} м² на {diff:.0%}",
                )
            )
    sewers = [f for f in m.fixed if f.type == "riser_sewer"]
    for r in m.rooms:
        if r.type in ("bathroom", "toilet", "bathroom_combined", "laundry"):
            c = polys[r.id].centroid if r.id in polys else None
            if c is not None and not any(
                hypot(f.position.x - c.x, f.position.y - c.y) <= 5000 for f in sewers
            ):
                out.append(
                    Issue(
                        "warning",
                        "wet_no_riser",
                        f"Рядом с «{r.name}» не отмечен стояк канализации",
                        r.id,
                    )
                )
        if r.type == "other":
            out.append(Issue("warning", "room_untyped", f"Укажите тип помещения «{r.name}»", r.id))
    for w in m.walls:
        dx, dy = abs(w.end.x - w.start.x), abs(w.end.y - w.start.y)
        if dx and dy and min(dx, dy) / max(dx, dy) < 0.035:
            out.append(Issue("warning", "wall_skew", "Стена почти, но не совсем ровная", w.id))
    return out


def has_errors(issues: list[Issue]) -> bool:
    return any(i.level == "error" for i in issues)
