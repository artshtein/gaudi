"""Вывод модели сегментации и маска стен от неё (план R3, задача 4)."""

import io
import logging
import os
import time

import numpy as np
import pytest
from PIL import Image

from app.core.config import get_settings
from app.recognition import raster
from app.recognition.ml import infer
from app.recognition.ml.render import CLASSES
from app.recognition.pipeline import recognize_image
from tests.recognition.test_raster import MM_PER_PX, _blob_photo, _hatched_plan


@pytest.fixture
def model_on(monkeypatch):
    monkeypatch.setattr(get_settings(), "recognition_model", True)


def _img(data: bytes) -> Image.Image:
    return raster.load(data)[0]


def test_missing_model_falls_back(model_on, monkeypatch, caplog):
    monkeypatch.setattr(infer, "MODEL_PATH", infer.MODEL_PATH.with_name("missing.onnx"))
    img = _img(_hatched_plan())
    with caplog.at_level(logging.WARNING, logger=infer.__name__):
        assert infer.seg_probs(img) is None
        m = raster.wall_mask(img, MM_PER_PX)
    assert np.array_equal(m, raster.classic_wall_mask(img, MM_PER_PX))
    assert sum("recognition model unavailable" in r.message for r in caplog.records) == 1


def test_broken_model_falls_back(model_on, monkeypatch, tmp_path):
    bad = tmp_path / "walls.onnx"
    bad.write_bytes(b"not a model")
    monkeypatch.setattr(infer, "MODEL_PATH", bad)
    img = _img(_hatched_plan())
    assert np.array_equal(
        raster.wall_mask(img, MM_PER_PX), raster.classic_wall_mask(img, MM_PER_PX)
    )


def test_setting_off_is_classic(monkeypatch):
    monkeypatch.setattr(get_settings(), "recognition_model", False)
    monkeypatch.setattr(infer, "seg_probs", lambda img: pytest.fail("модель вызвана"))
    img = _img(_hatched_plan())
    assert np.array_equal(
        raster.wall_mask(img, MM_PER_PX), raster.classic_wall_mask(img, MM_PER_PX)
    )


@pytest.mark.parametrize("size", [(600, 400), (3000, 600), (513, 1100)])
def test_small_and_long_images(size):
    img = Image.new("L", size, 255)
    p = infer.seg_probs(img)
    assert p is not None
    assert p.shape[1:] == (size[1], size[0])
    assert p.shape[0] in (4, len(CLASSES))  # до круга 3 «арка» была частью двери
    assert p.dtype == np.float32
    assert np.allclose(p.sum(0), 1, atol=1e-4)
    assert (p[1] > raster.SEG_WALL_P).mean() < 0.01  # чистый лист без стен


def test_tiles_agree_on_seams():
    """Стык тайлов не даёт ступеньки: сдвиг картинки на полтайла почти не меняет маску.
    Планы в своём масштабе: увеличенная штриховка меряла бы модель, а не стыки."""
    plan = _img(_hatched_plan())
    img = Image.new("L", (plan.width * 2, plan.height * 2), 255)
    for x, y in ((0, 0), (1, 0), (0, 1), (1, 1)):
        img.paste(plan, (x * plan.width, y * plan.height))
    a = infer.seg_probs(img)[1] > raster.SEG_WALL_P
    shift = infer.TILE // 2
    moved = Image.new("L", (img.width + shift, img.height), 255)
    moved.paste(img, (shift, 0))
    b = (infer.seg_probs(moved)[1] > raster.SEG_WALL_P)[:, shift:]
    assert (a != b).mean() < 0.002


def test_not_a_plan_still_rejected(model_on):
    r = recognize_image(_blob_photo())
    assert r.model is None and [i["code"] for i in r.issues] in (["not_a_plan"], ["too_complex"])


def test_hatched_room_by_model(model_on):
    img = _img(_hatched_plan())
    m = raster.wall_mask(img, MM_PER_PX)
    assert m[112, 300] and m[300, 112] and m[487, 300] and m[300, 687]  # четыре наружные
    assert not m[300, 250]  # пол комнаты
    r = recognize_image(_hatched_plan(), MM_PER_PX)
    assert r.model is not None
    assert sum(1 for w in r.model.walls if 220 <= w.thickness <= 280) >= 4


@pytest.mark.xfail(reason="крупный план с редкой штриховкой: стены рвутся (D-100)", strict=True)
def test_hatched_room_at_double_scale(model_on):
    """5 мм/px: ни веса круга 2, ни круга 3 помещений не находят. Начнут, тест об этом скажет."""
    plan = _img(_hatched_plan())
    buf = io.BytesIO()
    plan.resize((plan.width * 2, plan.height * 2)).save(buf, "PNG")
    r = recognize_image(buf.getvalue(), MM_PER_PX / 2)
    assert r.model is not None and len(r.model.rooms) == 2


@pytest.mark.skipif(bool(os.environ.get("CI")), reason="время меряется только локально")
def test_inference_time():
    img = Image.new("L", (2500, 1768), 255)
    infer.seg_probs(Image.new("L", (64, 64), 255))  # сессия создана
    t0 = time.perf_counter()
    infer.seg_probs(img)
    assert time.perf_counter() - t0 <= 4.0


def test_small_blobs_dropped(model_on, monkeypatch):
    """Пятно меньше SEG_MIN_MM2 (подпись, значок) не попадает в маску стен."""
    p = np.zeros((4, 400, 400), np.float32)
    p[0] = 1
    p[:, 50:350, 50:80] = [[[0]], [[1]], [[0]], [[0]]]  # стена 3000×300 мм при 10 мм/px
    p[:, 200:240, 200:240] = [[[0]], [[1]], [[0]], [[0]]]  # пятно 400×400 мм
    monkeypatch.setattr(raster, "seg_probs", lambda img: p)
    m = raster.wall_mask(Image.new("L", (400, 400), 255), MM_PER_PX)
    assert m[200, 65] and not m[220, 220]


def _probs(shape, walls=(), windows=()):
    p = np.zeros((len(CLASSES), *shape), np.float32)
    p[0] = 1
    for cls, boxes in ((1, walls), (2, windows)):
        for y0, y1, x0, x1 in boxes:
            p[:, y0:y1, x0:x1] = 0
            p[cls, y0:y1, x0:x1] = 1
    return p


def _mask(monkeypatch, p):
    monkeypatch.setattr(raster, "seg_probs", lambda img: p)
    return raster.wall_mask(Image.new("L", p.shape[:0:-1], 255), MM_PER_PX)


def test_hole_in_flat_fill_closed(model_on, monkeypatch):
    """Дыра модели в сплошной заливке стены закрывается, серый радиатор рядом нет."""
    p = _probs((400, 400), walls=[(50, 170, 50, 90), (240, 350, 50, 90)])
    a = np.full((400, 400), 255, np.uint8)
    a[50:350, 50:90] = 110  # стена 3000×400 мм, модель потеряла 700 мм
    a[180:230, 100:120] = 190  # радиатор
    monkeypatch.setattr(raster, "seg_probs", lambda img: p)
    m = raster.wall_mask(Image.fromarray(a), MM_PER_PX)
    assert m[50:350, 50:90].all() and not m[180:230, 100:120].any()


def test_mostly_rejected_fill_stays_out(model_on, monkeypatch):
    """Заливку, которую модель в основном не считает стеной (шахта), целиком не берём."""
    p = _probs((400, 400), walls=[(50, 350, 50, 80), (50, 100, 200, 300)])
    a = np.full((400, 400), 255, np.uint8)
    a[50:350, 50:80] = 110
    a[50:250, 200:300] = 60
    monkeypatch.setattr(raster, "seg_probs", lambda img: p)
    assert not raster.wall_mask(Image.fromarray(a), MM_PER_PX)[150:250, 200:300].any()


def test_loggia_behind_wide_window_kept(model_on, monkeypatch):
    """Лоджия держится за квартиру только широкими окнами: стены рвутся на 1800 мм."""
    flat = [(300, 330, 50, 100), (300, 330, 280, 330), (300, 600, 50, 80), (300, 600, 300, 330)]
    loggia = [(80, 110, 50, 330), (80, 120, 50, 80), (80, 120, 300, 330)]
    glass = [(300, 330, 100, 280), (120, 300, 55, 70), (120, 300, 305, 320)]
    m = _mask(monkeypatch, _probs((700, 700), flat + loggia, glass))
    assert m[95, 200] and m[315, 60] and m[500, 60]


def test_legend_and_frame_dropped(model_on, monkeypatch):
    """Образцы стен в легенде крупнее порога площади, но далеко от плана."""
    flat = [(100, 130, 50, 400), (100, 400, 50, 80), (100, 400, 370, 400), (370, 400, 50, 400)]
    m = _mask(monkeypatch, _probs((600, 900), [*flat, (100, 200, 700, 800), (0, 600, 890, 900)]))
    assert m[115, 200] and not m[150, 750] and not m[300, 895]


def test_pier_between_windows_kept(model_on, monkeypatch):
    """Простенок 550×310 мм между окнами меньше порога площади, но это стена."""
    walls = [(100, 131, 50, 100), (100, 131, 220, 275), (100, 131, 395, 450), (100, 500, 50, 80)]
    walls.append((100, 500, 420, 450))
    m = _mask(monkeypatch, _probs((600, 600), walls, [(100, 131, 100, 220), (100, 131, 275, 395)]))
    assert m[115, 247]


def test_no_walls_is_empty(model_on, monkeypatch):
    assert not _mask(monkeypatch, _probs((300, 300))).any()
    assert not _mask(monkeypatch, _probs((300, 300), (), [(50, 150, 50, 150)])).any()


def test_specks_at_photo_edge_are_not_a_plan(model_on, monkeypatch):
    """Крошки у края фото: масштаб угадан по их толщине, «квартира» 100+ м без помещений."""
    p = _probs((1500, 2000), walls=[(0, 5, 100, 220), (0, 5, 900, 1000), (0, 5, 1800, 1990)])
    monkeypatch.setattr(raster, "seg_probs", lambda img: p)
    buf = io.BytesIO()
    img = Image.new("L", (2000, 1500), 200)
    img.paste(40, (300, 700, 1700, 706))  # ровная линия: выпрямлять нечего
    img.save(buf, "PNG")
    r = recognize_image(buf.getvalue())
    assert r.model is None and [i["code"] for i in r.issues] == ["not_a_plan"]
