"""Растр в черновик R2.0 (план docs/plans/2026-12-17-recognition-r2-0.md, задача 1)."""

import io
from pathlib import Path

from PIL import Image, ImageDraw

from app.recognition.pipeline import recognize_image
from app.recognition.raster import MAX_PX, load, to_prims
from app.recognition.scale import GUESS_CONF, GUESS_WALL_MM, guess_scale
from tests.recognition.rasterize import DATASET, render, source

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
    s = guess_scale(to_prims(load(_png(_room))))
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
    img = load(_png(_room, size=(4000, 3000)))
    assert max(img.size) == MAX_PX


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
