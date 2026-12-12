"""Шаг openings: двери, окна и арки в разрывах стен (SPEC 6.3, план R1 задача 4).

Куски стен одной оси и толщины образуют линию стены. Проём ищем по условным знакам:
- дверь: дуга радиусом 500-1100 мм с центром у грани стены, один конец дуги лежит
  вдоль стены (второй край проёма), другой поперёк (полотно);
- окно: 2-4 параллельных стене отрезка одной длины внутри полосы стены, в разрыве;
- арка: разрыв 500-2500 мм между кусками одной линии без знаков, уверенность низкая.
Координаты в мм листа, как у `WallCand`.
"""

import math
from collections import defaultdict
from dataclasses import dataclass

from app.domain.apartment.model import OpeningType
from app.recognition.scale import Scale
from app.recognition.types import Prims
from app.recognition.walls import AXIS_MM, WallCand

DOOR_R = (500, 1300)  # входные и балконные двери шире межкомнатных
GAP = (500, 2500)
FACE_MM = 150  # центр дуги от грани стены не дальше
ALONG_SHARE = 0.3  # конец дуги «вдоль стены»: поперечное смещение меньше доли радиуса
LEAF_SHARE = 0.4  # конец дуги на полотне: полотно открыто хотя бы на ~25°
WINDOW_LINES = (2, 4)
WINDOW_MIN = 300
SAME_MM = 30
FACE_GAP = 15
FRAME_INSET = 200  # рама окна внутри проёма отступает от откосов не больше
CONF = {"door": 0.9, "window": 0.9, "balcony_door": 0.85, "arch": 0.4}


@dataclass(frozen=True)
class OpeningCand:
    type: OpeningType
    center: tuple[int, int]  # мм, на оси стены
    width: int
    wall_index: int  # ближайший кусок той же линии в списке стен
    swing_hint: str  # "start+" / "end-": петля у меньшей координаты или у большей, полотно в +/− сторону; "" без дуги
    confidence: float


@dataclass
class _Line:
    hor: bool
    axis: float
    thickness: int
    pieces: list[tuple[int, int, int]]  # (lo, hi, индекс в walls)

    def covered(self, t: float) -> bool:
        return any(lo < t < hi for lo, hi, _ in self.pieces)

    def nearest(self, t: float) -> int:
        return min(self.pieces, key=lambda p: max(p[0] - t, t - p[1], 0))[2]


def _lines(walls: list[WallCand]) -> list[_Line]:
    out: list[_Line] = []
    for i, w in enumerate(walls):
        hor = w.a[1] == w.b[1]
        ax = w.a[1] if hor else w.a[0]
        lo, hi = sorted((w.a[0], w.b[0]) if hor else (w.a[1], w.b[1]))
        for line in out:
            if (
                line.hor == hor
                and abs(line.axis - ax) <= AXIS_MM
                and abs(line.thickness - w.thickness) <= AXIS_MM
            ):
                line.pieces.append((lo, hi, i))
                break
        else:
            out.append(_Line(hor, ax, w.thickness, [(lo, hi, i)]))
    for line in out:
        line.pieces.sort()
    return out


def _split(p: tuple[float, float], hor: bool) -> tuple[float, float]:
    """(вдоль, поперёк) для линии нужной ориентации."""
    return (p[0], p[1]) if hor else (p[1], p[0])


def _point(line: _Line, t: float) -> tuple[int, int]:
    return (round(t), round(line.axis)) if line.hor else (round(line.axis), round(t))


def _doors(prims: Prims, lines: list[_Line], k: float) -> list[tuple[_Line, float, float, str]]:
    found = []
    for arc in prims.arcs:
        r = arc.radius * k
        if not DOOR_R[0] <= r <= DOOR_R[1]:
            continue
        c = (arc.center[0] * k, arc.center[1] * k)
        ends = [
            (c[0] + r * math.cos(math.radians(d)), c[1] + r * math.sin(math.radians(d)))
            for d in (arc.start_deg, arc.end_deg)
        ]
        best = None
        for line in lines:
            ca, cn = _split(c, line.hor)
            face = abs(cn - line.axis) - line.thickness / 2
            if face > FACE_MM or face < -line.thickness / 2 - SAME_MM:
                continue
            split = [_split(e, line.hor) for e in ends]
            # один конец дуги лежит вдоль стены (второй откос), другой на полотне:
            # полотно рисуют открытым на 90° или приоткрытым, важна только сторона
            along = [e for e in split if abs(e[1] - cn) < ALONG_SHARE * r]
            across = [e for e in split if abs(e[1] - cn) >= LEAF_SHARE * r]
            if len(along) != 1 or len(across) != 1:
                continue
            lo, hi = min(ca, along[0][0]), max(ca, along[0][0])
            lo, hi = _gap_around(line, lo, hi, _faces(line, lines))
            if line.covered((lo + hi) / 2):
                continue
            if best is None or face < best[0]:
                hinge = "start" if ca < along[0][0] else "end"
                side = "+" if across[0][1] > line.axis else "-"
                best = (face, line, lo, hi, hinge + side)
        if best is not None:
            found.append(best[1:])
    return found


def _faces(line: _Line, lines: list[_Line]) -> list[float]:
    """Грани поперечных стен, которые пересекают линию: там кончается кусок, но не откос."""
    out = []
    for o in lines:
        if o.hor == line.hor:
            continue
        if any(lo - SAME_MM <= line.axis <= hi + SAME_MM for lo, hi, _ in o.pieces):
            out += [o.axis - o.thickness / 2, o.axis + o.thickness / 2]
    return out


def _gap_around(
    line: _Line, lo: float, hi: float, faces: list[float] | None = None
) -> tuple[float, float]:
    """Рама окна (и полотно двери) рисуется внутри проёма с отступом: проём это разрыв
    между кусками стены, если он чуть шире рамы. У угла соседнего куска нет, тогда отступ
    берём симметричный. Для двери (faces задан) только симметричный разрыв между двумя
    откосами: кусок, оборванный гранью поперечной стены, откосом не считается."""
    left = max((p_hi for _, p_hi, _ in line.pieces if p_hi <= lo + SAME_MM), default=None)
    right = min((p_lo for p_lo, _, _ in line.pieces if p_lo >= hi - SAME_MM), default=None)
    d_left = lo - left if left is not None and lo - left <= FRAME_INSET else None
    d_right = right - hi if right is not None and right - hi <= FRAME_INSET else None
    if faces is not None and (  # дверь: разрыв берём, только если с обеих сторон откосы
        left is None
        or right is None
        or d_left is None
        or d_right is None
        or abs(d_left - d_right) > SAME_MM
        or any(abs(f - x) <= SAME_MM for f in faces for x in (left, right))
    ):
        return lo, hi
    # у угла простенка нет: отступ рамы с той стороны такой же, как с другой
    if d_left is None and d_right is not None:
        d_left = d_right
    if d_right is None and d_left is not None:
        d_right = d_left
    return lo - (d_left or 0), hi + (d_right or 0)


def _windows(prims: Prims, lines: list[_Line], k: float) -> list[tuple[_Line, float, float, int]]:
    found: list[tuple[_Line, float, float, int]] = []
    for line in lines:
        groups: dict[tuple[int, int], list[tuple[float, float, float]]] = defaultdict(list)
        for s in prims.segs:
            a = _split((s.a[0] * k, s.a[1] * k), line.hor)
            b = _split((s.b[0] * k, s.b[1] * k), line.hor)
            # линии окна внутри полосы, грани стены (ровно на t/2) не берём
            if abs(a[1] - b[1]) > 1 or abs(a[1] - line.axis) > line.thickness / 2 - FACE_GAP:
                continue
            lo, hi = sorted((a[0], b[0]))
            if hi - lo < WINDOW_MIN or line.covered((lo + hi) / 2):
                continue
            if lo < line.pieces[0][0] - GAP[1] or hi > line.pieces[-1][1] + GAP[1]:
                continue  # таблица или штамп на той же высоте, что стена
            key = (round(lo / SAME_MM), round(hi / SAME_MM))
            groups[key].append((lo, hi, a[1]))
        seen: list[tuple[float, float]] = []
        for items in groups.values():
            n = len({round(o) for _, _, o in items})
            lo = sum(i[0] for i in items) / len(items)
            hi = sum(i[1] for i in items) / len(items)
            if not WINDOW_LINES[0] <= n <= WINDOW_LINES[1]:
                continue
            if any(abs(lo - a) <= SAME_MM and abs(hi - b) <= SAME_MM for a, b in seen):
                continue
            seen.append((lo, hi))
            lo, hi = _gap_around(line, lo, hi)
            found.append((line, lo, hi, n))
    return found


def _overlaps(a: tuple[float, float], b: tuple[float, float]) -> bool:
    return min(a[1], b[1]) - max(a[0], b[0]) > 0


def detect_openings(prims: Prims, walls: list[WallCand], scale: Scale) -> list[OpeningCand]:
    if scale.mm_per_pt <= 0 or not walls:
        return []
    k = scale.mm_per_pt
    lines = _lines(walls)
    out: list[OpeningCand] = []
    taken: dict[int, list[tuple[float, float]]] = defaultdict(list)

    def add(kind: OpeningType, line: _Line, lo: float, hi: float, hint: str) -> None:
        mid = (lo + hi) / 2
        out.append(
            OpeningCand(
                kind, _point(line, mid), round(hi - lo), line.nearest(mid), hint, CONF[kind]
            )
        )
        taken[id(line)].append((lo, hi))

    windows = _windows(prims, lines, k)
    for line, lo, hi, hint in _doors(prims, lines, k):
        two_lines = any(
            w[0] is line and w[3] == 2 and _overlaps((lo, hi), (w[1], w[2])) for w in windows
        )
        add("balcony_door" if two_lines else "door", line, lo, hi, hint)
    for line, lo, hi, _ in windows:
        if not any(_overlaps((lo, hi), t) for t in taken[id(line)]):
            add("window", line, lo, hi, "")
    for line in lines:
        for (_, a_hi, _), (b_lo, _, _) in zip(line.pieces, line.pieces[1:], strict=False):
            gap = (a_hi, b_lo)
            if not GAP[0] <= b_lo - a_hi <= GAP[1]:
                continue
            if any(_overlaps(gap, t) for t in taken[id(line)]):
                continue
            add("arch", line, a_hi, b_lo, "")
    return out
