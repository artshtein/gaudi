"""Растр в черновик R2.0 (план docs/plans/2026-12-17-recognition-r2-0.md, задача 1)."""

import io
from pathlib import Path

from PIL import Image, ImageDraw

from app.recognition.dataset import DATASET, render, source
from app.recognition.pipeline import recognize_image
from app.recognition.raster import MAX_PX, load, to_prims
from app.recognition.scale import GUESS_CONF, GUESS_WALL_MM, guess_scale

MM_PER_PX = 10.0  # синтетика: 1 px = 10 мм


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


def test_blank_image_no_walls_no_crash():
    r = recognize_image(_png(lambda d: None))
    assert r.model is None and r.confidence == 0.0
    assert [i["code"] for i in r.issues] == ["scale_unknown"]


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
