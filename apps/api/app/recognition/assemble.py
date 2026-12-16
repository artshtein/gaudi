"""Шаг assemble: куски стен и проёмы → стены и проёмы ApartmentModel (план R1, задача 5).

1. Куски одной оси и толщины плюс проёмы на ней сливаются в прогоны. Разрыв меньше
   500 мм (узел, заглушка) тоже сливается.
2. Конец прогона, упёршийся в перпендикулярную стену, продлевается до её оси: на листе
   кусок кончается у грани, в модели стены сходятся по осям.
3. Близкие координаты склеиваются, начало координат в самой левой и верхней оси.
4. Проёму задаётся стена и отступ от её начала, распашке петля и сторона полотна.
5. Косые стены (D-069) сходятся с осевыми по пересечению осей: конец косой идёт до оси
   осевой стены, конец осевой до оси косой, если пересечение в полосе стены и END_TOL.
   Косая стена режется в узлах, лежащих на ней, проёмов на ней нет.
"""

import itertools
import math
from dataclasses import dataclass

from app.domain.apartment.model import ApartmentModel, Meta, Opening, Point, Swing, Wall
from app.recognition.openings import GAP, OpeningCand, _Line, _lines
from app.recognition.walls import AXIS_MM, WallCand

END_TOL = 250  # конец прогона у перпендикулярной стены: допуск сверх половины её толщины
NODE_MM = 30  # координаты ближе склеиваются
OBL_JOIN_DEG = 10  # косые стены сходятся углом, если оси расходятся больше
T_ROUND = 10  # толщина округляется до 10 мм
COORD_ROUND = 5  # координаты узлов от начала: до 5 мм, точнее лист не нарисован
SIZE_ROUND = 10  # ширина и отступ проёма тоже: на листе шум в 1-3 мм
HEIGHTS = {"door": (2100, 0), "balcony_door": (2100, 0), "arch": (2100, 0), "window": (1500, 850)}


@dataclass
class Run:
    hor: bool
    axis: float
    lo: float
    hi: float
    thickness: int
    confidence: float


def _runs(walls: list[WallCand], openings: list[OpeningCand]) -> list[Run]:
    lines = _lines(walls)
    runs: list[Run] = []
    for line in lines:
        spans: list[tuple[float, float, float]] = [
            (lo, hi, walls[i].confidence) for lo, hi, i in line.pieces
        ]
        for o in openings:
            if _on_line(o, line):
                t = o.center[0] if line.hor else o.center[1]
                spans.append((t - o.width / 2, t + o.width / 2, 1.0))
        spans.sort()
        cur = list(spans[0])
        for lo, hi, conf in spans[1:]:
            if lo - cur[1] < GAP[0]:
                cur[1] = max(cur[1], hi)
                cur[2] = min(cur[2], conf)
            else:
                runs.append(Run(line.hor, line.axis, cur[0], cur[1], line.thickness, cur[2]))
                cur = [lo, hi, conf]
        runs.append(Run(line.hor, line.axis, cur[0], cur[1], line.thickness, cur[2]))
    return runs


def _on_line(o: OpeningCand, line: _Line) -> bool:
    cross = o.center[1] if line.hor else o.center[0]
    return abs(cross - line.axis) <= AXIS_MM and any(i == o.wall_index for *_, i in line.pieces)


def _extend(runs: list[Run]) -> None:
    """Концы прогонов до осей перпендикулярных стен (на месте, по исходным прогонам)."""
    base = [(r.hor, r.axis, r.lo, r.hi, r.thickness) for r in runs]
    for r in runs:
        for end, sign in (("lo", -1), ("hi", 1)):
            e = getattr(r, end)
            near: list[float] = []
            inside: list[float] = []
            for hor, axis, lo, hi, t in base:
                if hor == r.hor:
                    continue
                if abs(axis - e) > t / 2 + END_TOL:
                    continue
                if not lo - r.thickness / 2 - END_TOL <= r.axis <= hi + r.thickness / 2 + END_TOL:
                    continue
                if abs(axis - e) <= t / 2 + NODE_MM:
                    inside.append(axis)
                elif sign * (axis - e) > 0:
                    near.append(axis)  # дальше полосы только наружу: выступ за угол не режем
            if inside:
                # торец в полосе двух стен (одна примыкает сбоку): стена идёт до дальней
                setattr(r, end, max(inside, key=lambda a: sign * a))
            elif near:
                setattr(r, end, min(near, key=lambda a: abs(a - e)))


@dataclass
class _Obl:
    p: list[float]  # начало, мм листа
    q: list[float]  # конец
    thickness: int
    confidence: float

    def unit(self) -> tuple[float, float, float]:
        length = math.dist(self.p, self.q) or 1.0  # концы могли сойтись при стыковке
        return (self.q[0] - self.p[0]) / length, (self.q[1] - self.p[1]) / length, length


def _join_oblique(runs: list[Run], obl: list[_Obl], orig: list[tuple[float, float]]) -> None:
    """Концы косых до осей осевых прогонов и других косых (повёрнутый план, эркер), концы
    прогонов до осей косых (на месте). Конец косой идёт к ближайшему пересечению."""
    for o in obl:
        ux, uy, _ = o.unit()
        for end in (o.p, o.q):
            best: tuple[float, float, float] | None = None
            for r in runs:
                sin = abs(uy) if r.hor else abs(ux)
                if sin < 1e-6:
                    continue
                t = (r.axis - end[1]) / uy if r.hor else (r.axis - end[0]) / ux
                along = end[0] + ux * t if r.hor else end[1] + uy * t
                reach = o.thickness / sin
                if abs(t) > r.thickness / 2 / sin + END_TOL:
                    continue
                if not r.lo - reach - END_TOL <= along <= r.hi + reach + END_TOL:
                    continue
                if best is None or abs(t) < abs(best[0]):
                    best = (t, end[0] + ux * t, end[1] + uy * t)
            for other in obl:
                if other is o:
                    continue
                vx, vy, vlen = other.unit()
                sin = abs(ux * vy - uy * vx)
                if sin < math.sin(math.radians(OBL_JOIN_DEG)):
                    continue
                # пересечение осей: end + u·t = other.p + v·w
                wx, wy = other.p[0] - end[0], other.p[1] - end[1]
                t = (wx * vy - wy * vx) / (ux * vy - uy * vx)
                w = (wx * uy - wy * ux) / (ux * vy - uy * vx)
                if abs(t) > other.thickness / 2 / sin + END_TOL:
                    continue
                if not -o.thickness / sin - END_TOL <= w <= vlen + o.thickness / sin + END_TOL:
                    continue
                if best is None or abs(t) < abs(best[0]):
                    best = (t, end[0] + ux * t, end[1] + uy * t)
            if best is not None:
                end[0], end[1] = best[1], best[2]
    for r, (lo0, hi0) in zip(runs, orig, strict=True):
        for name, e0 in (("lo", lo0), ("hi", hi0)):
            cur = getattr(r, name)
            best_q: float | None = None
            for o in obl:
                ux, uy, length = o.unit()
                sin = abs(uy) if r.hor else abs(ux)
                if sin < 1e-6:
                    continue
                t = (r.axis - o.p[1]) / uy if r.hor else (r.axis - o.p[0]) / ux
                if not -END_TOL <= t <= length + END_TOL:
                    continue
                q = o.p[0] + ux * t if r.hor else o.p[1] + uy * t
                if abs(q - e0) > o.thickness / 2 / sin + END_TOL:
                    continue
                if best_q is None or abs(q - e0) < abs(best_q - e0):
                    best_q = q
            if best_q is not None and (cur == e0 or abs(best_q - e0) < abs(cur - e0)):
                setattr(r, name, best_q)


def _clusters(vals: list[float], prefer: set[float]) -> dict[float, float]:
    """Значение → целое представителя группы; оси стен важнее концов."""
    out: dict[float, float] = {}
    group: list[float] = []

    def flush() -> None:
        if not group:
            return
        axes = [v for v in group if v in prefer]
        rep = sum(axes) / len(axes) if axes else sum(group) / len(group)
        for v in group:
            out[v] = rep
        group.clear()

    for v in sorted(set(vals)):
        if group and v - group[-1] > NODE_MM:
            flush()
        group.append(v)
    flush()
    return out


def _swing(hint: str, hor: bool) -> Swing:
    """swing_hint из openings → Swing модели. Стена идёт от меньшей координаты к большей,
    нормаль (-uy, ux): у горизонтальной стены это +y, у вертикальной −x."""
    if not hint:
        return "none"
    hinge, side = hint[:-1], hint[-1]
    positive = side == "+"
    inward = positive if hor else not positive
    return f"{'left' if hinge == 'start' else 'right'}_{'in' if inward else 'out'}"  # type: ignore[return-value]


def assemble(
    walls: list[WallCand], openings: list[OpeningCand], oblique: list[WallCand] | None = None
) -> tuple[ApartmentModel, tuple[int, int]]:
    """Модель со стенами и проёмами (без комнат) и сдвиг: мм листа = мм модели + сдвиг.
    `oblique`: косые стены (oblique.py), без проёмов."""
    if not walls and not oblique:
        return ApartmentModel(meta=Meta(source="upload")), (0, 0)
    runs = _runs(walls, openings) if walls else []
    orig = [(r.lo, r.hi) for r in runs]
    _extend(runs)
    obl = [
        _Obl(list(o.a), list(o.b), o.thickness, o.confidence) for o in oblique or [] if o.a != o.b
    ]
    _join_oblique(runs, obl, orig)
    xs = [r.axis for r in runs if not r.hor] + [v for r in runs if r.hor for v in (r.lo, r.hi)]
    ys = [r.axis for r in runs if r.hor] + [v for r in runs if not r.hor for v in (r.lo, r.hi)]
    xs += [e[0] for o in obl for e in (o.p, o.q)]
    ys += [e[1] for o in obl for e in (o.p, o.q)]
    cx = _clusters(xs, {r.axis for r in runs if not r.hor})
    cy = _clusters(ys, {r.axis for r in runs if r.hor})
    fx, fy = min(cx.values()), min(cy.values())

    def mx(v: float) -> int:
        return round((cx[v] - fx) / COORD_ROUND) * COORD_ROUND

    def my(v: float) -> int:
        return round((cy[v] - fy) / COORD_ROUND) * COORD_ROUND

    ox, oy = round(fx), round(fy)

    # прогоны в координатах модели: (гориз., ось, от, до, толщина, уверенность)
    segs: list[tuple[bool, int, int, int, int, float]] = []
    for r in runs:
        if r.hor:
            seg = (True, my(r.axis), mx(r.lo), mx(r.hi))
        else:
            seg = (False, mx(r.axis), my(r.lo), my(r.hi))
        if seg[2] < seg[3]:
            segs.append((*seg, max(T_ROUND, round(r.thickness / T_ROUND) * T_ROUND), r.confidence))

    # проёмы: (прогон, середина вдоль, кандидат)
    placed: list[tuple[int, float, OpeningCand]] = []
    for o in openings:
        for k, (hor, axis, lo, hi, _, _) in enumerate(segs):
            cross = o.center[1] - oy if hor else o.center[0] - ox
            t = o.center[0] - ox if hor else o.center[1] - oy
            if abs(cross - axis) <= AXIS_MM and lo - AXIS_MM <= t <= hi + AXIS_MM:
                placed.append((k, t, o))
                break

    # стены режутся в Т-узлах, как у builder, но не внутри проёма
    nodes = {(lo, axis) if hor else (axis, lo) for hor, axis, lo, _, _, _ in segs}
    nodes |= {(hi, axis) if hor else (axis, hi) for hor, axis, _, hi, _, _ in segs}
    nodes |= {(mx(e[0]), my(e[1])) for o in obl for e in (o.p, o.q)}
    model_walls: list[Wall] = []
    pieces: list[tuple[int, int, int, Wall]] = []  # (прогон, от, до, стена)
    for k, (hor, axis, lo, hi, t, conf) in sorted(
        enumerate(segs), key=lambda e: (not e[1][0], e[1][1], e[1][2])
    ):
        holes = [(c - o.width / 2, c + o.width / 2) for kk, c, o in placed if kk == k]
        cuts = sorted(
            {
                (n[0] if hor else n[1])
                for n in nodes
                if (n[1] if hor else n[0]) == axis
                and lo < (n[0] if hor else n[1]) < hi
                and not any(a < (n[0] if hor else n[1]) < b for a, b in holes)
            }
        )
        bounds = [lo, *cuts, hi]
        for a, b in itertools.pairwise(bounds):
            w = Wall(
                id=f"w{len(model_walls) + 1}",
                start=Point(x=a, y=axis) if hor else Point(x=axis, y=a),
                end=Point(x=b, y=axis) if hor else Point(x=axis, y=b),
                thickness=t,
                confidence=round(conf, 2),
            )
            model_walls.append(w)
            pieces.append((k, a, b, w))

    # косые стены: от узла до узла, режутся в узлах на себе
    for ob in obl:
        p = (mx(ob.p[0]), my(ob.p[1]))
        q = (mx(ob.q[0]), my(ob.q[1]))
        if p == q:
            continue
        line_len = math.dist(p, q)
        ux, uy = (q[0] - p[0]) / line_len, (q[1] - p[1]) / line_len
        inner = sorted(
            (
                (n[0] - p[0]) * ux + (n[1] - p[1]) * uy,
                n,
            )
            for n in nodes
            if n not in (p, q)
            and abs((n[0] - p[0]) * -uy + (n[1] - p[1]) * ux) <= NODE_MM
            and 0 < (n[0] - p[0]) * ux + (n[1] - p[1]) * uy < line_len
        )
        chain = [p, *(n for _, n in inner), q]
        tt = max(T_ROUND, round(ob.thickness / T_ROUND) * T_ROUND)
        for s0, s1 in itertools.pairwise(chain):
            model_walls.append(
                Wall(
                    id=f"w{len(model_walls) + 1}",
                    start=Point(x=s0[0], y=s0[1]),
                    end=Point(x=s1[0], y=s1[1]),
                    thickness=tt,
                    confidence=round(ob.confidence, 2),
                )
            )

    model_openings: list[Opening] = []
    for k, c, o in sorted(placed, key=lambda p: (p[2].center[1], p[2].center[0])):
        piece = next(
            ((a, b, w) for kk, a, b, w in pieces if kk == k and a - AXIS_MM <= c <= b + AXIS_MM),
            None,
        )
        if piece is None:
            continue
        a, b, w = piece
        width = min(round(o.width / SIZE_ROUND) * SIZE_ROUND, b - a)
        offset = round((c - width / 2 - a) / SIZE_ROUND) * SIZE_ROUND
        offset = min(max(0, offset), b - a - width)
        height, sill = HEIGHTS[o.type]
        model_openings.append(
            Opening(
                id=f"o{len(model_openings) + 1}",
                type=o.type,
                wall_id=w.id,
                offset=offset,
                width=width,
                height=height,
                sill_height=sill,
                swing=_swing(o.swing_hint, segs[k][0])
                if o.type in ("door", "balcony_door")
                else "none",
                confidence=o.confidence,
            )
        )
    model = ApartmentModel(meta=Meta(source="upload"), walls=model_walls, openings=model_openings)
    return model, (ox, oy)
