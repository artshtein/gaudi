"""Косая стена на растре (D-104): грань под малым углом это ступеньки в один пиксель."""

import math

import numpy as np
import pytest
from PIL import Image, ImageDraw

from app.domain.apartment.geometry import detect_rooms
from app.domain.apartment.validate import validate
from app.recognition.assemble import assemble
from app.recognition.oblique import drop_staircase, oblique_walls
from app.recognition.raster import FILL, mask_polys
from app.recognition.scale import MM_PER_PT_1, Scale
from app.recognition.types import Poly, Prims
from app.recognition.walls import (
    GROW_MAX,
    WallCand,
    _grow,
    detect_walls,
    oblique_share,
    wall_polys,
)

MM_PX = MM_PER_PT_1 * 72 / 150 * 50  # 1:50 при 150 dpi, около 8,5 мм
SCALE = Scale(MM_PX, "given", 1.0)
W, H, T, MARGIN = 6000, 5000, 300, 500
NOISE_RUN = 25  # строк подряд с одним сдвигом края


def _mask(lean: float, noise: int = 0, dent: float = 0) -> np.ndarray:
    """Комната W×H со стенами T. Правая стена внизу сдвинута влево на `lean` мм. `noise`:
    край маски плывёт участками на столько px. `dent`: на столько мм утоплена середина правой стены
    изнутри (неровная заливка)."""

    def px(pts):
        return [((x + MARGIN) / MM_PX, (y + MARGIN) / MM_PX) for x, y in pts]

    size = (round((W + 2 * MARGIN) / MM_PX), round((H + 2 * MARGIN) / MM_PX))
    img = Image.new("1", size, 0)
    d = ImageDraw.Draw(img)
    d.polygon(px([(0, 0), (W, 0), (W - lean, H), (0, H)]), fill=1)
    k = lean / H
    inner = [(T, T), (W - T - k * T, T)]
    if dent:
        inner += [(W - T, 2000), (W - T + dent, 2000), (W - T + dent, 3000), (W - T, 3000)]
    inner += [(W - T - k * (H - T), H - T), (T, H - T)]
    d.polygon(px(inner), fill=0)
    m = np.array(img)
    if noise:
        rng = np.random.default_rng(7)
        parts = rng.integers(-noise, noise + 1, m.shape[0] // NOISE_RUN + 1)
        rows = np.repeat(parts, NOISE_RUN)[: m.shape[0]]
        m = np.stack([np.roll(row, s) for row, s in zip(m, rows, strict=True)])
    return m


def _detect(mask: np.ndarray):
    prims = Prims(
        polys=[Poly(p, FILL) for p in mask_polys(mask)],
        page_w=mask.shape[1],
        page_h=mask.shape[0],
    )
    fills = wall_polys(prims, SCALE)
    cands = detect_walls(prims, SCALE)
    obl = oblique_walls(fills, cands, MM_PX)
    return fills, cands, drop_staircase(cands, obl, fills), obl


@pytest.mark.parametrize("noise", [0, 1])
@pytest.mark.parametrize("deg", [3, 4, 8, 20])
def test_pixel_staircase_is_one_wall(deg, noise):
    """Наклонная наружная стена: одна косая, контур замкнут, лесенки и ошибок нет."""
    lean = H * math.tan(math.radians(deg))
    fills, _, axis, obl = _detect(_mask(lean, noise))
    assert len(obl) == 1
    o = obl[0]
    real = math.degrees(math.atan2(abs(o.b[0] - o.a[0]), abs(o.b[1] - o.a[1])))
    assert real == pytest.approx(deg, abs=0.5)
    assert o.thickness == pytest.approx(T * math.cos(math.radians(deg)), abs=25)
    model, _ = assemble(axis, [], obl)
    assert len(model.walls) == 4
    assert len(detect_rooms(model)) == 1
    # помещения ставит следующий шаг (rooms.py), здесь только стены
    assert [i.code for i in validate(model) if i.level == "error"] == ["no_rooms"]
    assert oblique_share(fills, axis + obl, px_mm=MM_PX) < 0.01


@pytest.mark.parametrize(("noise", "dent"), [(0, 0), (1, 0), (2, 0), (1, 30), (1, 60)])
def test_straight_noisy_wall_stays_straight(noise, dent):
    """Шум края и неровная заливка на прямой стене не косая стена: осевые куски те же."""
    fills, cands, axis, obl = _detect(_mask(0, noise, dent))
    assert obl == []
    assert axis == cands
    assert {c.a[0] == c.b[0] or c.a[1] == c.b[1] for c in axis} == {True}
    assert oblique_share(fills, axis, px_mm=MM_PX) == 0


def test_shallow_wobble_is_not_oblique():
    """Грань, которая уходит от оси на несколько пикселей (raster-07), не косая стена."""
    d = 6 * MM_PX  # уход 6 px на 1200 мм: 2,4°, круче OBLIQUE_DEG
    fill = [(0, 0), (1200, d), (2400, 0), (2400, 300), (0, 300)]
    wall = WallCand((0, 160), (2400, 160), 300, "fill", 1.0)
    assert oblique_share([fill], [wall], px_mm=MM_PX) == 0
    assert oblique_walls([fill], [wall], MM_PX) == []


def test_partition_along_long_pier_reaches_wall():
    """Перегородка 90 слилась на маске с простенком 400 длиной 1700: идёт по нему до
    наружной стены, а не обрывается внутри простенка через GROW_MAX."""
    outline = [
        (0, 0), (6000, 0), (6000, 400), (3400, 400), (3400, 2100), (3090, 2100),
        (3090, 5000), (3000, 5000), (3000, 400), (0, 400),
    ]  # fmt: skip
    k = SCALE.mm_per_pt
    prims = Prims(polys=[Poly([(x / k, y / k) for x, y in outline], FILL)], page_w=900, page_h=700)
    cands = detect_walls(prims, SCALE)
    (part,) = [c for c in cands if c.thickness < 150]
    assert part.a[1] <= 400  # до внутренней грани наружной стены, дальше ведёт сборка
    assert part.b[1] == pytest.approx(5000, abs=25)
    model, _ = assemble(cands, [])
    (wall,) = [w for w in model.walls if w.thickness < 150]
    assert wall.start.y == 0


def test_thicker_part_of_same_wall_keeps_grow_limit():
    """Утолщение той же стены (ось утолщения внутри куска) не соседний простенок:
    предел роста GROW_MAX прежний."""
    thin = WallCand((0, 0), (0, 3000), 200, "fill", 1.0)
    thick = WallCand((50, 3000), (50, 5000), 300, "fill", 1.0)
    fill = [(-100, 0), (100, 0), (100, 3000), (200, 3000), (200, 5000), (-100, 5000)]
    grown = _grow([thin, thick], [fill])
    assert grown[0].b == (0, 3000 + GROW_MAX)
