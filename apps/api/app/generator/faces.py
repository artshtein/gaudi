"""Стены помещения изнутри (D-105): по ним считаются плинтус, отделка и развёртки.

У прямоугольной комнаты это её стороны. У комнаты сложной формы берём настоящий внутренний контур:
каждый прямой участок, за которым есть стена, в том числе косой и за пределами рабочей зоны.
Участок, за которым стены нет (комната открыта в соседнюю), сюда не попадает.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from itertools import pairwise
from math import hypot

from shapely.geometry import LineString, Polygon
from shapely.geometry.polygon import orient
from shapely.ops import unary_union

from app.domain.apartment.model import ApartmentModel, Wall
from app.generator.geom import SIDES, Rect, Side, side_length, side_point, to_side
from app.generator.plan.measure import XY, _wall_poly, along, wall_dir
from app.generator.workzone import WALL_TOL_MM

NORMALS: dict[Side, XY] = {"N": (0, 1), "E": (-1, 0), "S": (0, -1), "W": (1, 0)}
PARALLEL = 0.02  # синус угла, при котором стена и грань ещё одно направление


@dataclass(frozen=True)
class FaceGap:
    """Проём на стене: участок [t0, t1] от левого угла."""

    t0: int
    t1: int
    kind: str
    opening_id: str
    order: int  # место проёма в модели: первая дверь задаёт стену 1


@dataclass(frozen=True)
class Face:
    """Стена, если смотреть изнутри: t слева направо (по часовой стрелке), d от стены внутрь."""

    side: Side  # сторона света, у косой стены ближайшая
    wall_id: str  # своя у каждой стены помещения, пока стен в модели хватает
    walls: tuple[str, ...]  # все стены модели вдоль грани
    origin: XY
    u: XY
    length: int
    gaps: tuple[FaceGap, ...] = ()
    on_zone: bool = True  # лежит на стороне рабочей зоны, к ней ставят мебель
    shift: int = 0  # t начала стены в системе стороны рабочей зоны
    base: int = 0  # начало участков отделки, если та же стена модели видна из комнаты дважды

    @property
    def n(self) -> XY:
        return -self.u[1], self.u[0]

    def point(self, t: float, d: float = 0) -> tuple[int, int]:
        n = self.n
        return (
            round(self.origin[0] + self.u[0] * t + n[0] * d),
            round(self.origin[1] + self.u[1] * t + n[1] * d),
        )

    def t_of(self, p: XY) -> int:
        return round((p[0] - self.origin[0]) * self.u[0] + (p[1] - self.origin[1]) * self.u[1])

    def d_of(self, p: XY) -> int:
        n = self.n
        return round((p[0] - self.origin[0]) * n[0] + (p[1] - self.origin[1]) * n[1])

    def local(self, r: Rect) -> tuple[int, int, int, int]:
        """(t0, t1, d0, d1) прямоугольника относительно стены, как geom.world_to_local."""
        pts: list[XY] = [(r.x0, r.y0), (r.x1, r.y0), (r.x1, r.y1), (r.x0, r.y1)]
        ts, ds = [self.t_of(p) for p in pts], [self.d_of(p) for p in pts]
        return min(ts), max(ts), min(ds), max(ds)

    def near(self, r: Rect, gap: int) -> tuple[int, int] | None:
        """Участок стены, который закрывает предмет не дальше gap от неё; None, если он в стороне
        или за этой стеной, в другой части комнаты."""
        t0, t1, d0, d1 = self.local(r)
        if d0 > gap or d1 <= 0 or t1 <= 0 or t0 >= self.length:
            return None
        return max(t0, 0), min(t1, self.length)


@dataclass
class _Line:
    pts: list[XY] = field(default_factory=list)
    u: XY = (1, 0)
    size: float = 0  # длина самого длинного ребра: оно задаёт направление

    def add(self, a: XY, b: XY) -> None:
        L = hypot(b[0] - a[0], b[1] - a[1])
        self.pts += [a, b]
        if self.size < L:
            self.size, self.u = L, ((b[0] - a[0]) / L, (b[1] - a[1]) / L)

    def takes(self, a: XY, b: XY) -> bool:
        """Ребро продолжает эту грань: то же направление, ступенька не больше допуска."""
        L = hypot(b[0] - a[0], b[1] - a[1])
        dx, dy = b[0] - a[0], b[1] - a[1]
        if dx * self.u[0] + dy * self.u[1] <= 0:
            return False
        if abs(dx * self.u[1] - dy * self.u[0]) > PARALLEL * L:
            return False
        ox, oy = a[0] - self.pts[0][0], a[1] - self.pts[0][1]
        return abs(ox * self.u[1] - oy * self.u[0]) <= WALL_TOL_MM


def _lines(poly: Polygon) -> list[_Line]:
    """Прямые грани контура. Вершины на ровной стене и ступеньки в пару сантиметров там, где
    сошлись стены разной толщины, грань не делят."""
    pts = [(x, y) for x, y in list(orient(poly, 1.0).exterior.coords)[:-1]]
    edges = [
        (a, b)
        for a, b in pairwise([*pts, pts[0]])
        if hypot(b[0] - a[0], b[1] - a[1]) > 1  # нулевые рёбра остаются после починки контура
    ]

    def corner(i: int) -> bool:
        ends = [hypot(b[0] - a[0], b[1] - a[1]) > WALL_TOL_MM for a, b in (edges[i - 1], edges[i])]
        line = _Line()
        line.add(*edges[i - 1])
        return all(ends) and not line.takes(*edges[i])

    first = next((i for i in range(len(edges)) if corner(i)), 0)
    edges = edges[first:] + edges[:first]
    out: list[_Line] = []
    i = 0
    while i < len(edges):
        a, b = edges[i]
        step = hypot(b[0] - a[0], b[1] - a[1]) <= WALL_TOL_MM
        if out and out[-1].takes(a, b):
            out[-1].add(a, b)
        elif out and step and i + 1 < len(edges) and out[-1].takes(*edges[i + 1]):
            out[-1].add(*edges[i + 1])
            i += 1
        else:
            out.append(_Line())
            out[-1].add(a, b)
        i += 1
    return out


def _overlap(f: Face, w: Wall) -> int:
    """Длина стены модели вдоль грани; 0, если стена идёт не вдоль неё."""
    ux, uy = wall_dir(w)
    if abs(ux * f.u[1] - uy * f.u[0]) > PARALLEL:
        return 0
    half = w.thickness / 2
    mid = ((w.start.x + w.end.x) / 2, (w.start.y + w.end.y) / 2)
    if abs(f.d_of(mid)) > half + WALL_TOL_MM:
        return 0
    a, b = sorted((f.t_of((w.start.x, w.start.y)), f.t_of((w.end.x, w.end.y))))
    return max(0, round(min(b + half, f.length) - max(a - half, 0)))


def _gaps(m: ApartmentModel, f: Face) -> tuple[FaceGap, ...]:
    walls = {w.id: w for w in m.walls if w.id in f.walls}
    out = []
    for i, o in enumerate(m.openings):
        w = walls.get(o.wall_id)
        if w is None:
            continue
        a, b = sorted((f.t_of(along(w, o.offset)), f.t_of(along(w, o.offset + o.width))))
        a, b = max(a, 0), min(b, f.length)
        if b > a:
            out.append(FaceGap(a, b, o.type, o.id, i))
    return tuple(out)


def _side(u: XY) -> Side:
    nx, ny = -u[1], u[0]
    return max(SIDES, key=lambda s: NORMALS[s][0] * nx + NORMALS[s][1] * ny)


def _backed(line: _Line, solid: Polygon) -> list[tuple[XY, int]]:
    """Участки грани, за которыми есть стена: начало и длина."""
    (x, y), u = line.pts[0], line.u
    ts = [(px - x) * u[0] + (py - y) * u[1] for px, py in line.pts]
    t0, t1 = min(ts), max(ts)

    def at(t: float) -> XY:
        return x + u[0] * t, y + u[1] * t

    got = LineString([at(t0), at(t1)]).intersection(solid)
    out = []
    for g in getattr(got, "geoms", [got]):
        if g.is_empty or not isinstance(g, LineString):
            continue
        a, b = sorted((px - x) * u[0] + (py - y) * u[1] for px, py in (g.coords[0], g.coords[-1]))
        # solid шире стен на допуск: у края, где стена кончилась, отнимаем его обратно
        a = a if a <= t0 + 1 else a + WALL_TOL_MM
        b = b if b >= t1 - 1 else b - WALL_TOL_MM
        if b - a > 1:
            out.append((at(a), round(b - a)))
    return sorted(out, key=lambda v: (v[0][0] - x) * u[0] + (v[0][1] - y) * u[1])


def rect_face(rect: Rect, side: Side, wall_id: str = "") -> Face:
    """Сторона прямоугольника целиком."""
    nx, ny = NORMALS[side]
    return Face(
        side, wall_id, (wall_id,), side_point(rect, side, 0), (ny, -nx), side_length(rect, side)
    )


def _placed(f: Face, zone: Rect | None) -> Face:
    """Стена на стороне рабочей зоны считается от её линии: так же, как стоит мебель."""
    if zone is None:
        return f
    whole = rect_face(zone, f.side)
    a, b = f.origin, f.point(f.length)
    if any(abs(whole.d_of(p)) > WALL_TOL_MM for p in (a, b)):
        return f
    t0, t1 = to_side(zone, f.side, a), to_side(zone, f.side, b)
    if min(t1, whole.length) - max(t0, 0) <= WALL_TOL_MM:
        return f
    return Face(f.side, "", (), whole.point(t0), whole.u, t1 - t0, shift=t0)


def contour_faces(
    m: ApartmentModel, inner: Polygon, zone: Rect | None, wall_ids: dict[Side, str]
) -> list[Face]:
    """Стены по внутреннему контуру, по часовой стрелке, начиная с верхней стены рабочей зоны."""
    if inner.is_empty or not m.walls:
        return []
    solid = unary_union([_wall_poly(w) for w in m.walls]).buffer(WALL_TOL_MM, join_style="mitre")
    raw: list[Face] = []
    for line in _lines(inner):
        for start, length in _backed(line, solid):
            f = Face(_side(line.u), "", (), start, line.u, length, on_zone=False)
            raw.append(_placed(f, zone))
    named = _name(m, raw, wall_ids)
    faces = [replace(f, gaps=_gaps(m, f)) for f in named]
    top = next((i for i, f in enumerate(faces) if f.side == "N" and f.on_zone), 0)
    return faces[top:] + faces[:top]


def _name(m: ApartmentModel, raw: Sequence[Face], wall_ids: dict[Side, str]) -> list[Face]:
    """Стена модели для каждой грани. Id не повторяются, пока есть свободная стена рядом: по нему
    ведомость и развёртка находят грань. Повтор (стена видна с двух сторон) различает base."""
    taken: dict[str, int] = {}
    out: dict[int, Face] = {}
    for i in sorted(range(len(raw)), key=lambda i: -raw[i].length):
        f = raw[i]
        along_it = {w.id: n for w in m.walls if (n := _overlap(f, w)) > 0}
        main = wall_ids.get(f.side) if f.on_zone else None
        line = LineString([f.point(0), f.point(f.length)])

        def far(w: Wall, line: LineString = line) -> float:
            return line.distance(LineString([(w.start.x, w.start.y), (w.end.x, w.end.y)]))

        order = sorted(along_it, key=lambda k: (k != main, -along_it[k]))
        order += [w.id for w in sorted(m.walls, key=far) if w.id not in along_it][:2]
        wid = next((k for k in order if k not in taken), order[0])
        out[i] = replace(f, wall_id=wid, walls=tuple(along_it) or (wid,), base=taken.get(wid, 0))
        taken[wid] = taken.get(wid, 0) + f.length
    return [out[i] for i in range(len(raw))]
