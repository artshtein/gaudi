"""Шаг walls: куски стен из залитых контуров листа (SPEC 6.3, план R1 задача 3).

Контуры стен на листе общие (вся несущая коробка одним многоугольником), поэтому режем их
сеткой по координатам вершин. Ячейка внутри стены относится к горизонтальной стене, если
сплошная толщина по вертикали 80-700 мм и вдоль по горизонтали она длиннее толщины;
к вертикальной так же наоборот. Узлы (углы, примыкания) не попадают ни туда, ни туда:
концы стен до осей соседних достраивает сборка. Разрывы в куске это проёмы (задача 4).
"""

import itertools
import math
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import Literal

from shapely.geometry import LineString, Point, Polygon
from shapely.ops import unary_union

from app.recognition.budget import check
from app.recognition.hatch import hatch_grid
from app.recognition.scale import Scale
from app.recognition.types import Prims, Pt

# толщина стены, мм: перегородки в обмерах бывают 65-75, на растре такая это 7 px, то есть 59
T_MIN, T_MAX = 55, 700
DARK = 0.8  # заливка стены темнее (яркость 0-1)
BLACK = 0.1  # заливка темнее: чёрная
RECT_FILL = 0.8  # контур стены занимает почти весь свой габарит (треугольник шахты половину)
SNAP_MM = 10  # координаты сетки ближе этого склеиваются
AXIS_MM = 30  # оси ближе: один и тот же кусок
MIN_LEN = 150  # кусок короче не стена (заглушка, засечка)
JAMB_MIN = 60  # откос у угла бывает короче
MIN_AREA_MM2 = 80 * 400  # группы контуров меньше не стены (стояки, щиты, мебель)
TOUCH_GAP = 2  # мм между габаритами: контуры одной заливки касаются
GROUP_CELL = 1000  # ячейка поиска соседей, мм
ASPECT = 2.5  # кусок стены длиннее своей толщины хотя бы во столько раз
ASPECT_ALONE = 4  # то же для отдельного контура без длинной стены, если он ни во что не упирается
GROW_STEP = 25  # шаг дорастания конца по заливке, мм
GROW_MAX = 1000
BRIDGE_STEP = 50  # шаг проверки заливки на оси между кусками, мм
OPENING_MAX = 3000  # проём шире не бывает: соседние куски через него одна стена
OPENING_MIN = 500  # проём уже не бывает: такой зазор между кусками не проём
BOX_MM = 150  # торец стенки короба шахты от оси стены не дальше
BOX_LEN = 1500  # стенка короба короче; длинная поперечная стена это Т-узел, не короб
UNION_MM = 80  # щель между частями углового блока: уступ на растре 100 dpi смазан на 5 px
TOUCH_MM = 50  # торец перегородки ближе к соседней стене: примыкание
MAIN_LEN = 1500  # куски длиннее: ядро плана, от них растёт связность
NEAR_MM = 1300  # кусок ближе к плану часть плана: простенок за окном 1200 мм у угла


@dataclass(frozen=True)
class WallCand:
    a: tuple[int, int]  # мм, ось куска; у горизонтального a.y == b.y
    b: tuple[int, int]
    thickness: int
    source: Literal["fill", "hatch"]
    confidence: float
    tag: str = ""  # "glazing": откос остекления (R1.2); такие куски не лесенка
    # дотянут через короб или узел (_close_boxes, _bridge): заливкой покрыт не целиком
    # по построению, drop_staircase правило покрытия к нему не применяет (R1.2)
    extended: bool = False


def _brightness(c: tuple[float, float, float]) -> float:
    return 0.299 * c[0] + 0.587 * c[1] + 0.114 * c[2]


def _inside(p: Pt, poly: list[Pt]) -> bool:
    x, y = p
    n, ok = len(poly), False
    for i in range(n):
        (x0, y0), (x1, y1) = poly[i], poly[(i + 1) % n]
        if (y0 > y) != (y1 > y) and x < x0 + (y - y0) * (x1 - x0) / (y1 - y0):
            ok = not ok
    return ok


def _area(poly: list[Pt]) -> float:
    return (
        abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(poly, poly[1:] + poly[:1], strict=True)))
        / 2
    )


def _snap(vals: list[float]) -> list[float]:
    out: list[float] = []
    for v in sorted(vals):
        if not out or v - out[-1] > SNAP_MM:
            out.append(v)
    return out


def wall_polys(prims: Prims, scale: Scale) -> list[list[Pt]]:
    """Контуры стен в мм: тёмная заливка и площадь не меньше MIN_AREA_MM2."""
    k = scale.mm_per_pt
    raw: dict[tuple, list[list[Pt]]] = defaultdict(list)
    for p in prims.polys:
        if _brightness(p.fill) >= DARK:
            continue
        raw[tuple(round(c, 2) for c in p.fill or ())].append([(x * k, y * k) for x, y in p.points])
    # заливку стены ArchiCAD режет на куски по узлам: откос у угла бывает 200×100 мм.
    # Порог площади считаем по группе касающихся контуров одного цвета
    by_color = {c: kept for c, ps in raw.items() if (kept := _big_groups(ps))}
    if not by_color:
        return []
    has_grey = any(_brightness(c) >= BLACK for c in by_color)
    # чёрным залиты и стены (монолит), и значки (шахта, вентканал). При серых стенах чёрный
    # контур остаётся, только если он похож на стену: почти прямоугольник и вытянут
    return [
        m
        for c, ps in by_color.items()
        for m in ps
        if _brightness(c) >= BLACK or not has_grey or _wall_like(m)
    ]


def _big_groups(polys: list[list[Pt]]) -> list[list[Pt]]:
    """Контуры из групп касающихся (габариты ближе TOUCH_GAP) с общей площадью ≥ MIN_AREA_MM2."""
    boxes = [
        (min(x for x, _ in p), min(y for _, y in p), max(x for x, _ in p), max(y for _, y in p))
        for p in polys
    ]
    parent = list(range(len(polys)))

    def root(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    cells: dict[tuple[int, int], list[int]] = defaultdict(list)
    for i, (x0, y0, x1, y1) in enumerate(boxes):
        for cx in range(int(x0 // GROUP_CELL), int(x1 // GROUP_CELL) + 1):
            for cy in range(int(y0 // GROUP_CELL), int(y1 // GROUP_CELL) + 1):
                for j in cells[(cx, cy)]:
                    a, b = boxes[i], boxes[j]
                    if (
                        a[0] - TOUCH_GAP <= b[2]
                        and b[0] - TOUCH_GAP <= a[2]
                        and a[1] - TOUCH_GAP <= b[3]
                        and b[1] - TOUCH_GAP <= a[3]
                        and _touch(polys[i], polys[j])
                    ):
                        parent[root(i)] = root(j)
                cells[(cx, cy)].append(i)
    area: dict[int, float] = defaultdict(float)
    for i, p in enumerate(polys):
        area[root(i)] += _area(p)
    return [p for i, p in enumerate(polys) if area[root(i)] >= MIN_AREA_MM2]


def _seg_dist(p: Pt, a: Pt, b: Pt) -> float:
    dx, dy = b[0] - a[0], b[1] - a[1]
    n = dx * dx + dy * dy
    t = 0.0 if n == 0 else max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / n))
    return math.hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dy)


def _touch(p: list[Pt], q: list[Pt]) -> bool:
    """Контуры касаются: вершина одного ближе TOUCH_GAP к ребру другого. Габариты Г-образного
    контура накрывают стояк внутри, а касания нет."""
    check()
    for u, v in ((p, q), (q, p)):
        edges = list(zip(v, v[1:] + v[:1], strict=True))
        if any(_seg_dist(pt, a, b) <= TOUCH_GAP for pt in u for a, b in edges):
            return True
    return False


def _wall_like(poly: list[Pt]) -> bool:
    xs, ys = [x for x, _ in poly], [y for _, y in poly]
    w, h = max(xs) - min(xs), max(ys) - min(ys)
    if min(w, h) <= 0:
        return False
    return _area(poly) >= RECT_FILL * w * h and max(w, h) >= ASPECT * min(w, h)


def _runs(flags: list[bool]) -> list[tuple[int, int]]:
    """Отрезки подряд идущих True: [(начало, конец включительно)]."""
    out, start = [], None
    for i, f in enumerate([*flags, False]):
        if f and start is None:
            start = i
        elif not f and start is not None:
            out.append((start, i - 1))
            start = None
    return out


def _cells_inside(xs: list[float], ys: list[float], polys: list[list[Pt]]) -> list[list[bool]]:
    out = []
    for j in range(len(ys) - 1):
        check()  # растр: сетка из тысяч координат считается минутами (budget.py)
        out.append(
            [
                any(_inside(((xs[i] + xs[i + 1]) / 2, (ys[j] + ys[j + 1]) / 2), p) for p in polys)
                for i in range(len(xs) - 1)
            ]
        )
    return out


def _strips(
    xs: list[float], ys: list[float], inside: list[list[bool]], source: Literal["fill", "hatch"]
) -> list[WallCand]:
    """Тонкие длинные полосы сетки: ячейка (i, j) между xs[i]..xs[i+1] и ys[j]..ys[j+1]."""
    nx, ny = len(xs) - 1, len(ys) - 1
    # сплошные протяжённости через ячейку: по строке (вдоль x) и по столбцу (вдоль y)
    row_span = [[(0, 0)] * nx for _ in range(ny)]  # (i0, i1)
    col_span = [[(0, 0)] * nx for _ in range(ny)]  # (j0, j1)
    for j in range(ny):
        for i0, i1 in _runs(inside[j]):
            for i in range(i0, i1 + 1):
                row_span[j][i] = (i0, i1)
    for i in range(nx):
        for j0, j1 in _runs([inside[j][i] for j in range(ny)]):
            for j in range(j0, j1 + 1):
                col_span[j][i] = (j0, j1)

    def horiz(i: int, j: int) -> bool:
        if not inside[j][i]:
            return False
        j0, j1 = col_span[j][i]
        i0, i1 = row_span[j][i]
        t = ys[j1 + 1] - ys[j0]
        return T_MIN <= t <= T_MAX and xs[i1 + 1] - xs[i0] > t

    def vert(i: int, j: int) -> bool:
        if not inside[j][i]:
            return False
        j0, j1 = col_span[j][i]
        i0, i1 = row_span[j][i]
        t = xs[i1 + 1] - xs[i0]
        return T_MIN <= t <= T_MAX and ys[j1 + 1] - ys[j0] > t

    out: list[WallCand] = []
    seen: set[tuple] = set()
    # горизонтальные куски: подряд идущие ячейки строки с одной и той же полосой по y
    for j in range(ny):
        i = 0
        while i < nx:
            if not horiz(i, j):
                i += 1
                continue
            band = col_span[j][i]
            k = i
            while k + 1 < nx and horiz(k + 1, j) and col_span[j][k + 1] == band:
                k += 1
            key = ("h", band, i, k)
            if key not in seen:
                seen.add(key)
                y0, y1 = ys[band[0]], ys[band[1] + 1]
                # откос у угла: торец упирается в ячейку поперечной стены, длина от JAMB_MIN
                jamb = (i > 0 and vert(i - 1, j)) or (k + 1 < nx and vert(k + 1, j))
                if xs[k + 1] - xs[i] >= (JAMB_MIN if jamb else MIN_LEN):
                    yc = round((y0 + y1) / 2)
                    out.append(
                        WallCand(
                            (round(xs[i]), yc), (round(xs[k + 1]), yc), round(y1 - y0), source, 1.0
                        )
                    )
            i = k + 1
    for i in range(nx):
        j = 0
        while j < ny:
            if not vert(i, j):
                j += 1
                continue
            band = row_span[j][i]
            k = j
            while k + 1 < ny and vert(i, k + 1) and row_span[k + 1][i] == band:
                k += 1
            key = ("v", band, j, k)
            if key not in seen:
                seen.add(key)
                x0, x1 = xs[band[0]], xs[band[1] + 1]
                jamb = (j > 0 and horiz(i, j - 1)) or (k + 1 < ny and horiz(i, k + 1))
                if ys[k + 1] - ys[j] >= (JAMB_MIN if jamb else MIN_LEN):
                    xc = round((x0 + x1) / 2)
                    out.append(
                        WallCand(
                            (xc, round(ys[j])), (xc, round(ys[k + 1])), round(x1 - x0), source, 1.0
                        )
                    )
            j = k + 1
    return out


def detect_walls(prims: Prims, scale: Scale) -> list[WallCand]:
    if scale.mm_per_pt <= 0:
        return []
    polys = wall_polys(prims, scale)
    out: list[WallCand] = []
    if polys:
        xs = _snap([x for p in polys for x, _ in p])
        ys = _snap([y for p in polys for _, y in p])
        out = _split_mixed(_strips(xs, ys, _cells_inside(xs, ys, polys), "fill"), polys)
    if (hatch := hatch_grid(prims, scale)) is not None:
        out += [c for c in _strips(*hatch, "hatch") if not _covered(c, out)]
    k = scale.mm_per_pt
    arcs = [((a.center[0] * k, a.center[1] * k), a.radius * k) for a in prims.arcs]
    out = _close_boxes(_grow(_bridge(_merge(_drop_symbols(out, polys)), polys), polys), arcs)
    return out + _glazing(prims, k, out)


def _owner(pt: Pt, polys: list[list[Pt]]) -> int:
    return next((k for k, p in enumerate(polys) if _inside(pt, p)), -1)


def _split_mixed(cands: list[WallCand], polys: list[list[Pt]]) -> list[WallCand]:
    """Полоса из двух заливок вплотную (перегородка 90 и стена 300 на vector-04) сетка видит
    одной толщиной 390. Если одна заливка уходит за торец полосы, а другая нет, это разные
    стены: полоса делится по их границе. Стена с облицовкой одной длины не делится."""
    out: list[WallCand] = []
    for c in cands:
        parts = _split_one(c, polys)
        out += parts if parts else [c]
    return out


CUT_PROBE = 5  # владелец заливки по обе стороны среза смотрим так близко к нему


def _split_one(c: WallCand, polys: list[list[Pt]]) -> list[WallCand]:
    hor = c.a[1] == c.b[1]
    ax = 1 if hor else 0  # поперёк полосы
    lo, hi = sorted((c.a[1 - ax], c.b[1 - ax]))
    c0, c1 = c.a[ax] - c.thickness / 2, c.a[ax] + c.thickness / 2
    mid = (lo + hi) / 2
    tail = T_MAX + TOUCH_MM  # заливка за торцом дальше: самостоятельная стена, а не слой

    def at(across: float, along: float) -> Pt:
        return (along, across) if hor else (across, along)

    # срез только по вершинам заливок, которые сами лежат на полосе
    near = [
        p
        for p in polys
        if min(q[ax] for q in p) < c1
        and max(q[ax] for q in p) > c0
        and min(q[1 - ax] for q in p) < hi
        and max(q[1 - ax] for q in p) > lo
    ]
    cuts = sorted({q[ax] for p in near for q in p if c0 + T_MIN <= q[ax] <= c1 - T_MIN})
    for cut in cuts:
        k0, k1 = _owner(at((c0 + cut) / 2, mid), near), _owner(at((cut + c1) / 2, mid), near)
        if k0 < 0 or k1 < 0 or k0 == k1:
            continue
        if (
            _owner(at(cut - CUT_PROBE, mid), near) != k0
            or _owner(at(cut + CUT_PROBE, mid), near) != k1
        ):
            continue  # вершина не на границе двух заливок
        # заливка продолжается по оси своей части за торец: перегородка 90 на vector-04
        # идёт дальше на 3390 мм. Утеплитель, огибающий угол, дальше толщины стены не уходит
        tails = []
        for k, (a0, a1) in ((k0, (c0, cut)), (k1, (cut, c1))):
            axis = (a0 + a1) / 2
            tails.append(
                (
                    _inside(at(axis, lo - tail), near[k]),
                    _inside(at(axis, hi + tail), near[k]),
                )
            )
        if tails[0] == tails[1]:
            continue
        out = []
        for a0, a1 in ((c0, cut), (cut, c1)):
            axis = (a0 + a1) / 2
            pa, pb = at(axis, lo), at(axis, hi)
            out.append(
                WallCand(
                    (round(pa[0]), round(pa[1])),
                    (round(pb[0]), round(pb[1])),
                    round(a1 - a0),
                    c.source,
                    c.confidence,
                )
            )
        return out
    return []


SAME_GAP = 30  # совпадение концов линий
GLAZING_T = (60, 300)  # остекление балкона: полоса без заливки такой толщины
GLAZING_MIN = 1000  # и такой длины
JAMB_REACH = 300  # крайняя рама остекления от поперечной стены не дальше


def slanted_glazing(
    prims: Prims, scale: Scale, walls: list[WallCand], slanted: list[WallCand]
) -> list[WallCand]:
    """Остекление, которое одним концом упирается в косую стену (балкон raster-04, D-109).
    Косые стены находятся позже осевых, поэтому это второй проход."""
    return _glazing(prims, scale.mm_per_pt, walls, slanted) if slanted else []


def _glazing(
    prims: Prims, k: float, walls: list[WallCand], slanted: Sequence[WallCand] = ()
) -> list[WallCand]:
    """Остекление балкона рисуют полосой без заливки: две грани, внутри стекло и рамы
    (vector-04: грани y 1993 и 2093, стекло 2043, три створки). Полоса между двумя
    поперечными стенами, не покрытая стеной, продолжающая наружную стену вровень по
    грани и открытая наружу с одной стороны, становится стеной: два откоса от поперечных
    стен до крайних рам, разрыв между ними найдёт поиск окон."""
    segs = [((s.a[0] * k, s.a[1] * k), (s.b[0] * k, s.b[1] * k)) for s in prims.segs]
    hor = [
        (a[1], min(a[0], b[0]), max(a[0], b[0]))
        for a, b in segs
        if abs(a[1] - b[1]) <= 1 and abs(a[0] - b[0]) >= GLAZING_MIN
    ]
    ver = [
        (a[0], min(a[1], b[1]), max(a[1], b[1]))
        for a, b in segs
        if abs(a[0] - b[0]) <= 1 and abs(a[1] - b[1]) >= GLAZING_MIN
    ]
    short = [  # всё, что поперёк и вдоль внутри полосы: стекло и рамы
        (abs(a[1] - b[1]) <= 1, a, b) for a, b in segs
    ]
    out: list[WallCand] = []
    for is_hor, group in ((True, hor), (False, ver)):
        group = sorted(group)
        for i, (y0, a0, a1) in enumerate(group):
            for y1, b0, b1 in group[i + 1 :]:
                t = y1 - y0
                if t > GLAZING_T[1]:
                    break
                lo, hi = max(a0, b0), min(a1, b1)
                if t < GLAZING_T[0] or hi - lo < GLAZING_MIN:
                    continue
                band = _glazing_band(is_hor, (y0 + y1) / 2, t, lo, hi, short, walls, slanted)
                if band and not any(_same(band[0], o) for o in out):
                    out += band
    return out


def glazing_points(walls: list[WallCand]) -> list[tuple[float, float]]:
    """Середины откосов остекления и ограждения (parapet.py), мм листа: по ним
    rooms.label_rooms узнаёт балкон без подписи."""
    return [
        ((w.a[0] + w.b[0]) / 2, (w.a[1] + w.b[1]) / 2)
        for w in walls
        if w.tag in ("glazing", "parapet")
    ]


def _same(a: WallCand, b: WallCand) -> bool:
    return a.a == b.a and a.b == b.b


def _glazing_band(
    hor: bool,
    axis: float,
    t: float,
    lo: float,
    hi: float,
    segs: list[tuple[bool, Pt, Pt]],
    walls: list[WallCand],
    slanted: Sequence[WallCand] = (),
) -> list[WallCand]:
    def along(p: Pt) -> float:
        return p[0] if hor else p[1]

    def across(p: Pt) -> float:
        return p[1] if hor else p[0]

    # стекло: линия вдоль внутри полосы
    if not any(
        h == hor
        and abs(across(a) - axis) < t / 2 - 5
        and min(along(a), along(b)) >= lo - SAME_GAP
        and max(along(a), along(b)) <= hi + SAME_GAP
        and abs(along(a) - along(b)) >= 300
        for h, a, b in segs
    ):
        return []

    def cross_at(x: float) -> float | None:
        """Ось поперечной стены у конца полосы (None: стены нет). По пролёту допуск в
        полтолщины стены: у штриховки ячейка угла не входит ни в одну полосу, и
        поперечная стена начинается от грани соседней, а не от угла (ревью ветки)."""
        reach = T_MAX / 2 + TOUCH_MM
        for w in walls:
            if (w.a[1] == w.b[1]) == hor:
                continue
            c = w.a[0] if hor else w.a[1]
            s0, s1 = sorted((w.a[1], w.b[1]) if hor else (w.a[0], w.b[0]))
            if (
                c - w.thickness / 2 - TOUCH_MM <= x <= c + w.thickness / 2 + TOUCH_MM
                and s0 - reach <= axis <= s1 + reach
            ):
                return c
        return None

    def slant_at(x: float) -> tuple[float, float] | None:
        """Где полосу пересекают ось косой стены и её ближняя грань, если грань у конца
        полосы. Крайнюю раму на растре съедает маска стены, отсюда допуск JAMB_REACH."""
        for w in slanted:
            (p0, q0), (p1, q1) = (along(w.a), across(w.a)), (along(w.b), across(w.b))
            if abs(q1 - q0) <= abs(p1 - p0):
                continue  # идёт вдоль полосы, а не поперёк
            if not min(q0, q1) - t - TOUCH_MM <= axis <= max(q0, q1) + t + TOUCH_MM:
                continue
            c = p0 + (p1 - p0) * (axis - q0) / (q1 - q0)
            half = w.thickness / 2 * math.dist(w.a, w.b) / abs(q1 - q0)
            if abs(c - x) <= half + JAMB_REACH / 2:
                return c, c - math.copysign(half, c - (lo + hi) / 2)
        return None

    def covered() -> bool:
        """Полоса перекрывается по длине с параллельной стеной: это грани самой стены
        (с проёмом посередине), а не отдельное остекление."""
        for w in walls:
            if (w.a[1] == w.b[1]) != hor:
                continue
            c = w.a[1] if hor else w.a[0]
            s0, s1 = sorted((w.a[0], w.b[0]) if hor else (w.a[1], w.b[1]))
            if abs(c - axis) < (w.thickness + t) / 2 and min(s1, hi) - max(s0, lo) > SAME_GAP:
                return True
        return False

    def flush() -> bool:
        """Остекление продолжает наружную стену: у конца полосы кончается параллельная
        стена, и одна её грань вровень с гранью полосы. Мебель у стен комнаты так не стоит."""
        edges = (axis - t / 2, axis + t / 2)
        for w in walls:
            if (w.a[1] == w.b[1]) != hor:
                continue
            c = w.a[1] if hor else w.a[0]
            ends = (w.a[0], w.b[0]) if hor else (w.a[1], w.b[1])
            faces = (c - w.thickness / 2, c + w.thickness / 2)
            s0, s1 = sorted(ends)
            if (
                any(abs(f - e) <= SAME_GAP for f in faces for e in edges)
                and any(abs(e - x) <= T_MAX / 2 + TOUCH_MM for e in ends for x in (lo, hi))
                and min(s1, hi) - max(s0, lo) <= SAME_GAP  # продолжает, а не идёт рядом
            ):
                return True
        return False

    def open_side() -> bool:
        """С одной стороны полосы снаружи: по нормали из середины нет стены. У балкона
        и лоджии так, у ниши со шкафом в перегородке стены с обеих сторон."""
        m = (lo + hi) / 2
        hit = [False, False]
        for w in walls:
            if (w.a[1] == w.b[1]) != hor:
                continue
            c = w.a[1] if hor else w.a[0]
            s0, s1 = sorted((w.a[0], w.b[0]) if hor else (w.a[1], w.b[1]))
            if s0 <= m <= s1 and abs(c - axis) > (w.thickness + t) / 2:
                hit[c > axis] = True
        return not all(hit)

    x_lo, x_hi = cross_at(lo), cross_at(hi)
    s_lo = slant_at(lo) if x_lo is None else None
    s_hi = slant_at(hi) if x_hi is None else None
    if slanted and s_lo is None and s_hi is None:
        return []  # без косой стены полоса уже разобрана первым проходом
    start, end = lo, hi  # откос у косой стены доходит до её оси
    if s_lo is not None:
        x_lo = start = s_lo[0]
    if s_hi is not None:
        x_hi = end = s_hi[0]
    if x_lo is None or x_hi is None or covered() or not flush() or not open_side():
        return []
    # крайние рамы: поперечные линии во всю толщину полосы ближе JAMB_REACH к концам
    jambs = sorted(
        along(a)
        for h, a, b in segs
        if h != hor
        and abs(along(a) - along(b)) <= 1
        and min(across(a), across(b)) <= axis - t / 2 + 5
        and max(across(a), across(b)) >= axis + t / 2 - 5
    )
    left = min((j for j in jambs if lo + SAME_GAP < j <= lo + JAMB_REACH), default=None)
    right = max((j for j in jambs if hi - JAMB_REACH <= j < hi - SAME_GAP), default=None)
    # раму у косой стены съела маска: она такая же, как на другом конце, от грани стены
    if left is None and right is not None and s_lo is not None:
        left = s_lo[1] + (hi - right)
    if right is None and left is not None and s_hi is not None:
        right = s_hi[1] - (left - lo)
    if left is None or right is None or right - left < GLAZING_MIN / 2:
        return []

    def cand(p: float, q: float) -> WallCand:
        a = (round(p), round(axis)) if hor else (round(axis), round(p))
        b = (round(q), round(axis)) if hor else (round(axis), round(q))
        return WallCand(a, b, round(t), "fill", 0.8, "glazing")

    return [cand(start, left), cand(right, end)]


def _covered(c: WallCand, others: list[WallCand]) -> bool:
    """Кусок штриховки повторяет кусок заливки: та же ось, перекрытие по длине."""
    hor = c.a[1] == c.b[1]
    for o in others:
        if (o.a[1] == o.b[1]) != hor:
            continue
        ax = 1 if hor else 0
        if abs(o.a[ax] - c.a[ax]) > AXIS_MM:
            continue
        lo, hi = sorted((c.a[1 - ax], c.b[1 - ax]))
        olo, ohi = sorted((o.a[1 - ax], o.b[1 - ax]))
        if min(hi, ohi) - max(lo, olo) > 0:
            return True
    return False


def _in_line(c: WallCand, o: WallCand) -> bool:
    """Одна ось и толщина, между кусками не больше проёма."""
    hor = c.a[1] == c.b[1]
    if (o.a[1] == o.b[1]) != hor:
        return False
    ax = 1 if hor else 0
    if abs(o.a[ax] - c.a[ax]) > AXIS_MM or abs(o.thickness - c.thickness) > AXIS_MM:
        return False
    lo, hi = sorted((c.a[1 - ax], c.b[1 - ax]))
    olo, ohi = sorted((o.a[1 - ax], o.b[1 - ax]))
    return max(olo - hi, lo - ohi) <= OPENING_MAX


def _drop_symbols(cands: list[WallCand], polys: list[list[Pt]]) -> list[WallCand]:
    """Залитые значки (вентшахта, щит) дают короткие толстые куски, образцы в легенде лежат
    вне плана. Кусок остаётся, если он связан с длинными стенами (примыкает или стоит
    в линию через проём) и длиннее толщины в ASPECT раз (отдельно стоящий контур без
    длинной стены в ASPECT_ALONE раз), а короткий только в линию с другой стеной."""

    def length(c: WallCand) -> int:
        return abs(c.b[0] - c.a[0]) + abs(c.b[1] - c.a[1])

    def owner(c: WallCand) -> int:
        mid = ((c.a[0] + c.b[0]) / 2, (c.a[1] + c.b[1]) / 2)
        return next((k for k, p in enumerate(polys) if _inside(mid, p)), -1)

    if not any(length(c) >= MAIN_LEN for c in cands):
        return []
    owners = [owner(c) for c in cands]
    with_long = {owners[k] for k, c in enumerate(cands) if length(c) >= MAIN_LEN}

    def rect(c: WallCand) -> tuple[float, float, float, float]:
        h = c.thickness / 2
        if c.a[1] == c.b[1]:
            return (min(c.a[0], c.b[0]), c.a[1] - h, max(c.a[0], c.b[0]), c.a[1] + h)
        return (c.a[0] - h, min(c.a[1], c.b[1]), c.a[0] + h, max(c.a[1], c.b[1]))

    rects = [rect(c) for c in cands]

    def near(i: int, j: int) -> bool:
        a, b = rects[i], rects[j]
        return (
            a[0] - NEAR_MM <= b[2]
            and b[0] - NEAR_MM <= a[2]
            and a[1] - NEAR_MM <= b[3]
            and b[1] - NEAR_MM <= a[3]
        )

    # план: длинные куски и всё, что к ним примыкает или стоит с ними в линию через проём.
    # Образцы в легенде и штампе лежат отдельно и в план не попадают
    in_plan = {k for k, c in enumerate(cands) if length(c) >= MAIN_LEN}
    grown = True
    while grown:
        grown = False
        for k in range(len(cands)):
            if k in in_plan:
                continue
            if any(near(k, m) or _in_line(cands[k], cands[m]) for m in in_plan):
                in_plan.add(k)
                grown = True

    def abuts(k: int) -> bool:
        """Торец куска упирается в другую стену (перегородка), а не висит у стены (щит).
        Ячейка Т-узла не входит ни в одну полосу, поэтому смотрим и саму заливку за торцами:
        стена между двумя стенами (лоджия) упирается обоими, значок у стены только одним."""
        c = cands[k]
        hor = c.a[1] == c.b[1]
        both = True
        for end, sign in ((min(c.a, c.b), -1), (max(c.a, c.b), 1)):
            d = sign * TOUCH_MM
            beyond = (end[0] + d, end[1]) if hor else (end[0], end[1] + d)
            both = both and any(m != owners[k] and _inside(beyond, p) for m, p in enumerate(polys))
        if both:
            return True
        return any(
            owners[m] != owners[k]
            and r[0] - TOUCH_MM <= end[0] <= r[2] + TOUCH_MM
            and r[1] - TOUCH_MM <= end[1] <= r[3] + TOUCH_MM
            for end in (c.a, c.b)
            for m, r in enumerate(rects)
        )

    def tied(k: int) -> bool:
        """Простенок между двумя поперечными стенами. На растре весь контур одна заливка,
        `abuts` чужой заливки за торцом не находит, и простенок лоджии пропадал (D-114).
        Угловая ячейка в полосу поперечной стены не входит, её полоса продлена на толщину
        простенка. Значок у стены держится одним концом."""
        c = cands[k]
        ax = 0 if c.a[1] == c.b[1] else 1  # вдоль простенка
        for end in (c.a, c.b):
            for m, r in enumerate(rects):
                o = cands[m]
                if m not in in_plan or (o.a[1] == o.b[1]) == (ax == 0):
                    continue
                if (
                    r[ax] - TOUCH_MM <= end[ax] <= r[ax + 2] + TOUCH_MM
                    and r[1 - ax] - c.thickness <= end[1 - ax] <= r[3 - ax] + c.thickness
                ):
                    break
            else:
                return False
        return True

    def collinear(k: int) -> bool:
        """Простенок между окнами: та же ось и толщина, что у соседнего куска через проём."""
        return any(m != k and _in_line(cands[k], o) for m, o in enumerate(cands))

    out: list[int] = []
    dropped: list[int] = []
    for k, c in enumerate(cands):
        if k not in in_plan:
            continue
        if length(c) < ASPECT * c.thickness:
            (out if collinear(k) else dropped).append(k)
        elif (
            owners[k] in with_long
            or length(c) >= ASPECT_ALONE * c.thickness
            or abuts(k)
            or tied(k)
            or collinear(k)
        ):
            out.append(k)
        else:
            dropped.append(k)
    kept = [cands[k] for k in out]
    return kept + [
        b for r in _union([rects[k] for k in dropped], polys) if (b := _as_block(r, kept))
    ]


def _union(
    rs: list[tuple[float, float, float, float]], polys: Sequence[list[Pt]] = ()
) -> list[tuple[float, float, float, float]]:
    """Касающиеся прямоугольники склеиваются в общий: угловой блок сетка режет на части.
    На мелком растре уступ блока смазан, и между частями остаётся щель до UNION_MM; она не
    мешает, если сама залита."""

    def joined(a: tuple[float, ...], b: tuple[float, ...]) -> bool:
        gaps = [max(a[k] - b[k + 2], b[k] - a[k + 2]) for k in (0, 1)]
        if max(gaps) <= SNAP_MM:
            return True
        if max(gaps) > UNION_MM or min(gaps) > 0:
            return False
        # середина щели: по одной оси между частями, по другой в их общем участке
        x, y = ((max(a[k], b[k]) + min(a[k + 2], b[k + 2])) / 2 for k in (0, 1))
        return any(_inside((x, y), p) for p in polys)

    out = list(rs)
    merged = True
    while merged:
        merged = False
        for i in range(len(out)):
            for j in range(i + 1, len(out)):
                a, b = out[i], out[j]
                if joined(a, b):
                    out[i] = (min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3]))
                    del out[j]
                    merged = True
                    break
            if merged:
                break
    return out


def _as_block(r: tuple[float, float, float, float], kept: list[WallCand]) -> WallCand | None:
    """Угловой блок стены сетка режет поперёк: кусок толще своей длины. Если он лежит в полосе
    оставленной стены, доходит до одной её грани и занимает больше половины толщины (у другой
    грани бывает четверть проёма), это её кусок у угла за проёмом."""

    def touches(o: WallCand) -> bool:
        h = o.thickness / 2
        q: tuple[float, float, float, float]
        if o.a[1] == o.b[1]:
            q = (min(o.a[0], o.b[0]), o.a[1] - h, max(o.a[0], o.b[0]), o.a[1] + h)
        else:
            q = (o.a[0] - h, min(o.a[1], o.b[1]), o.a[0] + h, max(o.a[1], o.b[1]))
        return (
            r[0] - TOUCH_MM <= q[2]
            and q[0] - TOUCH_MM <= r[2]
            and r[1] - TOUCH_MM <= q[3]
            and q[1] - TOUCH_MM <= r[3]
        )

    # блок у угла: касается оставленной стены (обычно поперечной). Одинокий значок на оси
    # далёкой стены ни к чему не примыкает и стеной не становится
    if not any(touches(o) for o in kept):
        return None

    def gap(o: WallCand, lo: float, hi: float) -> float:
        ax = 0 if o.a[1] == o.b[1] else 1
        olo, ohi = sorted((o.a[ax], o.b[ax]))
        return max(olo - hi, lo - ohi, 0)

    def fits(lo: float, hi: float, axis: int, t: int) -> bool:
        f0, f1 = axis - t / 2, axis + t / 2
        return (
            lo >= f0 - AXIS_MM
            and hi <= f1 + AXIS_MM
            and (abs(lo - f0) <= AXIS_MM or abs(hi - f1) <= AXIS_MM)
            # блок ровно в половину толщины: края на растре гуляют на пиксель-другой (raster-10)
            and hi - lo >= t / 2 - AXIS_MM
        )

    # стена той же полосы ближайшая по длине и не дальше проёма
    for o in sorted(
        kept, key=lambda o: gap(o, *((r[0], r[2]) if o.a[1] == o.b[1] else (r[1], r[3])))
    ):
        if gap(o, *((r[0], r[2]) if o.a[1] == o.b[1] else (r[1], r[3]))) > OPENING_MAX:
            continue
        if o.a[1] == o.b[1]:
            y = o.a[1]
            if fits(r[1], r[3], y, o.thickness) and r[2] - r[0] >= MIN_LEN:
                return WallCand((round(r[0]), y), (round(r[2]), y), o.thickness, o.source, 1.0)
        else:
            x = o.a[0]
            if fits(r[0], r[2], x, o.thickness) and r[3] - r[1] >= MIN_LEN:
                return WallCand((x, round(r[1])), (x, round(r[3])), o.thickness, o.source, 1.0)
    return None


def _grow(cands: list[WallCand], polys: list[list[Pt]]) -> list[WallCand]:
    """Конец куска идёт по оси, пока под ней заливка: его оборвал примкнувший щит или
    узел. Дальше сборка подтянет конец к оси соседней стены. Если GROW_MAX
    застал конец внутри более толстой стены, идущей рядом (перегородка слилась на растре
    с простенком), кусок идёт до конца этой стены, а не повисает посреди неё (D-104)."""
    if not polys:
        return cands

    def filled(x: float, y: float) -> bool:
        return any(_inside((x, y), p) for p in polys)

    out = []
    for c in cands:
        hor = c.a[1] == c.b[1]
        ax = 1 if hor else 0
        piers = [
            sorted((o.a[1 - ax], o.b[1 - ax]))
            for o in cands
            if (o.a[1] == o.b[1]) == hor
            and o.thickness > c.thickness + SNAP_MM
            # ось толстой внутри куска: та же стена с утолщением, а не соседняя
            and c.thickness / 2 < abs(o.a[ax] - c.a[ax]) < o.thickness / 2
        ]
        ends = []
        for end, sign in ((c.a, -1), (c.b, 1)):
            x, y = end
            step = 0
            while step < GROW_MAX or any(lo < end[1 - ax] + sign * step < hi for lo, hi in piers):
                nx, ny = (
                    (x + sign * (step + GROW_STEP), y)
                    if hor
                    else (x, y + sign * (step + GROW_STEP))
                )
                if not filled(nx, ny):
                    break
                step += GROW_STEP
            ends.append((x + sign * step, y) if hor else (x, y + sign * step))
        out.append(replace(c, a=ends[0], b=ends[1]))
    return out


def _bridge(cands: list[WallCand], polys: list[list[Pt]]) -> list[WallCand]:
    """Склеивает куски одной оси и толщины, если ось между ними сплошь залита: стену
    прервала примкнувшая шахта или узел, а не проём."""
    out: list[WallCand] = []
    for c in sorted(
        cands, key=lambda c: (c.a[1] == c.b[1], c.a[1] if c.a[1] == c.b[1] else c.a[0], c.a)
    ):
        prev = out[-1] if out else None
        if prev is not None and (prev.a[1] == prev.b[1]) == (c.a[1] == c.b[1]):
            hor = c.a[1] == c.b[1]
            ax = 1 if hor else 0
            same = (
                abs(prev.a[ax] - c.a[ax]) <= SNAP_MM
                and abs(prev.thickness - c.thickness) <= SNAP_MM
            )
            g0, g1 = prev.b[1 - ax], c.a[1 - ax]
            if same and 0 < g1 - g0 <= OPENING_MAX:
                n = max(2, (g1 - g0) // BRIDGE_STEP)
                pts = [g0 + (g1 - g0) * (i + 0.5) / n for i in range(n)]
                full = all(
                    any(_inside((t, c.a[1]) if hor else (c.a[0], t), p) for p in polys) for t in pts
                )
                if full or _band_closed(prev, c, cands):
                    out[-1] = replace(prev, b=c.b, extended=True)
                    continue
        out.append(c)
    return out


def _band_closed(prev: WallCand, c: WallCand, cands: list[WallCand]) -> bool:
    """Разрыв между кусками закрыт соседними полосами другой толщины (утолщение у шахты,
    общая грань): свободных участков шириной в проём не осталось."""
    hor = c.a[1] == c.b[1]
    ax = 1 if hor else 0
    g0, g1 = prev.b[1 - ax], c.a[1 - ax]
    cover = sorted(
        sorted((o.a[1 - ax], o.b[1 - ax]))
        for o in cands
        if o is not prev
        and o is not c
        and (o.a[1] == o.b[1]) == hor
        and abs(o.a[ax] - c.a[ax]) < (o.thickness + c.thickness) / 2
        and abs(o.thickness - c.thickness) > SNAP_MM
    )
    if not cover:
        return False
    free, pos = 0.0, float(g0)
    for lo, hi in cover:
        if hi <= pos or lo >= g1:
            continue
        free = max(free, lo - pos)
        pos = max(pos, hi)
    free = max(free, g1 - pos)
    return pos > g0 and free < OPENING_MIN


def _merge(cands: list[WallCand]) -> list[WallCand]:
    """Куски одной стены, разрезанные сеткой (соседняя вершина рядом), склеиваются,
    если идут встык на одной оси с одной толщиной."""
    out: list[WallCand] = []
    for c in sorted(cands, key=lambda c: (c.a[1] == c.b[1], c.a, c.b)):
        prev = out[-1] if out else None
        if (
            prev is not None
            and prev.thickness == c.thickness
            and (prev.a[1] == prev.b[1]) == (c.a[1] == c.b[1])
            and (
                (c.a[1] == c.b[1] and prev.a[1] == c.a[1] and abs(prev.b[0] - c.a[0]) <= SNAP_MM)
                or (c.a[0] == c.b[0] and prev.a[0] == c.a[0] and abs(prev.b[1] - c.a[1]) <= SNAP_MM)
            )
        ):
            out[-1] = replace(
                c,
                a=prev.a,
                confidence=min(prev.confidence, c.confidence),
                extended=prev.extended or c.extended,
            )
        else:
            out.append(c)
    return out


def _close_boxes(
    cands: list[WallCand], arcs: list[tuple[Pt, float]] | None = None
) -> list[WallCand]:
    """Короб шахты у стены: торец перегородки смотрит на поперечную стену, а между ними
    в пролёт с одной стороны упираются торцы двух коротких стенок короба. Это сторона короба
    без заливки, перегородка доходит до грани поперечной стены, проёма там нет. Пролёт
    с дугой двери не закрывается. `arcs`: центр и радиус дуг в мм."""

    def span(o: WallCand, ax: int) -> tuple[int, int]:
        lo, hi = sorted((o.a[ax], o.b[ax]))
        return lo, hi

    out = []
    for c in cands:
        hor = c.a[1] == c.b[1]
        along, cross_ax = (0, 1) if hor else (1, 0)
        axis = c.a[cross_ax]
        reach = c.thickness / 2
        ends = list(sorted((c.a, c.b)))
        grown = False
        for n, sign in ((0, -1), (1, 1)):
            e = ends[n][along]
            perp = [o for o in cands if (o.a[1] == o.b[1]) != hor]
            faces = []
            for o in perp:
                lo, hi = span(o, cross_ax)
                if not lo - reach - SNAP_MM <= axis <= hi + reach + SNAP_MM:
                    continue
                if sign * (o.a[along] + sign * o.thickness / 2 - e) <= 0:
                    continue  # поперечная стена целиком позади торца
                face = o.a[along] - sign * o.thickness / 2
                if (
                    hi - lo <= BOX_LEN
                    and min(abs(lo - axis), abs(hi - axis)) <= reach + SNAP_MM
                    and sign * (face - e) > TOUCH_MM
                ):
                    # стенка короба вплотную к грани перегородки, а не стена за пролётом;
                    # грань у самого торца это примыкание (откос стены у узла)
                    continue
                faces.append((sign * (face - e), face))
            if not faces:
                continue
            d, face = min(faces)
            if not OPENING_MIN <= d <= OPENING_MAX:
                continue  # ближе это узел
            g0, g1 = sorted((e, face))
            if any(
                o is not c
                and (o.a[1] == o.b[1]) == hor
                and abs(o.a[cross_ax] - axis) < (o.thickness + c.thickness) / 2
                and min(g1, span(o, along)[1]) - max(g0, span(o, along)[0]) > SNAP_MM
                for o in cands
            ):
                continue  # за торцом та же стена продолжается: разрыв решают bridge и openings
            # короб замкнут: две короткие стенки упираются в пролёт с одной стороны.
            # Одна стенка (шкаф, ниша у прохода) короб не делает
            sides: dict[int, int] = defaultdict(int)
            for o in perp:
                lo, hi = span(o, cross_ax)
                if not g0 + SNAP_MM < o.a[along] < g1 - SNAP_MM or hi - lo > BOX_LEN:
                    continue
                near_end = lo if abs(lo - axis) <= abs(hi - axis) else hi
                if abs(near_end - axis) <= reach + BOX_MM:
                    sides[1 if (lo + hi) / 2 > axis else -1] += 1
            # дуга двери в пролёте: вдоль стены с допуском на петлю у рваного торца,
            # поперёк не дальше радиуса от оси
            door = any(
                g0 - TOUCH_MM <= (x if hor else y) <= g1 + TOUCH_MM
                and abs((y if hor else x) - axis) <= r + reach
                for (x, y), r in arcs or []
            )
            if max(sides.values(), default=0) >= 2 and not door:
                p = list(ends[n])
                p[along] = round(face)
                ends[n] = (p[0], p[1])
                grown = True
        out.append(replace(c, a=ends[0], b=ends[1], extended=c.extended or grown))
    return out


COVER_MM = 20  # допуск касания заливки и куска: округление граней сетки
OBLIQUE_DEG = 2  # ребро заливки отклоняется от осей больше: косое
# растр (D-104): вершина края маски отходит от прямой через соседние вершины не больше чем на
# столько пикселей: 1 на ступеньку и 2 на гуляние края ±1
PX_TOL = 3.0
PX_RISE = 9.0  # косое ребро уходит от оси не меньше пикселей, иначе это шум прямой грани
SIMPLIFY_MM = 5  # вершины сетки и округления на прямом ребре склеиваются


COLUMN_MM = 1000  # круглая колонна или стояк меньше в габарите
DIAMOND_TOL = 0.02  # вершина ромба круга от середины стороны габарита, доля габарита


def _round_symbol(p: list[Pt]) -> bool:
    """Круг или многоугольник (колонна, стояк) у стены: косые рёбра, но не косая стена.
    Круг PDF это четыре кривые Безье, extract берёт их концы: ромб, вершины которого стоят
    на серединах сторон габарита. Звено кривого фасада так не выглядит."""
    xs, ys = [x for x, _ in p], [y for _, y in p]
    w, h = max(xs) - min(xs), max(ys) - min(ys)
    if w >= COLUMN_MM or h >= COLUMN_MM or len(p) < 4:
        return False
    if len(p) == 4:
        cx, cy = (max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2
        tol = DIAMOND_TOL * max(w, h)
        return all(
            (abs(x - cx) <= tol and min(abs(y - min(ys)), abs(y - max(ys))) <= tol)
            or (abs(y - cy) <= tol and min(abs(x - min(xs)), abs(x - max(xs))) <= tol)
            for x, y in p
        )
    if len(p) < 6:
        return False
    edges = list(zip(p, p[1:] + p[:1], strict=True))
    slanted = 0
    for (ax, ay), (bx, by) in edges:
        deg = math.degrees(math.atan2(abs(by - ay), abs(bx - ax)))
        slanted += min(deg, 90 - deg) > OBLIQUE_DEG
    return slanted >= 0.75 * len(edges)


def oblique_share(
    polys: list[list[Pt]],
    cands: list[WallCand],
    outline: Sequence[tuple[Pt, Pt, bool]] = (),
    px_mm: float = 0.0,
) -> float:
    """Косые и кривые стены на листе (план R1.1, задача 5): длина рёбер заливки стен,
    отклонённых от осей больше OBLIQUE_DEG, в долях удвоенной длины найденных кусков.
    Считаются только группы заливки, которых касается хотя бы один кусок: условные
    обозначения и отдельные знаки не в счёт. Признак не зависит от того, как сетка по осям
    обошлась с косой стеной (пропустила или взяла лесенкой). Круглые колонны и стояки
    меньше COLUMN_MM не считаются. `outline`: косые линии контура стен из штриховки
    (hatch.hatch_outline) с флагом «в счёт», считаются цепочки, которых касается кусок
    (R1.2; до того стены из одной штриховки признак не видел, D-068). На прямых обмерах
    набора 0-1.4%, лист с одной косой стеной 12%, кривой фасад 12-16% при 8-160 отрезках.
    `px_mm`: мм на пиксель у растра, ступеньки края в PX_TOL и уход от оси
    меньше PX_RISE пикселей косыми не считаются."""
    # round, а не mitre: у узких треугольников сплошной штриховки mitre оставляет иглы
    shapes = [
        Polygon(p).buffer(TOUCH_GAP, join_style="round")
        for p in polys
        if len(p) >= 3 and not _round_symbol(p)
    ]
    if not (shapes or outline) or not cands:
        return 0.0
    near = unary_union(
        [
            LineString([c.a, c.b]).buffer(c.thickness / 2 + COVER_MM, cap_style="square")
            for c in cands
        ]
    )
    fill = unary_union(shapes) if shapes else Polygon()
    # рёбра, которые объясняет найденная косая стена (задача 6), в счёт не идут
    found = [
        (
            LineString([c.a, c.b]),
            c.thickness / 2 + COVER_MM,
            math.atan2(c.b[1] - c.a[1], c.b[0] - c.a[0]),
        )
        for c in cands
        if c.a[0] != c.b[0] and c.a[1] != c.b[1]
    ]

    def explained(ax: float, ay: float, bx: float, by: float) -> bool:
        mid = Point((ax + bx) / 2, (ay + by) / 2)
        ang = math.atan2(by - ay, bx - ax)
        length = math.hypot(bx - ax, by - ay)
        tol = max(math.sin(math.radians(1)), PX_TOL * px_mm / length if length else 1.0)
        return any(
            line.distance(mid) <= reach and abs(math.sin(ang - a)) < tol for line, reach, a in found
        )

    slanted = 0.0
    for chain in _chains(outline):
        # кресты и косые засечки значков короткие; кривая или косая стена длиннее.
        # Линии пером штриха только связывают цепочку, в длину не идут
        counted = [(a, b) for a, b, ok in chain if ok]
        if sum(math.dist(a, b) for a, b in counted) < CHAIN_MIN_MM:
            continue
        if any(near.intersects(LineString([a, b])) for a, b, _ in chain):
            slanted += sum(
                math.dist(a, b) for a, b in counted if not explained(a[0], a[1], b[0], b[1])
            )
    for g in getattr(fill, "geoms", [fill]):
        if g.is_empty or not g.intersects(near):
            continue
        for ring in (g.exterior, *g.interiors):
            pts = list(ring.simplify(max(SIMPLIFY_MM, PX_TOL * px_mm)).coords)
            for (ax, ay), (bx, by) in itertools.pairwise(pts):
                deg = math.degrees(math.atan2(abs(by - ay), abs(bx - ax)))
                if min(deg, 90 - deg) <= OBLIQUE_DEG:
                    continue
                if min(abs(bx - ax), abs(by - ay)) < PX_RISE * px_mm:
                    continue
                if explained(ax, ay, bx, by):
                    continue
                slanted += math.hypot(bx - ax, by - ay)
    length = unary_union([LineString([c.a, c.b]) for c in cands]).length
    return slanted / (2 * length) if length else 0.0


CHAIN_MM = 10  # концы косых линий контура ближе: одна цепочка
CHAIN_MIN_MM = 600  # цепочка косого контура штриховки короче: значок, а не стена


def _chains(segs: Sequence[tuple[Pt, Pt, bool]]) -> list[list[tuple[Pt, Pt, bool]]]:
    """Связные цепочки отрезков по общим концам (с точностью CHAIN_MM)."""
    parent = list(range(len(segs)))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    at: dict[tuple[int, int], int] = {}
    for i, sg in enumerate(segs):
        for p in (sg[0], sg[1]):
            key = (round(p[0] / CHAIN_MM), round(p[1] / CHAIN_MM))
            if key in at:
                parent[find(i)] = find(at[key])
            else:
                at[key] = i
    groups: dict[int, list[tuple[Pt, Pt, bool]]] = defaultdict(list)
    for i, sg in enumerate(segs):
        groups[find(i)].append(sg)
    return list(groups.values())
