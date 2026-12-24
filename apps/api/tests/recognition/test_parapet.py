"""Ограждение балкона цветной штриховкой в рамке того же стиля (D-078)."""

import time
from dataclasses import replace

import pytest
from shapely.geometry import box

from app.recognition.dataset import DATASET
from app.recognition.extract import extract
from app.recognition.parapet import detect_parapets
from app.recognition.pipeline import _Clock, _recognize
from app.recognition.scale import Scale, find_scale
from app.recognition.types import Prims, Seg
from app.recognition.walls import WallCand, detect_walls

SCALE = Scale(10.0, "given", 1.0)  # 10 мм в пункте
BLUE = (0.5, 0.87, 1.0)
WALLS = [  # фасад 6 м, балкон сверху; боковые стены вниз от фасада
    WallCand((0, 0), (6000, 0), 300, "fill", 0.9),
    WallCand((0, 0), (0, 4000), 300, "fill", 0.9),
    WallCand((6000, 0), (6000, 4000), 300, "fill", 0.9),
]


def _seg(x0, y0, x1, y1, color=BLUE):
    return Seg((x0 / 10, y0 / 10), (x1 / 10, y1 / 10), 0.54, color)


def _strip(x0, y0, x1, y1, color=BLUE, step=50):
    """Штрихи под 45° в прямоугольнике 150 мм толщиной."""
    if x1 - x0 > y1 - y0:
        return [_seg(x, y0, x + 150, y1, color) for x in range(x0, x1 - 150, step)]
    return [_seg(x0, y, x1, y + 150, color) for y in range(y0, y1 - 150, step)]


def _fence(color=BLUE):
    """Ограждение П: снаружи 1000..5000 × −1500, толщина 150, концы на грани фасада."""
    segs = [
        _seg(1000, -1500, 5000, -1500, color),
        _seg(1150, -1350, 4850, -1350, color),
        _seg(1000, -1500, 1000, -150, color),
        _seg(1150, -1350, 1150, -150, color),
        _seg(5000, -1500, 5000, -150, color),
        _seg(4850, -1350, 4850, -150, color),
    ]
    segs += _strip(1000, -1500, 5000, -1350, color)
    segs += _strip(1000, -1350, 1150, -150, color) + _strip(4850, -1350, 5000, -150, color)
    return segs


def test_fence_becomes_walls():
    got = detect_parapets(Prims(segs=_fence()), SCALE, WALLS)
    assert sorted((w.a, w.b, w.thickness) for w in got) == [
        ((1075, -1425), (1075, 0), 150),
        ((1075, -1425), (4925, -1425), 150),
        ((4925, -1425), (4925, 0), 150),
    ]
    assert {w.tag for w in got} == {"parapet"}


def test_fence_order_does_not_matter():
    fence = _fence()
    a = detect_parapets(Prims(segs=fence), SCALE, WALLS)
    b = detect_parapets(Prims(segs=fence[::-1]), SCALE, WALLS)
    assert len(a) == 3 and set(a) == set(b)


@pytest.mark.parametrize("color", [(0.0, 0.0, 0.0), (0.6, 0.6, 0.6), None])
def test_grey_style_ignored(color):
    assert detect_parapets(Prims(segs=_fence(color)), SCALE, WALLS) == []


def test_unattached_fence_ignored():
    """Та же рамка в стороне от квартиры: образец в легенде."""
    far = [replace(s, a=(s.a[0] + 2000, s.a[1]), b=(s.b[0] + 2000, s.b[1])) for s in _fence()]
    assert detect_parapets(Prims(segs=far), SCALE, WALLS) == []


def test_fence_with_missing_side_ignored():
    """Правой стороны нет: контур не замкнут на стену."""
    segs = [s for s in _fence() if min(s.a[0], s.b[0]) < 485 or max(s.a[1], s.b[1]) <= -135]
    assert detect_parapets(Prims(segs=segs), SCALE, WALLS) == []


def test_outline_with_strokes_only_in_corners_ignored():
    """Цветная рамка, штрихи только у углов: линии коммуникаций, а не ограждение."""
    segs = _fence()[:6]
    segs += _strip(1000, -1500, 1600, -1350, step=10) + _strip(4300, -1500, 5000, -1350, step=10)
    segs += _strip(1000, -1350, 1150, -950, step=10) + _strip(4850, -1350, 5000, -950, step=10)
    assert detect_parapets(Prims(segs=segs), SCALE, WALLS) == []


def test_branch_from_middle_does_not_break_fence():
    """Полоса от середины рамки в никуда отбрасывается, балкон остаётся."""
    segs = [*_fence(), _seg(3000, -3000, 3000, -1500), _seg(3150, -3000, 3150, -1500)]
    segs += _strip(3000, -3000, 3150, -1500)
    assert len(detect_parapets(Prims(segs=segs), SCALE, WALLS)) == 3


def test_chain_with_dangling_end_ignored():
    """От угла рамки полоса уходит дальше в никуда: это схема, а не балкон."""
    segs = [*_fence(), _seg(-1000, -1500, 1000, -1500), _seg(-1000, -1350, 1000, -1350)]
    segs += _strip(-1000, -1500, 1000, -1350)
    assert detect_parapets(Prims(segs=segs), SCALE, WALLS) == []


def test_coloured_floor_hatch_ignored():
    """Мокрая зона цветной штриховкой между стенами: штрихи от грани до грани, но грани
    в метре друг от друга."""
    segs = [_seg(150, 500, 5850, 500), _seg(150, 1500, 5850, 1500)]
    segs += [_seg(x, 500, x + 1000, 1500) for x in range(-300, 5350, 50)]
    assert detect_parapets(Prims(segs=segs), SCALE, WALLS) == []


def test_ticks_between_faces_ignored():
    """Короткие засечки посередине между гранями: размерная цепочка, а не штриховка."""
    segs = _fence()[:6]
    segs += [_seg(x, -1450, x + 50, -1400) for x in range(1000, 4950, 50)]
    segs += [_seg(x, y, x + 50, y + 50) for x in (1050, 4900) for y in range(-1350, -150, 50)]
    assert detect_parapets(Prims(segs=segs), SCALE, WALLS) == []


@pytest.mark.parametrize("case", sorted(p.parent.name for p in DATASET.glob("*/source.pdf")))
def test_only_vector_01_has_coloured_fence(case):
    prims = extract((DATASET / case / "source.pdf").read_bytes(), 0)
    scale = find_scale(prims)
    got = detect_parapets(prims, scale, detect_walls(prims, scale))
    assert len(got) == (3 if case == "vector-01" else 0)


def _on_vector_03(extra):
    """Красные отрезки поверх настоящего обмера, мм листа. Комната 3521..6791 × 7363..12493,
    фасад y = 2183."""
    prims = extract((DATASET / "vector-03" / "source.pdf").read_bytes(), 0)
    scale = find_scale(prims)
    k, red = scale.mm_per_pt, (0.9, 0.1, 0.1)
    prims.segs += [Seg((a / k, b / k), (c / k, d / k), 0.3, red) for a, b, c, d in extra]
    return _recognize(prims, scale, _Clock())


def _box(x0, y0, x1, y1, outline=True):
    t = min(x1 - x0, y1 - y0)
    out = [(x0, y0, x1, y0), (x0, y1, x1, y1), (x0, y0, x0, y1), (x1, y0, x1, y1)]
    out = out if outline else []
    if x1 - x0 > y1 - y0:
        return out + [(x, y0, x + t, y1) for x in range(x0, x1 - t + 1, 50)]
    return out + [(x0, y, x1, y + t) for y in range(y0, y1 - t + 1, 50)]


@pytest.mark.parametrize(
    "extra",
    [
        _box(3521, 9000, 6791, 9100),  # новая перегородка
        [*_box(3521, 9000, 6791, 9100), (3521, 9170, 6791, 9170)],  # и линия штукатурки
        _box(3521, 7363, 3621, 12493),  # обшивка вплотную к стене
        _box(3561, 7363, 3661, 12493),  # обшивка с отступом
        [s for y in range(8000, 8800, 100) for s in _box(3521, y, 6791, y + 100)],  # плитка
    ],
    ids=["partition", "plaster", "furring", "furring-gap", "tiles"],
)
def test_same_hatch_inside_flat_changes_nothing(extra):
    """Ревью: перегородка в комнате делила её на два «балкона» с уверенностью 0,93."""
    base, got = _on_vector_03([]), _on_vector_03(extra)
    assert [(r.type, r.area_m2) for r in got.model.rooms] == [
        (r.type, r.area_m2) for r in base.model.rooms
    ]
    assert len(got.model.walls) == len(base.model.walls) and got.confidence == base.confidence


@pytest.mark.parametrize("third_line", [False, True])
def test_fence_outside_is_balcony_for_engineer(third_line):
    x0, x1, y0, y1, t = 3400, 6700, 1000, 2183, 150
    extra = [(x0, y0, x1, y0), (x0 + t, y0 + t, x1 - t, y0 + t)]
    extra += [(x, y, x, y1) for x, y in ((x0, y0), (x0 + t, y0 + t), (x1, y0), (x1 - t, y0 + t))]
    extra += _box(x0, y0, x1, y0 + t, outline=False)
    extra += _box(x0, y0 + t, x0 + t, y1, outline=False)
    extra += _box(x1 - t, y0 + t, x1, y1, outline=False)
    if third_line:
        extra += [(3610, 1210, 6490, 1210), (3610, 1210, 3610, y1), (6490, 1210, 6490, y1)]
    r = _on_vector_03(extra)
    assert [m.type for m in r.model.rooms].count("balcony") == 1
    assert len(r.model.rooms) == 3
    assert r.confidence <= 0.5 and "parapet_found" in [i["code"] for i in r.issues]


def test_many_coloured_segments_are_quick():
    """Раскладка плитки или сети: 40 тыс. отрезков перебирались 73 с (ревью)."""
    n = 20_000
    segs = [_seg(x := i * 37 % 30000, y := i * 91 % 20000, x + 600, y) for i in range(n)]
    segs += [_seg(x := i * 53 % 30000, y := i * 17 % 20000, x + 90, y + 90) for i in range(n)]
    t0 = time.perf_counter()
    assert detect_parapets(Prims(segs=segs), SCALE, WALLS) == []
    assert time.perf_counter() - t0 < 5


def test_band_across_two_rooms_ignored():
    """Середина полосы ровно на границе комнат: полоса всё равно внутри квартиры."""
    segs = [_seg(150, 2000, 5850, 2000), _seg(150, 2100, 5850, 2100)]
    segs += [_seg(x, 2000, x + 100, 2100) for x in range(150, 5750, 50)]
    prims = Prims(segs=segs)
    assert len(detect_parapets(prims, SCALE, WALLS)) == 1
    rooms = [box(0, 0, 3000, 4000), box(3000, 0, 6000, 4000)]
    assert detect_parapets(prims, SCALE, WALLS, rooms) == []


@pytest.mark.parametrize(
    "extra",
    [_box(3121, 2183, 3221, 12493), _box(3221, 2123, 8681, 2183)],
    ids=["blind-wall", "wall-with-windows"],
)
def test_facade_insulation_is_not_fence(extra, monkeypatch):
    """Сравнение с прогоном без поиска ограждений: цветные линии поверх окон сами по себе
    сбивают поиск окон, это не про ограждения."""
    got = _on_vector_03(extra)
    monkeypatch.setattr("app.recognition.pipeline.detect_parapets", lambda *a, **k: [])
    base = _on_vector_03(extra)
    assert got.model.walls == base.model.walls and got.confidence == base.confidence
    assert "parapet_found" not in [i["code"] for i in got.issues]
