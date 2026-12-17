"""Растровый план в примитивы R1 (план docs/plans/2026-12-17-recognition-r2-0.md).

Обученной модели нет: тёмные области стен находятся порогом яркости и морфологией
(Pillow MinFilter/MaxFilter), маска превращается в залитые многоугольники `Poly` в пикселях.
Дальше работает пайплайн R1 с масштабом мм на пиксель. Текста растр не даёт (OCR нет).
"""

import io

import numpy as np
from PIL import Image, ImageFilter, ImageOps
from scipy import ndimage as ndi
from shapely.geometry import MultiLineString, Polygon, box
from shapely.ops import split, unary_union

from app.recognition.budget import check
from app.recognition.types import Poly, Prims

MAX_PX = 2500  # большая сторона после уменьшения: фото с телефона 4000×3000
DARK_RANGE = (140, 180)  # порог тёмного по Оцу в этих пределах: лучший на наборе (0,704)
CLOSE_PX = 5  # закрыть светлые щели внутри заливки
OPEN_PX = 5  # убрать тонкие линии (размеры, мебель, текст тоньше этого)
SKEW_MAX_DEG = 3.0  # наклон скана ищется в этих пределах
SKEW_MIN_DEG = 0.2  # меньше не поворачиваем: шум поиска
SKEW_SIDE_PX = 1200  # поиск наклона на уменьшенной копии
# штриховка (задача 3): белые ячейки между штрихами и контуром стены
HATCH_LIGHT = 235  # граница ячеек: серые штрихи светлее порога тёмного, но ячейку замыкают
CELL_AREA = (12, 3000)  # площадь ячейки, px: дырки букв меньше, комнаты больше
CELL_MAX_W = 16  # ширина косой ячейки, px: шаг штриховки монолита
SLANT_MAX_W = 32  # ширина ячейки перегородки, px: перегородка до 250 мм в 1:50
SLANT_PIECE_ELONG = 4  # кусок только из ячеек перегородки длиннее толщины хотя бы так
CELL_DIAG_DEG = 15  # косая ячейка между штрихами монолита: ось под 45° ± столько
CELL_ELONG = 2.5  # и вытянута хотя бы так (отношение осей)
NEIGHBOR_GAP_PX = 3  # соседняя полоса за линией штриха: от края полосы на столько дальше
CELL_SLANT_FILL = (
    0.85  # ячейка тонкой перегородки срезана штрихами наискось: заполняет габарит меньше
)
HATCH_GROW_PX = 3  # от ячеек до линий контура и штрихов вокруг
CELL_DARK = 0.3  # доля тёмного (ниже порога Оцу) в линиях вокруг ячейки стены
HATCH_MIN_CELLS = 3  # кусок стены со штриховкой: хотя бы столько ячеек
ZONE_STRIP_MM = 1200  # косая полоса между штрихами длиннее: зона пола, в стене до 700 мм короче
ZONE_ROUNDS = 5  # зона прирастает кусками не больше стольких раз
ZONE_NEAR_MM = 600  # кусок штриховки больше чем наполовину в пределах этого от такой полосы: зона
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


def wall_mask(img: Image.Image, mm_per_px: float | None = None) -> np.ndarray:
    """Маска стен: заливки и штриховка. Заливка: сначала открытие (тонкие линии, текст и
    штрихи букв уходят), потом закрытие (щели внутри заливки). В обратном порядке закрытие
    сливало буквы подписи в пятно, оно оставалось ложной стеной (raster-03: 0,16 → 0,92)."""
    t = otsu(img)
    g = img.point(lambda v: 0 if v < t else 255)
    g = g.filter(ImageFilter.MaxFilter(OPEN_PX)).filter(ImageFilter.MinFilter(OPEN_PX))
    g = g.filter(ImageFilter.MinFilter(CLOSE_PX)).filter(ImageFilter.MaxFilter(CLOSE_PX))
    return (np.asarray(g) < 128) | hatch_mask(img, mm_per_px)


def _cells(bar: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Белые связные области (между линиями `bar`), флаг «ячейка штриховки» и длина косой
    полосы (0 у остальных, −1 у ячейки перегородки) для каждой. Монолит: косые вытянутые полосы между штрихами под
    45°. Тонкая перегородка: короткие отрезки между двумя линиями контура, срезанные
    штрихами наискось (габарит заполнен меньше CELL_SLANT_FILL; окно тремя линиями даёт
    прямоугольники, они заполнены целиком)."""
    lab, n = ndi.label(~bar)
    if n == 0:
        return lab, np.zeros(0, bool), np.zeros(0)
    idx = np.arange(1, n + 1)
    area = ndi.sum_labels(np.ones_like(lab), lab, idx)
    boxes = ndi.find_objects(lab)
    bw = np.array([b[1].stop - b[1].start for b in boxes], float)
    bh = np.array([b[0].stop - b[0].start for b in boxes], float)
    yy, xx = np.indices(lab.shape, dtype=float)
    mx = ndi.sum_labels(xx, lab, idx) / area
    my = ndi.sum_labels(yy, lab, idx) / area
    cxx = ndi.sum_labels(xx * xx, lab, idx) / area - mx * mx + 1 / 12
    cyy = ndi.sum_labels(yy * yy, lab, idx) / area - my * my + 1 / 12
    cxy = ndi.sum_labels(xx * yy, lab, idx) / area - mx * my
    half = (cxx + cyy) / 2
    disc = np.sqrt(np.maximum(half * half - (cxx * cyy - cxy * cxy), 0))
    major, minor = half + disc, np.maximum(half - disc, 1e-9)
    ang = np.degrees(0.5 * np.arctan2(2 * cxy, cxx - cyy)) % 180
    off45 = np.minimum(np.abs(ang - 45), np.abs(ang - 135))
    strip = (
        (off45 < CELL_DIAG_DEG)
        & (np.sqrt(major / minor) >= CELL_ELONG)
        & (2 * np.sqrt(3 * minor) <= CELL_MAX_W)
        & (area >= CELL_AREA[0])
    )
    # штрихи идут семейством: у косой полосы штриховки за линией с одной из сторон ещё
    # полоса. Створка двери (две линии наискось) одна, по обе стороны фон или проём
    rad = np.radians(ang)
    nx, ny = -np.sin(rad), np.cos(rad)
    off = np.sqrt(3 * minor) + NEIGHBOR_GAP_PX
    h, w = lab.shape
    side = []
    for sgn in (1, -1):
        px = np.clip(np.round(mx + sgn * nx * off), 0, w - 1).astype(int)
        py = np.clip(np.round(my + sgn * ny * off), 0, h - 1).astype(int)
        side.append(lab[py, px])
    family = _family(strip, side)
    short, long_ = np.minimum(bw, bh), np.maximum(bw, bh)
    slant = (area / (bw * bh) <= CELL_SLANT_FILL) & (long_ >= 2 * short) & (short <= SLANT_MAX_W)
    for k, i in enumerate(np.flatnonzero(slant & (area >= CELL_AREA[0]) & (area <= CELL_AREA[1]))):
        if k % 1000 == 0:
            check()  # кандидатов на фото бывают десятки тысяч (ревью)
        slant[i] = _slanted_ends(lab[boxes[i]] == i + 1)
    size_ok = (area >= CELL_AREA[0]) & (area <= CELL_AREA[1])
    ok = size_ok & ((strip & family) | slant)
    # длина косой полосы (0 у остальных); у ячейки перегородки −1
    length = np.where(strip, 2 * np.sqrt(3 * major), 0.0)
    return lab, ok, np.where(ok & ~(strip & family), -1.0, length)


def _slanted_ends(m: np.ndarray) -> bool:
    """Параллелограмм со срезанными наискось концами: пусты ровно два противоположных угла
    габарита. Рамка окна (белое кольцо вокруг створки) заполняет все четыре."""
    tl, tr, bl, br = m[0, 0], m[0, -1], m[-1, 0], m[-1, -1]
    return bool((not tl and not br and tr and bl) or (not tr and not bl and tl and br))


def _zone_pieces(seed: np.ndarray, pieces: np.ndarray, n: int, near: float) -> np.ndarray:
    """Куски штриховки зоны пола: задевают длинную полосу `seed` или больше чем наполовину
    лежат в `near` px от уже найденной зоны. Зона растёт кусками, пока растёт: подписи
    и размерные линии рвут её штриховку на части."""
    idx = np.arange(1, n + 1)
    size = ndi.sum_labels(pieces > 0, pieces, idx)
    out = np.zeros(n + 1, bool)
    out[np.unique(pieces[ndi.binary_dilation(seed, iterations=HATCH_GROW_PX + 2)])] = True
    out[0] = False
    zone = seed | out[pieces]
    for _ in range(ZONE_ROUNDS):
        close = ndi.distance_transform_edt(~zone) <= near
        more = np.zeros(n + 1, bool)
        more[1:] = ndi.sum_labels(close, pieces, idx) > 0.5 * size
        more &= ~out
        more[0] = False
        if not more.any():
            break
        out |= more
        zone |= more[pieces]
    return out


def _family(strip: np.ndarray, side: list[np.ndarray]) -> np.ndarray:
    """Косая полоса, рядом с которой (по нормали за линией штриха) другая косая полоса."""
    flag = np.zeros(len(strip) + 1, bool)
    flag[1:] = strip
    own = np.arange(1, len(strip) + 1)
    return np.logical_or.reduce([flag[s] & (s != own) for s in side])


def hatch_mask(img: Image.Image, mm_per_px: float | None = None) -> np.ndarray:
    """Стены контуром со штриховкой: ячейки штриховки, разращённые до линий вокруг них.
    Пороги в пикселях подобраны под лист A3 около 150 dpi (raster-01): при 100 dpi
    (raster-07) штриховка не находится, при 210 dpi (raster-08) находится. Подбор
    плотности по числу ячеек не сработал (D-074 п. 6).
    Кусок с меньше чем HATCH_MIN_CELLS ячейками не стена (значок, буква). С известным
    масштабом отбрасывается штриховка зон пола (мокрая зона штрихуется так же, как
    монолит): кусок, больше чем наполовину лежащий в ZONE_NEAR_MM от косой полосы между
    штрихами длиннее ZONE_STRIP_MM (зона рвётся подписями и размерами на куски).
    В стене до 700 мм полоса короче. Без масштаба (заглушка `guess_scale`) зоны остаются,
    растр всё равно у оператора."""
    bar = np.asarray(img) < HATCH_LIGHT
    lab, ok, strip_len = _cells(bar)
    if not ok.any():
        return np.zeros(bar.shape, bool)
    cell = np.zeros(len(ok) + 1, bool)
    cell[1:] = ok
    cell_px = cell[lab]
    # ячейка стены окружена тёмным (контур, штрихи монолита); у ограждения балкона и
    # штриховки плиты линии серые
    ink = bar & (np.asarray(img) < otsu(img))
    near = ndi.grey_dilation(np.where(cell_px, lab, 0), size=3)
    ring = bar & (near > 0)
    idx = np.arange(1, len(ok) + 1)
    dark = ndi.sum_labels(ink, np.where(ring, near, 0), idx) / np.maximum(
        ndi.sum_labels(ring, np.where(ring, near, 0), idx), 1
    )
    cell[1:] &= dark >= CELL_DARK
    if not cell.any():
        return np.zeros(bar.shape, bool)
    # серые штрихи монолита (сглаживание) дают ячейки ниже CELL_DARK через одну: соседи
    # принятых ячеек возвращаются, на один шаг (ограждение балкона рядом со стеной не
    # протекает дальше первой ячейки)
    touch = ndi.binary_dilation(cell[lab], iterations=HATCH_GROW_PX + 1) & cell_px
    cell[np.unique(lab[touch])] = True
    cell[0] = False
    cell_px = cell[lab]
    grow = ndi.binary_dilation(cell_px, iterations=HATCH_GROW_PX) & (cell_px | bar)
    wall = ndi.binary_closing(grow, iterations=2)
    pieces, n = ndi.label(wall)
    ids = lab[cell_px]
    pairs = np.unique(np.stack([pieces[cell_px], ids], 1), axis=0)
    count = np.bincount(pairs[:, 0], minlength=n + 1)
    good = count >= HATCH_MIN_CELLS
    # кусок только из ячеек перегородки: длинный и тонкий. Рамка с подписью наклонным
    # шрифтом тоже даёт срезанные наискось промежутки, но она короткая и толстая
    monolith = np.zeros(n + 1, bool)
    monolith[pairs[strip_len[pairs[:, 1] - 1] >= 0, 0]] = True
    idx = np.arange(1, n + 1)
    thick = 2 * ndi.maximum(ndi.distance_transform_edt(wall), pieces, idx)
    boxes = ndi.find_objects(pieces)
    span = np.array([max(b[0].stop - b[0].start, b[1].stop - b[1].start) for b in boxes])
    good[1:] &= monolith[1:] | (span >= SLANT_PIECE_ELONG * np.maximum(thick, 1))
    if mm_per_px:
        long_strip = np.zeros(len(ok) + 1, bool)
        long_strip[1:] = strip_len * mm_per_px > ZONE_STRIP_MM
        good &= ~_zone_pieces(long_strip[lab], pieces, n, ZONE_NEAR_MM / mm_per_px)
    good[0] = False
    wall = good[pieces]
    # линия контура толще разращения: добираем её целиком, иначе край стены рваный и у
    # многоугольников тысячи вершин (detect_walls считал 50 с); открытие срезает хвосты
    # размерных линий, примкнувших к контуру
    wall |= ndi.binary_dilation(wall, iterations=HATCH_GROW_PX) & bar
    return ndi.binary_opening(wall, iterations=2)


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


def to_prims(img: Image.Image, mm_per_px: float | None = None) -> Prims:
    """Примитивы в пикселях уже выпрямленной картинки (`straighten`): стены залитыми
    `Poly`, отрезков, дуг и текста нет. page_w и page_h у неё же, от них считается кадр
    подложки."""
    mask = wall_mask(img, mm_per_px)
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
