"""Короткий кусок стены, без которого помещение не замыкается (D-114)."""

import numpy as np
import pytest
from PIL import Image, ImageDraw

from app.domain.apartment.model import ApartmentModel, Meta, Opening, Point, Wall
from app.recognition.openings import detect_openings
from app.recognition.raster import _drop_shaft_marks, _fill_flat, _fill_outlined, _Gap, _reach
from app.recognition.rooms import label_rooms
from app.recognition.scale import Scale
from app.recognition.types import Arc, Mark, Poly, Prims
from app.recognition.walls import WallCand, _union, detect_walls

MM_PX = 8.0
SCALE = Scale(1.0, "given", 1.0)
X0, X1, Y0, Y1 = 100, 117, 60, 200  # стена 136×1120 мм между двумя поперечными


def _sheet(tone: int = 215, hatch: int = 6) -> tuple[Image.Image, ImageDraw.ImageDraw]:
    """Торец балкона: бледный контур, частые бледные штрихи, сверху и снизу стены."""
    img = Image.new("L", (400, 400), 255)
    if hatch:
        layer = Image.new("L", (X1 - X0, Y1 - Y0), 255)
        d = ImageDraw.Draw(layer)
        for s in range(0, X1 - X0 + Y1 - Y0, hatch):
            d.line((0, s, s, 0), fill=tone)
        img.paste(layer, (X0, Y0))
    d = ImageDraw.Draw(img)
    d.line((X0, Y0, X0, Y1), fill=tone)
    d.line((X1, Y0, X1, Y1), fill=tone)
    d.rectangle((40, Y0 - 20, 300, Y0), fill=120)
    d.rectangle((40, Y1, 300, Y1 + 20), fill=120)
    return img, d


def _mask(*rects: tuple[int, int, int, int]) -> np.ndarray:
    m = np.zeros((400, 400), bool)
    for x0, y0, x1, y1 in rects:
        m[y0 : y1 + 1, x0 : x1 + 1] = True
    return m


CROSS = ((40, Y0 - 20, 300, Y0), (40, Y1, 300, Y1 + 20))


@pytest.mark.parametrize("turn", [False, True])
@pytest.mark.parametrize("seen", [Y0, 120])
def test_hatched_gap_between_walls_is_wall(seen, turn):
    """Модель нашла торец до половины или не нашла совсем, на листе он нарисован целиком."""
    img, _ = _sheet()
    wall = _mask(*CROSS, (X0, Y0, X1, seen))
    if turn:
        img, wall = img.transpose(Image.Transpose.TRANSPOSE), wall.T
    out = _fill_outlined(img, wall, MM_PX)
    if turn:
        out = out.T
    assert out[Y0 : Y1 + 1, X0 + 1 : X1].mean() > 0.97
    assert (out & ~_mask(*CROSS, (X0 - 2, Y0, X1 + 2, Y1))).sum() == 0


def test_wall_ends_at_its_own_contour_not_at_dimension_line():
    """Размерная линия в 130 мм от торца: стена кончается на своём контуре."""
    img, d = _sheet()
    d.line((X1 + 16, Y0, X1 + 16, Y1), fill=170)
    out = _fill_outlined(img, _mask(*CROSS, (X0, Y0, X1, 120)), MM_PX)
    assert not out[Y0 + 5 : Y1 - 5, X1 + 3 : X1 + 16].any()
    assert out[Y0 : Y1 + 1, X0 + 1 : X1].mean() > 0.97


def test_window_is_not_filled():
    """У окна между гранями линии вдоль стены, косых нет."""
    img, d = _sheet(hatch=0)
    for x in (X0 + 6, X0 + 11):
        d.line((x, Y0, x, Y1), fill=150)
    wall = _mask(*CROSS)
    assert (_fill_outlined(img, wall, MM_PX) == wall).all()


def test_hatched_sill_marked_as_opening_is_not_filled():
    """Подоконную часть окна штрихуют как стену, но модель видит там окно."""
    img, _ = _sheet()
    wall = _mask(*CROSS)
    window = 2 * _mask((X0, Y0 + 20, X1, Y1 - 20)).astype(int)
    assert (_fill_outlined(img, wall, MM_PX, window) == wall).all()


def test_window_mark_in_thin_partition_is_ignored():
    """Перегородка 68 мм: окна в ней не бывает, пятно окна там ошибка модели."""
    img, _ = _sheet()
    wall = _mask(*CROSS, (X0, Y0, X1, 120))
    window = 2 * _mask((X0, 121, X1, Y1 - 1)).astype(int)
    assert _fill_outlined(img, wall, MM_PX / 2, window)[Y0:Y1, X0 + 1 : X1].mean() > 0.97


def test_window_frame_between_thick_walls_is_not_partition():
    """Рама окна со штриховкой пола под ней тонкая, но стены по бокам толще (9100081)."""
    img, _ = _sheet()
    # край маски неровный: в полосе рамы стена выступает на пиксель
    wall = _mask(*CROSS, (X0 - 1, Y0, X1 + 1, Y0 + 1), (X0 - 1, Y1 - 1, X1 + 1, Y1))
    window = 2 * _mask((X0, Y0 + 2, X1, Y1 - 2)).astype(int)
    assert (_fill_outlined(img, wall, MM_PX / 2, window) == wall).all()


def _paper(img: Image.Image, tone: int, noise: float) -> Image.Image:
    """Тот же лист на серой зернистой бумаге."""
    grain = np.random.default_rng(1).normal(0, noise, (img.height, img.width))
    a = np.asarray(img, float) * tone / 255 + grain
    return Image.fromarray(a.clip(0, 255).astype(np.uint8))


@pytest.mark.parametrize("tone", [246, 235])
def test_paper_grain_is_not_hatch(tone):
    """Зерно бумаги темнее 245 давало «штриховку» в любом окне (синтетика 9100028)."""
    img, _ = _sheet(tone=110, hatch=0)
    wall = _mask(*CROSS)
    assert (_fill_outlined(_paper(img, tone, 4), wall, MM_PX) == wall).all()


def test_hatch_on_grey_paper_is_found():
    img, _ = _sheet(tone=150)
    wall = _mask(*CROSS, (X0, Y0, X1, 120))
    out = _fill_outlined(_paper(img, 235, 4), wall, MM_PX)
    assert out[Y0 : Y1 + 1, X0 + 1 : X1].mean() > 0.97


def test_empty_outline_is_not_filled():
    img, _ = _sheet(hatch=0)
    wall = _mask(*CROSS)
    assert (_fill_outlined(img, wall, MM_PX) == wall).all()


def test_outline_with_free_end_is_not_filled():
    """Штрихованный прямоугольник упирается в стену одним концом: шкаф или обшивка."""
    img, d = _sheet()
    d.rectangle((0, Y1, 399, Y1 + 20), fill=255)
    wall = _mask(CROSS[0])
    assert (_fill_outlined(img, wall, MM_PX) == wall).all()


def test_field_by_dimension_line_is_not_filled():
    """Стена, размерная линия рядом с ней и засечки: косые есть только на концах."""
    img, d = _sheet(hatch=0)
    for y in (Y0 + 10, Y1 - 10):
        d.line((X0 - 7, y + 7, X0 + 7, y - 7), fill=120)
        d.line((X1 - 7, y - 7, X1 + 7, y + 7), fill=120)
    wall = _mask(*CROSS)
    assert (_fill_outlined(img, wall, MM_PX) == wall).all()


def _loggia(pier_end: int) -> Prims:
    """Лоджия одним контуром заливки, разрезанным как на растре: простенок 360×1200 мм
    между верхней стеной и нижней, части касаются. `pier_end`: докуда идёт простенок."""

    def rect(x0, y0, x1, y1) -> Poly:
        return Poly([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], (0.2, 0.2, 0.2))

    polys = [
        rect(0, 0, 400, 6000),
        rect(400, 0, 1000, 500),
        # простенок вместе с кусками верхней и нижней стен: одна заливка
        Poly(
            [
                (2600, 0), (3700, 0), (3700, 500), (3500, 500), (3500, pier_end),
                *([(3500, 2020), (2700, 2020), (2700, 1700)] if pier_end == 1700 else []),
                (3140, pier_end), (3140, 500), (2600, 500),
            ],
            (0.2, 0.2, 0.2),
        ),
        rect(400, 1700, 900, 2020),
        rect(3700, 0, 6000, 500),  # разрез по центру соседней комнаты (`_no_holes`)
    ]  # fmt: skip
    return Prims([], polys, [], [], 7000, 7000)


def _pier(prims: Prims) -> list:
    return [
        w
        for w in detect_walls(prims, SCALE)
        if w.a[0] == w.b[0] and abs(w.a[0] - 3320) <= 30 and abs(w.b[1] - w.a[1]) >= 900
    ]


def test_pier_between_two_walls_of_one_fill_is_wall():
    assert _pier(_loggia(1700))


def test_stub_hanging_on_one_wall_is_not_wall():
    """Залитый щит у стены: держится одним концом."""
    assert not _pier(_loggia(1650))


def _corner(hatch: bool = True) -> tuple[Image.Image, np.ndarray]:
    """Угол короба шахты: плечи 72 мм, модель не видит сам угол."""
    layer = Image.new("L", (400, 400), 255)
    d = ImageDraw.Draw(layer)
    if hatch:
        for s in range(0, 800, 7):
            d.line((s, 0, s - 400, 400), fill=170)
    d.rectangle((0, 0, 399, 99), fill=255)
    d.rectangle((0, 211, 399, 399), fill=255)
    d.rectangle((0, 0, 99, 399), fill=255)
    d.rectangle((211, 0, 399, 399), fill=255)
    d.rectangle((100, 100, 201, 201), fill=255, outline=0)  # пустота шахты
    d.rectangle((100, 100, 210, 210), outline=0)
    wall = np.zeros((400, 400), bool)
    wall[100:130, 201:211] = True  # начало вертикального плеча
    wall[201:211, 100:180] = True  # горизонтальное плечо почти до угла
    return layer, wall


def test_corner_of_two_hatched_arms_is_closed():
    img, wall = _corner()
    out = _fill_outlined(img, wall, MM_PX)
    assert out[130:210, 202:210].mean() > 0.97
    assert out[202:210, 180:210].mean() > 0.97
    assert not out[105:195, 105:195].any()


def test_corner_is_closed_when_one_arm_touches_wall_by_both_ends():
    """raster-09: у угла остался кусочек маски, короткое плечо упирается в стену обоими
    концами, а стенка короба кончается у него и в стену не упирается."""
    img, wall = _corner()
    wall[201:211, 205:211] = True
    wall[201:211, 100:180] = True
    out = _fill_outlined(img, wall, MM_PX)
    assert out[130:200, 202:210].mean() > 0.97
    assert not out[105:195, 105:195].any()


def test_closed_arm_reaches_only_its_neighbour():
    closed = _Gap(100, 110, 20, 60, True, True)
    assert _reach(closed, _Gap(58, 66, 40, 99, True, False)) == (20, 60)
    assert _reach(closed, _Gap(300, 308, 40, 99, True, False)) is None


def test_corner_without_hatch_stays_open():
    img, wall = _corner(hatch=False)
    assert (_fill_outlined(img, wall, MM_PX) == wall).all()


def _block(marks: list[Mark]) -> list[tuple[str, tuple[int, int], int]]:
    """Фасад 660 мм: простенок до 4000, окно 1000 мм, дверь 850 мм, простенок с 5850."""
    walls = [
        WallCand((0, 0), (4000, 0), 660, "fill", 1.0),
        WallCand((5850, 0), (8000, 0), 660, "fill", 1.0),
    ]
    prims = Prims([], [], [], [], 1, 1, marks=marks)
    return [(o.type, o.center, o.width) for o in detect_openings(prims, walls, SCALE)]


WINDOW = Mark("window", (3950, -330, 5000, 330))


def test_balcony_door_split_into_two_marks():
    """Дверь балконного блока модель поделила на два пятна уже половины стены."""
    found = _block(
        [WINDOW, Mark("door", (5050, -230, 5800, 50)), Mark("arch", (5400, 0, 5840, 330))]
    )
    doors = [o for o in found if o[0] == "balcony_door"]
    assert len(doors) == 1
    assert doors[0][1][0] == pytest.approx(5425, abs=50)
    assert doors[0][2] == pytest.approx(850, abs=50)


def test_balcony_door_starts_at_its_mark_not_at_window():
    """Пятно окна короче рамы на 100 мм: ширину двери даёт её пятно."""
    short = Mark("window", (3950, -330, 4900, 330))
    found = _block(
        [short, Mark("door", (5000, -230, 5800, 50)), Mark("arch", (5400, 0, 5840, 330))]
    )
    assert ("balcony_door", (5425, 0), 850) in found


def test_unmarked_gap_beside_window_is_not_door():
    assert [t for t, *_ in _block([WINDOW, Mark("door", (5050, -230, 5300, 50))])] == ["window"]


def _arc_door(
    r: float, marks: list[Mark], cross: list[WallCand] | None = None
) -> list[tuple[str, tuple[int, int], int]]:
    """Тот же фасад, дверь у правого простенка по дуге радиуса `r` от 5000."""
    walls = [
        WallCand((0, 0), (4000, 0), 660, "fill", 1.0),
        WallCand((5850, 0), (8000, 0), 660, "fill", 1.0),
    ]
    arc = Arc((5000 + r, 330), r, 100, 180, fitted=True)
    prims = Prims([], [], [arc], [], 1, 1, marks=marks)
    walls += cross or []
    return [(o.type, o.center, o.width) for o in detect_openings(prims, walls, SCALE)]


def test_window_of_block_is_found_beside_arc_door():
    """raster-07: пятно окна слилось с соседним и вылезло на балкон, но промежуток между
    простенком и дверью закрывает целиком."""
    blot = Mark("window", (2000, -1400, 4950, 200))
    found = dict((t, (c[0], w)) for t, c, w in _arc_door(680, [blot]))
    assert found == {"window": (4500, 1000), "balcony_door": (5425, 850)}


def test_door_reaches_pier_starting_at_face_of_cross_wall():
    """Торец балкона стоит вровень с краем простенка: простенок шире, его край это откос."""
    cross = WallCand((5925, -2000), (5925, -330), 150, "fill", 1.0)
    doors = [(c[0], w) for t, c, w in _arc_door(680, [], [cross]) if t == "door"]
    assert doors == [(5425, 850)]


def test_gap_beside_door_without_window_mark_is_not_window():
    assert "window" not in [t for t, *_ in _arc_door(680, [])]


def _hall(turn: bool) -> list[tuple[int, int]]:
    """Перегородка кончается в 1500 мм от стены; `turn`: на её торце стена поворачивает."""
    walls = [
        WallCand((0, 0), (6000, 0), 200, "fill", 1.0),
        WallCand((0, 5000), (6000, 5000), 200, "fill", 1.0),
        WallCand((0, 0), (0, 5000), 200, "fill", 1.0),
        WallCand((6000, 0), (6000, 5000), 200, "fill", 1.0),
        WallCand((3000, 0), (3000, 3400), 100, "fill", 1.0),
    ]
    if turn:
        walls.append(WallCand((2950, 3350), (6000, 3350), 100, "fill", 1.0))
    prims = Prims([], [], [], [], 1, 1)
    return [o.center for o in detect_openings(prims, walls, SCALE)]


def test_corner_of_two_walls_is_not_jamb():
    assert _hall(turn=False) == [(3000, 4150)]
    assert _hall(turn=True) == []


def _flat(entry: str | None) -> list[str]:
    """Комната 4×4 м и балкон за ней без подписей. `entry`: вход в комнату."""
    wall = dict(thickness=200, kind="interior", confidence=1.0)
    model = ApartmentModel(
        meta=Meta(source="upload"),
        walls=[
            Wall(id="w1", start=Point(x=0, y=0), end=Point(x=4000, y=0), **wall),
            Wall(id="w2", start=Point(x=0, y=1400), end=Point(x=4000, y=1400), **wall),
            Wall(id="w3", start=Point(x=0, y=5400), end=Point(x=4000, y=5400), **wall),
            Wall(id="w4", start=Point(x=0, y=0), end=Point(x=0, y=5400), **wall),
            Wall(id="w5", start=Point(x=4000, y=0), end=Point(x=4000, y=5400), **wall),
        ],
        openings=[
            Opening(id="o1", wall_id="w2", type="balcony_door", offset=1500, width=800, height=2100)
        ]
        + (
            [Opening(id="o2", wall_id="w3", type=entry, offset=500, width=900, height=2100)]
            if entry
            else []
        ),
    )
    rooms = label_rooms(model, Prims([], [], [], [], 1, 1), SCALE, (0, 0)).rooms
    return [r.type for r in sorted(rooms, key=lambda r: min(p.y for p in r.polygon))]


def test_room_behind_balcony_door_only_is_balcony():
    assert _flat("arch") == ["balcony", "other"]


def test_two_rooms_with_one_balcony_door_stay_unknown():
    """Вход в комнату не нашли: по одной двери не понять, где балкон."""
    assert _flat(None) == ["other", "other"]


def _broken_contour(step: int) -> Image.Image:
    """Зерно фото выбило из бледного контура каждый `step`-й пиксель."""
    img, d = _sheet(tone=170)
    for x in (X0, X1):
        for y in range(Y0 + 3, Y1, step):
            d.point((x, y), fill=255)
    return img


def test_contour_broken_by_grain_is_still_line():
    """raster-10: линия длиной 35 px без единого просвета на фото почти не встречается."""
    out = _fill_outlined(_broken_contour(12), _mask(*CROSS, (X0, Y0, X1, 120)), MM_PX)
    assert out[Y0 : Y1 + 1, X0 + 1 : X1].mean() > 0.97


def test_dashed_contour_is_not_line():
    """Пунктир и ряды штрихов заняты наполовину, стеной по ним не дорисовываем."""
    img, d = _sheet(hatch=6)
    for y in range(Y0 + 1, Y1, 6):
        d.line((X1, y, X1, y + 2), fill=255)
    wall = _mask(*CROSS)
    assert (_fill_outlined(img, wall, MM_PX) == wall).all()


def test_window_mark_on_smaller_part_does_not_stop_wall():
    """raster-07: пятно окна залезло на треть торца, штриховка при этом идёт по всему."""
    img, _ = _sheet()
    wall = _mask(*CROSS)
    window = 2 * _mask((X0, Y0 + 40, X1, Y0 + 95)).astype(int)
    out = _fill_outlined(img, wall, MM_PX, window)
    assert out[Y0 : Y1 + 1, X0 + 1 : X1].mean() > 0.97


def _shaft(mark: list[tuple[int, int]], tone: int = 106) -> tuple[Image.Image, np.ndarray]:
    """Короб шахты в серых стенах, внутри чёрный знак, модель закрасила и его."""
    img = Image.new("L", (400, 400), 255)
    d = ImageDraw.Draw(img)
    d.rectangle((60, 60, 340, 200), fill=tone)
    d.rectangle((80, 80, 320, 180), fill=255)
    d.polygon(mark, fill=0)
    return img, np.asarray(img) < 200


def test_black_wedge_of_shaft_is_not_wall():
    """raster-05: чёрный клин знака шахты слит со стеной и съедает половину шахты."""
    img, wall = _shaft([(80, 180), (300, 130), (320, 90), (320, 180)])
    out = _drop_shaft_marks(img, wall)
    assert not out[82:179, 82:319].any()
    assert (out | _mask((78, 78, 322, 182)) == wall | _mask((78, 78, 322, 182))).all()


def test_black_column_in_grey_wall_stays():
    """Чёрный монолит в плане с серыми перегородками прямоугольный."""
    img, wall = _shaft([(80, 80), (140, 80), (140, 180), (80, 180)])
    assert (_drop_shaft_marks(img, wall) == wall).all()


def test_slanted_wall_of_common_tone_stays():
    img, wall = _shaft([(80, 180), (300, 130), (320, 90), (320, 180)], tone=0)
    assert (_drop_shaft_marks(img, wall) == wall).all()


@pytest.mark.parametrize(("tone", "filled"), [(106, True), (190, False)])
def test_thin_wall_seen_by_third_is_filled_only_in_wall_tone(tone, filled):
    """raster-05: стенка под шахтой тона всех стен закрашена меньше чем наполовину, и на её
    месте была арка. Радиатор другого тона так не дорисовывается."""
    img = Image.new("L", (400, 400), 255)
    d = ImageDraw.Draw(img)
    d.rectangle((20, 20, 380, 60), fill=106)
    d.rectangle((100, 200, 300, 214), fill=tone)
    wall = _mask((20, 20, 380, 60), (100, 200, 170, 214))
    out = _fill_flat(img, wall)
    assert out[203:212, 180:295].all() == filled


def test_pier_cut_by_ragged_step_is_one_block():
    """raster-07, 100 dpi: уступ простенка смазан на 5 px, между кусками 64 мм заливки."""
    a, b = (5791, 1206, 6337, 1498), (5867, 1562, 6337, 1828)
    solid = [(5791, 1206), (6337, 1206), (6337, 1828), (5791, 1828)]
    assert _union([a, b], [solid]) == [(5791, 1206, 6337, 1828)]
    assert _union([a, b]) == [a, b]


def test_wedge_rule_needs_dark_fill():
    """raster-09: у стен со штриховкой тон стены это бумага, и вместе с клином пропадали
    контур и штрихи стенки шахты."""
    img = Image.new("L", (400, 400), 255)
    d = ImageDraw.Draw(img)
    d.rectangle((60, 60, 340, 200), outline=0)
    d.rectangle((80, 80, 320, 180), outline=0)
    d.polygon([(200, 180), (300, 130), (320, 90), (320, 180)], fill=0)
    wall = _mask((60, 60, 340, 200)) & ~_mask((81, 81, 199, 179))
    assert (_drop_shaft_marks(img, wall) == wall).all()
