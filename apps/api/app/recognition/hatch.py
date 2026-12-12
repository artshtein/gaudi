"""Стены, нарисованные штриховкой (монолит, кирпич в ГОСТ-оформлении), а не заливкой.

Штрихи одного стиля (цвет, толщина) под 30-60° идут от одной границы стены до другой.
Растеризуем их, закрываем щели между штрихами (дилатация, затем эрозия) и получаем маску
стен. Границы сетки берём там, где маска меняется вдоль длинной прямой, и уточняем по
ближайшим осевым линиям контура: так толщина стены точная, а не с шагом растра.
"""

import itertools
import math
from collections import defaultdict

import numpy as np

from app.recognition.scale import Scale
from app.recognition.types import Prims, Seg

MIN_STROKES = 60  # меньше штрихов одного стиля: это не стены, а значок или легенда
MAX_STROKE_MM = 1100  # штрих поперёк стены 700 мм под 45° короче
PX_PT = 0.5  # шаг растра, пункты
EDGE_MM = (
    60  # граница сетки: маска меняется вдоль прямой хотя бы на такой длине (торец тонкой стены)
)
TICK_ON_PT = 0.7  # середина засечки на размерной линии
SIDE_PX = 20  # маску по сторонам линии контура смотрим на такую глубину: штрихи у торца рваные
SIDE_DIFF = 0.3  # доля маски по одну сторону больше, чем по другую
OUTLINE_PT = 1.5  # граница маски ближе к осевой линии контура: берём линию


def _diagonal(s: Seg) -> bool:
    dx, dy = s.b[0] - s.a[0], s.b[1] - s.a[1]
    ang = math.degrees(math.atan2(dy, dx)) % 180
    return 30 <= ang <= 60 or 120 <= ang <= 150


def _tick_index(segs: list[Seg]) -> tuple[dict[int, list[Seg]], dict[int, list[Seg]]]:
    hor: dict[int, list[Seg]] = defaultdict(list)
    ver: dict[int, list[Seg]] = defaultdict(list)
    for s in segs:
        if abs(s.a[1] - s.b[1]) < 0.3 and abs(s.a[0] - s.b[0]) > 3:
            hor[round(s.a[1])].append(s)
        elif abs(s.a[0] - s.b[0]) < 0.3 and abs(s.a[1] - s.b[1]) > 3:
            ver[round(s.a[0])].append(s)
    return hor, ver


def _is_tick(s: Seg, hor: dict[int, list[Seg]], ver: dict[int, list[Seg]]) -> bool:
    """Засечка размерной линии: середина штриха лежит на осевой линии."""
    mx, my = (s.a[0] + s.b[0]) / 2, (s.a[1] + s.b[1]) / 2
    for k in (round(my) - 1, round(my), round(my) + 1):
        for h in hor.get(k, ()):
            if abs(h.a[1] - my) <= TICK_ON_PT and min(h.a[0], h.b[0]) <= mx <= max(h.a[0], h.b[0]):
                return True
    for k in (round(mx) - 1, round(mx), round(mx) + 1):
        for v in ver.get(k, ()):
            if abs(v.a[0] - mx) <= TICK_ON_PT and min(v.a[1], v.b[1]) <= my <= max(v.a[1], v.b[1]):
                return True
    return False


def hatch_strokes(prims: Prims, scale: Scale) -> list[Seg]:
    """Штрихи стен: самая многочисленная группа диагональных отрезков одного стиля,
    кроме засечек размерных линий."""
    groups: dict[tuple, list[Seg]] = defaultdict(list)
    max_pt = MAX_STROKE_MM / scale.mm_per_pt
    hor, ver = _tick_index(prims.segs)
    for s in prims.segs:
        if _diagonal(s) and 2 < math.dist(s.a, s.b) <= max_pt and not _is_tick(s, hor, ver):
            groups[(round(s.width, 2), s.color)].append(s)
    best = max(groups.values(), key=len, default=[])
    return best if len(best) >= MIN_STROKES else []


def _spacing(strokes: list[Seg]) -> float:
    """Шаг штриховки, пункты: медиана расстояний до ближайшего параллельного штриха."""
    offs = []
    for s in strokes:
        dx, dy = s.b[0] - s.a[0], s.b[1] - s.a[1]
        n = math.hypot(dx, dy)
        offs.append((round(dx / n, 1), round(dy / n, 1), (s.a[0] * dy - s.a[1] * dx) / n))
    by_dir: dict[tuple, list[float]] = defaultdict(list)
    for ux, uy, o in offs:
        by_dir[(abs(ux), ux * uy > 0)].append(o)
    gaps = []
    for vals in by_dir.values():
        vals.sort()
        gaps += [b - a for a, b in itertools.pairwise(vals) if b - a > 0.3]
    return float(np.median(gaps)) if gaps else 3.0


def _shift_or(m: np.ndarray, r: int, axis: int) -> np.ndarray:
    out = m.copy()
    for k in range(1, r + 1):
        out |= np.roll(m, k, axis) | np.roll(m, -k, axis)
    return out


def _shift_and(m: np.ndarray, r: int, axis: int) -> np.ndarray:
    out = m.copy()
    for k in range(1, r + 1):
        out &= np.roll(m, k, axis) & np.roll(m, -k, axis)
    return out


def _mask(strokes: list[Seg], w: float, h: float, spacing: float) -> np.ndarray:
    nx, ny = int(w / PX_PT) + 2, int(h / PX_PT) + 2
    m = np.zeros((ny, nx), dtype=bool)
    for s in strokes:
        n = max(2, int(math.dist(s.a, s.b) / (PX_PT / 2)))
        t = np.linspace(0, 1, n)
        xs = ((s.a[0] + (s.b[0] - s.a[0]) * t) / PX_PT).astype(int)
        ys = ((s.a[1] + (s.b[1] - s.a[1]) * t) / PX_PT).astype(int)
        m[np.clip(ys, 0, ny - 1), np.clip(xs, 0, nx - 1)] = True
    r = math.ceil(spacing * 0.75 / PX_PT) + 1
    closed = _shift_or(_shift_or(m, r, 0), r, 1)
    return _shift_and(_shift_and(closed, r, 0), r, 1)


def _edges(mask: np.ndarray, axis: int, min_px: int) -> list[float]:
    """Координаты (пункты) прямых, вдоль которых маска меняется на длине >= min_px."""
    d = np.abs(np.diff(mask.astype(np.int8), axis=1 - axis))
    counts = d.sum(axis=axis)
    return [(i + 1) * PX_PT for i in np.nonzero(counts >= min_px)[0]]


def _outline_edges(mask: np.ndarray, prims: Prims, axis: int) -> set[float]:
    """Линии контура, по разные стороны от которых маска разная: торец тонкой перегородки
    штрихи режут косо, и по сумме изменений маски его граница не видна."""
    out = set()
    h, w = mask.shape
    for s in prims.segs:
        if axis == 0:  # вертикальная линия: x постоянен
            if abs(s.a[0] - s.b[0]) >= 0.3 or abs(s.a[1] - s.b[1]) <= 3:
                continue
            c, lo, hi = s.a[0], *sorted((s.a[1], s.b[1]))
        else:
            if abs(s.a[1] - s.b[1]) >= 0.3 or abs(s.a[0] - s.b[0]) <= 3:
                continue
            c, lo, hi = s.a[1], *sorted((s.a[0], s.b[0]))
        diff = 0
        n = 5
        mid = int(c / PX_PT)
        for t in range(n):
            along = int((lo + (hi - lo) * (t + 0.5) / n) / PX_PT)
            sides = []
            for sign in (-1, 1):
                span = range(mid + sign, mid + sign * (SIDE_PX + 1), sign)
                vals = [
                    bool(mask[along, q] if axis == 0 else mask[q, along])
                    for q in span
                    if 0 <= q < (w if axis == 0 else h) and 0 <= along < (h if axis == 0 else w)
                ]
                sides.append(sum(vals) / len(vals) if vals else 0.0)
            diff += int(abs(sides[0] - sides[1]) >= SIDE_DIFF)
        if diff >= 4:
            out.add(c)
    return out


def _refine(vals: list[float], lines: list[float]) -> list[float]:
    out = []
    for v in vals:
        near = min(lines, key=lambda x: abs(x - v), default=None)
        out.append(near if near is not None and abs(near - v) <= OUTLINE_PT else v)
    return out


def hatch_grid(
    prims: Prims, scale: Scale
) -> tuple[list[float], list[float], list[list[bool]]] | None:
    """Сетка в мм и флаги «ячейка внутри стены» для заштрихованных стен или None."""
    strokes = hatch_strokes(prims, scale)
    if not strokes:
        return None
    mask = _mask(strokes, prims.page_w, prims.page_h, _spacing(strokes))
    min_px = int(EDGE_MM / scale.mm_per_pt / PX_PT)
    vx = [s.a[0] for s in prims.segs if abs(s.a[0] - s.b[0]) < 0.3 and abs(s.a[1] - s.b[1]) > 3]
    hy = [s.a[1] for s in prims.segs if abs(s.a[1] - s.b[1]) < 0.3 and abs(s.a[0] - s.b[0]) > 3]
    xs_pt = sorted(set(_refine(_edges(mask, 0, min_px), vx)) | _outline_edges(mask, prims, 0))
    ys_pt = sorted(set(_refine(_edges(mask, 1, min_px), hy)) | _outline_edges(mask, prims, 1))
    if len(xs_pt) < 2 or len(ys_pt) < 2:
        return None
    k = scale.mm_per_pt
    inside = []
    for j in range(len(ys_pt) - 1):
        cy = int((ys_pt[j] + ys_pt[j + 1]) / 2 / PX_PT)
        row = []
        for i in range(len(xs_pt) - 1):
            cx = int((xs_pt[i] + xs_pt[i + 1]) / 2 / PX_PT)
            row.append(bool(mask[min(cy, mask.shape[0] - 1), min(cx, mask.shape[1] - 1)]))
        inside.append(row)
    return [x * k for x in xs_pt], [y * k for y in ys_pt], inside
