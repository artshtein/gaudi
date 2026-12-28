"""Прямые косые стены (план R1.1, задача 6, D-069).

Косая стена на листе это полоса заливки между двумя параллельными косыми рёбрами на
расстоянии толщины стены. Рёбра берутся с контура объединённой заливки (стыки кусков
внутри полосы пропадают), пара рёбер даёт кусок: ось посередине, длина по перекрытию.
Куски одной оси сливаются; разрыв от GAP_MIN (окно, проём) не ищем, стена идёт сплошной
с низкой уверенностью, проёмы на косых стенах в R1.1 вне задачи. Осевые куски, которыми
сетка взяла косую полосу лесенкой, выбрасываются.

На растре (D-104, `px_mm` больше нуля) косая грань это ступеньки в пиксель. Контур
упрощается с допуском в пикселях, иначе грань распадается на короткие хорды, похожие на
дугу и не параллельные хордам другой грани.
"""

import math

from shapely.geometry import LineString, Point, Polygon
from shapely.ops import unary_union

from app.recognition.budget import check
from app.recognition.types import Pt
from app.recognition.walls import (
    AXIS_MM,
    COVER_MM,
    MIN_LEN,
    OBLIQUE_DEG,
    PX_RISE,
    PX_TOL,
    SIMPLIFY_MM,
    T_MAX,
    T_MIN,
    TOUCH_GAP,
    WallCand,
)

PARALLEL_DEG = 0.5  # рёбра одной полосы
CURVE_TURN = 30  # соседние рёбра повёрнуты меньше: дуга из хорд, а не прямая стена
T_SAME = 20  # куски одной стены по толщине
GAP_MIN = 500  # разрыв на оси уже: шов, стена сплошная
STAIR_SHARE = 0.5  # осевой кусок больше чем наполовину в полосе косой стены: лесенка
STAIR_NEAR_MM = 1000  # лесенка от сетки на повёрнутом плане не дальше от косой стены
OBLIQUE_CONF = 0.9
OBLIQUE_GAP_CONF = 0.5  # на косой стене разрыв (окно, дверь), проём не распознан

Edge = tuple[Pt, Pt]


def is_oblique(c: WallCand) -> bool:
    return c.a[0] != c.b[0] and c.a[1] != c.b[1]


def _slanted(a: Pt, b: Pt) -> bool:
    deg = math.degrees(math.atan2(abs(b[1] - a[1]), abs(b[0] - a[0])))
    return min(deg, 90 - deg) > OBLIQUE_DEG


def _fill(polys: list[list[Pt]]):
    shapes = [Polygon(p).buffer(0) for p in polys if len(p) >= 3]
    # стыки кусков заливки закрываются без сдвига граней
    return unary_union([s.buffer(TOUCH_GAP, join_style="round") for s in shapes]).buffer(
        -TOUCH_GAP, join_style="round"
    )


def _turn(a: Pt, b: Pt, c: Pt) -> float:
    """Поворот в градусах между рёбрами a→b и b→c."""
    d1 = math.atan2(b[1] - a[1], b[0] - a[0])
    d2 = math.atan2(c[1] - b[1], c[0] - b[0])
    return abs(math.degrees((d2 - d1 + math.pi) % (2 * math.pi) - math.pi))


def _edges(fill, px_mm: float = 0.0) -> list[Edge]:
    """Косые рёбра контура заливки длиннее MIN_LEN. Ребро, у которого косой сосед тоже не
    короче MIN_LEN и повёрнут меньше чем на CURVE_TURN, это хорда дуги (кривой фасад): не
    стена. Осевой сосед с малым поворотом (вертикальная стена с изломом в 5°) не мешает."""
    out: list[Edge] = []
    tol = max(SIMPLIFY_MM, PX_TOL * px_mm)
    for g in getattr(fill, "geoms", [fill]):
        for ring in (g.exterior, *g.interiors):
            pts = list(ring.simplify(tol).coords)[:-1]
            n = len(pts)
            for i in range(n):
                a, b = pts[i], pts[(i + 1) % n]
                if math.dist(a, b) < MIN_LEN or not _slanted(a, b):
                    continue
                if min(abs(b[0] - a[0]), abs(b[1] - a[1])) < PX_RISE * px_mm:
                    continue
                prev, nxt = pts[i - 1], pts[(i + 2) % n]
                # короткий сосед (уголок у стыка заливок) хордой дуги не считается
                # осевой сосед с малым поворотом это излом стены, а не соседняя хорда
                if (
                    math.dist(prev, a) >= MIN_LEN
                    and _slanted(prev, a)
                    and _turn(prev, a, b) < CURVE_TURN
                ) or (
                    math.dist(b, nxt) >= MIN_LEN
                    and _slanted(b, nxt)
                    and _turn(a, b, nxt) < CURVE_TURN
                ):
                    continue
                out.append((a, b))
    return out


def _parallel_sin(length: float, px_mm: float) -> float:
    """Синус допуска параллельности. На растре концы ребра длиной `length` известны с
    точностью до пикселя, у короткого ребра угол плавает больше PARALLEL_DEG."""
    return max(math.sin(math.radians(PARALLEL_DEG)), PX_TOL * px_mm / length)


def _pair(e1: Edge, e2: Edge, fill, px_mm: float = 0.0) -> tuple[Pt, Pt, float] | None:
    """Ось и толщина полосы между двумя рёбрами или None."""
    (ax, ay), (bx, by) = e1
    length = math.dist(e1[0], e1[1])
    ux, uy = (bx - ax) / length, (by - ay) / length
    (cx, cy), (dx, dy) = e2
    vx, vy = dx - cx, dy - cy
    other = math.hypot(vx, vy)
    if abs(ux * vy - uy * vx) / other > _parallel_sin(min(length, other), px_mm):
        return None
    nx, ny = -uy, ux
    s = [(px - ax) * ux + (py - ay) * uy for px, py in e2]
    h = [(px - ax) * nx + (py - ay) * ny for px, py in e2]
    d = (h[0] + h[1]) / 2
    if not T_MIN <= abs(d) <= T_MAX:
        return None
    s0, s1 = max(0.0, min(s)), min(length, max(s))
    if s1 - s0 < MIN_LEN:
        return None

    def at(t: float, off: float) -> Pt:
        return (ax + ux * t + nx * off, ay + uy * t + ny * off)

    if not all(fill.contains(Point(at(s0 + (s1 - s0) * f, d / 2))) for f in (0.25, 0.5, 0.75)):
        return None  # между рёбрами не заливка: это грани разных стен
    return at(s0, d / 2), at(s1, d / 2), abs(d)


def _merge(pieces: list[tuple[Pt, Pt, float]], px_mm: float = 0.0) -> list[WallCand]:
    """Куски одной оси и толщины: одна стена от крайнего до крайнего конца."""
    groups: list[list[tuple[Pt, Pt, float]]] = []
    for p in pieces:
        for g in groups:
            q = g[0]
            ux, uy = q[1][0] - q[0][0], q[1][1] - q[0][1]
            vx, vy = p[1][0] - p[0][0], p[1][1] - p[0][1]
            lu, lv = math.hypot(ux, uy), math.hypot(vx, vy)
            cross = abs(ux * vy - uy * vx) / (lu * lv)
            off = abs((p[0][0] - q[0][0]) * -uy + (p[0][1] - q[0][1]) * ux) / math.hypot(ux, uy)
            if (
                cross < _parallel_sin(min(lu, lv), px_mm)
                and off <= AXIS_MM
                and abs(p[2] - q[2]) <= T_SAME
            ):
                g.append(p)
                break
        else:
            groups.append([p])
    out: list[WallCand] = []
    for g in groups:
        (ax, ay), (bx, by), _ = max(g, key=lambda p: math.dist(p[0], p[1]))
        length = math.dist((ax, ay), (bx, by))
        ux, uy = (bx - ax) / length, (by - ay) / length
        spans = sorted(
            tuple(sorted(((x0 - ax) * ux + (y0 - ay) * uy, (x1 - ax) * ux + (y1 - ay) * uy)))
            for (x0, y0), (x1, y1), _ in g
        )
        lo, hi = spans[0]
        gap = False
        for s0, s1 in spans[1:]:
            gap |= s0 - hi >= GAP_MIN
            hi = max(hi, s1)
        off = sum(((x0 - ax) * -uy + (y0 - ay) * ux) for (x0, y0), _, _ in g) / len(g)
        t = sum(p[2] for p in g) / len(g)
        nx, ny = -uy, ux
        a = (ax + ux * lo + nx * off, ay + uy * lo + ny * off)
        b = (ax + ux * hi + nx * off, ay + uy * hi + ny * off)
        out.append(
            WallCand(
                (round(a[0]), round(a[1])),
                (round(b[0]), round(b[1])),
                round(t),
                "fill",
                OBLIQUE_GAP_CONF if gap else OBLIQUE_CONF,
            )
        )
    return out


def oblique_walls(
    polys: list[list[Pt]], cands: list[WallCand], px_mm: float = 0.0
) -> list[WallCand]:
    """Косые стены по парам параллельных косых рёбер заливки. `cands` (осевые куски) пока
    не нужны: косая полоса может стоять и отдельно от осевых стен. `px_mm`: мм на пиксель
    у растра, 0 у вектора."""
    del cands
    if not polys:
        return []
    fill = _fill(polys)
    edges = _edges(fill, px_mm)
    pieces = []
    for i, e1 in enumerate(edges):
        check()  # срок растра (budget.py)
        for e2 in edges[i + 1 :]:
            if (p := _pair(e1, e2, fill, px_mm)) is not None:
                pieces.append(p)
    return _merge(pieces, px_mm)


def _rect(c: WallCand):
    return LineString([c.a, c.b]).buffer(c.thickness / 2, cap_style="flat")


def drop_staircase(
    cands: list[WallCand], oblique: list[WallCand], polys: list[list[Pt]] | None = None
) -> list[WallCand]:
    """Лесенка от косых стен: осевые куски, больше чем наполовину лежащие в полосе косой
    стены, и куски из заливки рядом с косой стеной (STAIR_NEAR_MM), которые заливкой покрыты
    меньше чем наполовину (сетка по осям на повёрнутом плане даёт ячейки, где внутри стены
    только середина)."""
    if not oblique:
        return cands
    bands = unary_union(
        [
            LineString([o.a, o.b]).buffer(o.thickness / 2 + COVER_MM, cap_style="flat")
            for o in oblique
        ]
    )
    fill = _fill(polys) if polys else None
    # покрытие заливкой проверяем только у косых стен и не у дотянутых кусков
    # (_close_boxes через короб, _bridge у утолщения, флаг extended): они заливкой
    # покрыты не целиком по построению
    near = unary_union(
        [
            LineString([o.a, o.b]).buffer(o.thickness * 1.5 + STAIR_NEAR_MM, cap_style="flat")
            for o in oblique
        ]
    )
    out = []
    for c in cands:
        if c.tag:  # откос остекления у косой стены не лесенка
            out.append(c)
            continue
        r = _rect(c)
        if r.area == 0:
            out.append(c)
            continue
        if r.intersection(bands).area / r.area > STAIR_SHARE:
            continue
        if (
            fill is not None
            and c.source == "fill"
            and not c.extended
            and r.intersects(near)
            and r.intersection(fill).area / r.area < STAIR_SHARE
        ):
            continue
        out.append(c)
    return out
