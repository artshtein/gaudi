"""Выравнивание перспективы: снимок под углом возвращается к виду сверху (SPEC 6.2)."""

import io
from math import cos, hypot, radians, sin

import numpy as np
import pytest
from PIL import Image

from app.recognition.dataset import DATASET, render
from app.recognition.rectify import FOCAL, apply, find, rectify, warp, whiten


def _sheet(case: str) -> Image.Image:
    img = Image.open(io.BytesIO(render(DATASET / case)[0])).convert("L")
    img.thumbnail((2000, 2000))
    return img


def _camera(img: Image.Image, pitch: float, yaw: float, roll: float):
    """Лист глазами телефона, наклонённого на эти углы: матрица и снимок."""
    w, h = img.size
    f = FOCAL * hypot(w, h)
    a, b, c = (radians(x) for x in (pitch, yaw, roll))
    rx = np.array([[1, 0, 0], [0, cos(a), -sin(a)], [0, sin(a), cos(a)]])
    ry = np.array([[cos(b), 0, sin(b)], [0, 1, 0], [-sin(b), 0, cos(b)]])
    rz = np.array([[cos(c), -sin(c), 0], [sin(c), cos(c), 0], [0, 0, 1]])
    r = rx @ ry @ rz
    lens = np.array([[f, 0, 0], [0, f, 0], [0, 0, 1.0]])
    m = (
        lens
        @ np.c_[r[:, 0], r[:, 1], [0, 0, f]]
        @ np.array([[1, 0, -w / 2], [0, 1, -h / 2], [0, 0, 1.0]])
    )
    seen = apply(m, [(0, 0), (w, 0), (w, h), (0, h)])
    x, y = max(abs(p[0]) for p in seen), max(abs(p[1]) for p in seen)
    m = np.array([[1, 0, x], [0, 1, y], [0, 0, 1.0]]) @ m
    return m, warp(img, m, (round(2 * x), round(2 * y)), int(np.median(np.asarray(img))))


def _error(m: np.ndarray, w: int, h: int) -> float:
    """Наибольшее расхождение точек листа после лучшего подобия, доля ширины."""
    grid = [(x * w, y * h) for x in np.linspace(0.15, 0.85, 5) for y in np.linspace(0.15, 0.85, 5)]
    a, b = np.array(grid), np.array(apply(m, grid))
    p, q = ((v - v.mean(0)) @ np.array([1, 1j]) for v in (a, b))
    s = (p.conj() @ q) / (p.conj() @ p)
    return float(np.abs(q - s * p).max() / abs(s) / w)


@pytest.mark.parametrize("case", ["raster-02", "raster-03", "raster-10"])
@pytest.mark.parametrize("angles", [(8, 0, 0), (15, 0, 0), (0, 20, 2), (15, -15, 3)])
def test_tilted_photo_becomes_flat(case, angles):
    img = _sheet(case)
    m, photo = _camera(img, *angles)
    found = find(photo)
    assert found is not None
    assert _error(m, *img.size) > 0.015
    assert _error(found[0] @ m, *img.size) < 0.012
    flat = rectify(photo)
    assert flat is not None and flat.width * flat.height <= photo.width * photo.height * 1.01


@pytest.mark.parametrize("case", sorted(d.name for d in DATASET.glob("raster-*")))
def test_flat_sheet_is_left_alone(case):
    """Ровный лист и просто повёрнутый скан не трогаем: их доворачивает straighten."""
    img = _sheet(case)
    assert find(img) is None
    assert find(img.rotate(4, Image.Resampling.BICUBIC, expand=True, fillcolor=255)) is None


def test_nothing_to_go_by():
    assert rectify(Image.new("L", (1600, 1200), 250)) is None
    noise = np.random.default_rng(1).integers(0, 255, (900, 1200), np.uint8)
    assert rectify(Image.fromarray(noise)) is None


def test_whiten_removes_shadow_and_keeps_walls():
    a = np.tile(np.linspace(140, 230, 1200), (900, 1))
    a[300:330, 200:1000] = 30
    out = np.asarray(whiten(Image.fromarray(a.astype(np.uint8))))
    assert out[100:250].min() >= 250
    assert out[305:325, 220:980].max() < 80
