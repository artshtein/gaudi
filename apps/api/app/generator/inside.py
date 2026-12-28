"""Стены внутри помещения (D-110): короб шахты, ниша, перегородка, которой нет в контуре комнаты.

Контур помещения идёт по внешним стенам, поэтому отдельно стоящая внутри стенка в него не входит,
и место под ней выглядит свободным полом. Здесь такие стенки и замкнутые ими короба
превращаются в прямоугольники препятствий.
"""

from itertools import pairwise

from shapely.geometry import Point as SPoint
from shapely.geometry import Polygon, box
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union

from app.domain.apartment.model import ApartmentModel, Wall
from app.generator.geom import Rect
from app.generator.plan.measure import _wall_poly, along, opening_rect, wall_normal
from app.generator.workzone import WALL_TOL_MM, ticks

WALL_KIND = "wall"  # вид препятствия в RoomPlan.obstacle_kinds
TOUCH_MM = 2  # погрешность округления до целых мм: такое касание не пересечение
PASSABLE = ("door", "balcony_door", "arch")


def _core(w: Wall) -> Polygon:
    """Стена от узла до узла, без продления торцов."""
    nx, ny = wall_normal(w)
    h = w.thickness / 2
    a, b = (w.start.x, w.start.y), (w.end.x, w.end.y)
    return Polygon(
        [(p[0] + nx * h * s, p[1] + ny * h * s) for p, s in ((a, 1), (b, 1), (b, -1), (a, -1))]
    )


def bodies(m: ApartmentModel) -> dict[str, BaseGeometry]:
    """Тело каждой стены без проёмов дверей. На плане торец всегда продлён на полтолщины, и толстая
    стена вылезает сквозь тонкую в комнату. Здесь продлеваем только внутрь соседних стен,
    а у свободного торца целиком, как нарисовано."""
    full = {w.id: _wall_poly(w) for w in m.walls}
    out: dict[str, BaseGeometry] = {}
    for w in m.walls:
        core = _core(w)
        near = unary_union([p for k, p in full.items() if k != w.id and p.intersects(full[w.id])])
        body: BaseGeometry = core
        for cap in _polys(full[w.id].difference(core)):
            joined = cap.distance(near) <= 1
            body = unary_union([body, *_polys(cap.intersection(near) if joined else cap)])
        holes = [opening_rect(w, o) for o in m.openings if o.wall_id == w.id and o.type in PASSABLE]
        out[w.id] = body.difference(unary_union(holes)) if holes else body
    return out


def _polys(g: BaseGeometry) -> list[Polygon]:
    parts = getattr(g, "geoms", [g])
    return [p for p in parts if isinstance(p, Polygon) and not p.is_empty]


def _cover(shape: BaseGeometry, rect: Rect) -> list[Rect]:
    """Прямоугольники по осям, которые вместе закрывают фигуру внутри rect."""
    xs, ys = {rect.x0, rect.x1}, {rect.y0, rect.y1}
    for p in _polys(shape):
        px, py = ticks(p)
        xs |= {x for x in px if rect.x0 < x < rect.x1}
        ys |= {y for y in py if rect.y0 < y < rect.y1}
    out: list[Rect] = []
    open_: dict[tuple[int, int], int] = {}  # отрезок по x → верх начатого прямоугольника
    cols, rows = list(pairwise(sorted(xs))), list(pairwise(sorted(ys)))
    for y0, y1 in rows:
        spans: list[tuple[int, int]] = []
        for x0, x1 in cols:
            # касание до 1 мм это округление координат, а не стена
            deep = box(x0, y0, x1, y1).buffer(-1, join_style="mitre")
            if not deep.intersects(shape):
                continue
            if spans and spans[-1][1] == x0:
                spans[-1] = (spans[-1][0], x1)
            else:
                spans.append((x0, x1))
        for s in [s for s in open_ if s not in spans]:
            out.append(Rect(s[0], open_.pop(s), s[1], y0))
        for s in spans:
            open_.setdefault(s, y0)
    out += [Rect(s[0], top, s[1], rect.y1) for s, top in open_.items()]
    return out


def _doors(m: ApartmentModel) -> list[SPoint]:
    """Точки по обе стороны каждой двери: место, куда она ведёт, занятым не считаем."""
    walls = {w.id: w for w in m.walls}
    out = []
    for o in m.openings:
        w = walls.get(o.wall_id)
        if w is None or o.type not in PASSABLE:
            continue
        x, y = along(w, o.offset + o.width / 2)
        nx, ny = wall_normal(w)
        k = w.thickness / 2 + 100
        out += [SPoint(x + nx * k * s, y + ny * k * s) for s in (1, -1)]
    return out


def taken_by_walls(
    m: ApartmentModel, inner: Polygon, rect: Rect, solid: dict[str, BaseGeometry]
) -> list[Rect]:
    """Место внутри рабочей зоны, занятое стенками внутри помещения и коробами, которые они
    замыкают. solid: тела стен из bodies()."""
    deep = inner.buffer(-TOUCH_MM, join_style="mitre")
    inside = [b for b in solid.values() if b.intersection(deep).area > 0]
    if not inside:
        return []
    shape = unary_union(inside).intersection(inner)
    half = WALL_TOL_MM / 2  # щель уже допуска: стенки сошлись неточно, короб замкнут
    rest = inner.difference(shape).buffer(-half, join_style="mitre")
    free = [p.buffer(half, join_style="mitre") for p in _polys(rest)]
    doors = _doors(m)
    if free:
        main = max(free, key=lambda p: p.area)
        closed = [p for p in free if p is not main and not any(p.contains(d) for d in doors)]
        shape = unary_union([shape, *closed]).intersection(inner)
    return _cover(shape, rect)
