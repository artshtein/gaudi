"""Шаг scale: сколько мм модели в одном пункте листа (SPEC 6.2, план R1 задача 2).

1. Размеры: число от 300 до 15000 у размерной линии, параллельной подписи. Медиана отношений
   «число / длина линии», затем привязка к стандартному масштабу, если он рядом.
2. Подпись «1:50» или «М 1:50». Один-два размера её только подтверждают (уверенность выше)
   или ставят под сомнение (`scale_disagree`): набор STANDARD плотный, и одиночный размер
   почти всегда попадает в какой-нибудь масштаб.
3. Подписи нет (штамп закрыт): один-два размера (лист демонтажа, у входной двери «966»)
   принимаются, если все ложатся на один стандартный масштаб, уверенность FEW_DIMS_CONF.
4. Иначе масштаба нет: план уходит оператору (`scale_unknown`).
"""

import itertools
import math
import re
import statistics
from dataclasses import dataclass
from typing import Literal

from shapely.geometry import Polygon
from shapely.ops import unary_union

from app.recognition.types import Prims, Seg, Text

MM_PER_PT_1 = 25.4 / 72  # мм бумаги в пункте
STANDARD = (10, 15, 20, 25, 30, 35, 40, 50, 60, 70, 75, 80, 100, 125, 150, 200)
DIM_MIN, DIM_MAX = 300, 15000
NEAR_PT = 15  # подпись не дальше от своей размерной линии
TICK_PT = 12  # засечка короче
EXT_PT = 30  # выносная линия у цепочки короче, длинные линии это стены и оси
AGREE = 0.03  # пара «согласна» с медианой
SNAPPED_SHARE = 0.6  # столько размеров согласны с медианой, и она у стандартного масштаба
SNAPPED_CONF = 0.95
SNAP = 0.04  # ближе к стандартному масштабу: берём его
FEW_DIMS_CONF = 0.6
RATIO_CONF = 0.7
RATIO_CONFIRMED_CONF = 0.8  # подпись «1:N», и один-два размера с ней согласны
_RATIO = re.compile(r"(?<!\d)1\s*:\s*(\d{2,3})(?!\d)")


@dataclass(frozen=True)
class Scale:
    mm_per_pt: float
    source: Literal["dims", "ratio", "given", "area", "guess", "none"]
    confidence: float
    denominator: int | None = None  # 1:N, если совпал со стандартным
    disagree: bool = False  # одиночные размеры не сходятся с подписью «1:N»


def _horizontal(s: Seg) -> bool:
    return abs(s.a[1] - s.b[1]) < 0.5 and abs(s.a[0] - s.b[0]) > 1


def _vertical(s: Seg) -> bool:
    return abs(s.a[0] - s.b[0]) < 0.5 and abs(s.a[1] - s.b[1]) > 1


def _dim_line(t: Text, segs: list[Seg]) -> Seg | None:
    """Размерная линия под подписью: параллельна ей, проходит под центром подписи."""
    cx, cy = (t.bbox[0] + t.bbox[2]) / 2, (t.bbox[1] + t.bbox[3]) / 2
    best: tuple[float, Seg] | None = None
    for s in segs:
        if t.angle in (0, 180) and _horizontal(s):
            lo, hi = sorted((s.a[0], s.b[0]))
            if not lo <= cx <= hi:
                continue
            d = abs(s.a[1] - cy)
        elif t.angle in (90, 270) and _vertical(s):
            lo, hi = sorted((s.a[1], s.b[1]))
            if not lo <= cy <= hi:
                continue
            d = abs(s.a[0] - cx)
        else:
            continue
        if d <= NEAR_PT and (best is None or d < best[0]):
            best = (d, s)
    return best[1] if best else None


def _span(t: Text, line: Seg, segs: list[Seg]) -> float:
    """Длина участка размерной цепочки, на котором стоит подпись. Цепочку делят засечки:
    короткие косые штрихи с серединой на линии; если засечек нет (стрелки, точки), короткие
    выносные линии поперёк. Длинные линии (стены, оси) цепочку не делят."""
    axis = 0 if _horizontal(line) else 1
    lo, hi = sorted((line.a[axis], line.b[axis]))
    level = line.a[1 - axis]
    ticks, ext = [], []
    for s in segs:
        if s is line or math.dist(s.a, s.b) > EXT_PT:
            continue
        a0, a1 = s.a[1 - axis], s.b[1 - axis]
        if not min(a0, a1) - 1 <= level <= max(a0, a1) + 1 or abs(a1 - a0) < 1e-6:
            continue
        k = (level - a0) / (a1 - a0)
        pos = s.a[axis] + k * (s.b[axis] - s.a[axis])
        if not lo - 0.5 <= pos <= hi + 0.5:
            continue
        slanted = abs(s.a[axis] - s.b[axis]) > 1 and abs(a1 - a0) > 1
        mid = (a0 + a1) / 2
        if slanted and math.dist(s.a, s.b) <= TICK_PT and abs(mid - level) <= 1.5:
            ticks.append(pos)
        elif not slanted:
            ext.append(pos)
    cuts = sorted({round(x, 1) for x in (ticks or ext)} | {round(lo, 1), round(hi, 1)})
    c = (t.bbox[axis] + t.bbox[axis + 2]) / 2
    for x0, x1 in itertools.pairwise(cuts):
        if x0 <= c <= x1:
            return x1 - x0
    return hi - lo


def _snap(mm_per_pt: float) -> int | None:
    for n in STANDARD:
        if abs(mm_per_pt / (MM_PER_PT_1 * n) - 1) < SNAP:
            return n
    return None


def find_scale(prims: Prims) -> Scale:
    ratios = []
    for t in prims.texts:
        # isdecimal, а не isdigit: надстрочная «¹» в «м²» для isdigit цифра, а int() падает
        if not (t.text.isascii() and t.text.isdecimal()):
            continue
        value = int(t.text)
        if not DIM_MIN <= value <= DIM_MAX:
            continue
        s = _dim_line(t, prims.segs)
        if s is not None and (length := _span(t, s, prims.segs)) > 1:
            ratios.append(value / length)
    if len(ratios) >= 3:
        med = statistics.median(ratios)
        share = sum(abs(r / med - 1) <= AGREE for r in ratios) / len(ratios)
        n = _snap(med)
        if n is not None:
            # большинство размеров сошлось со стандартным масштабом: это сильный признак
            conf = SNAPPED_CONF if share >= SNAPPED_SHARE else share
            return Scale(MM_PER_PT_1 * n, "dims", conf, n)
        return Scale(med, "dims", share * 0.9)
    snapped = {_snap(r) for r in ratios}
    for t in prims.texts:
        if m := _RATIO.search(t.text):
            n = int(m.group(1))
            if ratios and snapped == {n}:
                return Scale(MM_PER_PT_1 * n, "ratio", RATIO_CONFIRMED_CONF, n)
            # одиночный размер бывает с узла 1:10 или с чужой линии: подпись важнее,
            # а расхождение уходит оператору
            return Scale(MM_PER_PT_1 * n, "ratio", RATIO_CONF, n, disagree=bool(ratios))
    if ratios and len(snapped) == 1 and (n := snapped.pop()) is not None:
        # подписи нет (штамп закрыт), размеров мало, но все легли на стандартный масштаб
        return Scale(MM_PER_PT_1 * n, "dims", FEW_DIMS_CONF, n)
    return Scale(0, "none", 0)


GUESS_WALL_MM = 250  # растр без размеров: средневзвешенная толщина стен квартиры
GUESS_CONF = 0.3  # масштаб на глаз: ниже порога оператора (SPEC 6.5)


def guess_scale(prims: Prims) -> Scale:
    """Масштаб растра без текста: медиана толщины залитых областей по площади считается
    GUESS_WALL_MM. Толщина длинной полосы ≈ площадь / половина периметра. Это заглушка
    до инструмента «длина стены» в редакторе: уверенность GUESS_CONF, issue `scale_guess`."""
    items = []
    for p in prims.polys:
        if len(p.points) < 3:
            continue
        g = Polygon(p.points)
        if g.is_valid and g.area > 0 and g.length > 0:
            items.append((2 * g.area / g.length, g.area))
    if not items:
        return Scale(0.0, "none", 0.0)
    items.sort()
    half, acc = sum(a for _, a in items) / 2, 0.0
    for t, a in items:
        acc += a
        if acc >= half:
            return Scale(GUESS_WALL_MM / t, "guess", GUESS_CONF)
    return Scale(GUESS_WALL_MM / items[-1][0], "guess", GUESS_CONF)


AREA_CLOSE_MM = 1700  # шире окна и балконной двери: контур смыкается, комнаты не заливает
AREA_CONF = 0.5  # ошибка до 13% на наборе: размеры всё равно сверяет клиент
AREA_STEPS = 6
AREA_SPREAD = 2.0  # дальше от масштаба по толщине стен: контур не замкнулся


def area_scale(prims: Prims, area_m2: float) -> Scale:
    """Масштаб растра по площади из договора (D-111): проёмы в стенах смыкаем, берём внешний
    контур и вычитаем стены. Площадь внутри него и есть площадь квартиры. Старт от
    `guess_scale`; если контур не замкнулся, возвращаем его же."""
    guess = guess_scale(prims)
    if guess.source == "none":
        return guess
    polys = [Polygon(p.points).buffer(0) for p in prims.polys if len(p.points) > 2]
    walls = unary_union([p for p in polys if p.area > 0])
    s = guess.mm_per_pt
    for _ in range(AREA_STEPS):
        r = AREA_CLOSE_MM / s
        closed = walls.buffer(r, join_style="mitre").buffer(-r, join_style="mitre")
        parts = [Polygon(g.exterior) for g in getattr(closed, "geoms", [closed]) if not g.is_empty]
        if not parts:
            return guess
        inner = max(parts, key=lambda g: g.area).difference(walls).area
        if inner <= 0:
            return guess
        prev, s = s, math.sqrt(area_m2 * 1e6 / inner)
        if not 1 / AREA_SPREAD < s / guess.mm_per_pt < AREA_SPREAD:
            return guess
        if abs(s / prev - 1) < 0.005:
            break
    return Scale(s, "area", AREA_CONF)
