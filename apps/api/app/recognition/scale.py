"""Шаг scale: сколько мм модели в одном пункте листа (SPEC 6.2, план R1 задача 2).

1. Размеры: число от 300 до 15000 у размерной линии, параллельной подписи. Медиана отношений
   «число / длина линии», затем привязка к стандартному масштабу, если он рядом.
   Один-два размера (лист демонтажа, у входной двери «966») принимаются, если каждый сам по
   себе ложится на один и тот же стандартный масштаб, с уверенностью FEW_DIMS_CONF.
2. Подпись «1:50» или «М 1:50».
3. Иначе масштаба нет: план уходит оператору (`scale_unknown`).
"""

import itertools
import math
import re
import statistics
from dataclasses import dataclass
from typing import Literal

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
_RATIO = re.compile(r"(?<!\d)1\s*:\s*(\d{2,3})(?!\d)")


@dataclass(frozen=True)
class Scale:
    mm_per_pt: float
    source: Literal["dims", "ratio", "none"]
    confidence: float
    denominator: int | None = None  # 1:N, если совпал со стандартным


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
    if ratios and len(snapped) == 1 and (n := snapped.pop()) is not None:
        # размеров мало, но все попали в стандартный масштаб: подписи «1:N» верим меньше,
        # она бывает чужой (на vector-03 «1:50» при чертеже 1:40)
        return Scale(MM_PER_PT_1 * n, "dims", FEW_DIMS_CONF, n)
    for t in prims.texts:
        if m := _RATIO.search(t.text):
            n = int(m.group(1))
            return Scale(MM_PER_PT_1 * n, "ratio", 0.7, n)
    return Scale(0, "none", 0)
