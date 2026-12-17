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
DARK_RANGE = (140, 180)  # порог тёмного по Оцу в этих пределах: лучший на наборе (0,704)
CLOSE_PX = 5  # закрыть светлые щели внутри заливки
OPEN_PX = 5  # убрать тонкие линии (размеры, мебель, текст тоньше этого)
SKEW_MAX_DEG = 3.0  # наклон скана ищется в этих пределах
SKEW_MIN_DEG = 0.2  # меньше не поворачиваем: шум поиска
SKEW_SIDE_PX = 1200  # поиск наклона на уменьшенной копии
MIN_AREA_PX = 16  # мельче не стена
SIMPLIFY_PX = 0.8
FRAME_SPAN = 0.8  # рамка листа охватывает не меньше этой доли ширины и высоты
FRAME_MAX_PX = 12  # и тоньше этого: линия рамки 1-2 мм
FRAME_HOLE_SHARE = 0.6  # и пустота внутри не меньше этой доли габарита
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


def otsu(img: Image.Image) -> int:
    """Порог Оцу по гистограмме яркости, в пределах DARK_RANGE."""
    h = np.bincount(np.asarray(img).ravel(), minlength=256).astype(float)
    p = h / h.sum()
    w = np.cumsum(p)
    mu = np.cumsum(p * np.arange(256))
    with np.errstate(divide="ignore", invalid="ignore"):
        between = (mu[-1] * w - mu) ** 2 / (w * (1 - w))
    t = int(np.nanargmax(between)) if np.isfinite(between).any() else DARK_RANGE[1]
    return min(max(t, DARK_RANGE[0]), DARK_RANGE[1])


def skew(img: Image.Image) -> float:
    """Наклон листа в градусах (поворот, который его выпрямляет): строки и столбцы тёмного
    у ровного плана собраны в острые пики, сумма квадратов профилей максимальна."""
    small = img.copy()
    small.thumbnail((SKEW_SIDE_PX, SKEW_SIDE_PX))

    def sharp(a: float) -> float:
        m = np.asarray(small.rotate(a, Image.Resampling.BILINEAR, fillcolor=255)) < 200
        return float((m.sum(1).astype(float) ** 2).sum() + (m.sum(0).astype(float) ** 2).sum())

    steps = round(SKEW_MAX_DEG * 10)
    best = max((k / 10 for k in range(-steps, steps + 1)), key=sharp)
    return max((best + k / 20 for k in (-2, -1, 0, 1, 2)), key=sharp)


def rotate(img: Image.Image, deg: float) -> Image.Image:
    """Поворот на `deg` с расширением холста. Подложку сервис поворачивает этой же функцией
    на угол из `Result.deskew_deg`: тогда стены ложатся на неё (поля expand растут вместе
    с размером картинки, кадр подложки задан в мм)."""
    if deg == 0:
        return img
    return img.rotate(deg, Image.Resampling.BICUBIC, expand=True, fillcolor=255)


def straighten(img: Image.Image) -> tuple[Image.Image, float]:
    """Выпрямленная картинка и угол поворота (0, если наклон меньше SKEW_MIN_DEG)."""
    a = skew(img)
    if abs(a) < SKEW_MIN_DEG:
        return img, 0.0
    return rotate(img, a), a


def wall_mask(img: Image.Image) -> np.ndarray:
    """Маска тёмных заливок: True там, где стена. Сначала открытие (тонкие линии, текст и
    штрихи букв уходят), потом закрытие (щели внутри заливки). В обратном порядке закрытие
    сливало буквы подписи в пятно, оно оставалось ложной стеной (raster-03: 0,16 → 0,92)."""
    t = otsu(img)
    g = img.point(lambda v: 0 if v < t else 255)
    g = g.filter(ImageFilter.MaxFilter(OPEN_PX)).filter(ImageFilter.MinFilter(OPEN_PX))
    g = g.filter(ImageFilter.MinFilter(CLOSE_PX)).filter(ImageFilter.MaxFilter(CLOSE_PX))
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


def _frame(g: Polygon, w: int, h: int) -> bool:
    """Рамка листа: тонкое кольцо почти во весь лист, внутри одна большая пустота (рамка
    со штампом даёт ещё дыру поменьше). Стены плана, снятого вплотную, тоже бывают во весь
    кадр, но комнат внутри несколько, и самая большая меньше FRAME_HOLE_SHARE кадра
    (толщина полосы ≈ 2·площадь / периметр)."""
    x0, y0, x1, y1 = g.bounds
    big = x1 - x0 >= FRAME_SPAN * w and y1 - y0 >= FRAME_SPAN * h
    if not big or not g.interiors or 2 * g.area / g.length > FRAME_MAX_PX:
        return False
    hole = max(Polygon(r).area for r in g.interiors)
    return hole >= FRAME_HOLE_SHARE * (x1 - x0) * (y1 - y0)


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
    h, w = mask.shape
    out = []
    for g in getattr(u, "geoms", [u]):
        if isinstance(g, Polygon) and not _frame(g, w, h):
            for p in _no_holes(g):
                if p.area >= MIN_AREA_PX:
                    out.append([(float(x), float(y)) for x, y in p.exterior.coords][:-1])
    return out


def dark_share(mask: np.ndarray) -> float:
    """Доля площади под маской: у плана стены занимают малую часть листа."""
    return float(mask.mean()) if mask.size else 0.0


def to_prims(img: Image.Image) -> Prims:
    """Примитивы в пикселях уже выпрямленной картинки (`straighten`): стены залитыми
    `Poly`, отрезков, дуг и текста нет. page_w и page_h у неё же, от них считается кадр
    подложки."""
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
