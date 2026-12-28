"""Перегородка с редкой штриховкой, проём у короба шахты и остекление у косой стены (D-109)."""

import numpy as np
import pytest
from PIL import Image, ImageDraw

from app.recognition.openings import detect_openings
from app.recognition.raster import _fill_hatched
from app.recognition.scale import Scale
from app.recognition.types import Prims, Seg
from app.recognition.walls import WallCand, detect_walls, slanted_glazing

MM_PX = 8.0
X0, X1, Y0, Y1 = 100, 114, 60, 260  # перегородка 112×1600 мм
STEP = 40  # редкие штрихи: шаг заметно больше толщины
SCALE = Scale(1.0, "given", 1.0)


def _partition(cross: bool = False) -> Image.Image:
    img = Image.new("L", (400, 400), 255)
    d = ImageDraw.Draw(img)
    d.rectangle((X0, Y0, X1, Y1), outline=60)
    for y in range(Y0 + 30, Y1, STEP):
        d.line((X0, y, X1, y - (X1 - X0)), fill=90)
    if cross:  # поперечная стена сплошной заливкой
        d.rectangle((40, Y1, 300, Y1 + 20), fill=120)
    return img


def _mask(y0: int, y1: int, x0: int = X0, x1: int = X1) -> np.ndarray:
    m = np.zeros((400, 400), bool)
    m[y0 : y1 + 1, x0 : x1 + 1] = True
    return m


def test_partition_continues_along_sparse_hatch():
    """Модель закрасила верх перегородки и бросила её на середине."""
    out = _fill_hatched(_partition(), _mask(Y0, 130), MM_PX)
    assert out[Y0 : Y1 + 1, X0 + 2 : X1 - 1].mean() > 0.97
    assert out.sum() <= (Y1 - Y0 + 5) * (X1 - X0 + 5)  # в стороны стена не растёт


def test_crack_in_partition_is_filled():
    wall = _mask(Y0, Y1)
    wall[140:165] = False
    assert _fill_hatched(_partition(), wall, MM_PX)[Y0 : Y1 + 1, X0 + 2 : X1 - 1].mean() > 0.97


@pytest.mark.parametrize("gap", [10, 14, 24])
def test_field_by_dimension_line_is_not_wall(gap):
    """Поле между стеной и размерной линией тоже полоса с косыми засечками на концах."""
    img = Image.new("L", (400, 400), 255)
    d = ImageDraw.Draw(img)
    d.rectangle((40, 200, 340, 230), fill=120)
    y = 200 - gap
    d.line((60, y, 320, y), fill=120)
    for x in (90, 190, 290):
        d.line((x, y - 14, x, 200), fill=120)
        d.line((x - 9, y + 9, x + 9, y - 9), fill=120)
    wall = _mask(200, 230, 40, 340)
    assert (_fill_hatched(img, wall, MM_PX) & ~wall).sum() == 0


def test_floor_hatch_is_not_wall():
    img = Image.new("L", (400, 400), 255)
    d = ImageDraw.Draw(img)
    for s in range(120, 700, 14):
        d.line((s - 360, 360, s, 0), fill=150)
    d.rectangle((0, 0, 399, 80), fill=255)
    d.rectangle((80, 80, 320, 100), fill=120)
    wall = _mask(80, 100, 80, 320)
    assert (_fill_hatched(img, wall, MM_PX) & ~wall).sum() == 0


def _wall(a, b, t=100) -> WallCand:
    return WallCand(a, b, t, "fill", 1.0)


def test_door_at_corner_belongs_to_partition_not_shaft():
    """Угол кладовки: сюда смотрят торец перегородки и торец стенки короба шахты."""
    walls = [
        _wall((0, 0), (3000, 0)),
        _wall((0, 0), (0, 3000)),
        _wall((3000, 0), (3000, 3000)),
        _wall((0, 3000), (3000, 3000)),
        _wall((1800, 1400), (1800, 3000)),  # правая перегородка кладовки
        _wall((0, 1400), (900, 1400)),  # верхняя, дальше дверь
        _wall((900, 2400), (900, 3000)),  # стенка короба шахты
    ]
    found = [(o.center, o.type) for o in detect_openings(Prims([], [], [], [], 1, 1), walls, SCALE)]
    assert ((1325, 1400), "arch") in found
    assert not [c for c, _ in found if c[0] == 900]


def _balcony(right_frame: bool) -> tuple[Prims, list[WallCand], list[WallCand]]:
    """Балкон: слева простенок, справа косая стена, сверху остекление с одной линией стекла."""
    segs = [
        Seg((400, 0), (3000, 0), 0.5, None),
        Seg((400, 100), (3000, 100), 0.5, None),
        Seg((500, 50), (2900 if right_frame else 2850, 50), 0.5, None),
        Seg((500, 0), (500, 100), 0.5, None),
    ]
    if right_frame:
        segs.append(Seg((2900, 0), (2900, 100), 0.5, None))
    walls = [_wall((-2000, 150), (400, 150), 300), _wall((200, 0), (200, 1500), 400)]
    return Prims(segs, [], [], [], 1, 1), walls, [_wall((3120, -50), (3020, 1500), 200)]


@pytest.mark.parametrize("right_frame", [True, False])
def test_glazing_ends_at_slanted_wall(right_frame):
    prims, walls, slanted = _balcony(right_frame)
    assert not [w for w in detect_walls(prims, SCALE) if w.tag == "glazing"]
    stubs = slanted_glazing(prims, SCALE, walls, slanted)
    assert [w.tag for w in stubs] == ["glazing"] * 2
    assert stubs[1].b[0] == pytest.approx(3113, abs=5)  # до оси косой стены
    windows = [o for o in detect_openings(prims, walls + stubs, SCALE) if o.type == "window"]
    assert len(windows) == 1
    assert windows[0].width == pytest.approx(2400, abs=30)


def test_no_slanted_wall_no_second_pass():
    prims, walls, _ = _balcony(True)
    assert slanted_glazing(prims, SCALE, walls, []) == []
