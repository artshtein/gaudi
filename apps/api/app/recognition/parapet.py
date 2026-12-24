"""Ограждение балкона, нарисованное своим стилем (D-078, vector-01).

Стены обводят чёрным, а ограждение на обмере бывает цветной штриховкой в рамке того же
цвета и толщины линии. Полоса между двумя параллельными гранями одного стиля, заполненная
штрихами этого же стиля, становится стеной. Одиночная полоса (образец в легенде, пояс на
полу) не берётся: полосы должны замкнуться на стены квартиры с двух сторон.
"""

import itertools
import math
from collections import defaultdict
from dataclasses import dataclass, replace

from app.recognition.hatch import MIN_STROKES, _diagonal
from app.recognition.scale import Scale
from app.recognition.types import Prims, Seg
from app.recognition.walls import WallCand

PARAPET_T = (60, 300)  # толщина ограждения, мм
FACE_MIN = 500  # грань короче не ограждение
STROKE_GAP = 400  # вдоль полосы участок без штрихов не длиннее
INSIDE_MM = 15  # штрих выходит за грань не больше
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


def _filled(strokes: list[Seg], hor: bool, f0: float, f1: float, lo: float, hi: float) -> bool:
    """Штрихи лежат между гранями и идут по всей длине без больших пропусков."""
    i = 0 if hor else 1
    at = [lo]
    for s in strokes:
        c0, c1 = sorted((s.a[1 - i], s.b[1 - i]))
        m = (s.a[i] + s.b[i]) / 2
        if c0 >= f0 - INSIDE_MM and c1 <= f1 + INSIDE_MM and lo <= m <= hi:
            at.append(m)
    at = [*sorted(at), hi]
    return len(at) > 4 and max(b - a for a, b in itertools.pairwise(at)) <= STROKE_GAP


def _bands(strokes: list[Seg], faces: list[Seg]) -> list[_Band]:
    out = []
    for hor in (True, False):
        i = 0 if hor else 1
        lines = sorted(
            ((s.a[1 - i] + s.b[1 - i]) / 2, *sorted((s.a[i], s.b[i])))
            for s in faces
            if abs(s.a[1 - i] - s.b[1 - i]) <= 3 and abs(s.a[i] - s.b[i]) >= FACE_MIN
        )
        for n, (f0, a0, a1) in enumerate(lines):
            for f1, b0, b1 in lines[n + 1 :]:
                if f1 - f0 > PARAPET_T[1]:
                    break
                lo, hi = max(a0, b0), min(a1, b1)
                if f1 - f0 < PARAPET_T[0] or hi - lo < FACE_MIN:
                    continue
                if _filled(strokes, hor, f0, f1, lo, hi):
                    out.append(_Band(hor, f0, f1, lo, hi))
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


def _band_at(b: _Band, end: float, bands: list[_Band]) -> _Band | None:
    """Полоса, с которой `b` образует угол у конца `end`."""
    for o in bands:
        if o.hor != b.hor and o.f0 - TOUCH <= end <= o.f1 + TOUCH:
            near = min(abs(o.lo - b.f0), abs(o.lo - b.f1), abs(o.hi - b.f0), abs(o.hi - b.f1))
            if near <= TOUCH:
                return o
    return None


def detect_parapets(prims: Prims, scale: Scale, walls: list[WallCand]) -> list[WallCand]:
    k = scale.mm_per_pt
    if k <= 0 or not walls:
        return []
    groups: dict[tuple, tuple[list[Seg], list[Seg]]] = defaultdict(lambda: ([], []))
    for s in prims.segs:
        style = (round(s.width, 2), s.color)
        if s.color is None or max(s.color) - min(s.color) < CHROMA:
            continue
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
        out += _closed([b for b in _bands(*mm) if not _is_wall(b, walls)], walls)
    return out


def _is_wall(b: _Band, walls: list[WallCand]) -> bool:
    """На месте полосы уже есть стена квартиры."""
    i = 0 if b.hor else 1
    for w in walls:
        if (w.a[1] == w.b[1]) == b.hor and b.f0 <= w.a[1 - i] <= b.f1:
            s0, s1 = sorted((w.a[i], w.b[i]))
            if min(s1, b.hi) - max(s0, b.lo) > TOUCH:
                return True
    return False


def _closed(bands: list[_Band], walls: list[WallCand]) -> list[WallCand]:
    """Цепочки полос, оба конца которых упёрлись в стены квартиры."""
    ends = {}
    for n, b in enumerate(bands):
        ends[n] = [(_wall_at(b, e, walls), _band_at(b, e, bands)) for e in (b.lo, b.hi)]
    out: list[WallCand] = []
    left = set(ends)
    while left:
        chain, todo = set(), [min(left)]
        while todo:
            n = todo.pop()
            if n in chain:
                continue
            chain.add(n)
            todo += [bands.index(o) for _, o in ends[n] if o is not None]
            todo += [m for m in left for _, o in ends[m] if o is not None and o == bands[n]]
        left -= chain
        joined = [e for n in chain for e in ends[n]]
        if any(w is None and o is None for w, o in joined):
            continue  # висячий конец: не ограждение
        if sum(w is not None for w, _ in joined) < 2:
            continue
        for n in sorted(chain):
            b = bands[n]
            at = [w if w is not None else o.axis for w, o in ends[n]]  # type: ignore[union-attr]
            p = [(x, b.axis) if b.hor else (b.axis, x) for x in at]
            p0, p1 = ((round(x), round(y)) for x, y in p)
            out.append(WallCand(p0, p1, round(b.f1 - b.f0), "hatch", 0.8, "parapet", True))
    return out
