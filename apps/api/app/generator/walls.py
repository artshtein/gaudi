"""Точки на стенах помещения для электрики (план G3, задача 1).

Точка в DesignModel хранится как стена + offset от её начала (центр блока) + высота. Генератор
считает в системе стороны помещения (geom: t вдоль стороны), здесь перевод туда и обратно и
свободные участки стен, где точку можно поставить на заданной высоте.
"""

from dataclasses import dataclass

from shapely.geometry import Polygon

from app.domain.apartment.model import ApartmentModel
from app.generator.analyze import LOW_OBSTACLES, RoomPlan, side_of
from app.generator.checks import footprint
from app.generator.design import Furniture
from app.generator.geom import SIDES, Side, side_length, side_point, to_side, world_to_local
from app.generator.plan.measure import along, wall_dir, wall_normal
from app.generator.rules import rule

NEAR_WALL = 100  # предмет ближе этого к стене закрывает её
OPEN_BELOW = ("desk", "kids_desk", "vanity", "dining_2", "dining_4", "dining_6", "dining_8")
LOW_OBSTACLE_H = 900  # радиатор закрывает стену до этой высоты

Span = tuple[int, int]


@dataclass(frozen=True)
class Spot:
    side: Side
    t: int


def _walls_on(m: ApartmentModel, plan: RoomPlan, side: Side) -> list[tuple[str, int, int]]:
    out = []
    for w in m.walls:
        if side_of(plan.rect, w) != side:
            continue
        a = to_side(plan.rect, side, (w.start.x, w.start.y))
        b = to_side(plan.rect, side, (w.end.x, w.end.y))
        out.append((w.id, min(a, b), max(a, b)))
    return out


def to_wall(m: ApartmentModel, plan: RoomPlan, spot: Spot) -> tuple[str, int]:
    """Стена и offset от её начала для точки на стороне помещения."""
    cands = _walls_on(m, plan, spot.side)
    if not cands:
        raise ValueError(f"у стороны {spot.side} помещения {plan.room.id} нет стены")
    wid = min(cands, key=lambda c: max(c[1] - spot.t, spot.t - c[2], 0))[0]
    w = next(x for x in m.walls if x.id == wid)
    px, py = side_point(plan.rect, spot.side, spot.t)
    ux, uy = wall_dir(w)
    return wid, max(round((px - w.start.x) * ux + (py - w.start.y) * uy), 0)


def from_wall(
    m: ApartmentModel, plan: RoomPlan, wall_id: str, offset: int
) -> tuple[Side, int] | None:
    """Сторона помещения и t для точки на стене; None, если стена не граничит с помещением."""
    w = next((x for x in m.walls if x.id == wall_id), None)
    if w is None:
        return None
    side = side_of(plan.rect, w)
    if side is None:
        return None
    t = to_side(plan.rect, side, along(w, offset))
    return (side, t) if 0 <= t <= side_length(plan.rect, side) else None


def face_point(m: ApartmentModel, wall_id: str, offset: int, room_id: str) -> tuple[int, int]:
    """Точка на грани стены со стороны помещения (для листов)."""
    w = next(x for x in m.walls if x.id == wall_id)
    room = next(r for r in m.rooms if r.id == room_id)
    c = Polygon([(p.x, p.y) for p in room.polygon]).centroid
    x, y = along(w, offset)
    nx, ny = wall_normal(w)
    s = 1 if (c.x - x) * nx + (c.y - y) * ny > 0 else -1
    h = w.thickness / 2
    return round(x + nx * h * s), round(y + ny * h * s)


def cut(spans: list[Span], a: int, b: int) -> list[Span]:
    out: list[Span] = []
    for s0, s1 in spans:
        if b <= s0 or a >= s1:
            out.append((s0, s1))
            continue
        if a > s0:
            out.append((s0, a))
        if b < s1:
            out.append((b, s1))
    return out


def free_spans(
    plan: RoomPlan, furniture: list[Furniture], h: int, ignore: tuple[str, ...] = ()
) -> dict[Side, list[Span]]:
    """Участки сторон, где можно поставить точку на высоте h (центр блока).

    Вычитаются: углы и откосы (socket.from_corner_min), проёмы, оборудование у стены, мебель у
    стены, которая выше точки (кроме столов: под ними стена открыта). ignore: id мебели, которая
    точке не мешает (розетка встроенного прибора в соседнем модуле).
    """
    corner = int(rule("electric", "socket.from_corner_min"))
    above = int(rule("electric", "socket.above_furniture_min"))
    room = plan.rect
    own = [f for f in furniture if f.room_id == plan.room.id and f.id not in ignore]
    out: dict[Side, list[Span]] = {}
    for side in SIDES:
        if side not in plan.wall_ids:
            continue
        L = side_length(room, side)
        spans: list[Span] = [(corner, L - corner)] if 2 * corner < L else []
        for g in plan.gaps:
            if g.side == side:
                spans = cut(spans, g.t0 - corner, g.t1 + corner)
        for a, b in plan.open_spans.get(side, []):
            spans = cut(spans, a - corner, b + corner)
        for r, kind in zip(plan.obstacles, plan.obstacle_kinds, strict=True):
            if kind in LOW_OBSTACLES and h >= LOW_OBSTACLE_H:
                continue
            t0, t1, d0, _ = world_to_local(room, side, r)
            if d0 <= NEAR_WALL:
                spans = cut(spans, t0 - corner, t1 + corner)
        for f in own:
            if f.size.h + above <= h or (f.type in OPEN_BELOW and h < f.size.h):
                continue
            t0, t1, d0, _ = world_to_local(room, side, footprint(f))
            if d0 <= NEAR_WALL:
                spans = cut(spans, t0, t1)
        out[side] = [s for s in spans if s[1] > s[0]]
    return out


def fit(spans: list[Span], t: int, width: int) -> int | None:
    """Ближайший к t центр блока шириной width, целиком лежащего в одном из участков."""
    best: int | None = None
    for a, b in spans:
        lo, hi = a + width // 2, b - (width - width // 2)
        if lo > hi:
            continue
        c = min(max(t, lo), hi)
        if best is None or abs(c - t) < abs(best - t):
            best = c
    return best
