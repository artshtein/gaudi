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
CAP_MM = (30, 700)  # торец стены: короткая линия контура такой длины
CORNER_PT = 0.5  # концы торца на поперечных линиях контура
FILL_GAP_MM = 500  # полоса от торца: участок без штрихов не длиннее (строка легенды штампа)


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


OUTLINE_DEG = 2  # линия контура отклоняется от осей больше: косая (walls.OBLIQUE_DEG)
OUTLINE_SIDE_PX = 6  # маску по сторонам косой линии смотрим на такую глубину
OUTLINE_MIN_PT = 2  # косая линия контура короче не считается (засечки, стрелки)


Outline = tuple[tuple[float, float], tuple[float, float], bool]  # a, b (мм), в счёт ли


def hatch_outline(prims: Prims, scale: Scale) -> list[Outline]:
    """Косые линии контура стен из штриховки, мм: по одну сторону маска, по другую нет.
    Штрихи внутри полосы маской окружены с обеих сторон и не попадают. Для признака
    косых стен (walls.oblique_share): кривая стена без заливки иначе не видна (R1.2).

    Линия стиля штриха, прошедшая пробу, идёт с флагом «не в счёт»: у торцов маска рваная,
    и угловой штрих сходит за контур, но у автора vector-04 контур стен тем же пером, что
    штрих, и концы дуги под 30-60° попадают в группу штрихов. Такая линия только связывает
    цепочку (ревью задачи 4)."""
    strokes, mask = _strokes_mask(prims, scale)
    if mask is None:
        return []
    h, w = mask.shape
    k = scale.mm_per_pt
    style = {id(s) for s in strokes}
    out: list[Outline] = []
    for s in prims.segs:
        dx, dy = s.b[0] - s.a[0], s.b[1] - s.a[1]
        n = math.hypot(dx, dy)
        if n < OUTLINE_MIN_PT:
            continue
        deg = math.degrees(math.atan2(abs(dy), abs(dx)))
        if min(deg, 90 - deg) <= OUTLINE_DEG:
            continue
        nx, ny = -dy / n, dx / n
        hits = 0
        for t in (0.25, 0.5, 0.75):
            px, py = s.a[0] + dx * t, s.a[1] + dy * t
            sides = []
            for sign in (-1, 1):
                vals = []
                for d in range(1, OUTLINE_SIDE_PX + 1):
                    qx = int((px + sign * nx * d * PX_PT) / PX_PT)
                    qy = int((py + sign * ny * d * PX_PT) / PX_PT)
                    if 0 <= qx < w and 0 <= qy < h:
                        vals.append(bool(mask[qy, qx]))
                sides.append(sum(vals) / len(vals) if vals else 0.0)
            hits += int(abs(sides[0] - sides[1]) >= 0.5)
        if hits >= 2:
            out.append(((s.a[0] * k, s.a[1] * k), (s.b[0] * k, s.b[1] * k), id(s) not in style))
    return out


def _caps(prims: Prims, k: float, axis: int) -> list[tuple[float, float, float, float]]:
    """Торцы кусков стены: короткая линия контура (поперёк оси `axis`: 0 вертикальная),
    оба конца которой лежат на концах параллельных линий контура. Возвращает
    (c, lo, hi, far): координата торца, его концы и где кончаются боковые линии.

    Торцы идут и в границы сетки: последний штрих бывает далеко от торца (перегородка у
    арки на vector-04, R1.2), маска до торца не доходит, и без этой границы кусок у проёма
    пропадает. Лишняя граница сетки стену не создаёт: ячейки решает маска."""
    lo_pt, hi_pt = CAP_MM[0] / k, CAP_MM[1] / k
    along: list[tuple[float, float, float]] = []  # боковые линии: (c, lo, hi)
    caps: list[tuple[float, float, float]] = []
    for s in prims.segs:
        dx, dy = abs(s.a[0] - s.b[0]), abs(s.a[1] - s.b[1])
        xs = (min(s.a[0], s.b[0]), max(s.a[0], s.b[0]))
        ys = (min(s.a[1], s.b[1]), max(s.a[1], s.b[1]))
        if dx < 0.3 and dy > 0.3:  # вертикальная
            (caps if axis == 0 else along).append((s.a[0], *ys))
        elif dy < 0.3 and dx > 0.3:  # горизонтальная
            (along if axis == 0 else caps).append((s.a[1], *xs))

    by_c: dict[int, list[tuple[float, float, float]]] = defaultdict(list)
    for ln in along:
        by_c[round(ln[0])].append(ln)

    def far_end(c: float, at: float) -> float | None:
        """Дальний конец боковой линии на `at`, которая начинается или кончается на c."""
        best: float | None = None
        near = [ln for q in (round(at) - 1, round(at), round(at) + 1) for ln in by_c.get(q, ())]
        for lc, l0, l1 in near:
            if abs(lc - at) > CORNER_PT:
                continue
            for end, other in ((l0, l1), (l1, l0)):
                if abs(end - c) <= CORNER_PT and (best is None or abs(other - c) > abs(best - c)):
                    best = other
        return best

    out = []
    for c, lo, hi in caps:
        if not lo_pt <= hi - lo <= hi_pt:
            continue
        a, b = far_end(c, lo), far_end(c, hi)
        if a is None or b is None or (a - c) * (b - c) <= 0:
            continue
        out.append((c, lo, hi, min(a, b, key=lambda v: abs(v - c))))
    return out


Cap = tuple[float, float, float, float]  # торец: (c, lo, hi, far), пункты


def _box(axis: int, cap: Cap) -> tuple[float, float, float, float]:
    """Прямоугольник полосы торца (x0, y0, x1, y1), пункты."""
    c, lo, hi, far = cap
    a0, a1 = sorted((c, far))
    return (a0, lo, a1, hi) if axis == 0 else (lo, a0, hi, a1)


def _hatched_caps(caps: tuple[list[Cap], list[Cap]], strokes: list[Seg]) -> tuple[list[Cap], ...]:
    """Только торцы штрихованных кусков: в полосе от торца есть штрих, координаты на листе.
    Торец любого прямоугольника (мебель, ячейки таблиц, текст кривыми) иначе даёт границу
    сетки через весь лист, и число ячеек растёт квадратично; отрицательная координата
    читала бы маску с другого края."""
    mids = [((s.a[0] + s.b[0]) / 2, (s.a[1] + s.b[1]) / 2) for s in strokes]
    out: list[list[Cap]] = [[], []]
    for axis in (0, 1):
        for cap in caps[axis]:
            x0, y0, x1, y1 = _box(axis, cap)
            if min(x0, y0) >= 0 and any(x0 < mx < x1 and y0 < my < y1 for mx, my in mids):
                out[axis].append(cap)
    return out[0], out[1]


def _cap_bands(
    caps: tuple[list[Cap], ...], strokes: list[Seg], k: float
) -> list[tuple[float, float, float, float]]:
    """Полосы контура от торца до конца боковых линий, по всей длине со штрихами: внутри
    стены (x0, y0, x1, y1 в пунктах). Огрызок у арки (откос 90 × 190 мм) несёт один штрих,
    и закрытие маски его не заполняет. Проверяется по центрам ячеек сетки, а не по маске:
    у узкой ячейки рядом с торцом шаг растра больше её ширины."""
    mids = [((s.a[0] + s.b[0]) / 2, (s.a[1] + s.b[1]) / 2, s) for s in strokes]
    gap_pt = FILL_GAP_MM / k
    out = []
    for axis in (0, 1):
        for cap in caps[axis]:
            x0, y0, x1, y1 = _box(axis, cap)
            a0, a1 = (x0, x1) if axis == 0 else (y0, y1)
            spans = sorted(
                (min(s.a[axis], s.b[axis]), max(s.a[axis], s.b[axis]))
                for mx, my, s in mids
                if x0 < mx < x1 and y0 < my < y1
            )
            if spans and _dense(spans, a0, a1, gap_pt):
                out.append((x0, y0, x1, y1))
    return out


def _dense(spans: list[tuple[float, float]], lo: float, hi: float, gap: float) -> bool:
    """Штрихи идут по всей полосе lo..hi без пустых участков длиннее gap."""
    reach = lo
    for s0, s1 in spans:
        if s0 - reach > gap:
            return False
        reach = max(reach, s1)
    return hi - reach <= gap


def _refine(vals: list[float], lines: list[float]) -> list[float]:
    out = []
    for v in vals:
        near = min(lines, key=lambda x: abs(x - v), default=None)
        out.append(near if near is not None and abs(near - v) <= OUTLINE_PT else v)
    return out


_last: tuple[Prims, float, list[Seg], np.ndarray] | None = None


def _strokes_mask(prims: Prims, scale: Scale) -> tuple[list[Seg], np.ndarray | None]:
    """Штрихи и маска листа. Маску ждут и сетка, и hatch_outline: запоминаем последний
    лист (сравнение по объекту, не по id)."""
    global _last
    last = _last  # одно чтение: в inline-режиме распознавание идёт в потоках API
    if last is not None and last[0] is prims and last[1] == scale.mm_per_pt:
        return last[2], last[3]
    strokes = hatch_strokes(prims, scale)
    if not strokes:
        return strokes, None
    mask = _mask(strokes, prims.page_w, prims.page_h, _spacing(strokes))
    _last = (prims, scale.mm_per_pt, strokes, mask)
    return strokes, mask


def hatch_grid(
    prims: Prims, scale: Scale
) -> tuple[list[float], list[float], list[list[bool]]] | None:
    """Сетка в мм и флаги «ячейка внутри стены» для заштрихованных стен или None."""
    strokes, mask = _strokes_mask(prims, scale)
    if mask is None:
        return None
    caps = _hatched_caps(
        (_caps(prims, scale.mm_per_pt, 0), _caps(prims, scale.mm_per_pt, 1)), strokes
    )
    bands = _cap_bands(caps, strokes, scale.mm_per_pt)
    min_px = int(EDGE_MM / scale.mm_per_pt / PX_PT)
    vx = [s.a[0] for s in prims.segs if abs(s.a[0] - s.b[0]) < 0.3 and abs(s.a[1] - s.b[1]) > 3]
    hy = [s.a[1] for s in prims.segs if abs(s.a[1] - s.b[1]) < 0.3 and abs(s.a[0] - s.b[0]) > 3]
    k = scale.mm_per_pt
    xs_pt = sorted(
        set(_refine(_edges(mask, 0, min_px), vx))
        | _outline_edges(mask, prims, 0)
        | {c for c, _, _, _ in caps[0]}
    )
    ys_pt = sorted(
        set(_refine(_edges(mask, 1, min_px), hy))
        | _outline_edges(mask, prims, 1)
        | {c for c, _, _, _ in caps[1]}
    )
    if len(xs_pt) < 2 or len(ys_pt) < 2:
        return None
    inside = []
    for j in range(len(ys_pt) - 1):
        cy = int((ys_pt[j] + ys_pt[j + 1]) / 2 / PX_PT)
        my = (ys_pt[j] + ys_pt[j + 1]) / 2
        row = []
        for i in range(len(xs_pt) - 1):
            mx = (xs_pt[i] + xs_pt[i + 1]) / 2
            cx = int(mx / PX_PT)
            row.append(
                bool(mask[min(cy, mask.shape[0] - 1), min(cx, mask.shape[1] - 1)])
                or any(x0 < mx < x1 and y0 < my < y1 for x0, y0, x1, y1 in bands)
            )
        inside.append(row)
    return [x * k for x in xs_pt], [y * k for y in ys_pt], inside
