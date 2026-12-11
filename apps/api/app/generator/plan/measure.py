"""Геометрия обмерного плана без отрисовки: стены с проёмами, внутренние грани, цепочки размеров.

Размеры от черновой отделки (внутренние грани стен), округлены до 5 мм (примечание листа).
Отметки округляются до вычитания, поэтому звенья цепочки в сумме дают общий размер.
"""

from dataclasses import dataclass
from math import hypot

from shapely.geometry import LineString, MultiPolygon, Polygon
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union

from app.domain.apartment.geometry import _on_segment, inset_polygon, room_edge_insets
from app.domain.apartment.model import ApartmentModel, Opening, Room, Wall

ROUND_MM = 5
XY = tuple[float, float]


def round5(v: float) -> int:
    return int(ROUND_MM * round(v / ROUND_MM))


def is_bearing(w: Wall) -> bool:
    return w.kind == "exterior" or w.load_bearing == "yes"


def wall_dir(w: Wall) -> XY:
    dx, dy = w.end.x - w.start.x, w.end.y - w.start.y
    L = hypot(dx, dy) or 1
    return dx / L, dy / L


def wall_normal(w: Wall) -> XY:
    ux, uy = wall_dir(w)
    return -uy, ux


def along(w: Wall, t: float) -> XY:
    ux, uy = wall_dir(w)
    return w.start.x + ux * t, w.start.y + uy * t


def opening_rect(w: Wall, o: Opening, extra: float = 2) -> Polygon:
    """Прямоугольник проёма в толще стены (с запасом, чтобы вырез был чистым)."""
    nx, ny = wall_normal(w)
    h = w.thickness / 2 + extra
    a, b = along(w, o.offset), along(w, o.offset + o.width)
    return Polygon(
        [
            (a[0] + nx * h, a[1] + ny * h),
            (b[0] + nx * h, b[1] + ny * h),
            (b[0] - nx * h, b[1] - ny * h),
            (a[0] - nx * h, a[1] - ny * h),
        ]
    )


@dataclass
class WallShapes:
    bearing: BaseGeometry
    partition: BaseGeometry


def _wall_poly(w: Wall) -> Polygon:
    # квадратный торец продлевает стену на полтолщины: углы стыкуются без щелей (как в редакторе)
    line = LineString([(w.start.x, w.start.y), (w.end.x, w.end.y)])
    poly: Polygon = line.buffer(w.thickness / 2, cap_style="square", join_style="mitre")
    return poly


def wall_shapes(m: ApartmentModel) -> WallShapes:
    walls = {w.id: w for w in m.walls}
    holes = unary_union(
        [opening_rect(walls[o.wall_id], o) for o in m.openings if o.wall_id in walls]
    )
    bearing = unary_union([_wall_poly(w) for w in m.walls if is_bearing(w)])
    partition = unary_union([_wall_poly(w) for w in m.walls if not is_bearing(w)])
    return WallShapes(bearing=bearing.difference(holes), partition=partition.difference(holes))


def rings(g: BaseGeometry) -> list[list[list[tuple[int, int]]]]:
    """Фигуры для Path: у каждой внешний контур и дыры, координаты целые."""
    polys = list(g.geoms) if isinstance(g, MultiPolygon) else [g] if isinstance(g, Polygon) else []
    out = []
    for p in polys:
        if p.is_empty:
            continue
        rs = [p.exterior, *p.interiors]
        out.append([[(round(x), round(y)) for x, y in list(r.coords)[:-1]] for r in rs])
    return out


def room_inner(m: ApartmentModel, room: Room) -> list[XY]:
    pts: list[XY] = [(p.x, p.y) for p in room.polygon]
    return inset_polygon(pts, room_edge_insets(room, m.walls))


@dataclass
class Chain:
    room_id: str
    a: XY  # начало внутренней грани
    b: XY  # конец
    inward: XY  # нормаль внутрь помещения
    marks: list[int]  # отметки от a, мм, округлены до 5: 0 … total
    on_wall: bool

    @property
    def total(self) -> int:
        return self.marks[-1]

    @property
    def values(self) -> list[int]:
        return [b - a for a, b in zip(self.marks, self.marks[1:], strict=False)]

    @property
    def direction(self) -> XY:
        L = hypot(self.b[0] - self.a[0], self.b[1] - self.a[1]) or 1
        return (self.b[0] - self.a[0]) / L, (self.b[1] - self.a[1]) / L


def _inward(poly: list[XY], i: int) -> XY:
    from app.domain.apartment.geometry import polygon_area_mm2

    sign = 1 if polygon_area_mm2(poly) > 0 else -1
    (x1, y1), (x2, y2) = poly[i], poly[(i + 1) % len(poly)]
    L = hypot(x2 - x1, y2 - y1) or 1
    return -(y2 - y1) / L * sign, (x2 - x1) / L * sign


def dim_chains(m: ApartmentModel) -> list[Chain]:
    walls = m.walls
    chains: list[Chain] = []
    for room in m.rooms:
        inner = room_inner(m, room)
        n = len(room.polygon)
        for i in range(n):
            p, q = room.polygon[i], room.polygon[(i + 1) % n]
            a, b = inner[i], inner[(i + 1) % n]
            L = hypot(b[0] - a[0], b[1] - a[1])
            if L < 100:
                continue
            ux, uy = (b[0] - a[0]) / L, (b[1] - a[1]) / L
            on = [w for w in walls if _on_segment(p, q, w)]
            raw = [0.0, L]
            for w in on:
                for o in m.openings:
                    if o.wall_id != w.id:
                        continue
                    for t in (o.offset, o.offset + o.width):
                        x, y = along(w, t)
                        s = (x - a[0]) * ux + (y - a[1]) * uy
                        if 0 < s < L:
                            raw.append(s)
            marks = sorted({round5(v) for v in raw})
            chains.append(
                Chain(
                    room_id=room.id,
                    a=a,
                    b=b,
                    inward=_inward([(pt.x, pt.y) for pt in room.polygon], i),
                    marks=marks,
                    on_wall=bool(on),
                )
            )
    return chains
