"""Растровый план в примитивы R1 (план docs/plans/2026-12-17-recognition-r2-0.md).

Обученной модели нет: тёмные области стен находятся порогом яркости и морфологией
(Pillow MinFilter/MaxFilter), маска превращается в залитые многоугольники `Poly` в пикселях.
Дальше работает пайплайн R1 с масштабом мм на пиксель. Текста растр не даёт (OCR нет).
"""

import io

import numpy as np
from PIL import Image, ImageFilter, ImageOps
from shapely.geometry import LineString, Polygon, box
from shapely.ops import split, unary_union

from app.recognition.types import Poly, Prims

MAX_PX = 2500  # большая сторона после уменьшения: фото с телефона 4000×3000
DARK = 170  # порог яркости тёмного (0-255); задача 2 заменит на порог по Оцу
CLOSE_PX = 5  # закрыть светлые щели внутри заливки
OPEN_PX = 5  # убрать тонкие линии (размеры, мебель, текст тоньше этого)
MIN_AREA_PX = 16  # мельче не стена
SIMPLIFY_PX = 0.8
FILL = (0.2, 0.2, 0.2)  # заливка `Poly`: тёмная, как у стен в векторе


def load(data: bytes) -> Image.Image:
    """Картинка в оттенках серого, повёрнута по EXIF, не больше MAX_PX по большей стороне."""
    img = ImageOps.exif_transpose(Image.open(io.BytesIO(data))).convert("L")
    if max(img.size) > MAX_PX:
        k = MAX_PX / max(img.size)
        img = img.resize((round(img.width * k), round(img.height * k)), Image.Resampling.LANCZOS)
    return img


def wall_mask(img: Image.Image) -> np.ndarray:
    """Маска тёмных заливок: True там, где стена."""
    g = img.point(lambda v: 0 if v < DARK else 255)
    g = g.filter(ImageFilter.MinFilter(CLOSE_PX)).filter(ImageFilter.MaxFilter(CLOSE_PX))
    g = g.filter(ImageFilter.MaxFilter(OPEN_PX)).filter(ImageFilter.MinFilter(OPEN_PX))
    return np.asarray(g) < 128


def _no_holes(g: Polygon) -> list[Polygon]:
    """Многоугольник с дырами режется вертикалью через каждую дыру, пока дыр не останется:
    кольцо стен вокруг комнаты иначе стало бы одной сплошной заливкой."""
    if not g.interiors:
        return [g]
    x = g.interiors[0].centroid.x
    _, y0, _, y1 = g.bounds
    parts = split(g, LineString([(x, y0 - 1), (x, y1 + 1)]))
    return [q for p in parts.geoms if isinstance(p, Polygon) for q in _no_holes(p)]


def mask_polys(mask: np.ndarray) -> list[list[tuple[float, float]]]:
    """Маска в многоугольники без дыр: отрезки строк объединяются, контур упрощается."""
    boxes = []
    for y in range(mask.shape[0]):
        d = np.diff(np.concatenate(([0], mask[y].astype(np.int8), [0])))
        for x0, x1 in zip(np.flatnonzero(d == 1), np.flatnonzero(d == -1), strict=True):
            boxes.append(box(int(x0), y, int(x1), y + 1))
    if not boxes:
        return []
    u = unary_union(boxes).simplify(SIMPLIFY_PX)
    out = []
    for g in getattr(u, "geoms", [u]):
        if isinstance(g, Polygon):
            for p in _no_holes(g):
                if p.area >= MIN_AREA_PX:
                    out.append([(float(x), float(y)) for x, y in p.exterior.coords][:-1])
    return out


def to_prims(img: Image.Image) -> Prims:
    """Примитивы в пикселях: стены залитыми `Poly`, отрезков, дуг и текста нет."""
    polys = [Poly(pts, FILL) for pts in mask_polys(wall_mask(img))]
    return Prims(polys=polys, page_w=img.width, page_h=img.height)
