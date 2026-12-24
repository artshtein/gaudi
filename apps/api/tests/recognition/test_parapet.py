"""Ограждение балкона цветной штриховкой в рамке того же стиля (D-078)."""

from dataclasses import replace

import pytest

from app.recognition.dataset import DATASET
from app.recognition.extract import extract
from app.recognition.parapet import detect_parapets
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
    """Мокрая зона цветной штриховкой между стенами: грани далеко друг от друга."""
    segs = [_seg(150, 500, 5850, 500), _seg(150, 3500, 5850, 3500)]
    segs += [_seg(x, 500, x + 1000, 1500) for x in range(150, 4800, 50)]
    assert detect_parapets(Prims(segs=segs), SCALE, WALLS) == []


@pytest.mark.parametrize("case", sorted(p.parent.name for p in DATASET.glob("*/source.pdf")))
def test_only_vector_01_has_coloured_fence(case):
    prims = extract((DATASET / case / "source.pdf").read_bytes(), 0)
    scale = find_scale(prims)
    got = detect_parapets(prims, scale, detect_walls(prims, scale))
    assert len(got) == (3 if case == "vector-01" else 0)
