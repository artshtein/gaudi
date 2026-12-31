"""Шаг openings: двери, окна и арки в разрывах стен (SPEC 6.3, план R1 задача 4).

Куски стен одной оси и толщины образуют линию стены. Проём ищем по условным знакам:
- дверь: дуга радиусом 500-1100 мм с центром у грани стены, один конец дуги лежит
  вдоль стены (второй край проёма), другой поперёк (полотно);
- окно: 2-4 параллельных стене отрезка одной длины внутри полосы стены, в разрыве;
- арка: разрыв 500-1800 мм без знаков между кусками одной линии или от торца куска до
  грани поперечной стены (проём у угла), уверенность низкая.
- пятна модели сегментации (только растр): проём, у которого знак не нашёлся, а модель
  его видит. Край ставится на торец стены или соседний проём, если он рядом.
Координаты в мм листа, как у `WallCand`.
"""

import math
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass, replace

from app.domain.apartment.model import OpeningType
from app.recognition.scale import Scale
from app.recognition.types import Mark, Prims
from app.recognition.walls import AXIS_MM, BOX_LEN, GLAZING_MIN, WallCand, _inside, wall_polys

DOOR_R = (500, 1300)  # входные и балконные двери шире межкомнатных
GAP = (500, 2500)
BLOCK_SEEN = 0.8  # дверь балконного блока: пятна закрывают столько промежутка
ARCH_MAX = 1800  # разрыв шире без знака двери: скорее стыкуются разные стены на одной оси
FACE_MM = 150  # центр дуги от грани стены не дальше
ALONG_SHARE = 0.3  # конец дуги «вдоль стены»: поперечное смещение меньше доли радиуса
LEAF_SHARE = 0.4  # конец дуги на полотне: полотно открыто хотя бы на ~25°
WINDOW_LINES = (2, 8)  # рама, стекло, подоконник; профиль рамы в обмерах до 7 линий
WINDOW_MIN = 300
SAME_MM = 30
FACE_GAP = 15
BLOCK_GAP = 100  # дверь и окно балконного блока: между полотном и рамой окна не больше
SASH_GAP = 200  # створки одного окна идут через импост не шире
CAP_MM = 250  # торцевая линия стены внутри разрыва от его края не дальше
STUB_LEN = 700  # стенка короба шахты у стены короче, перегородка у двери длиннее
CAP_SHARE = 0.8  # торцевая линия не короче такой доли толщины
FRAME_INSET = 200  # рама окна внутри проёма отступает от откосов не больше
HINGE_SNAP_MM = 200  # центр дуги двери от откоса со стороны петли не дальше (100 dpi: 171)
MARK_SNAP = 250  # край пятна модели от торца стены или соседнего проёма не дальше
MARK_MIN = {"window": 450, "door": 550, "arch": 550, "hole": 550}
MARK_GLASS_T = 120  # окно по пятну только в стене толще: в перегородке это пустой проём
MARK_CONF = 0.6  # проём только по пятну модели: клиент проверяет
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
    glazing: bool = False  # все куски откосы остекления (walls._glazing)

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
        line.glazing = all(walls[i].tag == "glazing" for _, _, i in line.pieces)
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
        # дуга принадлежит стене, у которой центр ближе к грани снаружи или внутри неё
        # (с точностью SAME_MM, среди равных та, где проём прошёл проверки). Не прошла,
        # двери нет: на дальнюю стену дуга не уходит (балконная дверь у торца боковой
        # стены на vector-04, R1.2)
        cands = []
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
            # дверь у куска своей стены, а не на продолжении чужой оси
            ok = any(
                abs(p_hi - lo) <= FRAME_INSET or abs(p_lo - hi) <= FRAME_INSET
                for p_lo, p_hi, _ in line.pieces
            )
            hinge = "start" if ca < along[0][0] else "end"
            if ok:
                gap = _gap_around(line, lo, hi, lines, door=True)
                if gap == (lo, hi) and arc.fitted:
                    gap = _hinge_jamb(line, lo, hi, hinge, lines)
                lo, hi = gap
                ok = not line.covered((lo + hi) / 2)
            side = "+" if across[0][1] > line.axis else "-"
            # центр внутри своей стены (петля в коробке посередине) лучший кандидат
            cands.append((max(face, 0.0), line, lo, hi, hinge + side, ok))
        if cands:
            near = min(x[0] for x in cands) + SAME_MM
            best = min((x for x in cands if x[0] <= near), key=lambda x: (not x[5], x[0]))
            if best[5]:
                found.append(best[1:5])
    return found


def _hinge_jamb(
    line: _Line, lo: float, hi: float, hinge: str, lines: list[_Line]
) -> tuple[float, float]:
    """Петля двери у откоса: край проёма со стороны петли на торце куска стены, если он
    ближе HINGE_SNAP_MM. Только для дуги, подобранной по растру: её центр гуляет на
    десятки мм, и ширина двери балконного блока, у которого другой край на раме окна,
    гуляла вместе с ним (raster-01 на CI: 640 и 570 мм при эталоне 660). У вектора центр
    точный, а кусок стены у откоса бывает короче проёма (vector-01: торец на 3723 при
    откосе 3796). Торец у грани поперечной стены не откос, если только кусок не шире самой
    этой стены: простенок у торца балкона кончается сам (raster-07, D-115)."""
    faces = _faces(line, lines)
    at = lo if hinge == "start" else hi
    ends = []
    for p_lo, p_hi, _ in line.pieces:
        e = p_hi if hinge == "start" else p_lo
        cut = any(
            min(abs(f0 - e), abs(f1 - e)) <= SAME_MM
            and not (p_lo - SAME_MM <= f0 and f1 <= p_hi + SAME_MM)
            for f0, f1 in zip(faces[::2], faces[1::2], strict=True)
        )
        if abs(e - at) <= HINGE_SNAP_MM and not cut:
            ends.append(e)
    if not ends:
        return lo, hi
    e = min(ends, key=lambda x: abs(x - at))
    return (e, hi) if hinge == "start" else (lo, e)


def _faces(line: _Line, lines: list[_Line]) -> list[float]:
    """Грани поперечных стен, которые доходят до линии: там кончается кусок, но не откос."""
    reach = line.thickness / 2 + SAME_MM
    out = []
    for o in lines:
        if o.hor == line.hor:
            continue
        if any(lo - reach <= line.axis <= hi + reach for lo, hi, _ in o.pieces):
            out += [o.axis - o.thickness / 2, o.axis + o.thickness / 2]
    return out


def _gap_around(
    line: _Line, lo: float, hi: float, lines: list[_Line], door: bool = False
) -> tuple[float, float]:
    """Рама окна (и полотно двери) рисуется внутри проёма с отступом: проём это разрыв
    между кусками стены, если он чуть шире рамы. У угла соседнего куска нет, тогда отступ
    берём симметричный; рядом с соседним проёмом (балконный блок) край не двигаем.
    Дверь берёт только симметричный разрыв между двумя откосами: кусок, оборванный гранью
    поперечной стены, откосом не считается."""
    faces = _faces(line, lines)
    left = max((p_hi for _, p_hi, _ in line.pieces if p_hi <= lo + SAME_MM), default=None)
    right = min((p_lo for p_lo, _, _ in line.pieces if p_lo >= hi - SAME_MM), default=None)
    d_left = lo - left if left is not None and lo - left <= FRAME_INSET else None
    d_right = right - hi if right is not None and right - hi <= FRAME_INSET else None
    if door:
        if (
            left is None
            or right is None
            or d_left is None
            or d_right is None
            or abs(d_left - d_right) > SAME_MM
            or any(abs(f - x) <= SAME_MM for f in faces for x in (left, right))
        ):
            return lo, hi
        return lo - d_left, hi + d_right
    if d_left is None and d_right is not None:
        if not any(abs(f - lo) <= FRAME_INSET for f in faces):
            return lo, hi  # с той стороны соседний проём: рама может стоять в четверти
        d_left = d_right
    if d_right is None and d_left is not None:
        if not any(abs(f - hi) <= FRAME_INSET for f in faces):
            return lo, hi
        d_right = d_left
    return lo - (d_left or 0), hi + (d_right or 0)


def _edge(cl: list[tuple[float, float, set[int], int]], end: int, tie: Callable) -> float:
    """Край окна, на котором сходится больше всего линий: рама, а не контур ниши или
    одна линия по грани. Створки одного окна дают ничью, тогда берём крайнюю."""
    vals = sorted((x[1] if end else x[0], x[3]) for x in cl)
    groups: list[list[tuple[float, int]]] = []
    for v in vals:
        if groups and v[0] - groups[-1][-1][0] <= SAME_MM:
            groups[-1].append(v)
        else:
            groups.append([v])
    best = max(sum(n for _, n in g) for g in groups)
    top = [g for g in groups if sum(n for _, n in g) == best]
    g = tie(top, key=lambda g: g[0][0])
    return sum(v * n for v, n in g) / sum(n for _, n in g)


def _windows(prims: Prims, lines: list[_Line], k: float) -> list[tuple[_Line, float, float, int]]:
    found: list[tuple[_Line, float, float, int]] = []
    for line in lines:
        his = [p_hi for _, p_hi, _ in line.pieces]
        los = [p_lo for p_lo, _, _ in line.pieces]
        items: list[tuple[float, float, float]] = []
        for s in prims.segs:
            a = _split((s.a[0] * k, s.a[1] * k), line.hor)
            b = _split((s.b[0] * k, s.b[1] * k), line.hor)
            if abs(a[1] - b[1]) > 1:
                continue
            lo, hi = sorted((a[0], b[0]))
            off = abs(a[1] - line.axis)
            if off > line.thickness / 2 + FACE_GAP:
                continue
            # линия по грани: окно, только если ровно закрывает разрыв между кусками.
            # У остекления по граням идут и рамы створок, и сами грани полосы во всю длину:
            # годится всё, что не заходит на откосы
            if line.glazing:
                if any(min(hi, p_hi) - max(lo, p_lo) > SAME_MM for p_lo, p_hi, _ in line.pieces):
                    continue
            elif off > line.thickness / 2 - FACE_GAP and not (
                any(abs(lo - e) <= SAME_MM for e in his + los)
                and any(abs(hi - e) <= SAME_MM for e in los + his)
                # сквозь простенок идёт грань самой стены, а не рама (raster-03)
                and not any(
                    p_lo > lo + SAME_MM and p_hi < hi - SAME_MM and p_hi - p_lo > SASH_GAP
                    for p_lo, p_hi, _ in line.pieces
                )
            ):
                continue
            if hi - lo < WINDOW_MIN or line.covered((lo + hi) / 2):
                continue
            # грань соседней параллельной стены, а не рама в разрыве
            if any(
                o is not line
                and o.hor == line.hor
                and abs(a[1] - o.axis) <= o.thickness / 2 + FACE_GAP
                and o.covered((lo + hi) / 2)
                for o in lines
            ):
                continue
            # рама ближе к оси соседней параллельной линии и в её пролёте: её окно
            # (остекление балкона рядом с толстой наружной стеной, vector-04)
            if any(
                o is not line
                and o.hor == line.hor
                and abs(a[1] - o.axis) < off
                and abs(a[1] - o.axis) <= o.thickness / 2 + FACE_GAP
                and min(p[0] for p in o.pieces) - SAME_MM <= lo
                and hi <= max(p[1] for p in o.pieces) + SAME_MM
                for o in lines
            ):
                continue
            if _beyond_cross(line, lo, hi, lines):
                continue  # за поперечной стеной окно чужой линии
            if lo < line.pieces[0][0] - GAP[1] or hi > line.pieces[-1][1] + GAP[1]:
                continue  # таблица или штамп на той же высоте, что стена
            items.append((lo, hi, a[1]))
        # группы по пролёту; вложенные и соседние одинаковые (створки одного окна) склеиваются,
        # соседние разные (дверь и окно балконного блока) и внахлёст (контур ниши) нет
        groups: dict[tuple[int, int], list[tuple[float, float, float]]] = defaultdict(list)
        for it in items:
            groups[(round(it[0] / SAME_MM), round(it[1] / SAME_MM))].append(it)
        spans = sorted(
            (
                sum(i[0] for i in g) / len(g),
                sum(i[1] for i in g) / len(g),
                {round(i[2]) for i in g},
                len(g),
            )
            for g in groups.values()
        )
        clusters: list[list[tuple[float, float, set[int], int]]] = []
        for sp in spans:
            last = clusters[-1] if clusters else None
            if last is not None:
                c_hi = max(x[1] for x in last)
                nested = sp[1] <= c_hi + SAME_MM  # список по началу: конец не дальше
                sash = (
                    sp[0] - c_hi <= SASH_GAP
                    and sp[2] == last[-1][2]
                    and not line.covered((c_hi + sp[0]) / 2)
                )
                if nested or sash:
                    last.append(sp)
                    continue
            clusters.append([sp])
        for cl in clusters:
            n = len(set().union(*(x[2] for x in cl)))
            lo, hi = _edge(cl, 0, min), _edge(cl, 1, max)
            # у остекления стекло уже проверено в walls._glazing, на растре это одна линия;
            # короче проёма остекления бывает только грань поперечной стены
            glass = line.glazing and hi - lo >= GLAZING_MIN / 2
            if not (1 if glass else WINDOW_LINES[0]) <= n <= WINDOW_LINES[1]:
                continue
            lo, hi = _gap_around(line, lo, hi, lines)
            if line.glazing:  # проём остекления: весь промежуток между откосами
                mid = (lo + hi) / 2
                for (_, p_hi, _), (p_lo, _, _) in zip(line.pieces, line.pieces[1:], strict=False):
                    if p_hi <= mid <= p_lo:
                        lo, hi = p_hi, p_lo
            found.append((line, lo, hi, n))
    return found


def _beyond_cross(line: _Line, lo: float, hi: float, lines: list[_Line]) -> bool:
    """Рама вне пролёта линии, и между концом линии и рамой её пересекает поперечная стена
    (рамы окна наружной стены за боковой стеной балкона, vector-04)."""
    s0: float = min(p[0] for p in line.pieces)
    s1: float = max(p[1] for p in line.pieces)
    gap: tuple[float, float]
    if hi <= s0 + SAME_MM:
        gap = (hi, s0)
    elif lo >= s1 - SAME_MM:
        gap = (s1, lo)
    else:
        return False
    reach = line.thickness / 2
    return any(
        o.hor != line.hor
        and gap[0] < o.axis < gap[1]
        and any(p_lo - reach <= line.axis <= p_hi + reach for p_lo, p_hi, _ in o.pieces)
        for o in lines
    )


def _overlaps(a: tuple[float, float], b: tuple[float, float]) -> bool:
    return min(a[1], b[1]) - max(a[0], b[0]) > 0


def _beside(span: tuple[float, float], glass: list[tuple[float, float]]) -> bool:
    """Окно вплотную: балконный блок."""
    return any(abs(span[0] - g[1]) <= BLOCK_GAP or abs(g[0] - span[1]) <= BLOCK_GAP for g in glass)


def _band_covered(line: _Line, lo: float, hi: float, lines: list[_Line]) -> bool:
    """Стена другой толщины в той же полосе (общая грань, утолщение у шахты) закрывает разрыв."""
    return any(
        other is not line
        and other.hor == line.hor
        and abs(other.axis - line.axis) < (line.thickness + other.thickness) / 2
        and any(min(hi, ohi) - max(lo, olo) > SAME_MM for olo, ohi, _ in other.pieces)
        for other in lines
    )


def _caps(line: _Line, lo: float, hi: float, prims: Prims, k: float) -> tuple[float, float]:
    """Края арки по торцевым линиям: отрезок поперёк полосы стены длиной в её толщину,
    внутри разрыва у края. Штриховка у торца рваная, и кусок стены кончается раньше линии."""
    new_lo, new_hi = lo, hi
    for sg in prims.segs:
        a, b = (
            _split((sg.a[0] * k, sg.a[1] * k), line.hor),
            _split((sg.b[0] * k, sg.b[1] * k), line.hor),
        )
        if abs(a[0] - b[0]) > SAME_MM:
            continue  # не поперёк стены
        length = abs(a[1] - b[1])
        if not CAP_SHARE * line.thickness <= length <= line.thickness + 2 * SAME_MM:
            continue
        if max(abs(a[1] - line.axis), abs(b[1] - line.axis)) > line.thickness / 2 + SAME_MM:
            continue
        t = (a[0] + b[0]) / 2
        # ближайшая к торцу куска: дальше в проёме бывают линии раскладки пола
        if lo < t <= lo + CAP_MM:
            new_lo = t if new_lo == lo else min(new_lo, t)
        elif hi - CAP_MM <= t < hi:
            new_hi = t if new_hi == hi else max(new_hi, t)
    return (new_lo, new_hi) if new_hi - new_lo >= GAP[0] else (lo, hi)


def _turns(line: _Line, e: float, sign: int, lines: list[_Line]) -> bool:
    """Стена у торца `e` поворачивает: здесь же кончается перпендикулярный кусок не тоньше
    самой стены, и за угол заливка не выходит. Это угол, а не откос проёма (D-114)."""
    for o in lines:
        if o.hor == line.hor or o.thickness < line.thickness - AXIS_MM:
            continue
        if not abs(e - (o.axis + sign * o.thickness / 2)) <= AXIS_MM:
            continue
        reach = line.thickness / 2 + AXIS_MM
        if any(min(abs(lo - line.axis), abs(hi - line.axis)) <= reach for lo, hi, _ in o.pieces):
            return True
    return False


def _corner_gaps(
    lines: list[_Line], in_fill: Callable[[tuple[float, float]], bool]
) -> list[tuple[_Line, float, float]]:
    """Разрывы от торца куска до грани поперечной стены, которая пересекает ось куска:
    проём у угла, второй стороной служит сама поперечная стена. Берётся ближайшая
    поперечная стена за торцом: ближе GAP[0] это узел, дальше ARCH_MAX свободный торец.

    Торец не свободный (R1.2, vector-04), если:
    - сбоку от него заливка, и кусок не длиннее BOX_LEN: стенка короба шахты, торец в
      углу короба;
    - в него упирается арка у угла поперечной перегородки: торец служит ей откосом. Из двух
      торцов у одного угла проём остаётся у длинного куска: короткий это стенка короба
      шахты, у которой на растре потерялась крышка (raster-04, D-109)."""
    found: list[tuple[_Line, float, int, _Line, float, float]] = []
    for line in lines:
        reach = line.thickness / 2 + SAME_MM
        for piece, e, sign in (
            (line.pieces[0], line.pieces[0][0], -1),
            (line.pieces[-1], line.pieces[-1][1], 1),
        ):
            faces = []
            for cross in lines:
                if cross.hor == line.hor:
                    continue
                if not any(lo - reach <= line.axis <= hi + reach for lo, hi, _ in cross.pieces):
                    continue
                if sign * (cross.axis + sign * cross.thickness / 2 - e) <= 0:
                    continue  # поперечная стена целиком позади торца
                faces.append((sign * (cross.axis - sign * cross.thickness / 2 - e), cross))
            if not faces or _turns(line, e, sign, lines):
                continue
            d, cross = min(faces, key=lambda f: f[0])
            if not GAP[0] <= d <= ARCH_MAX:
                continue
            face = cross.axis - sign * cross.thickness / 2
            lo, hi = sorted((e, face))
            if _band_covered(line, lo, hi, lines):
                continue
            inner = e - sign * SAME_MM  # чуть внутри куска от торца
            side = line.thickness / 2 + SAME_MM
            # заливка сбоку гасит арку только у короткой стенки короба (D-066, BOX_LEN):
            # у длинной перегородки рядом бывает колонна или короб стояков
            if piece[1] - piece[0] <= BOX_LEN and any(
                in_fill((inner, line.axis + d) if line.hor else (line.axis + d, inner))
                for d in (-side, side)
            ):
                continue
            found.append((line, e, piece[1] - piece[0], cross, lo, hi))

    def jamb(end: tuple[_Line, float, int, _Line, float, float]) -> bool:
        """Торец `end` откос арки, которая подходит к нему от поперечной перегородки."""
        return any(
            o[3] is end[0]
            and abs(o[0].axis - end[1]) <= o[0].thickness / 2 + CAP_MM
            and not stub(o, end)
            for o in found
        )

    def stub(end: tuple[_Line, float, int, _Line, float, float], other: tuple) -> bool:
        """`end` короткая стенка короба, а у того же угла кончается кусок длиннее."""
        return end[2] <= STUB_LEN and other[2] > end[2]

    def beaten(end: tuple[_Line, float, int, _Line, float, float]) -> bool:
        return any(
            o[0] is end[3]
            and abs(end[0].axis - o[1]) <= end[0].thickness / 2 + CAP_MM
            and stub(end, o)
            for o in found
        )

    return [(f[0], f[4], f[5]) for f in found if not jamb(f) and not beaten(f)]


def _marked(
    mark: Mark,
    lines: list[_Line],
    taken: dict[int, list[tuple[float, float]]],
    k: float,
    marks: list[Mark],
) -> tuple[_Line, float, float] | None:
    """Проём по пятну модели: линия стены, в полосе которой пятно лежит, и свободный
    промежуток вокруг его середины. Оба края должны на что-то опираться не дальше
    MARK_SNAP: торец куска, соседний проём, грань поперечной стены или вплотную пятно
    второй половины балконного блока (`marks`: окно к двери, дверь к окну). С опорой на одну сторону
    дверью становилось пятно за углом дома, и стена удлинялась на 800 мм (raster-09)."""
    x0, y0, x1, y1 = (v * k for v in mark.box)
    best: tuple[tuple[int, float], _Line, float, float] | None = None
    for line in lines:
        (lo, hi), (n0, n1) = ((x0, x1), (y0, y1)) if line.hor else ((y0, y1), (x0, x1))
        if mark.kind == "window" and line.thickness < MARK_GLASS_T:
            continue
        half = line.thickness / 2
        band = min(n1, line.axis + half) - max(n0, line.axis - half)
        if band < 0.5 * line.thickness:
            continue
        mid = (lo + hi) / 2
        busy = [(a, b) for a, b, _ in line.pieces] + taken[id(line)]
        if any(a < mid < b for a, b in busy):
            continue
        # у угла второй откос проёма это грань поперечной стены
        faces = _faces(line, lines)
        left = max((e for e in [b for _, b in busy] + faces if e <= mid), default=-math.inf)
        right = min((e for e in [a for a, _ in busy] + faces if e >= mid), default=math.inf)
        snapped = [lo - left <= MARK_SNAP, right - hi <= MARK_SNAP]
        if not any(snapped):
            continue
        if not all(snapped):
            edge = hi if snapped[0] else lo
            along = 0 if line.hor else 1
            if not any(
                (h.kind == "window") != (mark.kind == "window")
                and min(abs(h.box[i] * k - edge) for i in (along, along + 2)) <= BLOCK_GAP
                and h.box[1 - along] * k < line.axis < h.box[3 - along] * k
                for h in marks
            ):
                continue
        lo, hi = left if snapped[0] else lo, right if snapped[1] else hi
        if not MARK_MIN[mark.kind] <= hi - lo <= GAP[1] or _beyond_cross(line, lo, hi, lines):
            continue
        rank = (-sum(snapped), abs((n0 + n1) / 2 - line.axis))
        if best is None or rank < best[0]:
            best = (rank, line, lo, hi)
    return best[1:] if best else None


def _block_doors(
    line: _Line, lo: float, hi: float, marks: list[Mark], k: float
) -> list[tuple[float, float]]:
    """Промежутки от окна `lo`..`hi` до ближайших кусков стены, закрытые пятнами двери и
    проёма. Модель делит дверь балконного блока на два пятна (дверь и проём), каждое уже
    половины толщины стены, и по отдельности `_marked` их не берёт (raster-10, D-114)."""
    left = max((p for _, p, _ in line.pieces if p <= lo), default=None)
    right = min((p for p, _, _ in line.pieces if p >= hi), default=None)
    out = []
    for a, b in ((left, lo), (hi, right)):
        if a is None or b is None or not GAP[0] <= b - a <= DOOR_R[1]:
            continue
        spans = []
        for m in marks:
            x0, y0, x1, y1 = (v * k for v in m.box)
            (m0, m1), (n0, n1) = ((x0, x1), (y0, y1)) if line.hor else ((y0, y1), (x0, x1))
            in_band = n0 < line.axis + line.thickness / 2 and n1 > line.axis - line.thickness / 2
            if m.kind != "window" and in_band and min(m1, b) > max(m0, a):
                spans.append((max(m0, a), min(m1, b)))
        end, covered = a, 0.0
        for s0, s1 in sorted(spans):
            covered += max(0.0, s1 - max(s0, end))
            end = max(end, s1)
        if covered < BLOCK_SEEN * (b - a):
            continue
        # край у окна по пятну двери: пятно окна бывает короче рамы
        if b == lo and lo - end <= MARK_SNAP and end - a >= GAP[0]:
            b = end
        first = min(s for s, _ in spans)
        if a == hi and first - hi <= MARK_SNAP and b - first >= GAP[0]:
            a = first
        out.append((a, b))
    return out


def _block_windows(
    line: _Line, lo: float, hi: float, marks: list[Mark], k: float
) -> list[tuple[float, float]]:
    """Промежутки от двери `lo`..`hi` до ближайших кусков стены, закрытые пятном окна: вторая
    половина балконного блока. Пятна соседних окон на мелком растре сливаются в одно, его
    середина попадает в простенок, и `_marked` его не берёт (raster-07, D-115)."""
    if line.thickness < MARK_GLASS_T:
        return []
    left = max((p for _, p, _ in line.pieces if p <= lo), default=None)
    right = min((p for p, _, _ in line.pieces if p >= hi), default=None)
    out = []
    for a, b in ((left, lo), (hi, right)):
        if a is None or b is None or not MARK_MIN["window"] <= b - a <= GAP[1]:
            continue
        for m in marks:
            x0, y0, x1, y1 = (v * k for v in m.box)
            (m0, m1), (n0, n1) = ((x0, x1), (y0, y1)) if line.hor else ((y0, y1), (x0, x1))
            seen = min(m1, b) - max(m0, a) >= BLOCK_SEEN * (b - a)
            if m.kind == "window" and seen and n0 < line.axis < n1:
                out.append((a, b))
                break
    return out


def detect_openings(prims: Prims, walls: list[WallCand], scale: Scale) -> list[OpeningCand]:
    if scale.mm_per_pt <= 0 or not walls:
        return []
    k = scale.mm_per_pt
    lines = _lines(walls)
    out: list[OpeningCand] = []
    owners: list[_Line] = []  # линия каждого проёма из `out`
    taken: dict[int, list[tuple[float, float]]] = defaultdict(list)

    def add(
        kind: OpeningType, line: _Line, lo: float, hi: float, hint: str, conf: float = 0.0
    ) -> None:
        mid = (lo + hi) / 2
        conf = conf or CONF[kind]
        out.append(
            OpeningCand(kind, _point(line, mid), round(hi - lo), line.nearest(mid), hint, conf)
        )
        taken[id(line)].append((lo, hi))
        owners.append(line)

    polys: list[list[tuple[float, float]]] | None = None

    def in_fill(p: tuple[float, float]) -> bool:
        """Точка в заливке стены. Контуры считаются один раз и только когда есть
        кандидат в арки."""
        nonlocal polys
        if polys is None:
            polys = wall_polys(prims, scale)
        return any(_inside(p, q) for q in polys)

    def filled(line: _Line, lo: float, hi: float) -> bool:
        """Разрыв закрыт заливкой (блок шахты в стене): не проём."""
        mid = _point(line, (lo + hi) / 2)
        return in_fill((mid[0], mid[1]))

    windows = _windows(prims, lines, k)
    for line, lo, hi, hint in _doors(prims, lines, k):
        # дверь в остеклении: балконный блок, проём по всему остеклению
        # остекление шире полотна: линии коробки и порога в разрыве двери не окно
        glass = [
            w
            for w in windows
            if w[0] is line
            and _overlaps((lo, hi), (w[1], w[2]))
            and (w[2] - w[1]) - (hi - lo) >= WINDOW_MIN
        ]
        if glass:
            lo, hi = min(lo, *(w[1] for w in glass)), max(hi, *(w[2] for w in glass))
        # дверь вплотную к окну без простенка: балконный блок, дверь до рамы окна
        left = [w[2] for w in windows if w[0] is line and 0 <= lo - w[2] <= BLOCK_GAP]
        right = [w[1] for w in windows if w[0] is line and 0 <= w[1] - hi <= BLOCK_GAP]
        lo, hi = (max(left) if left else lo), (min(right) if right else hi)
        block = bool(glass or left or right)
        add("balcony_door" if block else "door", line, lo, hi, hint)
    for line, lo, hi, _ in windows:
        if not any(_overlaps((lo, hi), t) for t in taken[id(line)]):
            add("window", line, lo, hi, "")
    glassed: dict[int, list[tuple[float, float]]] = defaultdict(list)
    for o, line in zip(out, owners, strict=True):
        if o.type == "window":
            t = o.center[0] if line.hor else o.center[1]
            glassed[id(line)].append((t - o.width / 2, t + o.width / 2))
    for mark in sorted(prims.marks, key=lambda m: m.kind != "window"):  # дверь блока к окну
        hit = _marked(mark, lines, taken, k, prims.marks)
        if hit is None or filled(*hit):
            continue
        line, lo, hi = hit
        if mark.kind == "window":
            add("window", line, lo, hi, "", MARK_CONF)
            glassed[id(line)].append((lo, hi))
        elif _beside((lo, hi), glassed[id(line)]):
            add("balcony_door", line, lo, hi, "", MARK_CONF)
        # остальные разрывы разбираются ниже: края там точнее, а дверь от проёма без
        # полотна модель на настоящих чертежах не отличает (D-100), решает дуга
    for line in lines:  # дверь балконного блока: от найденного окна до простенка
        for lo, hi in list(glassed[id(line)]):
            for gap in _block_doors(line, lo, hi, prims.marks, k):
                if not any(_overlaps(gap, t) for t in taken[id(line)]) and not filled(line, *gap):
                    add("balcony_door", line, *gap, "", MARK_CONF)
    for o, line in list(zip(out, owners, strict=True)):  # и наоборот: окно к двери по дуге
        if o.type != "door":
            continue
        t = o.center[0] if line.hor else o.center[1]
        for gap in _block_windows(line, t - o.width / 2, t + o.width / 2, prims.marks, k):
            if not any(_overlaps(gap, u) for u in taken[id(line)]) and not filled(line, *gap):
                add("window", line, *gap, "", MARK_CONF)
                glassed[id(line)].append(gap)
    for i, (o, line) in enumerate(zip(out, owners, strict=True)):
        t = o.center[0] if line.hor else o.center[1]
        if o.type == "door" and _beside((t - o.width / 2, t + o.width / 2), glassed[id(line)]):
            out[i] = replace(o, type="balcony_door", confidence=min(o.confidence, MARK_CONF))
    for line in lines:
        for (_, a_hi, _), (b_lo, _, _) in zip(line.pieces, line.pieces[1:], strict=False):
            gap = (a_hi, b_lo)
            if not GAP[0] <= b_lo - a_hi <= ARCH_MAX:
                continue
            if (
                any(_overlaps(gap, t) for t in taken[id(line)])
                or filled(line, *gap)
                or _band_covered(line, *gap, lines)
            ):
                continue
            add("arch", line, *_caps(line, a_hi, b_lo, prims, k), "")
    for line, lo, hi in _corner_gaps(lines, in_fill):
        if not any(_overlaps((lo, hi), t) for t in taken[id(line)]) and not filled(line, lo, hi):
            add("arch", line, *_caps(line, lo, hi, prims, k), "")
    return out
