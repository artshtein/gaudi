"""Правила тюнинга R1 (D-064) на маленьких синтетических случаях, по одному на правило."""

import pytest

from app.recognition.assemble import Run, _extend
from app.recognition.metrics import match_rooms
from app.recognition.openings import _edge, _gap_around, _Line, detect_openings
from app.recognition.scale import MM_PER_PT_1, Scale
from app.recognition.types import Arc, Poly, Prims, Seg
from app.recognition.walls import WallCand, _as_block, _union, wall_polys
from tests.recognition.synth import synth_pdf

SCALE = Scale(MM_PER_PT_1 * 50, "dims", 1.0, 50)
K = SCALE.mm_per_pt
BLACK = (0.0, 0.0, 0.0)
GREY = (0.42, 0.42, 0.42)


def _rect(x0: float, y0: float, x1: float, y1: float, fill=GREY) -> Poly:
    return Poly([(x0 / K, y0 / K), (x1 / K, y0 / K), (x1 / K, y1 / K), (x0 / K, y1 / K)], fill)


def _seg(x0: float, y0: float, x1: float, y1: float) -> Seg:
    return Seg((x0 / K, y0 / K), (x1 / K, y1 / K), 0.2, BLACK)


# стены: заливка


def test_black_walls_stay_with_grey_partitions():
    """Монолит чёрным, перегородки серым и по площади их больше: монолит не значок."""
    polys = [_rect(0, 0, 300, 6000, BLACK), _rect(5000, 0, 5300, 6000, BLACK)]
    polys += [_rect(500 + i * 500, 500, 600 + i * 500, 5500) for i in range(8)]
    assert len(wall_polys(Prims(polys=polys), SCALE)) == 10


def test_black_shaft_symbol_dropped():
    """Треугольник вентшахты чёрным при серых стенах не стена."""
    tri = Poly([(1000 / K, 1000 / K), (3000 / K, 1000 / K), (3000 / K, 1440 / K)], BLACK)
    polys = [_rect(0, 0, 300, 6000), _rect(0, 0, 6000, 300), tri]
    assert len(wall_polys(Prims(polys=polys), SCALE)) == 2


# стены: угловой блок


def test_corner_block_joins_wall_band():
    """Блок у угла за проёмом лежит в полосе верхней стены и касается правой: её кусок."""
    kept = [
        WallCand((0, 335), (5000, 335), 670, "hatch", 1.0),
        WallCand((6242, 670), (6242, 7000), 200, "hatch", 1.0),
    ]
    b = _as_block((5863, 30, 6342, 671), kept)
    assert b == WallCand((5863, 335), (6342, 335), 670, "hatch", 1.0)


def test_far_block_on_wall_axis_is_not_wall():
    """Значок на оси далёкой стены ни к чему не примыкает: не фантомный кусок стены."""
    kept = [WallCand((0, 150), (3000, 150), 300, "fill", 1.0)]
    assert _as_block((8000, 0, 8400, 300), kept) is None


def test_union_of_touching_rects():
    assert _union([(0, 0, 100, 100), (100, 50, 300, 200), (1000, 0, 1100, 100)]) == [
        (0, 0, 300, 200),
        (1000, 0, 1100, 100),
    ]


# сборка: концы прогонов


def _run(hor: bool, axis: float, lo: float, hi: float, t: int = 200) -> Run:
    return Run(hor, axis, lo, hi, t, 1.0)


def test_extend_keeps_protrusion():
    """Выступ стены за угол 300 мм не обрезается до оси поперечной стены."""
    wall = _run(True, 0, -300, 5000)
    runs = [wall, _run(False, 0, 0, 3000), _run(False, 5000, 0, 3000)]
    _extend(runs)
    assert (wall.lo, wall.hi) == (-300, 5000)


def test_extend_pulls_free_end_to_wall():
    """Торец перегородки в 200 мм от грани стены дотягивается до её оси."""
    part = _run(False, 2000, 300, 3000)
    runs = [part, _run(True, 0, 0, 5000), _run(True, 3000, 0, 5000)]
    _extend(runs)
    assert (part.lo, part.hi) == (0, 3000)


def test_extend_goes_to_farther_of_two_bands():
    """Торец в полосе двух стен (одна примыкает сбоку): стена идёт до дальней."""
    wall = _run(False, 2590, 5080, 6750, 100)
    runs = [wall, _run(True, 6635, 0, 2590), _run(True, 6850, 2590, 6812)]
    _extend(runs)
    assert wall.hi == 6850


# проёмы


def _line(*pieces: tuple[int, int]) -> _Line:
    return _Line(True, 0, 300, [(lo, hi, i) for i, (lo, hi) in enumerate(pieces)])


def test_window_frame_snaps_to_gap():
    line = _line((0, 1000), (2000, 3000))
    assert _gap_around(line, 1075, 1925, [line]) == (1000, 2000)


def test_window_next_to_opening_not_snapped():
    """С одной стороны соседний проём (балконный блок): край рамы не двигаем."""
    line = _line((0, 1000))
    assert _gap_around(line, 1075, 1925, [line]) == (1075, 1925)


def test_door_takes_only_symmetric_gap():
    line = _line((0, 1000), (2000, 3000))
    assert _gap_around(line, 1020, 1900, [line], door=True) == (1020, 1900)
    assert _gap_around(line, 1025, 1975, [line], door=True) == (1000, 2000)


def test_window_edges_by_line_majority():
    """Линия по грани проёма одна, створки по две линии: края по створкам, крайние."""
    cl = [
        (2578.0, 4308.0, {250}, 1),
        (2653.0, 3368.0, {50, 100}, 2),
        (3518.0, 4233.0, {50, 100}, 2),
    ]
    assert _edge(cl, 0, min) == 2653
    assert _edge(cl, 1, max) == 4233


def _door_prims(gap_hi: float, leaf: float) -> tuple[Prims, list[WallCand]]:
    walls = [
        WallCand((0, 1000), (2000, 1000), 200, "fill", 1.0),
        WallCand((round(gap_hi), 1000), (6000, 1000), 200, "fill", 1.0),
    ]
    arc = Arc((2000 / K, 1100 / K), leaf / K, 0, 90)
    lines = [_seg(2000, 970, gap_hi, 970), _seg(2000, 1030, gap_hi, 1030)]
    return Prims(segs=lines, arcs=[arc], page_w=842, page_h=595), walls


def test_door_with_frame_lines_is_not_balcony():
    """Линии коробки вдоль стены в разрыве двери не делают её балконной."""
    prims, walls = _door_prims(2800, 800)
    ops = detect_openings(prims, walls, SCALE)
    assert [o.type for o in ops] == ["door"]


def test_door_in_glazing_is_balcony_block():
    """Дверь в остеклении шире полотна: балконный блок на всё остекление."""
    prims, walls = _door_prims(3810, 760)
    ops = detect_openings(prims, walls, SCALE)
    assert [(o.type, o.width) for o in ops] == [("balcony_door", 1810)]


# метрики


def test_match_rooms():
    _, model, _ = synth_pdf("demo-2k-54")
    assert match_rooms(model, model) == (1.0, 1.0)
    fewer = model.model_copy(deep=True)
    fewer.rooms = fewer.rooms[1:]
    n = len(model.rooms)
    assert match_rooms(model, fewer) == (1.0, pytest.approx((n - 1) / n))
    empty = model.model_copy(deep=True)
    empty.rooms = []
    assert match_rooms(model, empty) == (0.0, 0.0)
