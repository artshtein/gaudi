"""Растровый план в примитивы R1 (план docs/plans/2026-12-17-recognition-r2-0.md).

Обученной модели нет: тёмные области стен находятся порогом яркости и морфологией
(Pillow MinFilter/MaxFilter), маска превращается в залитые многоугольники `Poly` в пикселях.
Дальше работает пайплайн R1 с масштабом мм на пиксель. Текста растр не даёт (OCR нет).
"""

import io

import numpy as np
from PIL import Image, ImageFilter, ImageOps
from shapely.geometry import MultiLineString, Polygon, box
from shapely.ops import split, unary_union

from app.recognition.types import Poly, Prims

MAX_PX = 2500  # большая сторона после уменьшения: фото с телефона 4000×3000
DARK = 170  # порог яркости тёмного (0-255); задача 2 заменит на порог по Оцу
CLOSE_PX = 5  # закрыть светлые щели внутри заливки
OPEN_PX = 5  # убрать тонкие линии (размеры, мебель, текст тоньше этого)
MIN_AREA_PX = 16  # мельче не стена
SIMPLIFY_PX = 0.8
FILL = (0.2, 0.2, 0.2)  # заливка `Poly`: тёмная, как у стен в векторе
# предохранители: тёмное фото или не план давали маску на всю картинку, и detect_walls
# считал минутами (ревью). У планов набора доля маски до 0,11 и вершин до 4 тыс.
MAX_DARK_SHARE = 0.4
MAX_VERTICES = 20000
# сетка правил R1 (walls._cells_inside) из различных x и y вершин: у планов набора до 0,9 млн
# клеток, у пятен фото от 1,4 млн; время растёт с сеткой, а не с числом вершин (ревью)
MAX_GRID = 2_500_000


class NotAPlan(Exception):
    """На картинке не план или снимок слишком тёмный: стены искать бессмысленно."""


def load(data: bytes) -> tuple[Image.Image, float]:
    """Картинка в оттенках серого, повёрнута по EXIF, не больше MAX_PX по большей стороне,
    и во сколько раз уменьшена (1.0 без уменьшения): масштаб задан для исходных пикселей."""
    img = ImageOps.exif_transpose(Image.open(io.BytesIO(data))).convert("L")
    if max(img.size) <= MAX_PX:
        return img, 1.0
    k = MAX_PX / max(img.size)
    small = img.resize((round(img.width * k), round(img.height * k)), Image.Resampling.LANCZOS)
    return small, img.width / small.width


def wall_mask(img: Image.Image) -> np.ndarray:
    """Маска тёмных заливок: True там, где стена."""
    g = img.point(lambda v: 0 if v < DARK else 255)
    g = g.filter(ImageFilter.MinFilter(CLOSE_PX)).filter(ImageFilter.MaxFilter(CLOSE_PX))
    g = g.filter(ImageFilter.MaxFilter(OPEN_PX)).filter(ImageFilter.MinFilter(OPEN_PX))
    return np.asarray(g) < 128


def _no_holes(g: Polygon) -> list[Polygon]:
    """Многоугольник с дырами режется вертикалями через центры дыр, пока дыр не останется:
    кольцо стен вокруг комнаты иначе стало бы одной сплошной заливкой. Все дыры куска
    режутся одним split, цикл вместо рекурсии (тысячи дыр не упираются в глубину)."""
    out, todo = [], [g]
    while todo:
        p = todo.pop()
        if not p.interiors:
            out.append(p)
            continue
        _, y0, _, y1 = p.bounds
        cuts = MultiLineString(
            [[(x, y0 - 1), (x, y1 + 1)] for x in sorted({h.centroid.x for h in p.interiors})]
        )
        todo += [q for q in split(p, cuts).geoms if isinstance(q, Polygon)]
    return out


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


def dark_share(mask: np.ndarray) -> float:
    """Доля площади под маской: у плана стены занимают малую часть листа."""
    return float(mask.mean()) if mask.size else 0.0


def to_prims(img: Image.Image) -> Prims:
    """Примитивы в пикселях: стены залитыми `Poly`, отрезков, дуг и текста нет."""
    mask = wall_mask(img)
    if dark_share(mask) > MAX_DARK_SHARE:
        raise NotAPlan
    polys = [Poly(pts, FILL) for pts in mask_polys(mask)]
    if sum(len(p.points) for p in polys) > MAX_VERTICES:
        raise NotAPlan
    xs = {round(x) for p in polys for x, _ in p.points}
    ys = {round(y) for p in polys for _, y in p.points}
    if len(xs) * len(ys) > MAX_GRID:
        raise NotAPlan
    return Prims(polys=polys, page_w=img.width, page_h=img.height)
