"""Растр в черновик R2.0 (план docs/plans/2026-12-17-recognition-r2-0.md, задача 1)."""

import io
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

from app.core.config import get_settings
from app.recognition.dataset import DATASET, render, source
from app.recognition.pipeline import recognize_image
from app.recognition.raster import MAX_PX, load, to_prims
from app.recognition.scale import GUESS_CONF, GUESS_WALL_MM, guess_scale

MM_PER_PX = 10.0  # синтетика: 1 px = 10 мм


@pytest.fixture(autouse=True)
def model(request, monkeypatch):
    """Файл проверяет классическую маску: она работает без walls.onnx и при выключенной
    `recognition_model`. Тесты с `both_masks` идут и с моделью."""
    monkeypatch.setattr(get_settings(), "recognition_model", getattr(request, "param", False))


both_masks = pytest.mark.parametrize(
    "model", [False, True], indirect=True, ids=["classic", "model"]
)


def _png(draw, size=(800, 600)) -> bytes:
    img = Image.new("L", size, 255)
    draw(ImageDraw.Draw(img))
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


def _room(d: ImageDraw.ImageDraw) -> None:
    """Комната 6000×4000 по осям, стены 200 мм (20 px) залиты чёрным."""
    d.rectangle((100, 100, 700, 120), fill=0)
    d.rectangle((100, 480, 700, 500), fill=0)
    d.rectangle((100, 100, 120, 500), fill=0)
    d.rectangle((680, 100, 700, 500), fill=0)


@both_masks
def test_filled_room_walls_with_given_scale():
    r = recognize_image(_png(_room), MM_PER_PX)
    assert r.model is not None
    assert len(r.model.walls) == 4
    lengths = sorted(
        round(abs(w.end.x - w.start.x) + abs(w.end.y - w.start.y)) for w in r.model.walls
    )
    assert lengths[0] >= 3800 and lengths[-1] <= 6200
    assert all(150 <= w.thickness <= 250 for w in r.model.walls)
    assert "scale_guess" not in [i["code"] for i in r.issues]


@both_masks
def test_without_scale_guess_and_low_confidence():
    """Без масштаба: заглушка по толщине стен, issue `scale_guess`, уверенность не выше
    GUESS_CONF, чтобы черновик ушёл оператору."""
    r = recognize_image(_png(_room))
    assert r.model is not None and r.model.walls
    assert "scale_guess" in [i["code"] for i in r.issues]
    assert r.confidence <= GUESS_CONF
    s = guess_scale(to_prims(load(_png(_room))[0]))  # синтетика ровная, выпрямлять нечего
    assert s.source == "guess"
    # толщина 20 px считается GUESS_WALL_MM: стена 200 мм выйдет на 25% толще, это заглушка
    assert abs(s.mm_per_pt - GUESS_WALL_MM / 20) / (GUESS_WALL_MM / 20) < 0.1


@both_masks
def test_blank_image_no_walls_no_crash():
    r = recognize_image(_png(lambda d: None))
    assert r.model is None and r.confidence == 0.0
    assert [i["code"] for i in r.issues] == ["not_a_plan"]


def test_not_an_image_is_error_result():
    r = recognize_image(b"not an image")
    assert r.model is None and [i["code"] for i in r.issues] == ["error"]


def test_large_photo_downscaled():
    img, k = load(_png(_room, size=(4000, 3000)))
    assert max(img.size) == MAX_PX and abs(k - 4000 / MAX_PX) < 0.01


def test_given_scale_survives_downscale():
    """Масштаб задан для исходных пикселей: тот же случай при 150 и 300 dpi (300 dpi
    уменьшается до MAX_PX) даёт близкие IoU и ширину кадра (ревью: план выходил вдвое
    меньше)."""
    from app.domain.apartment.model import ApartmentModel
    from app.recognition.metrics import wall_iou

    case = DATASET / "raster-04"
    expected = ApartmentModel.model_validate_json((source(case) / "expected.json").read_text())
    res = []
    for dpi in (150, 300):
        data, mm = render(case, dpi)
        r = recognize_image(data, mm)
        assert r.model is not None and r.underlay_frame is not None
        res.append((wall_iou(expected, r.model), r.underlay_frame[0]))
    (iou_a, w_a), (iou_b, w_b) = res
    assert abs(iou_a - iou_b) < 0.1
    assert abs(w_a - w_b) / w_a < 0.02


@both_masks
def test_dark_noisy_photo_quick_not_a_plan():
    """Фото в полутени: порог даёт маску почти на всю картинку, detect_walls считал
    минуты. Ранний выход: «не план», быстро (ревью)."""
    import random
    import time

    from PIL import ImageFilter

    rnd = random.Random(1)  # noqa: S311 (шум картинки, не криптография)
    img = Image.new("L", (4000, 3000), 140)
    d = ImageDraw.Draw(img)
    for _ in range(400):
        x, y, rr = rnd.randrange(4000), rnd.randrange(3000), rnd.randrange(20, 200)
        d.ellipse((x - rr, y - rr, x + rr, y + rr), fill=rnd.randrange(60, 220))
    img = img.filter(ImageFilter.GaussianBlur(3))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=70)
    t0 = time.perf_counter()
    r = recognize_image(buf.getvalue())
    assert time.perf_counter() - t0 < 15
    assert r.model is None and [i["code"] for i in r.issues] == ["not_a_plan"]


def test_raster_cases_render_from_source():
    """Каждый случай raster ссылается на исходный случай с эталоном и PDF; рендер даёт
    картинку и мм на пиксель из 1:N и dpi."""
    cases = sorted(p for p in DATASET.iterdir() if p.name.startswith("raster-"))
    assert len(cases) >= 6
    for case in cases:
        src: Path = source(case)
        assert (src / "expected.json").exists() and (src / "source.pdf").exists()
    data, mm = render(DATASET / "raster-02")
    assert Image.open(io.BytesIO(data)).size[0] > 1000
    assert abs(mm - 25.4 / 150 * 35) < 1e-9  # vector-02 в 1:35


def test_photo_variant_is_grey_noisy_and_stable():
    """Вариант `photo` (R2.1, задача 3): JPEG, бумага серая и неровная, рендер не меняется
    от прогона к прогону (eval сравнивает с базовой линией)."""
    import numpy as np

    data, _ = render(DATASET / "raster-11")
    assert data[:2] == b"\xff\xd8"  # JPEG
    assert render(DATASET / "raster-11")[0] == data
    a = np.asarray(Image.open(io.BytesIO(data)).convert("L"), dtype=float)
    h, w = a.shape
    paper = np.median(a[h // 3 : h // 2, w // 3 : w // 2])
    corner = np.median(a[: h // 10, -w // 10 :])
    assert 215 <= paper <= 235 and corner < paper - 5
    assert a[h // 3 : h // 2, w // 3 : w // 2].std() >= 3  # шум


def _blob_photo(mean=200, grid=200, blur=15, noise=3, seed=2) -> bytes:
    """Фото со светлым фоном и крупными размытыми пятнами: доля маски и вершины ниже
    порогов, а сетка R1 огромная (ревью: 53 с)."""
    import numpy as np
    from PIL import ImageFilter

    rnd = np.random.default_rng(seed)
    small = rnd.normal(mean, 60, (3000 // grid + 2, 4000 // grid + 2)).clip(0, 255)
    img = Image.fromarray(small.astype(np.uint8)).resize((4000, 3000), Image.Resampling.BICUBIC)
    a = np.asarray(img.filter(ImageFilter.GaussianBlur(blur))).astype(float)
    a += rnd.normal(0, noise, a.shape)
    buf = io.BytesIO()
    Image.fromarray(a.clip(0, 255).astype(np.uint8)).save(buf, "JPEG", quality=90)
    return buf.getvalue()


@both_masks
def test_blob_photo_quick():
    import time

    t0 = time.perf_counter()
    r = recognize_image(_blob_photo())
    assert time.perf_counter() - t0 < 15
    assert r.model is None and [i["code"] for i in r.issues] in (["not_a_plan"], ["too_complex"])


def test_budget_stops_raster_recognition(monkeypatch):
    """Страховка поверх порогов: срок вышел, значит результат без модели, issue
    `too_complex`, без исключения. Векторный путь срока не задаёт."""
    from app.recognition import pipeline

    monkeypatch.setattr(pipeline, "RASTER_BUDGET_S", 0.0)
    data, mm = render(DATASET / "raster-06")
    r = recognize_image(data, mm)
    assert r.model is None and [i["code"] for i in r.issues] == ["too_complex"]


def _room_with_noise(d: ImageDraw.ImageDraw) -> None:
    """Комната и то, что стеной не является: рамка листа 1 мм (6 px), подпись и размерные
    линии рядом со стеной, штамп-таблица в углу."""
    _room(d)
    d.rectangle((10, 10, 789, 589), outline=0, width=6)  # рамка листа
    d.text((130, 60), "Отв. для вентиляции 2 910 мм", fill=0)
    d.line((100, 80, 700, 80), fill=0, width=1)  # размерная линия
    for x in (100, 400, 700):
        d.line((x, 70, x, 90), fill=0, width=1)
    for y in range(520, 581, 15):  # таблица штампа
        d.line((600, y, 780, y), fill=0, width=2)


def test_frame_text_and_dimensions_are_not_walls():
    r = recognize_image(_png(_room_with_noise), MM_PER_PX)
    assert r.model is not None
    assert len(r.model.walls) == 4, [(w.start, w.end, w.thickness) for w in r.model.walls]
    assert all(150 <= w.thickness <= 250 for w in r.model.walls)


@both_masks
def test_skewed_scan_straightened():
    """Скан повёрнут на 1,5°: стены после выравнивания по осям, их четыре."""
    from app.recognition.raster import skew

    img = Image.open(io.BytesIO(_png(_room))).rotate(1.5, fillcolor=255, expand=True)
    assert abs(skew(img) + 1.5) <= 0.1
    buf = io.BytesIO()
    img.save(buf, "PNG")
    r = recognize_image(buf.getvalue(), MM_PER_PX)
    assert r.model is not None and len(r.model.walls) == 4
    assert abs(r.deskew_deg + 1.5) <= 0.1


@both_masks
def test_walls_land_on_rotated_underlay():
    """Подложка, повёрнутая на `deskew_deg` той же `rotate`, совпадает со стенами: середина
    каждой стены по кадру подложки попадает в тёмное (ревью: кадр считался по исходной
    картинке, стены лежали в повёрнутой и расширенной)."""
    from app.recognition.raster import rotate

    src = Image.open(io.BytesIO(_png(_room, size=(1600, 1200)))).convert("L")
    src = src.rotate(-2.0, Image.Resampling.BICUBIC, fillcolor=255, expand=True)
    buf = io.BytesIO()
    src.save(buf, "PNG")
    r = recognize_image(buf.getvalue(), MM_PER_PX / 2)
    assert r.model is not None and r.underlay_frame is not None and r.deskew_deg != 0
    under = rotate(src, r.deskew_deg)
    width, ox, oy = r.underlay_frame
    px = under.width / width
    for w in r.model.walls:
        x, y = (w.start.x + w.end.x) / 2, (w.start.y + w.end.y) / 2
        u, v = round((x - ox) * px), round((y - oy) * px)
        assert under.getpixel((u, v)) < 128, (w.id, u, v)


def test_raster_confidence_below_operator_threshold():
    """Растр всегда к оператору (D-074 п. 3): даже чистый план с известным масштабом."""
    from app.core.config import get_settings
    from app.recognition.pipeline import RASTER_MAX_CONF

    r = recognize_image(_png(_room), MM_PER_PX)
    assert r.model is not None
    assert r.confidence <= RASTER_MAX_CONF < get_settings().recog_operator_threshold


def test_otsu_in_range():
    from app.recognition.raster import DARK_RANGE, otsu

    t = otsu(Image.open(io.BytesIO(_png(_room))).convert("L"))
    assert DARK_RANGE[0] <= t <= DARK_RANGE[1]


def test_tight_crop_plan_with_thin_walls_kept():
    """План снят вплотную, стены тонкие (10 px), как рамка: но комнат три, и это не рамка."""

    def plan(d: ImageDraw.ImageDraw) -> None:
        d.rectangle((20, 20, 779, 579), outline=0, width=10)
        d.rectangle((400, 20, 409, 579), fill=0)
        d.rectangle((20, 300, 409, 309), fill=0)

    r = recognize_image(_png(plan), MM_PER_PX)
    assert r.model is not None and len(r.model.walls) >= 6


def _hatched(img: Image.Image, rect, step: int, hatch: int = 110, outline: int | None = 0) -> None:
    """Прямоугольник контуром (3 px) с косой штриховкой «/» шагом `step` px."""
    rect = tuple(rect)
    layer = Image.new("L", img.size, 255)
    d = ImageDraw.Draw(layer)
    for t in range(-img.height, img.width, step):
        d.line((t, img.height, t + img.height, 0), fill=hatch, width=1)
    img.paste(layer.crop(rect), rect)
    if outline is not None:
        ImageDraw.Draw(img).rectangle(rect, outline=outline, width=3)


def _hatched_plan(extra=None) -> bytes:
    """Комната 6000×4000 мм, стены 250 мм контуром со штриховкой шагом 6 px, перегородка
    100 мм шагом 16 px (1 px = 10 мм)."""
    img = Image.new("L", (900, 700), 255)
    for r in (
        (100, 100, 700, 125),
        (100, 475, 700, 500),
        (100, 100, 125, 500),
        (675, 100, 700, 500),
    ):
        _hatched(img, r, 6)
    _hatched(img, (400, 125, 410, 475), 16)
    if extra:
        extra(img)
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


def test_hatched_walls_and_partition():
    r = recognize_image(_hatched_plan(), MM_PER_PX)
    assert r.model is not None
    ts = sorted(w.thickness for w in r.model.walls)
    assert len(r.model.walls) >= 5, ts
    assert sum(1 for t in ts if 220 <= t <= 280) >= 4, ts  # наружные 250 мм
    assert any(80 <= t <= 130 for t in ts), ts  # перегородка 100 мм


def test_hatched_wet_zone_is_not_wall():
    """Мокрая зона 2000×2500 мм заштрихована, как монолит, но это пол."""

    def zone(img: Image.Image) -> None:
        _hatched(img, (140, 140, 340, 390), 8, hatch=150, outline=None)
        ImageDraw.Draw(img).rectangle((140, 140, 340, 390), outline=120, width=1)

    base = recognize_image(_hatched_plan(), MM_PER_PX)
    r = recognize_image(_hatched_plan(zone), MM_PER_PX)
    assert r.model is not None and base.model is not None
    assert len(r.model.walls) == len(base.model.walls)
    assert not _hatch_of(_hatched_plan(zone))[140:391, 140:341].any()


def test_door_leaf_and_grey_parapet_are_not_walls():
    """Створка двери (две тёмные линии наискось от стены) и ограждение балкона серым
    контуром со штриховкой не стены."""

    def extra(img: Image.Image) -> None:
        d = ImageDraw.Draw(img)
        d.line((450, 474, 520, 404), fill=0, width=2)
        d.line((456, 474, 526, 404), fill=0, width=2)
        d.line((520, 404, 526, 404), fill=0, width=2)
        _hatched(img, (100, 20, 700, 40), 6, hatch=200, outline=None)
        d.rectangle((100, 20, 700, 40), outline=190, width=2)

    base = recognize_image(_hatched_plan(), MM_PER_PX)
    r = recognize_image(_hatched_plan(extra), MM_PER_PX)
    assert r.model is not None and base.model is not None
    assert len(r.model.walls) == len(base.model.walls)
    mask = _hatch_of(_hatched_plan(extra))
    assert not mask[404:470, 455:530].any()  # створка
    assert not mask[15:45, 130:670].any()  # ограждение


def _hatch_of(data: bytes):
    from app.recognition.raster import hatch_mask

    return hatch_mask(Image.open(io.BytesIO(data)).convert("L"), MM_PER_PX)


@both_masks
def test_boxed_italic_label_is_not_wall():
    """Подпись наклонным шрифтом в рамке: промежутки букв срезаны наискось, как ячейки
    перегородки, но кусок короткий и толстый."""

    def label(img: Image.Image) -> None:
        d = ImageDraw.Draw(img)
        d.rectangle((180, 200, 300, 240), outline=0, width=2)
        for x in range(186, 296, 7):
            d.line((x, 240, x + 5, 200), fill=0, width=2)

    base = recognize_image(_hatched_plan(), MM_PER_PX)
    r = recognize_image(_hatched_plan(label), MM_PER_PX)
    assert r.model is not None and base.model is not None
    assert len(r.model.walls) == len(base.model.walls)
    assert not _hatch_of(_hatched_plan(label))[200:241, 180:301].any()


# задача 4: проёмы по тонким линиям и дугам


def _room_gaps(d: ImageDraw.ImageDraw) -> None:
    """Комната `_room` с разрывом 1200 мм в верхней стене (x 300-420) и 900 мм в нижней
    (x 300-390)."""
    _room(d)
    d.rectangle((300, 100, 420, 120), fill=255)
    d.rectangle((300, 480, 390, 500), fill=255)


def _window(d: ImageDraw.ImageDraw, ink: int = 0) -> None:
    for y in (104, 110, 116):  # рама, стекло, подоконник тонкими линиями
        d.line((300, y, 420, y), fill=ink, width=1)


def _door(d: ImageDraw.ImageDraw, dashed: bool = False, leaf: bool = True) -> None:
    """Петля у торца (300, 480), полотно открыто на 90° в комнату, дуга до второго
    откоса (390, 480)."""
    if leaf:
        d.line((300, 480, 300, 390), fill=0, width=2)
    if dashed:
        for a in range(270, 360, 10):  # разрыв 3° ≈ 5 px, как у пунктира raster-06
            d.arc((210, 390, 390, 570), a, a + 7, fill=0, width=1)
    else:
        d.arc((210, 390, 390, 570), 270, 360, fill=0, width=1)


def _openings(draw) -> list:
    r = recognize_image(_png(draw), MM_PER_PX)
    assert r.model is not None
    return sorted((o.type, o.width) for o in r.model.openings)


def test_window_from_thin_lines_in_gap():
    found = _openings(lambda d: (_room_gaps(d), _window(d)))
    windows = [w for t, w in found if t == "window"]
    assert len(windows) == 1 and abs(windows[0] - 1200) <= 100


def test_window_from_pale_grey_lines():
    """Рамы окна светло-серые, как в части обмеров (raster-05: 233-236): окно находится
    вторым проходом по светлым линиям (R2.1, задача 2)."""
    found = _openings(lambda d: (_room_gaps(d), _window(d, ink=235)))
    windows = [w for t, w in found if t == "window"]
    assert len(windows) == 1 and abs(windows[0] - 1200) <= 100


def test_dark_frame_with_pale_halo_still_line():
    """Тёмная рама со светлым ореолом сглаживания (300 dpi после уменьшения) остаётся
    тонкой линией: ореол не утолщает её за LINE_MAX_W (raster-09 терял окно при общем
    светлом пороге)."""

    def halo(d: ImageDraw.ImageDraw) -> None:
        _room_gaps(d)
        for y in (104, 110, 116):
            d.line((300, y - 2, 420, y - 2), fill=240, width=2)
            d.line((300, y + 1, 420, y + 1), fill=240, width=2)
        _window(d)

    found = _openings(halo)
    windows = [w for t, w in found if t == "window"]
    assert len(windows) == 1 and abs(windows[0] - 1200) <= 100


def test_door_from_arc_and_leaf():
    found = _openings(lambda d: (_room_gaps(d), _door(d)))
    doors = [w for t, w in found if t == "door"]
    assert len(doors) == 1 and abs(doors[0] - 900) <= 100


def test_dashed_door_arc():
    found = _openings(lambda d: (_room_gaps(d), _door(d, dashed=True)))
    doors = [w for t, w in found if t == "door"]
    assert len(doors) == 1 and abs(doors[0] - 900) <= 100


def test_arc_without_leaf_is_not_door():
    """Дуга без полотна (подпись, выноска по окружности) дверью не считается: проём
    остаётся аркой."""
    found = _openings(lambda d: (_room_gaps(d), _door(d, leaf=False)))
    assert "door" not in [t for t, _ in found]


def test_wall_mask_joins_pixel_gaps(monkeypatch):
    """Перегородку из ячеек штриховки рвут перемычки в 1-2 px (сглаживание при уменьшении
    300 dpi, raster-09: 0,11 → 0,59): итоговая маска их сшивает, а разрыв шире 4 px
    (проём) остаётся (R2.1, ревью задачи 1)."""
    import numpy as np
    from scipy import ndimage as ndi

    from app.recognition import raster

    bar = np.zeros((600, 800), bool)
    bar[120:480, 390:400] = True
    bar[200:202, 390:400] = False  # перемычка 2 px
    bar[300:301, 390:400] = False  # 1 px
    bar[400:410, 390:400] = False  # 10 px: проём, не сшивается
    monkeypatch.setattr(raster, "hatch_mask", lambda img, mm=None: bar.copy())
    m = raster.wall_mask(Image.new("L", (800, 600), 255))
    pieces = ndi.label(m[:, 390:400])[1]
    assert pieces == 2
    assert m[200:202, 390:400].all() and not m[403:407, 390:400].any()


def test_budget_from_settings(monkeypatch):
    """Срок растра задаётся настройкой (демо-стенд на медленном CPU, D-077)."""
    from app.core.config import get_settings
    from app.recognition import pipeline

    seen = []
    real = pipeline.limit

    def spy(seconds):
        seen.append(seconds)
        return real(seconds)

    monkeypatch.setattr(pipeline, "limit", spy)
    monkeypatch.setattr(get_settings(), "recognition_raster_budget_s", 45.0)
    recognize_image(_hatched_plan(), MM_PER_PX)
    monkeypatch.setattr(get_settings(), "recognition_raster_budget_s", None)
    recognize_image(_hatched_plan(), MM_PER_PX)
    assert seen == [45.0, pipeline.RASTER_BUDGET_S]


@pytest.mark.parametrize("model", [True], indirect=True)
def test_area_gives_true_scale():
    """План без размеров: по площади квартиры масштаб сходится с настоящим (D-111).
    По толщине стен помещений на этом плане не находилось вовсе."""
    data, mm_per_px = render(DATASET / "raster-06")
    r = recognize_image(data, budget_s=120.0, area_m2=32.4)
    assert r.model is not None and r.underlay_frame is not None
    width = Image.open(io.BytesIO(data)).width * mm_per_px
    assert r.underlay_frame[0] == pytest.approx(width, rel=0.02)
    assert len(r.model.rooms) == 3
