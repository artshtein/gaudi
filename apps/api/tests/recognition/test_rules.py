"""Правила тюнинга R1 (D-064) на маленьких синтетических случаях, по одному на правило."""

import math

import pytest

from app.recognition.assemble import Run, _extend
from app.recognition.extract import extract
from app.recognition.metrics import match_rooms
from app.recognition.openings import _edge, _gap_around, _Line, detect_openings
from app.recognition.pipeline import recognize_pdf
from app.recognition.rooms import declared_area
from app.recognition.scale import MM_PER_PT_1, Scale, find_scale
from app.recognition.types import Arc, Poly, Prims, Seg, Text
from app.recognition.walls import (
    WallCand,
    _as_block,
    _band_closed,
    _close_boxes,
    _union,
    detect_walls,
    glazing_points,
    oblique_share,
    wall_polys,
)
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


# арка у угла (R1.1, задача 2)


def _corner_walls(gap: int) -> list[WallCand]:
    """Перегородка по y=1000 обрывается за `gap` мм до грани вертикальной стены x=3000."""
    face = 3000 - 100
    return [
        WallCand((0, 1000), (face - gap, 1000), 100, "fill", 1.0),
        WallCand((3000, 0), (3000, 3000), 200, "fill", 1.0),
    ]


def test_arch_between_end_and_cross_wall():
    ops = detect_openings(Prims(page_w=842, page_h=595), _corner_walls(800), SCALE)
    assert [(o.type, o.width, o.center) for o in ops] == [("arch", 800, (2500, 1000))]


def test_short_gap_to_cross_wall_closes():
    assert detect_openings(Prims(page_w=842, page_h=595), _corner_walls(300), SCALE) == []


def test_free_end_far_from_wall_not_arch():
    assert detect_openings(Prims(page_w=842, page_h=595), _corner_walls(2400), SCALE) == []


# откосы, короба, торцы (R1.1, задачи 2-3)


def test_small_fill_pieces_grouped():
    """Заливку стены режут на куски по узлам: откос 200×100 у угла остаётся, отдельный
    маленький контур (стояк) нет."""
    wall = _rect(0, 0, 3000, 100)
    jamb = _rect(3000, 0, 3200, 100)
    riser = _rect(5000, 5000, 5100, 5100)
    got = wall_polys(Prims(polys=[wall, jamb, riser]), SCALE)
    assert len(got) == 2


def test_jamb_stub_kept_at_corner():
    """Откос 130 мм торцом в вертикальную стену становится куском и держит проём узким."""
    polys = [
        _rect(0, 950, 2000, 1050),  # перегородка
        _rect(2900, 950, 3030, 1050),  # откос
        _rect(3030, 0, 3230, 3000),  # вертикальная стена
    ]
    walls = detect_walls(Prims(polys=polys, page_w=842, page_h=595), SCALE)
    ops = detect_openings(Prims(polys=polys, page_w=842, page_h=595), walls, SCALE)
    assert [(o.type, o.width) for o in ops] == [("arch", 900)]


def test_parallel_band_closes_gap():
    """Разрыв наружной стены закрыт утолщением другой толщины (у шахты): стена сплошная."""
    cands = [
        WallCand((0, 0), (0, 3000), 200, "hatch", 1.0),
        WallCand((0, 4000), (0, 7000), 200, "hatch", 1.0),
        WallCand((40, 3100), (40, 3900), 280, "hatch", 1.0),
    ]
    assert _band_closed(cands[0], cands[1], cands)
    assert not _band_closed(cands[0], cands[1], cands[:2])


def _box(*sides: WallCand) -> list[WallCand]:
    """Наружная стена x=0, перегородка по y=2000 с торцом у x=630 и стенки в пролёте."""
    return [
        WallCand((0, 0), (0, 6000), 200, "hatch", 1.0),
        WallCand((630, 2000), (3000, 2000), 70, "hatch", 1.0),
        *sides,
    ]


def test_shaft_box_side_closed():
    """В пролёт упираются две стенки короба: перегородка доходит до наружной стены."""
    cands = _box(
        WallCand((300, 2120), (300, 2900), 135, "fill", 1.0),
        WallCand((500, 2120), (500, 2900), 80, "hatch", 1.0),
    )
    got = _close_boxes(cands)
    assert got[1].a == (100, 2000)
    assert got[0] == cands[0] and got[2:] == cands[2:]


def test_closet_side_keeps_passage():
    """Одна короткая стенка шкафа у прохода короба не делает: проход остаётся."""
    cands = _box(WallCand((500, 2150), (500, 3450), 80, "hatch", 1.0))
    assert _close_boxes(cands)[1] == cands[1]


def test_door_in_box_span_kept():
    """В пролёте нарисована дуга двери: это проход, а не сторона короба."""
    cands = _box(
        WallCand((300, 2120), (300, 2900), 135, "fill", 1.0),
        WallCand((500, 2120), (500, 2900), 80, "hatch", 1.0),
    )
    assert _close_boxes(cands, [((120, 2000), 500)])[1] == cands[1]


def test_tee_partition_is_not_box():
    """Длинная поперечная перегородка в пролёте это Т-узел, разрыв не закрывается."""
    cands = [
        WallCand((0, 0), (0, 6000), 200, "hatch", 1.0),
        WallCand((1300, 2000), (3000, 2000), 70, "hatch", 1.0),
        WallCand((600, 2100), (600, 5000), 80, "hatch", 1.0),
    ]
    assert _close_boxes(cands)[1] == cands[1]


def test_arch_edge_on_end_cap():
    """Штриховка у торца рваная: край арки по торцевой линии поперёк стены."""
    walls = [
        WallCand((1000, 0), (1000, 2000), 84, "hatch", 1.0),
        WallCand((1000, 3000), (1000, 5000), 84, "hatch", 1.0),
    ]
    cap = _seg(958, 2180, 1042, 2180)
    ops = detect_openings(Prims(segs=[cap], page_w=842, page_h=595), walls, SCALE)
    assert [(o.type, o.width) for o in ops] == [("arch", 820)]


def test_arch_cap_rejects_far_short_and_outside():
    """Торцевая линия дальше 250 мм, короче 0.8 толщины или вне полосы края не двигает."""
    walls = [
        WallCand((1000, 0), (1000, 2000), 84, "hatch", 1.0),
        WallCand((1000, 3000), (1000, 5000), 84, "hatch", 1.0),
    ]
    for cap in (
        _seg(958, 2300, 1042, 2300),  # дальше 250 мм
        _seg(980, 2100, 1020, 2100),  # короче
        _seg(1100, 2100, 1184, 2100),  # вне полосы
    ):
        ops = detect_openings(Prims(segs=[cap], page_w=842, page_h=595), walls, SCALE)
        assert [(o.type, o.width) for o in ops] == [("arch", 1000)]


def test_arch_cap_nearest_to_piece_end():
    """Две линии поперёк у края: берём ближайшую к торцу куска, дальше раскладка пола."""
    walls = [
        WallCand((1000, 0), (1000, 2000), 84, "hatch", 1.0),
        WallCand((1000, 3000), (1000, 5000), 84, "hatch", 1.0),
    ]
    caps = [_seg(958, 2100, 1042, 2100), _seg(958, 2200, 1042, 2200)]
    ops = detect_openings(Prims(segs=caps, page_w=842, page_h=595), walls, SCALE)
    assert [(o.type, o.width) for o in ops] == [("arch", 900)]


def test_corner_gap_door_not_doubled():
    """Дверь в разрыве у угла: одна дверь, арки поверх нет."""
    walls = _corner_walls(800)
    # петля у торца перегородки (x=2100), полотно поперёк стены
    arc = Arc((2100 / K, 1050 / K), 760 / K, 0, 90)
    ops = detect_openings(Prims(arcs=[arc], page_w=842, page_h=595), walls, SCALE)
    assert "arch" not in [o.type for o in ops]


def test_corner_gap_filled_or_covered():
    """Разрыв у угла залит (блок) или закрыт стеной другой толщины в той же полосе: не арка."""
    block = _rect(2100, 950, 2900, 1050)
    assert (
        detect_openings(Prims(polys=[block], page_w=842, page_h=595), _corner_walls(800), SCALE)
        == []
    )
    covered = [*_corner_walls(800), WallCand((2000, 1020), (2950, 1020), 160, "fill", 1.0)]
    assert detect_openings(Prims(page_w=842, page_h=595), covered, SCALE) == []


@pytest.mark.parametrize(("gap", "arch"), [(1800, True), (1850, False)])
def test_corner_gap_arch_max(gap, arch):
    ops = detect_openings(Prims(page_w=842, page_h=595), _corner_walls(gap), SCALE)
    assert bool(ops) is arch


def test_free_end_partition_is_arch_known():
    """Известное поведение (D-066): полустенка в 500-1800 мм от поперечной стены даёт арку
    с низкой уверенностью, план уходит оператору."""
    ops = detect_openings(Prims(page_w=842, page_h=595), _corner_walls(1500), SCALE)
    assert [o.type for o in ops] == ["arch"] and ops[0].confidence < 0.5


def test_riser_inside_l_contour_not_grouped():
    """Стояк внутри габарита Г-образного контура стен, но без касания, в группу не входит."""
    ell = Poly(
        [
            (p[0] / K, p[1] / K)
            for p in [(0, 0), (4000, 0), (4000, 100), (100, 100), (100, 4000), (0, 4000)]
        ],
        GREY,
    )
    riser = _rect(2000, 2000, 2100, 2100)
    assert len(wall_polys(Prims(polys=[ell, riser]), SCALE)) == 1


def test_box_sides_flush_to_partition():
    """Стенки короба вплотную к грани перегородки не считаются стеной за пролётом."""
    cands = _box(
        WallCand((300, 2035), (300, 2900), 135, "fill", 1.0),
        WallCand((500, 2035), (500, 2900), 80, "hatch", 1.0),
    )
    assert _close_boxes(cands)[1].a == (100, 2000)


def test_door_hinge_past_ragged_end_kept():
    """Петля двери на 20 мм за торцом куска (рваная штриховка): пролёт не закрывается."""
    cands = _box(
        WallCand((300, 2120), (300, 2900), 135, "fill", 1.0),
        WallCand((500, 2120), (500, 2900), 80, "hatch", 1.0),
    )
    assert _close_boxes(cands, [((650, 2000), 500)])[1] == cands[1]


def _cell(text: str, x: float, y: float) -> Text:
    return Text(text=text, bbox=(x, y, x + 30, y + 8), angle=0)


def test_total_without_label_is_column_sum():
    """Экспликация vector-04: строка итога без «Итого», только «59,11 м²» под столбцом."""
    col = ["7,80", "13,68", "13,68", "15,13", "3,30", "2,07", "3,45"]
    texts = [_cell(v, 700, 100 + 12 * i) for i, v in enumerate(col)]
    texts.append(_cell("59,11 м²", 698, 100 + 12 * len(col)))
    assert declared_area(Prims(texts=texts)) == 59.11


def test_column_total_is_bottom_not_partial_sum():
    """В каждой строке «м²»: 5,37 = 3,30 + 2,07 частичная сумма, итог ниже."""
    col = ["3,30 м²", "2,07 м²", "5,37 м²", "13,68 м²", "24,42 м²"]
    texts = [_cell(v, 700, 100 + 12 * i) for i, v in enumerate(col)]
    assert declared_area(Prims(texts=texts)) == 24.42


def test_room_labels_above_table_ignored():
    """Подписи площадей на плане стоят в том же столбце выше таблицы."""
    texts = [_cell("18,20 м²", 700, 20), _cell("9,10", 705, 40)]
    texts += [_cell(v, 700, 100 + 12 * i) for i, v in enumerate(["7,80", "13,68", "15,13"])]
    texts.append(_cell("36,61 м²", 700, 136))
    assert declared_area(Prims(texts=texts)) == 36.61


def test_area_not_column_sum_is_not_total():
    texts = [_cell("7,80", 700, 100), _cell("13,68", 700, 112), _cell("30,00 м²", 700, 124)]
    texts.append(_cell("21,48 м²", 900, 124))  # другой столбец
    assert declared_area(Prims(texts=texts)) is None


def test_far_arc_does_not_block_box():
    """Дуга двери далеко поперёк пролёта (в соседней комнате) короб не отменяет."""
    cands = _box(
        WallCand((300, 2120), (300, 2900), 135, "fill", 1.0),
        WallCand((500, 2120), (500, 2900), 80, "hatch", 1.0),
    )
    assert _close_boxes(cands, [((300, 6500), 800)])[1].a == (100, 2000)


def test_jamb_at_partition_end_is_node():
    """vector-01: откос поперечной стены вплотную к торцу перегородки (зазор 0) это узел.
    Короткие куски той же стены ниже не стенки короба, перегородка не уходит дальше."""
    cands = [
        WallCand((0, 0), (0, 6000), 200, "hatch", 1.0),
        WallCand((100, 2000), (1700, 2000), 68, "hatch", 1.0),
        WallCand((1742, 2034), (1742, 2100), 84, "hatch", 1.0),
        WallCand((1753, 2164), (1753, 2800), 84, "hatch", 1.0),
        WallCand((2700, 0), (2700, 6000), 72, "hatch", 1.0),
    ]
    assert _close_boxes(cands)[1] == cands[1]


def _curved_facade_pdf(segments: int = 20) -> bytes:
    """demo-2k-54 и кривой фасад снаружи правой стены: полуэллипс из коротких залитых отрезков,
    вынос 1500 мм, толщина 300, концы касаются наружных углов (как эркер на обмере)."""

    import pymupdf

    data, _, scale = synth_pdf("demo-2k-54")
    k = MM_PER_PT_1 * scale
    doc = pymupdf.open("pdf", data)
    page = doc[0]
    x0, y0, y1, bulge, t = 13075, 2850, 9750, 1500, 300
    inner, outer = [], []
    for i in range(segments + 1):
        a = math.pi * i / segments
        x, y = x0 + bulge * math.sin(a), y0 + (y1 - y0) * (1 - math.cos(a)) / 2
        nx, ny = (y1 - y0) / 2 * math.sin(a), -bulge * math.cos(a)  # нормаль наружу
        n = math.hypot(nx, ny)
        inner.append((x, y))
        outer.append((x + nx / n * t, y + ny / n * t))
    for i in range(segments):  # отрезки без зазоров: соседние делят ребро, как в CAD
        quad = [inner[i], inner[i + 1], outer[i + 1], outer[i], inner[i]]
        page.draw_polyline([(x / k, y / k) for x, y in quad], fill=(0.42, 0.42, 0.42), width=0)
    return doc.tobytes()


@pytest.mark.parametrize("segments", [20, 80])
def test_curved_facade_low_confidence(segments):
    """Кривой фасад не распознан: уверенность ≤ 0.5 и issue `oblique_walls`. При 80 отрезках
    других ошибок нет, и потолок держит именно этот признак."""
    r = recognize_pdf(_curved_facade_pdf(segments), 0)
    assert r.model is not None
    assert r.confidence <= 0.5
    assert "oblique_walls" in [i["code"] for i in r.issues]


def test_straight_plan_no_oblique_issue():
    r = recognize_pdf(synth_pdf("demo-2k-54")[0], 0)
    assert "oblique_walls" not in [i["code"] for i in r.issues] and r.confidence > 0.9


def test_oblique_share_counts_slanted_fill_edges():
    """Косые рёбра заливки, которой касается стена, считаются; прямоугольник и отдельный
    косой знак (условные обозначения) нет."""
    wall = [(0.0, 0.0), (4000.0, 0.0), (4000.0, 200.0), (0.0, 200.0)]
    cand = WallCand((0, 100), (4000, 100), 200, "fill", 1.0)
    slanted = [(4000.0, 0.0), (4200.0, 0.0), (4600.0, 3000.0), (4400.0, 3000.0)]
    legend = [(9000.0, 0.0), (9800.0, 600.0), (9800.0, 720.0), (9000.0, 120.0)]
    assert oblique_share([wall, legend], [cand]) == 0
    got = oblique_share([wall, slanted, legend], [cand])
    assert got == pytest.approx(2 * 3027 / (2 * 4000), abs=0.02)


@pytest.mark.parametrize("step", [5, 50, 1000])
def test_straight_wall_of_thin_triangles_not_oblique(step):
    """Сплошная штриховка AutoCAD режет заливку на узкие треугольники: стена прямая."""
    tris = []
    for x in range(0, 10000, step):
        a, b = float(x), float(x + step)
        tris += [[(a, 0.0), (b, 0.0), (a, 200.0)], [(b, 0.0), (b, 200.0), (a, 200.0)]]
    cand = WallCand((0, 100), (10000, 100), 200, "fill", 1.0)
    assert oblique_share(tris, [cand]) < 0.01


def test_round_columns_at_wall_ignored():
    """Круглые колонны 600 мм у стены (каркасный дом), нарисованные кривыми PDF: после
    extract это ромбы, косой стеной они не считаются."""
    import pymupdf

    data, _, scale = synth_pdf("demo-2k-54")
    k = MM_PER_PT_1 * scale
    doc = pymupdf.open("pdf", data)
    for cx in range(4000, 13000, 1500):  # 6 колонн у внутренней грани верхней стены
        doc[0].draw_circle((cx / k, 3450 / k), 300 / k, fill=(0.42, 0.42, 0.42), width=0)
    prims = extract(doc.tobytes(), 0)
    s = find_scale(prims)
    assert len(prims.polys[-1].points) == 4  # круг из кривых Безье пришёл ромбом
    assert oblique_share(wall_polys(prims, s), detect_walls(prims, s)) < 0.01  # без правила 4.6%


def test_round_polyline_column_ignored():

    wall = [(0.0, 0.0), (6000.0, 0.0), (6000.0, 200.0), (0.0, 200.0)]
    cols = [
        [
            (cx + 300 * math.cos(i * math.pi / 16), 500 + 300 * math.sin(i * math.pi / 16))
            for i in range(32)
        ]
        for cx in (1000, 3000, 5000)
    ]
    cand = WallCand((0, 100), (6000, 100), 200, "fill", 1.0)
    assert oblique_share([wall, *cols], [cand]) < 0.01


# стены: короткая толстая стена из соседних заливок (R1.2, задача 1)


def _balcony_side() -> list[Poly]:
    """vector-04: перегородка 90 и боковая стена балкона 300 вплотную, у торца наружной."""
    return [
        _rect(5000, 1993, 10585, 2393),  # наружная стена 400
        _rect(10585, 2393, 10675, 7133),  # перегородка 90 вниз
        _rect(10675, 1993, 10975, 3743),  # боковая стена балкона 300
        _rect(5000, 7133, 10675, 7333),  # нижняя стена, чтобы был план
    ]


def test_short_wall_of_two_fills_kept():
    walls = detect_walls(Prims(polys=_balcony_side(), page_w=842, page_h=595), SCALE)
    side = [
        w
        for w in walls
        if w.a[0] == w.b[0] and abs(w.a[0] - 10825) <= 20 and abs(w.thickness - 300) <= 20
    ]
    assert side and max(abs(w.b[1] - w.a[1]) for w in side) >= 1600
    part = [w for w in walls if w.a[0] == w.b[0] and abs(w.a[0] - 10630) <= 20]
    assert part and all(abs(w.thickness - 90) <= 20 for w in part)
    assert max(max(w.a[1], w.b[1]) for w in part) >= 7100


def test_fill_symbol_at_wall_still_dropped():
    """Щит 300 × 600 гранью у стены и торцом в неё: значок, а не стена."""
    polys = [
        _rect(0, 0, 6000, 200),
        _rect(0, 200, 200, 5000),
        _rect(0, 4800, 6000, 5000),
        _rect(2000, 200, 2600, 500),
    ]
    walls = detect_walls(Prims(polys=polys, page_w=842, page_h=595), SCALE)
    assert not any(
        min(w.a[0], w.b[0]) >= 1900 and max(w.a[0], w.b[0]) <= 2700 and max(w.a[1], w.b[1]) <= 600
        for w in walls
    )


def test_arc_does_not_move_to_side_wall_end():
    """vector-04: дуга балконной двери у торца боковой стены 300. Горизонтальная стена 170
    ближе к центру дуги, но откоса своей стены у двери нет: двери нет, а не дверь на
    продолжении боковой стены вниз."""
    walls = [
        WallCand((10825, 1993), (10825, 3743), 300, "fill", 1.0),
        WallCand((12530, 3658), (13946, 3658), 170, "fill", 1.0),
    ]
    arc = Arc((11076 / K, 3713 / K), 627 / K, 0, 90)
    ops = detect_openings(Prims(arcs=[arc], page_w=842, page_h=595), walls, SCALE)
    assert not [o for o in ops if o.type in ("door", "balcony_door")]


@pytest.mark.parametrize(("fitted", "width"), [(True, 980), (False, 900)])
def test_fitted_arc_hinge_snaps_to_jamb(fitted, width):
    """Дуга, подобранная по растру, сдвинута от откоса на 80 мм (центр гуляет от прогона к
    прогону, raster-01 на CI): край проёма со стороны петли встаёт на торец стены. Дуга из
    вектора точная, её не двигаем (vector-01: кусок стены у откоса короче проёма)."""
    walls = [
        WallCand((0, 1000), (2000, 1000), 200, "fill", 1.0),
        WallCand((3000, 1000), (5000, 1000), 200, "fill", 1.0),
    ]
    arc = Arc((2080 / K, 1000 / K), 900 / K, 0, 90, fitted)
    ops = detect_openings(Prims(arcs=[arc], page_w=842, page_h=595), walls, SCALE)
    doors = [o for o in ops if o.type == "door"]
    assert len(doors) == 1 and doors[0].width == width


def test_arc_prefers_wall_with_gap_on_tie():
    """Входная дверь: центр дуги на грани и тонкой стены, и толстой соседней. Дверь идёт
    на ту, где у дуги есть откос, а не на ту, что выше по списку."""
    walls = [
        WallCand((3987, 9224), (7177, 9224), 600, "fill", 1.0),
        WallCand((5427, 9460), (8189, 9460), 128, "fill", 1.0),
        WallCand((9155, 9460), (13545, 9460), 128, "fill", 1.0),
    ]
    arc = Arc((9123 / K, 9525 / K), 902 / K, 90, 180)
    ops = detect_openings(Prims(arcs=[arc], page_w=842, page_h=595), walls, SCALE)
    doors = [o for o in ops if o.type == "door"]
    assert len(doors) == 1 and doors[0].center[1] == 9460


def _vert_near(walls: list[WallCand], x0: float, x1: float) -> list[WallCand]:
    return [
        w for w in walls if w.a[0] == w.b[0] and x0 <= w.a[0] <= x1 and min(w.a[1], w.b[1]) < 3700
    ]


def test_split_ignores_foreign_vertex():
    """Посторонний контур с вершиной по x внутри ширины полосы не режет её не там."""
    polys = [*_balcony_side(), _rect(10650, 20000, 12650, 20300)]
    walls = detect_walls(Prims(polys=polys, page_w=842, page_h=842), SCALE)
    near = _vert_near(walls, 10550, 10950)
    assert sorted({round(w.thickness / 10) * 10 for w in near}) == [90, 300]
    assert len({w.a[0] for w in near}) == 2


def test_composite_corner_not_split():
    """Утеплитель 100 огибает угол, ядро 300 упирается в ядро поперечной стены: верхняя
    стена остаётся одной толщиной 400, как и левая."""
    polys = [
        _rect(0, 0, 6000, 100),  # утеплитель верхней
        _rect(400, 100, 6000, 400),  # ядро верхней
        _rect(0, 100, 100, 5000),  # утеплитель левой
        _rect(100, 100, 400, 5000),  # ядро левой
    ]
    walls = detect_walls(Prims(polys=polys, page_w=842, page_h=595), SCALE)
    top = [w for w in walls if w.a[1] == w.b[1] and max(w.a[0], w.b[0]) > 3000]
    assert top and all(abs(w.thickness - 400) <= 20 for w in top)


def test_door_centre_inside_wall_with_partition_near():
    """Петля в коробке посередине стены 250: центр дуги на оси у откоса. Перегородка рядом
    гранью в 50 мм от центра не отнимает дверь."""
    walls = [
        WallCand((0, 1125), (3000, 1125), 250, "fill", 1.0),
        WallCand((3900, 1125), (7000, 1125), 250, "fill", 1.0),
        WallCand((2900, 1250), (2900, 4000), 100, "fill", 1.0),
    ]
    arc = Arc((3000 / K, 1125 / K), 900 / K, 0, 90)
    ops = detect_openings(Prims(arcs=[arc], page_w=842, page_h=595), walls, SCALE)
    assert [(o.type, o.width) for o in ops if o.type != "arch"] == [("door", 900)]


# окна: остекление балкона за поперечной стеной (R1.2, задача 2)


def _glazing_prims(with_cross: bool = True) -> Prims:
    """vector-04: наружная стена 400 до боковой стены балкона 300, дальше остекление полосой
    без заливки (грани y 1993 и 2093, стекло 2043), три створки с импостами 50 мм."""
    polys = [_rect(5000, 1993, 10975, 2393), _rect(5000, 2393, 5200, 6000)]
    if with_cross:
        polys += [_rect(10675, 2393, 10975, 3743), _rect(13748, 1993, 13968, 4573)]
    segs = [_seg(10975, 1993, 13854, 1993), _seg(10975, 2093, 13854, 2093)]
    for x0, x1 in ((11075, 11935), (11985, 12844), (12894, 13754)):
        segs += [_seg(x0, y, x1, y) for y in (1993, 2043, 2093)]  # рама, стекло, рама
        segs += [_seg(x0, 1993, x0, 2093), _seg(x1, 1993, x1, 2093)]
    segs += [_seg(10975, 1993, 10975, 2093), _seg(13854, 1993, 13854, 2093)]
    return Prims(polys=polys, segs=segs, page_w=1190, page_h=842)


def test_glazing_beyond_cross_wall_not_extending():
    prims = _glazing_prims()
    walls = detect_walls(prims, SCALE)
    glazing = [w for w in walls if w.a[1] == w.b[1] and abs(w.a[1] - 2043) <= 20]
    assert glazing and all(abs(w.thickness - 100) <= 20 for w in glazing)
    ops = detect_openings(prims, walls, SCALE)
    wins = [o for o in ops if o.type == "window" and o.center[0] > 10975]
    assert len(wins) == 1 and abs(wins[0].center[1] - 2043) <= 20
    assert abs(wins[0].width - 2679) <= 60
    top = [w for w in walls if w.a[1] == w.b[1] and abs(w.a[1] - 2193) <= 20]
    assert max(max(w.a[0], w.b[0]) for w in top) <= 10975 + 20


def test_glazing_without_cross_walls_is_not_wall():
    """Две параллельные линии без поперечных стен на концах (размерная цепочка, мебель)
    стеной не становятся."""
    walls = detect_walls(_glazing_prims(with_cross=False), SCALE)
    assert not [w for w in walls if w.a[1] == w.b[1] and abs(w.a[1] - 2043) <= 20]


def test_corner_window_kept():
    """Окно у угла между концом линии и поперечной стеной остаётся окном этой линии:
    поперечная стена за окном, а не между линией и окном."""
    walls = [
        WallCand((0, 100), (3000, 100), 200, "fill", 1.0),
        WallCand((4600, 0), (4600, 3000), 200, "fill", 1.0),
    ]
    segs = [_seg(3100, y, 4400, y) for y in (30, 100, 170)]
    ops = detect_openings(Prims(segs=segs, page_w=842, page_h=595), walls, SCALE)
    assert [(o.type, o.center[1]) for o in ops] == [("window", 100)]


def _glazed_balcony() -> Prims:
    """Комната 4000 × 4000 и справа балкон без подписи: фасад сверху продолжает
    остекление полосой 100 вровень по наружной грани, две створки с рамами."""
    polys = [
        _rect(0, 0, 3700, 300),
        _rect(0, 300, 300, 3700),
        _rect(0, 3700, 3700, 4000),
        _rect(3700, 0, 4000, 4000),  # между комнатой и балконом
        _rect(4000, 3700, 5500, 4000),
        _rect(5500, 0, 5800, 4000),
    ]
    segs = [_seg(4000, y, 5500, y) for y in (0, 100)]
    for x0, x1 in ((4100, 4725), (4775, 5400)):
        segs += [_seg(x0, y, x1, y) for y in (0, 50, 100)]
        segs += [_seg(x0, 0, x0, 100), _seg(x1, 0, x1, 100)]
    return Prims(polys=polys, segs=segs, page_w=842, page_h=595)


def test_glazed_unlabeled_room_is_balcony():
    """Помещение без подписи за остеклением балкон: стена между ним и комнатой
    наружная, окно на ней не ошибка валидатора."""
    from app.domain.apartment.validate import validate
    from app.recognition.assemble import assemble
    from app.recognition.rooms import label_rooms

    prims = _glazed_balcony()
    walls = detect_walls(prims, SCALE)
    model, shift = assemble(walls, detect_openings(prims, walls, SCALE))
    model = label_rooms(model, prims, SCALE, shift, glazing_points(walls))
    kinds = sorted(r.type for r in model.rooms)
    assert kinds == ["balcony", "other"]
    between = [w for w in model.walls if w.start.x == w.end.x and w.thickness == 300]
    mid = sorted(between, key=lambda w: w.start.x)[1]
    assert mid.kind == "exterior"
    assert any(o.type == "window" for o in model.openings)
    assert not [i for i in validate(model) if "наружную" in i.message]


def test_glazing_in_niche_is_not_wall():
    """Ниша 1500 × 300 со шкафом в перегородке: с обеих сторон полосы стены, это не
    остекление."""
    polys = [
        _rect(0, 0, 4000, 200),  # стена сверху
        _rect(0, 3000, 2000, 3300),  # перегородка до ниши
        _rect(3500, 3000, 6000, 3300),  # после ниши
        _rect(1750, 3000, 2000, 3600),  # торцы ниши
        _rect(3500, 3000, 3750, 3600),
        _rect(0, 6000, 6000, 6200),  # стена снизу
    ]
    segs = [_seg(2000, y, 3500, y) for y in (3000, 3300)]
    segs += [_seg(2250, 3150, 3250, 3150), _seg(2250, 3000, 2250, 3300)]
    segs += [_seg(3250, 3000, 3250, 3300)]
    walls = detect_walls(Prims(polys=polys, segs=segs, page_w=842, page_h=595), SCALE)
    assert not [w for w in walls if w.tag == "glazing"]


# разрывы перегородок без дуг (R1.2, задача 3)


def test_jamb_end_not_second_corner_arch():
    """vector-04: в торец полустенки упирается арка поперечной перегородки. Торец занят
    откосом, второй арки от него до стены напротив нет. Известное поведение (D-071):
    настоящий угловой проход с двумя арками у одного торца теряет вторую арку."""
    walls = [
        WallCand((0, 100), (6000, 100), 200, "fill", 1.0),  # стена сверху, грань 200
        WallCand((3000, 1400), (3000, 5000), 100, "fill", 1.0),  # полустенка, торец 1400
        WallCand((0, 1445), (2150, 1445), 90, "fill", 1.0),  # арка 2150..2950 у полустенки
    ]
    ops = detect_openings(Prims(page_w=842, page_h=595), walls, SCALE)
    assert [(o.type, o.width, o.center) for o in ops] == [("arch", 800, (2550, 1445))]


def test_box_side_end_not_corner_arch():
    """Стенка короба шахты: торец в заливке короба, это угол, а не свободный торец."""
    walls = [
        WallCand((7000, 6952), (11000, 6952), 100, "fill", 1.0),
        WallCand((10181, 8511), (10181, 9519), 62, "hatch", 1.0),
    ]
    prims = Prims(polys=[_rect(10150, 8495, 10675, 9395)], page_w=842, page_h=595)
    assert detect_openings(prims, walls, SCALE) == []


def _hatched(
    x0: float, y0: float, x1: float, y1: float, margin: float, far: float | None = None
) -> list[Seg]:
    """Белая штриховка: контур и штрихи под 45° по общей сетке листа x + y = 360·n, как
    у ArchiCAD. У ближнего торца без штрихов полоса `margin`, у дальнего `far`."""
    segs = [_seg(x0, y0, x1, y0), _seg(x1, y0, x1, y1), _seg(x1, y1, x0, y1), _seg(x0, y1, x0, y0)]
    hor = x1 - x0 >= y1 - y0
    end = margin if far is None else far
    lo, hi = (x0 + margin, x1 - end) if hor else (y0 + margin, y1 - end)
    for n in range(int((x0 + y0) // 360), int((x1 + y1) // 360) + 2):
        c = 360 * n
        # отрезок прямой x + y = c внутри прямоугольника
        xa, xb = max(x0, c - y1), min(x1, c - y0)
        if xb - xa < 20:
            continue
        if (hor and (xa < lo or xb > hi)) or (not hor and (c - xb < lo or c - xa > hi)):
            continue
        segs.append(_seg(xa, c - xa, xb, c - xb))
    return segs


def test_hatch_partition_gap_is_arch():
    """Перегородка 100 белой штриховкой с разрывом 900 без дуги, последний штрих в 300 мм
    от торца: кусок у разрыва не теряется, в разрыве арка 900."""
    segs = _hatched(0, 0, 300, 8000, 20) + _hatched(8700, 0, 9000, 8000, 20)
    segs += _hatched(300, 0, 8700, 300, 20) + _hatched(300, 7700, 8700, 8000, 20)
    segs += _hatched(300, 3000, 4000, 3100, 20, 300) + _hatched(4900, 3000, 8700, 3100, 300, 20)
    prims = Prims(segs=segs, page_w=842, page_h=595)
    walls = detect_walls(prims, SCALE)
    part = [w for w in walls if w.a[1] == w.b[1] and abs(w.a[1] - 3050) <= 20]
    assert part and min(min(w.a[0], w.b[0]) for w in part) <= 320
    assert any(abs(max(w.a[0], w.b[0]) - 4000) <= 20 for w in part)
    assert any(abs(min(w.a[0], w.b[0]) - 4900) <= 20 for w in part)
    arches = [o for o in detect_openings(prims, walls, SCALE) if o.type == "arch"]
    assert [(abs(o.width - 900) <= 20, abs(o.center[1] - 3050) <= 20) for o in arches] == [
        (True, True)
    ]


def test_wide_gap_not_arch():
    """Разрыв 3200 в штрихованной перегородке остаётся двумя стенами без арки."""
    segs = _hatched(0, 0, 300, 8000, 20) + _hatched(8700, 0, 9000, 8000, 20)
    segs += _hatched(300, 0, 8700, 300, 20) + _hatched(300, 7700, 8700, 8000, 20)
    segs += _hatched(300, 3000, 2500, 3100, 20, 300) + _hatched(5700, 3000, 8700, 3100, 300, 20)
    prims = Prims(segs=segs, page_w=842, page_h=595)
    walls = detect_walls(prims, SCALE)
    assert not [o for o in detect_openings(prims, walls, SCALE) if o.type == "arch"]


def test_hatch_stub_with_one_stroke_kept():
    """Огрызок 90 × 190 у стены с одним штрихом (vector-04, откос арки) остаётся куском
    перегородки, между ним и перегородкой арка 810."""
    segs = _hatched(0, 0, 300, 8000, 20) + _hatched(8700, 0, 9000, 8000, 20)
    segs += _hatched(300, 0, 8700, 300, 20) + _hatched(300, 7700, 8700, 8000, 20)
    segs += _hatched(300, 3000, 8700, 3200, 20)
    segs += [
        _seg(3000, 3200, 3000, 3390),
        _seg(3090, 3200, 3090, 3390),
        _seg(3000, 3390, 3090, 3390),
    ]
    segs += [_seg(3000, 3360, 3090, 3270)]  # единственный штрих
    segs += _hatched(3000, 4200, 3090, 7700, 300, 20)
    prims = Prims(segs=segs, page_w=842, page_h=595)
    walls = detect_walls(prims, SCALE)
    stub = [w for w in walls if w.a[0] == w.b[0] and abs(w.a[0] - 3045) <= 20 and w.b[1] < 3500]
    assert stub
    arches = [o for o in detect_openings(prims, walls, SCALE) if o.type == "arch"]
    assert [(abs(o.width - 810) <= 20, abs(o.center[0] - 3045) <= 20) for o in arches] == [
        (True, True)
    ]


def _hatched_plan() -> list[Seg]:
    segs = _hatched(0, 0, 300, 8000, 20) + _hatched(8700, 0, 9000, 8000, 20)
    segs += _hatched(300, 0, 8700, 300, 20) + _hatched(300, 7700, 8700, 8000, 20)
    return segs + _hatched(300, 3000, 4000, 3100, 20, 300) + _hatched(4900, 3000, 8700, 3100, 300)


def test_many_small_rects_do_not_slow_hatch_grid():
    """Торцы прямоугольников без штрихов (мебель, таблицы, текст кривыми) в сетку не идут.
    1000 пустых прямоугольников на поле листа: без отбора 3 с, с отбором 0.1 с."""
    import time

    rects: list[Seg] = []
    for n in range(1000):
        x, y = 9500 + (n * 4.937) % 4800, 100 + (n * 9.811) % 9900
        rects += [_seg(x, y, x + 120, y), _seg(x + 120, y, x + 120, y + 100)]
        rects += [_seg(x + 120, y + 100, x, y + 100), _seg(x, y + 100, x, y)]
    t0 = time.perf_counter()
    detect_walls(Prims(segs=_hatched_plan() + rects, page_w=842, page_h=595), SCALE)
    assert time.perf_counter() - t0 < 1.0


def test_long_partition_with_column_at_end_is_arch():
    """Длинная перегородка со свободным торцом в 900 мм от стены, сбоку у торца залитая
    колонна: арка остаётся (правило заливки только для стенки короба, BOX_LEN)."""
    walls = [
        WallCand((0, 1000), (3900, 1000), 100, "fill", 1.0),
        WallCand((5000, 0), (5000, 3000), 200, "fill", 1.0),
    ]
    prims = Prims(polys=[_rect(3600, 1050, 3900, 1350)], page_w=842, page_h=595)
    ops = detect_openings(prims, walls, SCALE)
    assert [(o.type, o.width) for o in ops] == [("arch", 1000)]


def test_glazing_on_hatch_walls():
    """Тот же балкон, но стены только белой штриховкой, без заливки: поперечные стены
    начинаются от грани верхней, а не от угла, остекление и окно всё равно находятся."""
    from tests.recognition.test_oblique import _hatch_fill, _hatch_strip

    glazed = _glazed_balcony()
    segs = list(glazed.segs)
    for x0, y0, x1, y1 in [
        (0, 0, 3700, 300),
        (0, 300, 300, 3700),
        (0, 3700, 3700, 4000),
        (3700, 0, 4000, 4000),
        (4000, 3700, 5500, 4000),
        (5500, 0, 5800, 4000),
    ]:
        segs += _hatch_strip([(x0, y0), (x1, y0), (x1, y1)], [(x0, y0), (x0, y1), (x1, y1)])
        segs += _hatch_fill(x0, y0, x1, y1)
    prims = Prims(segs=segs, page_w=842, page_h=595)
    walls = detect_walls(prims, SCALE)
    assert [w for w in walls if w.tag == "glazing"]
    wins = [o for o in detect_openings(prims, walls, SCALE) if o.type == "window"]
    assert len(wins) == 1 and abs(wins[0].width - 1300) <= 60
