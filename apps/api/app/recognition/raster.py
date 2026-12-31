"""Растровый план в примитивы R1 (план docs/plans/2026-12-17-recognition-r2-0.md).

Обученной модели нет: тёмные области стен находятся порогом яркости и морфологией
(Pillow MinFilter/MaxFilter), маска превращается в залитые многоугольники `Poly` в пикселях.
Дальше работает пайплайн R1 с масштабом мм на пиксель. Текста растр не даёт (OCR нет).
"""

import io
import math
from collections.abc import Callable
from dataclasses import dataclass

import numpy as np
from PIL import Image, ImageFilter, ImageOps
from scipy import ndimage as ndi
from shapely.geometry import MultiLineString, Polygon, box
from shapely.ops import split, unary_union

from app.core.config import get_settings
from app.recognition.budget import check
from app.recognition.ml.infer import seg_probs
from app.recognition.types import Arc, Mark, Poly, Prims, Seg

MAX_PX = 2500  # большая сторона после уменьшения: фото с телефона 4000×3000
DARK_RANGE = (140, 180)  # порог тёмного по Оцу в этих пределах: лучший на наборе (0,704)
CLOSE_PX = 5  # закрыть светлые щели внутри заливки
OPEN_PX = 5  # убрать тонкие линии (размеры, мебель, текст тоньше этого)
MASK_JOIN_PX = 2  # закрытие итоговой маски стен, около 17 мм при 150 dpi
MARK_MIN_PX = 60  # пятно проёма мельче: шум
SEG_WALL_P = 0.5  # порог вероятности стены у модели сегментации (R3, D-076)
# пятна маски модели меньше не стены: подписи, значки легенды, углы рамки. Без фильтра
# одно такое пятно сдвигает начало координат плана (raster-02: 0,21 → 0,78, D-076)
SEG_MIN_MM2 = 400_000
# пятна дальше этого от главного скопления стен не план: легенда, рамка листа, штамп,
# аксонометрия. 1500 мм перекрывает проём между кусками стен (задача 5)
SEG_GAP_MM = 1500
SEG_PIER_MM2 = 80_000  # внутри скопления остаются и мелкие куски: простенок 550×310 мм
SEG_CLUSTER_MM = 100  # клетка, на которой ищется скопление
# однородная заливка: в окне FLAT_PX яркость меняется не больше FLAT_TONE (шум JPEG и скана)
FLAT_PX, FLAT_TONE = 5, 12
FLAT_LIGHT = 230  # светлее уже бумага
FLAT_SHARE = 0.5  # доля пятна заливки, которую модель признала стеной
FLAT_SHARE_TONE = 0.25  # хватает такой, если пятно того же тёмного тона, что и стены (raster-05)
# чёрный клин знака вентшахты: темнее заливки стен и со скошенной стороной (raster-05, D-115)
SHAFT_DARKER = 60  # на столько темнее обычной заливки стен
SHAFT_SLANT = 0.25  # доля контура не по осям: чёрный монолит прямоугольный
SHAFT_AREA_PX = 200
# редкая штриховка перегородки: модель рвёт такую стену или бросает на полпути (D-109)
STROKE_PX = 9  # штрих под 45° не короче, px
STROKE_MAX_W = 5  # и тоньше: толще уже заливка
BAND_MAX_MM = 250  # толще не перегородка: поле у размерной линии, пол, шахта
BAND_TOL_PX = 3  # край полосы и край стены совпадают с такой точностью
BAND_SEEN = 0.25  # модель закрасила такую долю ячейки: вся ячейка стена
BAND_CUT_MAX = 1.3  # пусто в габарите полосы: два среза по половине квадрата толщины
BAND_STROKE = 0.8  # штрих режет ячейку не меньше чем на такую долю толщины
EIGHT = np.ones((3, 3), bool)  # соседство по диагонали
BAND_SPARSE = 0.5  # толщина ячейки от короткой стороны её габарита
BAND_MIN_MM2 = 10_000  # добавленный кусок мельче 100×100 мм не нужен
BAND_ROUNDS = 12  # стена продолжается не больше чем на столько ячеек
# разрыв стены, нарисованной двумя линиями контура со штриховкой между ними (D-114)
GAP_LINE_MM = 300  # линия контура не короче
GAP_LINE_FILL = 0.92  # и закрашена на столько: зерно фото рвёт бледный контур
GAP_LINE_HOLE = 3  # просвет в линии короче этого, px: между штрихами он не меньше
GAP_T_MM = (40, 300)  # между внутренними гранями контура: у перегородки 70 мм около 50
GAP_MAX_MM = 1500  # разрыв длиннее: модель не увидела стену совсем, это не дыра
GAP_SEEN = 0.7  # поперечник стены закрашен моделью на столько: стена здесь есть
GAP_PLAIN = 4  # без штрихов подряд не больше стольких толщин
GAP_HOLE = 0.5  # модель видит проём в большей части разрыва: не стена
GLASS_T = 120  # стена с окном не тоньше, как MARK_GLASS_T в openings.py
PAPER_PX = 64  # клетка, на которой ищется яркость бумаги
PAPER_NEAR = 30  # отклонение больше уже не зерно бумаги, а линии
PAPER_GRAIN = 4  # линия темнее бумаги во столько раз сильнее зерна
GAP_EDGE_PX = 3  # линия контура не дотягивает до поперечной стены не больше
GAP_ONE_WAY = 3  # штрихов одного направления во столько раз больше, чем другого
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
LINE_DARK = 200  # тёмные рамы и линии; светлые ищет второй проход, LINE_PALE
LINE_MIN_PX = 12  # линия длиннее (окно 300 мм в 1:100 при 150 dpi около 18 px)
LINE_MAX_W = 4  # и тоньше поперёк оси
LINE_PALE = 245  # светлые рамы окон (raster-02 до 235, raster-05 233-236)
LINE_PALE_GAP = 2  # светлая линия не ближе к тёмной, px
ARC_MIN_PX, ARC_MAX_PX = 15, 400  # радиус дуги двери (500-1300 мм при 1:50-1:100)
ARC_TRIES = 4000  # троек точек на кусок при подборе окружности
ARC_WORK = 1_500_000
ARC_TOP = (
    300  # окружностей с наибольшим числом точек, проверяемых как дуга (вдоль полотна их десятки)
)
ARC_CUT_PX = 40  # прямые длиннее убираются перед поиском дуг
ARC_MAX_POINTS = 6000  # кусок больше (сеть размерных линий) не дуга
ARC_TOL_PX = 1.2  # точка на окружности ближе этого
ARC_HOLE_DEG = 12  # разрыв внутри дуги не больше
ARC_HOLE_PX = 10  # и не длиннее (пунктир до 8 px; цифры размеров в столбик дальше)
ARC_SPAN = (25, 110)  # дуга открывания, градусы: полотно рисуют и приоткрытым на 30°
ARC_PER_PIECE = 3  # дуг в одном куске не больше
ARC_HINGE_MM, ARC_HINGE_PX = 250, 15  # центр дуги от заливки стены не дальше
ARC_LEAF_SHARE = 0.8  # доля точек полотна с краской
ARC_LEAF_DEG = 20
ARC_SAME_PX = 4
ARC_JOIN_DEG = 15
ARC_R_MM = (400, 1400)  # радиус дуги двери с известным масштабом (openings.DOOR_R с запасом)
ARC_DASH_LEN = 30  # штрих пунктира не длиннее, px
ARC_DASH_PX = 4  # разрыв пунктира дуги не больше двойного (у PIL и в raster-06 до 8 px)
ARC_FILL = 0.3  # точек на дуге не меньше такой доли её длины (пунктир около половины)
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
    fill = 255 if img.mode in ("L", "1") else (255, 255, 255)
    return img.rotate(deg, Image.Resampling.BICUBIC, expand=True, fillcolor=fill)


def straighten(img: Image.Image) -> tuple[Image.Image, float]:
    """Выпрямленная картинка и угол поворота (0, если наклон меньше SKEW_MIN_DEG)."""
    a = skew(img)
    if abs(a) < SKEW_MIN_DEG:
        return img, 0.0
    return rotate(img, a), a


def model_probs(img: Image.Image) -> np.ndarray | None:
    """Вероятности классов, если модель включена и её файл на месте."""
    return seg_probs(img) if get_settings().recognition_model else None


def opening_marks(probs: np.ndarray) -> list[Mark]:
    """Пятна проёмов: связные области, где класс проёма вероятнее остальных."""
    best = probs.argmax(0)
    kinds = {2: "window", 3: "door", 4: "arch"} if len(probs) > 4 else {2: "window", 3: "hole"}
    out = []
    for cls, kind in kinds.items():
        lab, _ = ndi.label(best == cls)
        for i, (sy, sx) in enumerate(ndi.find_objects(lab), 1):
            if (lab[sy, sx] == i).sum() >= MARK_MIN_PX:
                out.append(Mark(kind, (sx.start, sy.start, sx.stop, sy.stop)))
    return out


def wall_mask(
    img: Image.Image, mm_per_px: float | None = None, probs: np.ndarray | None = None
) -> np.ndarray:
    """Маска стен. При включённой модели (R3, D-076) это пиксели с вероятностью стены выше
    SEG_WALL_P, без файла модели или с выключенной `recognition_model` классика."""
    if probs is None:
        probs = model_probs(img)
    if probs is not None:
        m = _drop_shaft_marks(img, _fill_flat(img, probs[1] > SEG_WALL_P))
        if mm_per_px:
            m = _fill_outlined(img, _fill_hatched(img, m, mm_per_px), mm_per_px, probs.argmax(0))
            m &= _plan_area(m, probs[0] < 0.5, mm_per_px)
        return m | ndi.binary_closing(m, structure=np.ones((3, 3), bool), iterations=MASK_JOIN_PX)
    return classic_wall_mask(img, mm_per_px)


def _fill_flat(img: Image.Image, wall: np.ndarray) -> np.ndarray:
    """Дыры модели внутри сплошной заливки. Стена на листе залита ровным тоном, а модель на
    широких участках теряет куски (raster-02, raster-05): арка в целой стене, помещения
    сливаются. Пятно ровного тона, больше чем наполовину признанное стеной, стена целиком."""
    a = np.asarray(img.convert("L"))
    lo, hi = ndi.minimum_filter(a, FLAT_PX), ndi.maximum_filter(a, FLAT_PX)
    flat = (hi - lo <= FLAT_TONE) & (hi < FLAT_LIGHT)
    lab, n = ndi.label(flat)
    if n == 0:
        return wall
    size = np.bincount(lab.ravel(), None, n + 1)
    share = np.bincount(lab.ravel(), wall.ravel(), n + 1) / size
    share[0] = 0
    good = share > FLAT_SHARE
    tone = float(np.median(a[wall])) if wall.any() else 255.0
    if tone < DARK_RANGE[1]:  # у стен со штриховкой это тон бумаги, он ничего не говорит
        same = np.abs(np.bincount(lab.ravel(), a.ravel(), n + 1) / size - tone) <= FLAT_TONE / 2
        good |= same & (share > FLAT_SHARE_TONE)
    core = good[lab]
    # окно фильтра съедает края пятна, возвращаем их
    return wall | ndi.binary_dilation(core, np.ones((FLAT_PX, FLAT_PX), bool)) & (a < FLAT_LIGHT)


def _drop_shaft_marks(img: Image.Image, wall: np.ndarray) -> np.ndarray:
    """Чёрный клин внутри вентшахты не стена: он слит со стенами короба, и шахта вместе с
    соседним помещением теряла площадь. Чёрный монолит в плане с серыми перегородками тоже
    темнее, но у него стороны по осям."""
    if not wall.any():
        return wall
    a = np.asarray(img.convert("L"))
    tone = float(np.median(a[wall]))
    limit = tone - SHAFT_DARKER
    if limit <= 0 or tone >= DARK_RANGE[1]:  # у стен со штриховкой это тон бумаги
        return wall
    core = ndi.binary_opening((a < limit) & wall, np.ones((FLAT_PX, FLAT_PX), bool))
    lab, _ = ndi.label(core)
    out = wall
    for i, (sy, sx) in enumerate(ndi.find_objects(lab), 1):
        piece = np.pad(lab[sy, sx] == i, 1)
        if piece.sum() < SHAFT_AREA_PX:
            continue
        slant = total = 0.0
        for q in mask_polys(piece):
            # раскрытие превращает пологий скос в ступеньки по осям, упрощаем грубее их
            p = list(Polygon(q).simplify(FLAT_PX).exterior.coords)[:-1]
            for (x0, y0), (x1, y1) in zip(p, p[1:] + p[:1], strict=True):
                side = math.hypot(x1 - x0, y1 - y0)
                total += side
                if min(abs(x1 - x0), abs(y1 - y0)) > MASK_JOIN_PX:
                    slant += side
        if slant < SHAFT_SLANT * total:
            continue
        # острый конец и сглаженный край клина раскрытие срезало, берём их с запасом
        grown = ndi.binary_dilation(lab == i, iterations=FLAT_PX)
        out = out & ~(
            ndi.binary_propagation(lab == i, mask=(a < limit) & wall) | grown & (a < limit)
        )
    return out


def _strokes(bar: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Штрихи под 45° в каждую сторону: тонкие косые линии, без заливок."""
    down = np.eye(STROKE_PX, dtype=bool)
    solid = ndi.binary_opening(bar, np.ones((STROKE_MAX_W, STROKE_MAX_W), bool))
    thin = ~ndi.binary_dilation(solid, iterations=2)
    return ndi.binary_opening(bar, down) & thin, ndi.binary_opening(bar, down[::-1]) & thin


def _in_line(m: np.ndarray, wall: np.ndarray, box_: tuple[slice, slice]) -> bool:
    """Ячейка продолжает стену: это полоса вдоль осей, и у её конца стена `wall` идёт по той
    же оси той же толщины. Поле между стеной и размерной линией лежит сбоку от стены."""
    sy, sx = box_
    if m.shape[1] > m.shape[0]:  # полоса лежит: кладём её вертикально
        m, wall, sy, sx = m.T, wall.T, sx, sy
    s = m.shape[1]
    if m.size - m.sum() > BAND_CUT_MAX * s * s:
        return False
    y0, y1 = max(0, sy.start - s - BAND_TOL_PX), sy.stop + s + BAND_TOL_PX
    x0 = max(0, sx.start - 3 * BAND_TOL_PX)
    w = wall[y0:y1, x0 : sx.stop + 3 * BAND_TOL_PX]
    lo, hi = sx.start - x0, sx.stop - x0
    inner = w[:, lo + BAND_TOL_PX : max(hi - BAND_TOL_PX, lo + BAND_TOL_PX + 1)].all(1)
    outer = np.concatenate([w[:, : max(lo - BAND_TOL_PX, 0)], w[:, hi + BAND_TOL_PX :]], 1)
    return bool((inner & ~outer.any(1)).sum() >= BAND_TOL_PX)


def _fill_hatched(img: Image.Image, wall: np.ndarray, mm_per_px: float) -> np.ndarray:
    """Продолжение стены по штриховке (D-109). Перегородка нарисована контуром с редкими
    штрихами, и модель оставляет в ней трещины или обрывает её на середине (raster-04:
    кладовка и ванная сливались с прихожей). Стена дорастает от ячейки к ячейке: ячейка
    у штриха под 45° берётся, если модель закрасила её часть, если она продолжает стену
    по оси той же толщиной или если граничит со стеной через целый штрих."""
    bar = np.asarray(img.convert("L")) < HATCH_LIGHT
    lab, n = ndi.label(~bar)
    if n == 0 or not wall.any():
        return wall
    down, up = _strokes(bar)
    strokes = down | up
    area = np.bincount(lab.ravel(), minlength=n + 1)
    touch = np.bincount(lab.ravel(), ndi.binary_dilation(strokes, iterations=2).ravel(), n + 1)
    ok = (area >= CELL_AREA[0]) & (area <= CELL_AREA[1]) & (touch >= STROKE_PX)
    ok[0] = False
    boxes = ndi.find_objects(lab)
    out = wall.copy()
    pad = HATCH_GROW_PX + 1
    for _ in range(BAND_ROUNDS):
        check()
        near = np.unique(lab[ndi.binary_dilation(out, iterations=pad) & ~out])
        grown = False
        for i in near[ok[near]]:
            sy, sx = boxes[i - 1]
            zone = (
                slice(max(0, sy.start - 2 * pad), sy.stop + 2 * pad),
                slice(max(0, sx.start - 2 * pad), sx.stop + 2 * pad),
            )
            cell = lab[zone] == i
            short = min(sy.stop - sy.start, sx.stop - sx.start)
            thick = 2 * ndi.distance_transform_edt(np.pad(cell, 1)).max()
            solid = ndi.binary_dilation(out[zone] & ~bar[zone] & ~cell, iterations=pad)
            # сам штрих лежит между ячейкой и стеной; штрихи внутри стены за её контуром
            # ячейки не касаются. Засечка размера короче толщины поля, которое она режет
            ring = ndi.binary_dilation(cell, iterations=2)
            side = strokes[zone] & ring
            # штрихи стены параллельны, засечки по краям размера смотрят в разные стороны
            mixed = min((down[zone] & ring).sum(), (up[zone] & ring).sum())
            spans = [
                min(b.stop - b.start for b in o)
                for o in ndi.find_objects(ndi.label(side, EIGHT)[0])
            ]
            marks, _ = ndi.label(strokes[zone], EIGHT)
            hit = set(np.unique(marks[side])) - {0}
            # штрих стены кончается на её контуре, засечка пересекает размерную линию
            reach = max(
                (
                    min(b.stop - b.start for b in o)
                    for j, o in enumerate(ndi.find_objects(marks), 1)
                    if j in hit
                ),
                default=0,
            )
            seen = (out[zone] & cell).sum() >= BAND_SEEN * area[i]
            # поле у размерной линии лежит на стене длинной стороной, перегородка торцом
            rim = cell & ~ndi.binary_erosion(cell)
            by_stroke = rim & ndi.binary_dilation(strokes[zone], iterations=2)
            edge = rim & ~by_stroke & ~out[zone]
            edge &= ndi.binary_dilation(out[zone] & ~cell, iterations=2 * pad)
            ok[i] = (
                thick * mm_per_px <= BAND_MAX_MM
                and max(spans, default=0) >= BAND_STROKE * thick
                and mixed < STROKE_PX
                and reach <= short + BAND_TOL_PX
                and edge.sum() <= thick + 4 * pad  # торец и угол по обе стороны от него
                # в густой штриховке ячейка узкая косая полоса, такую стену модель видит сама
                and thick >= BAND_SPARSE * short
            )
            if not ok[i]:
                continue
            across = side & solid
            if (
                not seen
                and across.sum() < 2 * STROKE_PX
                and not _in_line(lab[sy, sx] == i, out, (sy, sx))
            ):
                continue
            out[zone] |= ndi.binary_dilation(cell, iterations=HATCH_GROW_PX) & (cell | bar[zone])
            ok[i] = False
            grown = True
        if not grown:
            break
    # мелочь у рам и контуров не нужна: она только рвёт край стены
    new, _ = ndi.label(out & ~wall, EIGHT)
    big = np.bincount(new.ravel()) * mm_per_px**2 >= BAND_MIN_MM2
    big[0] = False
    return wall | big[new]


def _fill_outlined(
    img: Image.Image, wall: np.ndarray, mm_per_px: float, classes: np.ndarray | None = None
) -> np.ndarray:
    """Дыра модели в стене со штриховкой (D-114): на листе видны обе линии контура и косые
    штрихи между ними, а модель бросает стену на середине (торец балкона, перегородка у
    шахты), и помещение не замыкается. Разрыв закрывается, если с обоих концов упирается в
    найденную стену или в такой же разрыв под прямым углом (угол короба шахты). У окна линии
    внутри идут вдоль, у поля размерной линии косые засечки стоят только на концах.
    `classes`: классы модели по пикселям, подоконную часть окна тоже штрихуют."""
    ink = _pale_ink(np.asarray(img.convert("L"), dtype=np.float32))
    hole = np.zeros(wall.shape, np.uint8) if classes is None else classes
    out = wall.copy()
    hor = _outlined_gaps(ink, wall, hole, mm_per_px)
    ver = _outlined_gaps(ink.T, wall.T, hole.T, mm_per_px)
    for gaps, src, dst in ((hor, ink, out), (ver, ink.T, out.T)):
        for g in gaps:
            if g.left and g.right and _hatched(src[g.y0 + 1 : g.y1, g.x0 : g.x1]):
                dst[g.y0 : g.y1 + 1, g.x0 : g.x1] = True
    for h in hor:
        for v in ver:
            # один конец в стене у обоих плеч или у одного, а второе уже закрыто само
            if (h.left == h.right and v.left == v.right) or not (h.left or h.right):
                continue
            # плечи сходятся: свободный конец каждого не дальше толщины от полосы другого
            a = _reach(h, v)
            b = _reach(v, h)
            if a is None or b is None:
                continue
            if _hatched(ink[h.y0 + 1 : h.y1, a[0] : a[1]]) and _hatched(
                ink.T[v.y0 + 1 : v.y1, b[0] : b[1]]
            ):
                out[h.y0 : h.y1 + 1, a[0] : a[1]] = True
                out[b[0] : b[1], v.y0 : v.y1 + 1] = True
    return out


def _pale_ink(a: np.ndarray) -> np.ndarray:
    """Бледные линии: темнее бумаги рядом сильнее её зерна. С постоянным порогом
    LINE_PALE зерно серой бумаги давало линии и штрихи в любом месте листа."""
    h, w = a.shape
    pad = np.pad(a, ((0, -h % PAPER_PX), (0, -w % PAPER_PX)), mode="edge")
    cells = pad.reshape(pad.shape[0] // PAPER_PX, PAPER_PX, pad.shape[1] // PAPER_PX, PAPER_PX)
    # медиана светлой половины клетки: бумага, а не чернила; клетку внутри стены спасают соседи
    paper = ndi.maximum_filter(np.percentile(cells, 75, axis=(1, 3)), 3)
    drop = np.repeat(np.repeat(paper, PAPER_PX, 0), PAPER_PX, 1)[:h, :w] - a
    near = drop[np.abs(drop) < PAPER_NEAR]
    grain = float(np.percentile(np.abs(near), 68)) if near.size else 0.0
    return drop > max(255 - LINE_PALE, PAPER_GRAIN * grain)


@dataclass(frozen=True)
class _Gap:
    """Разрыв между линиями контура `y0` и `y1` (внутренние грани), `x0`..`x1` вдоль стены.
    `left`, `right`: конец упирается в найденную стену."""

    y0: int
    y1: int
    x0: int
    x1: int
    left: bool
    right: bool


def _reach(g: _Gap, cross: _Gap) -> tuple[int, int] | None:
    """Плечо `g` вдоль себя до дальней грани поперечного плеча, `None`: не сходятся."""
    lo, hi = cross.y0, cross.y1 + 1
    if g.left and g.right:  # закрыто само, поперечное плечо должно к нему подходить
        near = g.x0 - GAP_EDGE_PX - 1 <= hi and lo <= g.x1 + GAP_EDGE_PX + 1
        return (g.x0, g.x1) if near else None
    free = g.x1 if g.left else g.x0
    if not lo - GAP_EDGE_PX - 1 <= free <= hi + GAP_EDGE_PX + 1:
        return None
    return (g.x0, max(g.x1, hi)) if g.left else (min(g.x0, lo), g.x1)


def _outlined_gaps(
    ink: np.ndarray, wall: np.ndarray, hole: np.ndarray, mm_per_px: float
) -> list[_Gap]:
    """Горизонтальные разрывы стены между двумя линиями контура, хотя бы один конец в стене."""
    length = max(3, round(GAP_LINE_MM / mm_per_px))
    strict = ndi.binary_opening(ink, np.ones((1, length), bool))
    # зерно фото выбивает из бледного контура отдельные пиксели, поэтому не сплошь, а почти
    full = ndi.uniform_filter1d(ink.astype(np.float32), length, axis=1) >= GAP_LINE_FILL
    solid = ndi.binary_closing(ink, np.ones((1, GAP_LINE_HOLE), bool)) | ink
    line = ndi.binary_dilation(full, np.ones((1, length), bool)) & solid
    # внутренние грани: ряд линии, под которым (над которым) её уже нет
    top = (line & ~np.roll(line, -1, 0)).sum(1) >= length
    bottom = (line & ~np.roll(line, 1, 0)).sum(1) >= length
    t0, t1 = (max(3, round(v / mm_per_px)) for v in GAP_T_MM)
    out = []
    for y0 in map(int, np.flatnonzero(top)):
        check()
        upper = line[max(0, y0 - 1) : y0 + 2].any(0)
        for y1 in range(y0 + t0, min(y0 + t1 + 1, len(line))):
            if not bottom[y1]:
                continue
            both = upper & line[y1 - 1 : y1 + 2].any(0)
            seen = wall[y0 + 1 : y1].mean(0) >= GAP_SEEN
            reach = ndi.binary_dilation(both, np.ones(2 * GAP_EDGE_PX + 1, bool))
            for (span,) in ndi.find_objects(ndi.label(reach & ~seen)[0]):
                x0, x1 = span.start, span.stop
                if not (y1 - y0) / 2 <= x1 - x0 <= GAP_MAX_MM / mm_per_px:
                    continue
                left, right = x0 > 0 and seen[x0 - 1], x1 < len(seen) and seen[x1]
                if not (left or right):
                    continue
                if both[x0:x1].sum() < x1 - x0 - 2 * GAP_EDGE_PX:
                    continue
                # между гранями ещё линия: стена кончается на ней, дальше размерная линия.
                # Здесь линия сплошная: иначе за неё сходит размытый край самого контура
                if (strict[y0 + 2 : y1 - 1, x0:x1].mean(1) > 0.5).any():
                    continue
                # окна в тонкой перегородке не бывает, пятно окна там ошибка модели. Перегородка
                # и за разрывом такая же тонкая, а у рамы окна стены по бокам толще.
                # Сечение берём чуть глубже: край маски неровный
                deep = ((max(0, x0 - 1 - GAP_EDGE_PX), left), (x1 + GAP_EDGE_PX, right))
                sides = [wall[:, min(x, wall.shape[1] - 1)] for x, ok in deep if ok]
                beyond = (max(0, y0 - 1 - GAP_EDGE_PX), min(len(wall) - 1, y1 + 1 + GAP_EDGE_PX))
                slim = any(not (c[beyond[0]] or c[beyond[1]]) for c in sides)
                thin = (y1 - y0 + 2) * mm_per_px < GLASS_T  # с контуром
                first = 3 if thin and slim else 2
                if (hole[y0 + 1 : y1, x0:x1] >= first).mean() <= GAP_HOLE:
                    out.append(_Gap(y0, y1, x0, x1, bool(left), bool(right)))
    return out


def _hatched(band: np.ndarray) -> bool:
    """Полоса между линиями контура заштрихована наискось: штрихи в одну сторону и без
    пустых мест длиннее GAP_PLAIN толщин. Штрих ищется по толщине полосы: у перегородки 70 мм
    она всего 5-7 px."""
    size = max(4, min(STROKE_PX, len(band) - 1))
    thin = band & ~ndi.binary_opening(band, np.ones((STROKE_MAX_W - 1,) * 2, bool))
    eye = np.eye(size, dtype=bool)
    ways = [ndi.binary_opening(thin, e) for e in (eye, eye[::-1])]
    few, many = sorted(int(w.sum()) for w in ways)
    gaps = ndi.find_objects(ndi.label(~(ways[0] | ways[1]).any(0))[0])
    empty = max((g.stop - g.start for (g,) in gaps), default=0)
    return many >= 2 * size and many >= GAP_ONE_WAY * few and empty <= GAP_PLAIN * len(band)


def _plan_area(wall: np.ndarray, solid: np.ndarray, mm_per_px: float) -> np.ndarray:
    """Где на листе план: главное скопление стен без пятен подписей, легенды и рамки.

    `solid` это всё, что модель не считает фоном. Скопление ищется по нему, а не по стенам:
    широкое окно или балконный блок рвут стены на куски, и лоджия за окном 1800 мм
    отрезалась (raster-02). По той же причине площадь пятна меряется вместе с проёмами,
    иначе пропадали простенки между окнами (raster-03)."""
    solid = solid | wall
    lab, n = ndi.label(solid)
    if n == 0:
        return solid
    area = ndi.sum_labels(solid, lab, np.arange(n + 1))
    big = (area >= SEG_MIN_MM2 / mm_per_px**2)[lab] & solid
    if not (big & wall).any():
        return np.zeros_like(solid)
    piece = (area >= SEG_PIER_MM2 / mm_per_px**2)[lab] & solid
    return piece & _main_cluster(big, wall, mm_per_px)


def _main_cluster(m: np.ndarray, wall: np.ndarray, mm_per_px: float) -> np.ndarray:
    """Окрестность скопления пятен `m`, в котором больше всего стен `wall`. Пятна ближе
    SEG_GAP_MM одно скопление. Близость считается на клетках SEG_CLUSTER_MM: на полном
    листе расширение на сотни px медленное."""
    k = max(1, round(SEG_CLUSTER_MM / mm_per_px))
    h, w = m.shape

    def cells(a: np.ndarray) -> np.ndarray:
        pad = np.pad(a, ((0, -h % k), (0, -w % k)))
        return pad.reshape(pad.shape[0] // k, k, pad.shape[1] // k, k).sum((1, 3))

    reach = SEG_GAP_MM / 2 / (k * mm_per_px)
    near = ndi.distance_transform_edt(cells(m) == 0) <= reach
    lab, n = ndi.label(near)
    walls = ndi.sum_labels(cells(wall & m), lab, np.arange(1, n + 1))
    keep = lab == 1 + int(np.argmax(walls))
    return np.repeat(np.repeat(keep, k, 0), k, 1)[:h, :w]


def classic_wall_mask(img: Image.Image, mm_per_px: float | None = None) -> np.ndarray:
    """Маска стен без модели: заливки и штриховка. Заливка: сначала открытие (тонкие линии,
    текст и штрихи букв уходят), потом закрытие (щели внутри заливки). В обратном порядке
    закрытие сливало буквы подписи в пятно, оно оставалось ложной стеной (raster-03:
    0,16 → 0,92)."""
    t = otsu(img)
    g = img.point(lambda v: 0 if v < t else 255)
    g = g.filter(ImageFilter.MaxFilter(OPEN_PX)).filter(ImageFilter.MinFilter(OPEN_PX))
    g = g.filter(ImageFilter.MinFilter(CLOSE_PX)).filter(ImageFilter.MaxFilter(CLOSE_PX))
    m = (np.asarray(g) < 128) | hatch_mask(img, mm_per_px)
    # перемычки в 1-2 px от сглаживания рвут тонкую перегородку на обрывки, и R1 собирает
    # из них меньше стен (raster-09, 300 dpi после уменьшения: 0,11 → 0,59; ревью R2.1)
    return m | ndi.binary_closing(m, structure=np.ones((3, 3), bool), iterations=MASK_JOIN_PX)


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
    (raster-07) штриховка не находится, при 210 dpi (raster-08) и 300 dpi после
    уменьшения (raster-09) находится. Подбор плотности не сработал (D-074 п. 6, D-075).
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


def _axis_segs(ink: np.ndarray, out: list[Seg]) -> None:
    """Линии по осям из `ink` в `out`. Открытие отрезком LINE_MIN_PX
    вдоль оси оставляет линии и убирает буквы; кусок толще LINE_MAX_W поперёк не линия."""
    for hor in (True, False):
        st = np.ones((1, LINE_MIN_PX) if hor else (LINE_MIN_PX, 1), bool)
        lines = ndi.binary_opening(ink, structure=st)
        lab, _ = ndi.label(lines, structure=np.ones((3, 3), bool))
        for b in ndi.find_objects(lab):
            y0, y1, x0, x1 = b[0].start, b[0].stop, b[1].start, b[1].stop
            across = (y1 - y0) if hor else (x1 - x0)
            if across > LINE_MAX_W:
                continue
            if hor:
                yc = (y0 + y1 - 1) / 2
                out.append(Seg((float(x0), yc), (float(x1 - 1), yc), float(across), None))
            else:
                xc = (x0 + x1 - 1) / 2
                out.append(Seg((xc, float(y0)), (xc, float(y1 - 1)), float(across), None))


def thin_lines(
    img: Image.Image, walls: np.ndarray, mm_per_px: float | None = None
) -> tuple[list[Seg], list[Arc]]:
    """Тонкие линии вне стен (задача 4). По осям в `Seg`: рама и стекло окна, подоконник,
    размерные и выносные линии. Открытие отрезком LINE_MIN_PX вдоль оси оставляет линии
    и убирает буквы; кусок толще LINE_MAX_W поперёк оси не линия. Светлые рамы (до
    LINE_PALE) ищет второй проход вдали от тёмных линий. Остальные штрихи, похожие на
    дугу окружности, в `Arc`: открывание двери."""
    a = np.asarray(img)
    off_walls = ~ndi.binary_dilation(walls, iterations=1)
    ink = (a < LINE_DARK) & off_walls
    out: list[Seg] = []
    _axis_segs(ink, out)
    # рамы окон в части обмеров светло-серые (raster-02: 200-235). Светлый порог сразу
    # для всего листа сглаживанием утолщает тёмные рамы за LINE_MAX_W (raster-09 терял
    # окно), поэтому второй проход берёт только светлые линии вдали от тёмных
    pale = (a < LINE_PALE) & off_walls & ~ndi.binary_dilation(ink, iterations=LINE_PALE_GAP)
    _axis_segs(pale, out)
    # дуги открывания в обмерах рисуют тонкой серой линией: порог светлее, чем у рам.
    # Прямые убираются только длинные: у дуги радиусом 70 px почти вертикальный кусок
    # около 24 px, при LINE_MIN_PX он уходил в прямые
    light = (a < HATCH_LIGHT) & ~ndi.binary_dilation(walls, iterations=1)
    long_ = np.zeros(ink.shape, bool)
    for st in (np.ones((1, ARC_CUT_PX), bool), np.ones((ARC_CUT_PX, 1), bool)):
        long_ |= ndi.binary_opening(light, structure=st)
    r_px = (
        (ARC_R_MM[0] / mm_per_px, ARC_R_MM[1] / mm_per_px)
        if mm_per_px
        else (float(ARC_MIN_PX), float(ARC_MAX_PX))
    )
    if not walls.any():
        return out, []
    far = ndi.distance_transform_edt(~walls)
    ink_any = ndi.binary_dilation(a < HATCH_LIGHT, iterations=1)
    reach = ARC_HINGE_MM / mm_per_px if mm_per_px else ARC_HINGE_PX
    h, w = walls.shape

    def door(arc: Arc) -> bool:
        """Петля у стены: центр дуги не дальше ARC_HINGE_MM от заливки, от него идёт
        полотно. Дуги по буквам, штриховке и выноскам отпадают, иначе они мешали
        walls._close_boxes закрывать короба (raster-03 IoU стен 0,92 → 0,91)."""
        y = min(max(round(arc.center[1]), 0), h - 1)
        x = min(max(round(arc.center[0]), 0), w - 1)
        return bool(far[y, x] <= reach and r_px[0] <= arc.radius <= r_px[1]) and _leaf(ink_any, arc)

    arcs = _merge_arcs(_arcs(light & ~ndi.binary_dilation(long_, iterations=1), r_px, door))
    return out, [arc for arc in arcs if door(arc)]


def _merge_arcs(arcs: list[Arc]) -> list[Arc]:
    """Куски одной дуги (её пересекла размерная линия, дыра больше ARC_HOLE_DEG)
    склеиваются: центр и радиус совпадают с точностью ARC_SAME_PX, между кусками не
    больше ARC_JOIN_DEG."""
    out: list[Arc] = []
    for a in sorted(arcs, key=lambda x: x.start_deg):
        for i, b in enumerate(out):
            if (
                math.hypot(a.center[0] - b.center[0], a.center[1] - b.center[1]) > ARC_SAME_PX
                or abs(a.radius - b.radius) > ARC_SAME_PX
            ):
                continue
            b_span = (b.end_deg - b.start_deg) % 360
            a_span = (a.end_deg - a.start_deg) % 360
            # один кусок дуги нашёлся в обоих проходах: берётся длинный
            if _inside_span(a, b) or _inside_span(b, a):
                out[i] = a if a_span > b_span else b
                break
            gap = (a.start_deg - b.end_deg) % 360
            if gap <= ARC_JOIN_DEG and b_span + gap + a_span <= ARC_SPAN[1]:
                out[i] = Arc(b.center, (a.radius + b.radius) / 2, b.start_deg, a.end_deg, True)
                break
            gap = (b.start_deg - a.end_deg) % 360
            if gap <= ARC_JOIN_DEG and b_span + gap + a_span <= ARC_SPAN[1]:
                out[i] = Arc(b.center, (a.radius + b.radius) / 2, a.start_deg, b.end_deg, True)
                break
        else:
            out.append(a)
    return out


def _inside_span(a: Arc, b: Arc) -> bool:
    """Середина дуги `a` внутри пролёта дуги `b`."""
    a_span = (a.end_deg - a.start_deg) % 360
    mid = (a.start_deg + a_span / 2) % 360
    return (mid - b.start_deg) % 360 <= (b.end_deg - b.start_deg) % 360


def _leaf(ink: np.ndarray, a: Arc) -> bool:
    """От петли к одному из концов дуги идёт полотно: прямая с краской почти на всём
    протяжении, за дугой не продолжается. Дуги по строке текста и по штрихам
    штриховки полотна не имеют, у дуги поперёк размерных линий «полотно» длиннее."""
    t = np.linspace(0.15, 0.9, 24)
    # полотно кончается у дуги; размерная или выносная линия идёт дальше
    beyond = np.linspace(1.15, 1.5, 12)
    # конец дуги находится неточно (пунктир, размерная линия поперёк): полотно ищется
    # на ARC_LEAF_DEG дальше конца наружу
    span = (a.end_deg - a.start_deg) % 360
    tries = [a.start_deg - d for d in range(0, ARC_LEAF_DEG + 1, 3)]
    tries += [a.start_deg + span + d for d in range(0, ARC_LEAF_DEG + 1, 3)]
    for deg in tries:
        ex = a.center[0] + a.radius * np.cos(np.radians(deg))
        ey = a.center[1] + a.radius * np.sin(np.radians(deg))
        if _ray(ink, a.center, (ex, ey), t) >= ARC_LEAF_SHARE and (
            _ray(ink, a.center, (ex, ey), beyond) < ARC_LEAF_SHARE
        ):
            return True
    return False


def _ray(ink: np.ndarray, c: tuple[float, float], e: tuple[float, float], t: np.ndarray) -> float:
    """Доля точек c + t·(e − c) с краской."""
    h, w = ink.shape
    xs = np.clip(np.round(c[0] + t * (e[0] - c[0])), 0, w - 1).astype(int)
    ys = np.clip(np.round(c[1] + t * (e[1] - c[1])), 0, h - 1).astype(int)
    return float(ink[ys, xs].mean())


def _arcs(ink: np.ndarray, r_px: tuple[float, float], prefer: Callable[[Arc], bool]) -> list[Arc]:
    """Дуги окружности в штрихах. Дуга открывания срастается с полотном и рамой, поэтому
    окружность подбирается по случайным тройкам точек куска (ARC_TRIES), побеждает та, на
    которой больше всего точек (ближе ARC_TOL_PX). Годится дуга от ARC_SPAN[0] до
    ARC_SPAN[1] градусов, без дыр больше ARC_HOLE_DEG. Два прохода: связные куски как
    есть и пунктир, короткие штрихи (не длиннее ARC_DASH_LEN), склеенные разращением на
    ARC_DASH_PX. Склейка всех кусков сращивала дугу с подписями, и в большом куске
    дуга находилась через раз."""
    full = np.ones((3, 3), bool)
    lab, _ = ndi.label(ink, structure=full)
    boxes = ndi.find_objects(lab)
    short = np.zeros(len(boxes) + 1, bool)
    short[1:] = [max(b[0].stop - b[0].start, b[1].stop - b[1].start) <= ARC_DASH_LEN for b in boxes]
    dash = ink & short[lab]
    dlab, _ = ndi.label(ndi.binary_dilation(dash, iterations=ARC_DASH_PX), structure=full)
    out: list[Arc] = []
    for lb in (lab, np.where(dash, dlab, 0)):
        for i, b in enumerate(ndi.find_objects(lb), 1):
            if b is None:
                continue
            h, w = b[0].stop - b[0].start, b[1].stop - b[1].start
            if max(h, w) < ARC_MIN_PX:
                continue
            check()
            ys, xs = np.nonzero(lb[b] == i)
            pts = np.column_stack([xs + b[1].start, ys + b[0].start]).astype(float)
            if ARC_MIN_PX <= len(pts) <= ARC_MAX_POINTS:
                # генератор свой у куска, от его положения и размера: дверь зависит только
                # от своего куска, правка в другом углу листа не перетасует тройки (ревью)
                rng = np.random.default_rng((b[0].start, b[1].start, len(pts)))
                out += _piece_arcs(pts, rng, r_px, prefer)
    return out


def _piece_arcs(
    pts: np.ndarray,
    rng: np.random.Generator,
    r_px: tuple[float, float],
    prefer: Callable[[Arc], bool],
) -> list[Arc]:
    """В одном куске дуга, полотно и засечки: найденная дуга вынимается, поиск
    повторяется (окружность вдоль полотна двери тоже проходит как дуга)."""
    out = []
    for _ in range(ARC_PER_PIECE):
        found = _fit_arc(pts, rng, r_px, prefer)
        if found is None:
            break
        arc, on = found
        out.append(arc)
        pts = pts[~on]
        if len(pts) < ARC_MIN_PX:
            break
    return out


def _circle(p: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Центры и радиусы окружностей через тройки точек p[:, 0..2] (n×3×2)."""
    a, b, c = p[:, 0], p[:, 1], p[:, 2]
    d = 2 * (
        a[:, 0] * (b[:, 1] - c[:, 1])
        + b[:, 0] * (c[:, 1] - a[:, 1])
        + c[:, 0] * (a[:, 1] - b[:, 1])
    )
    sa, sb, sc = (a * a).sum(1), (b * b).sum(1), (c * c).sum(1)
    with np.errstate(divide="ignore", invalid="ignore"):
        ux = (sa * (b[:, 1] - c[:, 1]) + sb * (c[:, 1] - a[:, 1]) + sc * (a[:, 1] - b[:, 1])) / d
        uy = (sa * (c[:, 0] - b[:, 0]) + sb * (a[:, 0] - c[:, 0]) + sc * (b[:, 0] - a[:, 0])) / d
    cen = np.column_stack([ux, uy])
    return cen, np.hypot(a[:, 0] - ux, a[:, 1] - uy)


def _fit_arc(
    pts: np.ndarray,
    rng: np.random.Generator,
    r_px: tuple[float, float],
    prefer: Callable[[Arc], bool],
) -> tuple[Arc, np.ndarray] | None:
    """Радиус в `r_px`: с известным масштабом это размер двери, иначе окружности
    вдоль полотна большого радиуса набирают больше точек и вытесняют дугу из ARC_TOP.
    Из прошедших проверку дуги берётся первая, для которой верно `prefer` (дверь:
    петля у стены и полотно), иначе первая: окружность поперёк двух линий полотна
    набирает больше точек, чем дуга, и при выборе по числу точек дуга двери терялась."""
    # дуга в куске с полотном: точек на ней около пятой части, тройка целиком на дуге
    # выпадает редко. Троек больше, но не больше ARC_WORK пар точка-окружность
    tries = int(min(ARC_TRIES, max(100, ARC_WORK // len(pts))))
    cen, r = _circle(pts[rng.integers(0, len(pts), (tries, 3))])
    good = np.isfinite(r) & (r >= max(r_px[0], ARC_MIN_PX)) & (r <= min(r_px[1], ARC_MAX_PX))
    if not good.any():
        return None
    cen, r = cen[good], r[good]
    d = np.hypot(pts[None, :, 0] - cen[:, None, 0], pts[None, :, 1] - cen[:, None, 1])
    near = np.abs(d - r[:, None]) <= ARC_TOL_PX
    # дуга срастается с полотном: окружность большого радиуса вдоль полотна набирает
    # больше точек, но не проходит проверку дуги. Берётся лучшая из прошедших
    # почти одинаковые окружности (тройки с одной дуги) проверяются один раз, иначе
    # ARC_TOP забивают десятки копий окружности вдоль полотна
    seen: set[tuple[int, int, int]] = set()
    order = []
    # stable: порядок равных одинаков на всех платформах (D-075 п. 6)
    for k in np.argsort(-near.sum(1), kind="stable"):
        key = (
            round(cen[k, 0] / ARC_SAME_PX),
            round(cen[k, 1] / ARC_SAME_PX),
            round(r[k] / ARC_SAME_PX),
        )
        if key not in seen:
            seen.add(key)
            order.append(k)
            if len(order) == ARC_TOP:
                break
    first = None
    for k in order:
        cx, cy, rr, on = float(cen[k, 0]), float(cen[k, 1]), float(r[k]), near[k]
        arc = _arc_on(pts[on], cx, cy, rr)
        if arc is None:
            continue  # уточнение дорогое: только для прошедших (было 4 с из 8 на raster-05)
        cx, cy, rr, fine = _refine(pts, on, cx, cy, rr)
        better = _arc_on(pts[fine], cx, cy, rr)
        if better is not None:
            arc, on = better, fine
        if prefer(arc):
            return arc, on
        first = first or (arc, on)
    return first


def _refine(
    pts: np.ndarray, on: np.ndarray, cx: float, cy: float, r: float
) -> tuple[float, float, float, np.ndarray]:
    """Окружность по тройке точек сдвинута на пиксель-два, и края дуги выпадают из
    допуска: подгонка Каса по точкам на ней, дважды."""
    for _ in range(2):
        q = pts[on]
        if len(q) < 3:
            break
        m = np.column_stack([q[:, 0], q[:, 1], np.ones(len(q))])
        sol, *_ = np.linalg.lstsq(m, -(q * q).sum(1), rcond=None)
        nx, ny = -sol[0] / 2, -sol[1] / 2
        r2 = nx * nx + ny * ny - sol[2]
        if r2 <= 0:
            break
        nr = float(np.sqrt(r2))
        new = np.abs(np.hypot(pts[:, 0] - nx, pts[:, 1] - ny) - nr) <= ARC_TOL_PX
        if new.sum() < on.sum():
            break  # в точки попало полотно и потянуло окружность: остаётся прежняя
        cx, cy, r, on = float(nx), float(ny), nr, new
    return cx, cy, r, on


def _arc_on(on: np.ndarray, cx: float, cy: float, rr: float) -> Arc | None:
    if len(on) < 3:
        return None
    ang = np.sort(np.degrees(np.arctan2(on[:, 1] - cy, on[:, 0] - cx)) % 360)
    if len(ang) < 2:
        return None
    gaps = np.diff(np.concatenate([ang, ang[:1] + 360]))
    g = int(np.argmax(gaps))
    span = 360 - float(gaps[g])
    # дыра в дуге больше ARC_HOLE_DEG: это не одна дуга, а точки разных штрихов
    inner = np.delete(gaps, g)
    if not ARC_SPAN[0] <= span <= ARC_SPAN[1] or (
        inner.size and inner.max() > min(ARC_HOLE_DEG, np.degrees(ARC_HOLE_PX / rr))
    ):
        return None
    if len(on) < ARC_FILL * rr * np.radians(span):
        return None
    start = float(ang[(g + 1) % len(ang)])
    return Arc((cx, cy), rr, start, (start + span) % 360, True)


def dark_share(mask: np.ndarray) -> float:
    """Доля площади под маской: у плана стены занимают малую часть листа."""
    return float(mask.mean()) if mask.size else 0.0


def to_prims(img: Image.Image, mm_per_px: float | None = None) -> Prims:
    """Примитивы в пикселях уже выпрямленной картинки (`straighten`): стены залитыми
    `Poly`, отрезков, дуг и текста нет. page_w и page_h у неё же, от них считается кадр
    подложки."""
    probs = model_probs(img)
    mask = wall_mask(img, mm_per_px, probs)
    if dark_share(mask) > MAX_DARK_SHARE:
        raise NotAPlan
    polys = [Poly(pts, FILL) for pts in mask_polys(mask)]
    if sum(len(p.points) for p in polys) > MAX_VERTICES:
        raise NotAPlan
    xs = {round(x) for p in polys for x, _ in p.points}
    ys = {round(y) for p in polys for _, y in p.points}
    if len(xs) * len(ys) > MAX_GRID:
        raise NotAPlan
    check()
    segs, arcs = thin_lines(img, mask, mm_per_px)
    return Prims(
        segs=segs,
        polys=polys,
        arcs=arcs,
        marks=[] if probs is None else opening_marks(probs),
        page_w=img.width,
        page_h=img.height,
    )
