"""Ограждение балкона, нарисованное своим стилем (D-078, vector-01).

Стены обводят чёрным, а ограждение на обмере бывает цветной штриховкой в рамке того же
цвета и толщины линии. Полоса между двумя параллельными гранями одного стиля, заполненная
штрихами этого же стиля, становится стеной. Одиночная полоса (образец в легенде, пояс на
полу) не берётся: полосы должны замкнуться на стены квартиры с двух сторон. Той же
штриховкой рисуют новые перегородки и обшивку, поэтому цепочка, зашедшая внутрь помещения,
отбрасывается (`outside`), а план с ограждением всегда смотрит инженер (PARAPET_CAP).
"""

import itertools
import math
from bisect import bisect_left, bisect_right
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, replace

from shapely.geometry import LineString, Polygon

from app.domain.apartment.geometry import detect_rooms
from app.recognition.assemble import assemble
from app.recognition.hatch import MIN_STROKES, _diagonal
from app.recognition.openings import OpeningCand
from app.recognition.scale import Scale
from app.recognition.types import Prims, Seg
from app.recognition.walls import WallCand

PARAPET_T = (60, 300)  # толщина ограждения, мм
FACE_MIN = 500  # грань короче не ограждение
STROKE_GAP = 400  # вдоль полосы участок без штрихов не длиннее
REACH_MM = 15  # штрих идёт от грани до грани с таким допуском
MAX_FACES = 400  # граней одного стиля больше: раскладка плитки или сети, а не ограждение
MAX_BANDS = 30
INSIDE_SHARE = 1 / 3  # доля полосы в помещениях больше: она внутри квартиры
CLAD_MM = 300  # просвет до параллельной стены меньше: утепление, балкон глубже
CHROMA = 0.15  # разброс каналов цвета: серое и чёрное это сами стены и подписи
TOUCH = 60  # конец полосы у грани стены или другой полосы


@dataclass(frozen=True)
class _Band:
    hor: bool
    f0: float  # грани поперёк полосы
    f1: float
    lo: float  # концы вдоль, по короткой грани
    hi: float

    @property
    def axis(self) -> float:
        return (self.f0 + self.f1) / 2


class _Strokes:
    """Штрихи одного стиля, упорядоченные поперёк полосы: перебор всех на каждую пару
    граней на плотном листе шёл больше минуты (ревью)."""

    def __init__(self, strokes: list[Seg], i: int) -> None:
        rows = sorted(
            ((s.a[1 - i] + s.b[1 - i]) / 2, abs(s.a[1 - i] - s.b[1 - i]), (s.a[i] + s.b[i]) / 2)
            for s in strokes
        )
        self.rows = rows
        self.mids = [r[0] for r in rows]

    def fill(self, f0: float, f1: float, lo: float, hi: float) -> bool:
        """Штрихи от грани до грани идут по всей длине без больших пропусков."""
        axis, t = (f0 + f1) / 2, f1 - f0
        part = self.rows[
            bisect_left(self.mids, axis - REACH_MM) : bisect_right(self.mids, axis + REACH_MM)
        ]
        at = [m for _, span, m in part if abs(span - t) <= 2 * REACH_MM and lo <= m <= hi]
        if len(at) < 4:
            return False
        return max(b - a for a, b in itertools.pairwise([lo, *sorted(at), hi])) <= STROKE_GAP


def _bands(strokes: list[Seg], faces: list[Seg]) -> list[_Band]:
    out = []
    for hor in (True, False):
        i = 0 if hor else 1
        lines = sorted(
            {
                (round((s.a[1 - i] + s.b[1 - i]) / 2), *sorted((round(s.a[i]), round(s.b[i]))))
                for s in faces
                if abs(s.a[1 - i] - s.b[1 - i]) <= 3 and abs(s.a[i] - s.b[i]) >= FACE_MIN
            }
        )
        if len(lines) > MAX_FACES:
            return []
        index = _Strokes(strokes, i)
        for n, (f0, a0, a1) in enumerate(lines):
            for f1, b0, b1 in lines[n + 1 :]:
                if f1 - f0 > PARAPET_T[1]:
                    break
                lo, hi = max(a0, b0), min(a1, b1)
                if f1 - f0 < PARAPET_T[0] or hi - lo < FACE_MIN:
                    continue
                if index.fill(f0, f1, lo, hi):
                    out.append(_Band(hor, f0, f1, lo, hi))
        if len(out) > MAX_BANDS:
            return []
    return out


def _wall_at(b: _Band, end: float, walls: list[WallCand]) -> float | None:
    """Ось поперечной стены квартиры у конца полосы."""
    for w in walls:
        hor = w.a[1] == w.b[1]
        if hor == b.hor or (w.a[0] != w.b[0] and not hor):
            continue
        i = 0 if b.hor else 1
        c, h = w.a[i], w.thickness / 2 + TOUCH
        s0, s1 = sorted((w.a[1 - i], w.b[1 - i]))
        if abs(c - end) <= h and s0 - TOUCH <= b.axis <= s1 + TOUCH:
            return c
    return None


def _band_at(b: _Band, end: float, bands: list[_Band]) -> int | None:
    """Номер полосы, с которой `b` образует угол у конца `end`."""
    for n, o in enumerate(bands):
        if o.hor != b.hor and o.f0 - TOUCH <= end <= o.f1 + TOUCH:
            near = min(abs(o.lo - b.f0), abs(o.lo - b.f1), abs(o.hi - b.f0), abs(o.hi - b.f1))
            if near <= TOUCH:
                return n
    return None


def detect_parapets(
    prims: Prims, scale: Scale, walls: list[WallCand], rooms: Sequence[Polygon] = ()
) -> list[WallCand]:
    """Стены ограждения. `rooms`: помещения без ограждений, мм листа (`rooms_without`)."""
    k = scale.mm_per_pt
    if k <= 0 or not walls:
        return []
    groups: dict[tuple, tuple[list[Seg], list[Seg]]] = defaultdict(lambda: ([], []))
    for s in prims.segs:
        if s.color is None or max(s.color) - min(s.color) < CHROMA:
            continue
        style = (round(s.width, 2), s.color)
        if _diagonal(s):
            groups[style][0].append(s)
        elif min(abs(s.a[0] - s.b[0]), abs(s.a[1] - s.b[1])) < 0.3:
            groups[style][1].append(s)
    out: list[WallCand] = []
    for strokes, faces in groups.values():
        if len(strokes) < MIN_STROKES or not faces:
            continue
        mm = [
            [
                replace(s, a=(s.a[0] * k, s.a[1] * k), b=(s.b[0] * k, s.b[1] * k))
                for s in part
                if math.dist(s.a, s.b) > 0
            ]
            for part in (strokes, faces)
        ]
        bands = [b for b in _bands(*mm) if not _is_wall(b, walls)]
        out += _closed(bands, walls, rooms)
    return out


def rooms_without(
    walls: list[WallCand], openings: list[OpeningCand], slanted: list[WallCand]
) -> list[Polygon]:
    """Помещения квартиры до поиска ограждений, мм листа. Без проёмов стена у окна не
    смыкается, и помещения не находятся."""
    model, (dx, dy) = assemble(walls, openings, slanted)
    return [Polygon([(p.x + dx, p.y + dy) for p in r]) for r in detect_rooms(model)]


def _is_wall(b: _Band, walls: list[WallCand]) -> bool:
    """На месте полосы уже есть стена квартиры."""
    i = 0 if b.hor else 1
    for w in walls:
        if (w.a[1] == w.b[1]) == b.hor and b.f0 <= w.a[1 - i] <= b.f1:
            s0, s1 = sorted((w.a[i], w.b[i]))
            if min(s1, b.hi) - max(s0, b.lo) > TOUCH:
                return True
    return False


def _inside(b: _Band, rooms: Sequence[Polygon]) -> bool:
    """В помещениях лежит больше INSIDE_SHARE полосы. Середины мало: она может попасть
    ровно на стену между комнатами (ревью)."""
    ends = [(x, b.axis) if b.hor else (b.axis, x) for x in (b.lo, b.hi)]
    line = LineString(ends)
    return sum(line.intersection(r).length for r in rooms) > INSIDE_SHARE * line.length


def _clad(b: _Band, walls: list[WallCand]) -> bool:
    """Полоса идёт вплотную вдоль стены (вместе с её окнами): утепление фасада или обшивка,
    а не ограждение."""
    i = 0 if b.hor else 1
    ends: list[int] = []
    for w in walls:
        if (w.a[1] == w.b[1]) != b.hor:
            continue
        c, h = w.a[1 - i], w.thickness / 2
        if max(b.f0 - (c + h), (c - h) - b.f1) < CLAD_MM:
            ends += [w.a[i], w.b[i]]
    return bool(ends) and min(max(ends), b.hi) - max(min(ends), b.lo) > (b.hi - b.lo) / 2


def _closed(bands: list[_Band], walls: list[WallCand], rooms: Sequence[Polygon]) -> list[WallCand]:
    """Цепочки полос снаружи помещений, оба конца которых упёрлись в стены квартиры."""
    ends = [[(_wall_at(b, e, walls), _band_at(b, e, bands)) for e in (b.lo, b.hi)] for b in bands]
    near: list[set[int]] = [set() for _ in bands]
    for n, pair in enumerate(ends):
        for _, o in pair:
            if o is not None:
                near[n].add(o)
                near[o].add(n)
    out: list[WallCand] = []
    left = set(range(len(bands)))
    while left:
        chain: set[int] = set()
        todo = [min(left)]
        while todo:
            n = todo.pop()
            if n not in chain:
                chain.add(n)
                todo += near[n]
        left -= chain
        joined = [e for n in chain for e in ends[n]]
        if any(w is None and o is None for w, o in joined):
            continue  # висячий конец: не ограждение
        if sum(w is not None for w, _ in joined) < 2 or any(
            _inside(bands[n], rooms) or _clad(bands[n], walls) for n in chain
        ):
            continue
        for n in sorted(chain):
            b = bands[n]
            at = [w if w is not None else bands[o].axis for w, o in ends[n]]  # type: ignore[index]
            p0, p1 = ((round(x), round(b.axis)) if b.hor else (round(b.axis), round(x)) for x in at)
            out.append(WallCand(p0, p1, round(b.f1 - b.f0), "hatch", 0.8, "parapet", True))
    return out
