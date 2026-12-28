"""Качество снимка: когда просим клиента переснять (SPEC 2, краевые случаи)."""

import io

import numpy as np
import pytest
from PIL import Image, ImageFilter

from app.recognition.dataset import DATASET, render
from app.recognition.photo import photo_issues

CASES = sorted(d.name for d in DATASET.glob("raster-*"))


def _img(case: str) -> Image.Image:
    return Image.open(io.BytesIO(render(DATASET / case)[0])).convert("L")


def _codes(img: Image.Image) -> list[str]:
    return [i["code"] for i in photo_issues(img)]


def _from_side(img: Image.Image, k: float) -> Image.Image:
    """Верхний край дальше от камеры: он уже нижнего на 2k ширины."""
    w, h = img.size
    seen = [(k * w, 0), (w - k * w, 0), (w, h), (0, h)]
    rows, right = [], []
    for (x, y), (u, v) in zip(seen, [(0, 0), (w, 0), (w, h), (0, h)], strict=True):
        rows += [[x, y, 1, 0, 0, 0, -u * x, -u * y], [0, 0, 0, x, y, 1, -v * x, -v * y]]
        right += [u, v]
    c = np.linalg.solve(np.array(rows, float), np.array(right, float))
    return img.transform(
        img.size, Image.Transform.PERSPECTIVE, tuple(c), Image.Resampling.BICUBIC, fillcolor=235
    )


@pytest.mark.parametrize("case", CASES)
def test_dataset_sheets_are_fine(case):
    """Ни чистый растр, ни скан с наклоном, ни фото с шумом переснимать не просим."""
    assert _codes(_img(case)) == []


def test_reasons():
    img = _img("raster-02")
    assert _codes(img.resize((600, 400))) == ["photo_small"]
    assert _codes(img.point(lambda v: v // 4)) == ["photo_dark"]
    assert _codes(img.filter(ImageFilter.GaussianBlur(7))) == ["photo_blurry"]
    assert _codes(_from_side(img, 0.15)) == ["photo_tilted"]


def test_blank_sheet_is_not_blurry():
    assert _codes(Image.new("L", (1600, 1200), 250)) == []
