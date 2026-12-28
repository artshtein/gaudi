"""Рабочая зона помещения сложной формы (D-102).

Расстановка, электрика и свет считаются в прямоугольнике. Если комната Г-образная, со скосом или с
нишей, берём самый большой прямоугольник, который целиком помещается внутри. Остаток комнаты это
свободный пол. Участки сторон без стены помечаются открытыми: к ним ничего не ставим.
"""

from collections.abc import Sequence
from itertools import pairwise
from math import hypot

from shapely.geometry import LineString, Polygon, box
from shapely.prepared import prep
from shapely.validation import make_valid

from app.generator.geom import SIDES, Rect, Side, side_length, side_point, to_side

MIN_SHARE = 0.5  # меньшая доля комнаты: зона не описывает помещение, решает дизайнер
MIN_SIDE_MM = 700
SLOPE_STEP_MM = 50  # шаг перебора вдоль скошенной стены
MAX_STEPS = 24
WALL_TOL_MM = 60  # ступенька на стыке стен разной толщины: стена остаётся одной стороной


def outline(pts: Sequence[tuple[float, float]]) -> Polygon:
    """Внутренний контур без самопересечений. Они появляются на стыке стен разной толщины вдоль
    одной линии: грани отступают на разное расстояние, и контур там складывается."""
    poly = Polygon(pts)
    if poly.is_valid:
        return poly
    fixed = make_valid(poly)
    parts = [p for p in getattr(fixed, "geoms", [fixed]) if isinstance(p, Polygon)]
    parts += [q for p in getattr(fixed, "geoms", []) for q in getattr(p, "geoms", [])]
    return max(parts, key=lambda p: p.area) if parts else poly


def _ticks(poly: Polygon) -> tuple[list[int], list[int]]:
    """Координаты, по которым может пройти граница прямоугольника: углы и точки скосов."""
    pts = list(poly.exterior.coords)
    xs, ys = set(), set()
    for (ax, ay), (bx, by) in pairwise(pts):
        xs.add(round(ax))
        ys.add(round(ay))
        slope = min(abs(bx - ax), abs(by - ay))
        if slope <= 1:
            continue
        n = min(MAX_STEPS, max(2, int(slope // SLOPE_STEP_MM)))
        for k in range(1, n):
            xs.add(round(ax + (bx - ax) * k / n))
            ys.add(round(ay + (by - ay) * k / n))
    return sorted(xs), sorted(ys)


def inscribed(poly: Polygon) -> Rect | None:
    """Самый большой прямоугольник по осям внутри помещения; None, если он не описывает комнату."""
    if not poly.is_valid or poly.is_empty:
        return None
    xs, ys = _ticks(poly)
    room = prep(poly.buffer(2, join_style="mitre"))
    cols, rows = len(xs) - 1, len(ys) - 1
    inside = [
        [room.contains(box(xs[i], ys[j], xs[i + 1], ys[j + 1])) for i in range(cols)]
        for j in range(rows)
    ]
    best: Rect | None = None
    for top in range(rows):
        free = [True] * cols
        for low in range(top, rows):
            free = [a and b for a, b in zip(free, inside[low], strict=True)]
            i = 0
            while i < cols:
                if not free[i]:
                    i += 1
                    continue
                j = i
                while j < cols and free[j]:
                    j += 1
                r = Rect(xs[i], ys[top], xs[j], ys[low + 1])
                if best is None or r.area > best.area:
                    best = r
                i = j
    if best is None or min(best.w, best.h) < MIN_SIDE_MM or best.area < MIN_SHARE * poly.area:
        return None
    return best


def open_spans(poly: Polygon, rect: Rect) -> dict[Side, list[tuple[int, int]]]:
    """Участки сторон рабочей зоны, за которыми нет стены: там продолжается комната."""
    wall = poly.exterior.buffer(WALL_TOL_MM)
    out: dict[Side, list[tuple[int, int]]] = {}
    for side in SIDES:
        L = side_length(rect, side)
        line = LineString([side_point(rect, side, 0), side_point(rect, side, L)])
        rest = line.difference(wall)
        parts = [g for g in getattr(rest, "geoms", [rest]) if not g.is_empty]
        spans = []
        for g in parts:
            a, b = sorted(to_side(rect, side, p) for p in (g.coords[0], g.coords[-1]))
            # буфер съедает по WALL_TOL_MM у каждого угла: возвращаем
            a, b = max(0, a - WALL_TOL_MM), min(L, b + WALL_TOL_MM)
            if b - a > 2 * WALL_TOL_MM:
                spans.append((a, b))
        if spans:
            out[side] = sorted(spans)
    return out


def way_in(
    rect: Rect, spans: dict[Side, list[tuple[int, int]]], door: tuple[float, float], width: int
) -> tuple[Side, int, int] | None:
    """Где в рабочую зону входят от двери из остатка комнаты: открытый участок ближе всего к ней."""
    best: tuple[float, Side, int, int] | None = None
    for side, parts in spans.items():
        for a, b in parts:
            w = min(width, b - a)
            c = min(max(to_side(rect, side, door), a + w // 2), b - (w - w // 2))
            x, y = side_point(rect, side, c)
            d = hypot(x - door[0], y - door[1])
            if best is None or d < best[0]:
                best = (d, side, c - w // 2, c - w // 2 + w)
    return best[1:] if best else None
