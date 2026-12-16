"""Распознавание R1.1, задача 6: прямые косые стены (D-069)."""

import itertools
import math

import pytest

from app.recognition.assemble import assemble
from app.recognition.oblique import OBLIQUE_GAP_CONF, drop_staircase, oblique_walls
from app.recognition.scale import MM_PER_PT_1, Scale
from app.recognition.types import Poly, Prims
from app.recognition.walls import WallCand, detect_walls, oblique_share, wall_polys

SCALE = Scale(MM_PER_PT_1 * 50, "dims", 1.0, 50)
K = SCALE.mm_per_pt
DARK = (0.3, 0.3, 0.3)
R2 = math.sqrt(2)


def _poly(pts: list[tuple[float, float]], fill=DARK) -> Poly:
    return Poly([(x / K, y / K) for x, y in pts], fill)


def _cut_square(window: bool = False) -> list[Poly]:
    """Квадрат 6000 по наружным граням, стены 200, верхний правый угол срезан под 45°:
    наружная грань среза x − y = 4000, внутренняя x − y = 4000 − 200·√2. С window косая
    стена разрезана проёмом 900 по середине."""
    c = 4000 - 200 * R2  # внутренняя грань среза: x − y = c
    polys = [
        _poly([(0, 0), (4000, 0), (c + 200, 200), (0, 200)]),  # верх
        _poly([(6000, 2000), (6000, 6000), (5800, 6000), (5800, 5800 - c)]),  # право
        _poly([(0, 200), (200, 200), (200, 5800), (0, 5800)]),  # лево
        _poly([(0, 5800), (6000, 5800), (6000, 6000), (0, 6000)]),  # низ
    ]
    outer = ((4000, 0), (6000, 2000))
    inner = ((c + 200, 200), (5800, 5800 - c))
    if not window:
        polys.append(_poly([outer[0], outer[1], inner[1], inner[0]]))
        return polys
    # проём 900 по середине: отрезки вдоль среза [0, s0] и [s1, 1]
    span = math.dist(*outer)
    s0, s1 = 0.5 - 450 / span, 0.5 + 450 / span

    def at(seg, s):
        (ax, ay), (bx, by) = seg
        return (ax + (bx - ax) * s, ay + (by - ay) * s)

    polys.append(_poly([outer[0], at(outer, s0), at(inner, s0), inner[0]]))
    polys.append(_poly([at(outer, s1), outer[1], inner[1], at(inner, s1)]))
    return polys


def _detect(polys: list[Poly]):
    prims = Prims(polys=polys, page_w=842, page_h=595)
    fills = wall_polys(prims, SCALE)
    cands = detect_walls(prims, SCALE)
    obl = oblique_walls(fills, cands)
    return fills, drop_staircase(cands, obl, fills), obl


def _is_axis(w) -> bool:
    return w.start.x == w.end.x or w.start.y == w.end.y


def test_oblique_wall_found():
    """Срезанный угол: пять стен, косая по осям (3959, 100)…(5900, 2041), длина 2746."""
    _, axis, obl = _detect(_cut_square())
    assert len(obl) == 1
    o = obl[0]
    assert o.thickness == pytest.approx(200, abs=10)
    model, _ = assemble(axis, [], obl)
    assert len(model.walls) == 5
    (slanted,) = [w for w in model.walls if not _is_axis(w)]
    length = math.dist((slanted.start.x, slanted.start.y), (slanted.end.x, slanted.end.y))
    assert length == pytest.approx((5900 - (4000 - 100 * R2 + 100)) * R2, abs=20)


def test_oblique_joins_axis_walls():
    """Концы косой стены в узлах с соседними: верхняя и правая стены кончаются там же."""
    _, axis, obl = _detect(_cut_square())
    model, _ = assemble(axis, [], obl)
    (slanted,) = [w for w in model.walls if not _is_axis(w)]
    ends = {(slanted.start.x, slanted.start.y), (slanted.end.x, slanted.end.y)}
    others = {(p.x, p.y) for w in model.walls if _is_axis(w) for p in (w.start, w.end)}
    assert ends <= others


def test_oblique_furniture_ignored():
    """Столешница под тем же углом: тонкая тёмная полоса 40 мм и светлая широкая не стены."""
    polys = _cut_square()
    d = 40 / R2
    polys.append(_poly([(1500, 1500), (2500, 2500), (2500 - d, 2500 + d), (1500 - d, 1500 + d)]))
    w = 600 / R2
    polys.append(
        _poly([(1000, 3000), (2000, 4000), (2000 - w, 4000 + w), (1000 - w, 3000 + w)], (0.9,) * 3)
    )
    _, _, obl = _detect(polys)
    assert len(obl) == 1


def test_oblique_explained_not_counted():
    """Найденная косая стена объясняет косые рёбра заливки: признак oblique_walls гаснет."""
    fills, axis, obl = _detect(_cut_square())
    assert oblique_share(fills, axis) > 0.05
    assert oblique_share(fills, axis + obl) < 0.01


def test_oblique_gap_is_skipped_opening():
    """Проём в косой стене не ищем: стена идёт сплошной, уверенность низкая (issue)."""
    _, _, obl = _detect(_cut_square(window=True))
    assert len(obl) == 1 and obl[0].confidence == OBLIQUE_GAP_CONF


def test_staircase_pieces_dropped():
    """Осевые куски, которыми сетка взяла косую полосу лесенкой, выбрасываются."""
    stair = WallCand((5000, 1000), (5000, 1300), 200, "fill", 1.0)
    keep = WallCand((5900, 2100), (5900, 5900), 200, "fill", 1.0)
    obl = WallCand((3959, 100), (5900, 2041), 200, "fill", 1.0)
    assert drop_staircase([stair, keep], [obl]) == [keep]


def _rooms(polys: list[Poly]):
    from app.domain.apartment.geometry import detect_rooms

    _, axis, obl = _detect(polys)
    model, _ = assemble(axis, [], obl)
    return obl, detect_rooms(model)


def test_axis_wall_kinked_into_oblique():
    """Правая стена снизу вертикальная, выше идёт под 5°: одна косая стена, помещение
    замкнуто. Сосед с малым поворотом осевой, это излом, а не хорда дуги."""
    tg = math.tan(math.radians(5))

    def xo(y):  # наружная грань косого участка
        return 6000 + (3000 - y) * tg

    def xi(y):
        return 5800 + (3000 - y) * tg

    polys = [
        _poly([(0, 0), (xo(0), 0), (xi(200), 200), (0, 200)]),
        _poly([(0, 200), (200, 200), (200, 5800), (0, 5800)]),
        _poly([(0, 5800), (6000, 5800), (6000, 6000), (0, 6000)]),
        _poly([(5800, 3000), (6000, 3000), (6000, 5800), (5800, 5800)]),
        _poly([(6000, 3000), (xo(0), 0), (xi(200), 200), (5800, 3000)]),
    ]
    obl, rooms = _rooms(polys)
    assert len(obl) == 1 and len(rooms) == 1


@pytest.mark.parametrize("deg", [10, 30, 45])
def test_rotated_box_closes(deg):
    """План целиком повёрнут: четыре косые стены сходятся углами, помещение замкнуто."""
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))

    def rot(pts):
        return [(5000 + x * c - y * s, 1000 + x * s + y * c) for x, y in pts]

    walls = [
        [(0, 0), (6000, 0), (6000, 200), (0, 200)],
        [(5800, 0), (6000, 0), (6000, 4000), (5800, 4000)],
        [(0, 3800), (6000, 3800), (6000, 4000), (0, 4000)],
        [(0, 0), (200, 0), (200, 4000), (0, 4000)],
    ]
    obl, rooms = _rooms([_poly(rot(w)) for w in walls])
    assert len(obl) == 4 and len(rooms) == 1


def test_far_box_partition_kept():
    """Перегородка, дотянутая через короб шахты (заливка только на 1700..2700), далеко от
    косой стены в другом углу листа остаётся: правило покрытия действует только у косых."""
    part = WallCand((200, 3000), (2700, 3000), 100, "fill", 1.0)
    fill = [[(1700.0, 2950.0), (2700.0, 2950.0), (2700.0, 3050.0), (1700.0, 3050.0)]]
    obl = WallCand((5000, 3000), (7800, 200), 200, "fill", 1.0)
    assert drop_staircase([part], [obl], fill) == [part]


def test_extended_partition_near_oblique_kept():
    """Перегородка, дотянутая через короб шахты (`_close_boxes`, extended), у косой стены
    ближе STAIR_NEAR_MM остаётся: заливкой она покрыта не целиком по построению."""
    part = WallCand((200, 3000), (2700, 3000), 100, "fill", 1.0, extended=True)
    fill = [[(1700.0, 2950.0), (2700.0, 2950.0), (2700.0, 3050.0), (1700.0, 3050.0)]]
    obl = WallCand((3000, 3600), (5800, 800), 200, "fill", 1.0)
    assert drop_staircase([part], [obl], fill) == [part]
    plain = WallCand((200, 3000), (2700, 3000), 100, "fill", 1.0)
    assert drop_staircase([plain], [obl], fill) == []


def test_bridge_and_close_boxes_mark_extended():
    from app.recognition.walls import _bridge, _close_boxes

    a = WallCand((0, 100), (2000, 100), 200, "fill", 1.0)
    b = WallCand((2500, 100), (5000, 100), 200, "fill", 1.0)
    filled = [[(0.0, 0.0), (5000.0, 0.0), (5000.0, 200.0), (0.0, 200.0)]]
    (joined,) = _bridge([a, b], filled)
    assert joined.extended and joined.b == (5000, 100)
    # торец перегородки, короб из двух стенок у пролёта, поперечная стена: дотягивается
    part = WallCand((0, 1000), (2000, 1000), 100, "fill", 1.0)
    cross = WallCand((3100, 0), (3100, 3000), 200, "fill", 1.0)
    box = [WallCand((2300, 1050), (2300, 1600), 60, "fill", 1.0)]
    box += [WallCand((2700, 1050), (2700, 1600), 60, "fill", 1.0)]
    out = _close_boxes([part, cross, *box])
    assert out[0].b == (3000, 1000) and out[0].extended
    assert not out[1].extended


def _hatch_strip(pts_out, pts_in, pen: float = 0.35) -> list:
    """Стена белой штриховкой: контур из двух ломаных и штрихи под 45° между ними."""
    from app.recognition.types import Seg

    def seg(a, b, w=0.18):
        return Seg((a[0] / K, a[1] / K), (b[0] / K, b[1] / K), w, (0.0, 0.0, 0.0))

    segs = [seg(a, b, pen) for a, b in itertools.pairwise(pts_out)]
    segs += [seg(a, b, pen) for a, b in itertools.pairwise(pts_in)]
    segs += [seg(pts_out[0], pts_in[0], pen), seg(pts_out[-1], pts_in[-1], pen)]
    return segs


def _hatch_fill(x0, y0, x1, y1) -> list:
    """Штрихи под 45° по сетке x + y = 180·n внутри прямоугольника."""
    from app.recognition.types import Seg

    out = []
    for n in range(int((x0 + y0) // 180), int((x1 + y1) // 180) + 2):
        c = 180 * n
        xa, xb = max(x0, c - y1), min(x1, c - y0)
        if xb - xa > 10:
            out.append(Seg((xa / K, (c - xa) / K), (xb / K, (c - xb) / K), 0.18, (0.0, 0.0, 0.0)))
    return out


def _hatch_plan(curved: bool, bulge_mm: float = 600, pen: float = 0.35) -> Prims:
    """Квадрат 6000 из штриховки без заливки, стены 200. С curved правая стена дугой
    (выпуклость 600, 12 отрезков контура), штрихи по ней под 45° между гранями."""
    from app.recognition.types import Seg

    segs: list[Seg] = []
    rects = [(0, 0, 6000, 200), (0, 200, 200, 5800), (0, 5800, 6000, 6000)]
    if not curved:
        rects.append((5800, 200, 6000, 5800))
    for x0, y0, x1, y1 in rects:
        segs += _hatch_strip([(x0, y0), (x1, y0), (x1, y1)], [(x0, y0), (x0, y1), (x1, y1)], pen)
        segs += _hatch_fill(x0, y0, x1, y1)
    if curved:
        n = 12
        out_pts, in_pts = [], []
        for i in range(n + 1):
            y = 200 + 5600 * i / n
            bulge = bulge_mm * math.sin(math.pi * i / n)
            out_pts.append((6000 + bulge, y))
            in_pts.append((5800 + bulge, y))
        segs += _hatch_strip(out_pts, in_pts, pen)
        # штрихи общей сетки x + y = 180·n, срезанные полосой дуги, как у ArchiCAD
        from shapely.geometry import LineString, Polygon

        band = Polygon(out_pts + in_pts[::-1])
        x_max = 6000 + bulge_mm + 10
        for m in range(5800 // 180, int((x_max + 5800) // 180) + 2):
            c = 180 * m
            cut = band.intersection(LineString([(c - 6000, 6000), (c, 0)]))
            for part in getattr(cut, "geoms", [cut]):
                if part.length > 10:
                    (ax, ay), (bx, by) = part.coords[0], part.coords[-1]
                    segs.append(Seg((ax / K, ay / K), (bx / K, by / K), 0.18, (0.0, 0.0, 0.0)))
    return Prims(segs=segs, page_w=842, page_h=595)


@pytest.mark.parametrize(("bulge", "pen"), [(600, 0.35), (1500, 0.35), (1500, 0.18)])
def test_hatch_only_curved_wall_counted(bulge, pen):
    """Кривая стена из одной штриховки, без заливки: признак oblique_walls горит. С пером
    штриха (0.18, как у автора vector-04) концы дуги под 30-60° попадают в группу штрихов:
    они только связывают цепочку, но не рвут её."""
    from app.recognition.confidence import OBLIQUE_TOL
    from app.recognition.hatch import hatch_outline

    prims = _hatch_plan(curved=True, bulge_mm=bulge, pen=pen)
    cands = detect_walls(prims, SCALE)
    share = oblique_share(wall_polys(prims, SCALE), cands, hatch_outline(prims, SCALE))
    assert share > OBLIQUE_TOL


def test_straight_hatch_not_oblique():
    """Прямая стена со штриховкой 45°: штрихи внутри полосы признак не зажигают."""
    from app.recognition.hatch import hatch_outline

    prims = _hatch_plan(curved=False)
    cands = detect_walls(prims, SCALE)
    assert oblique_share(wall_polys(prims, SCALE), cands, hatch_outline(prims, SCALE)) < 0.01


def test_stroke_style_outline_links_chain():
    """Отрезок контура пером штриха связывает цепочку, но в длину не идёт: дуга, чей
    конец у прямой стены нарисован тем же пером, что штрих, признак не теряет."""
    wall = WallCand((0, 100), (6000, 100), 200, "fill", 1.0)
    link = ((6000.0, 200.0), (6300.0, 500.0), False)  # перо штриха у примыкания
    pts = [(6300.0 + 100 * i, 500.0 + 400 * i) for i in range(6)]
    arc = [(a, b, True) for a, b in itertools.pairwise(pts)]
    share = oblique_share([], [wall], [link, *arc])
    assert share == pytest.approx(5 * math.hypot(100, 400) / (2 * 6000), rel=0.01)
    assert oblique_share([], [wall], arc) == 0  # без связки цепочка не касается стены
