"""Целочисленная геометрия генератора: прямоугольники и стороны помещения.

Сторона помещения задаёт систему координат «спиной к стене»: t вдоль стены, d от стены внутрь.
Стороны обходятся по часовой стрелке (ось Y вниз): N вдоль +X от левого верхнего угла,
E вдоль +Y от правого верхнего, S вдоль -X от правого нижнего, W вдоль -Y от левого нижнего.
"""

from dataclasses import dataclass
from math import hypot
from typing import Literal

from app.domain.apartment.model import Fixed

Side = Literal["N", "E", "S", "W"]
SIDES: tuple[Side, ...] = ("N", "E", "S", "W")
OPPOSITE: dict[Side, Side] = {"N": "S", "S": "N", "E": "W", "W": "E"}


@dataclass(frozen=True)
class Rect:
    x0: int
    y0: int
    x1: int
    y1: int

    @property
    def w(self) -> int:
        return self.x1 - self.x0

    @property
    def h(self) -> int:
        return self.y1 - self.y0

    @property
    def area(self) -> int:
        return self.w * self.h

    @property
    def center(self) -> tuple[int, int]:
        return (self.x0 + self.x1) // 2, (self.y0 + self.y1) // 2

    def overlap(self, o: "Rect") -> int:
        """Площадь пересечения; касание по грани даёт 0."""
        w = min(self.x1, o.x1) - max(self.x0, o.x0)
        h = min(self.y1, o.y1) - max(self.y0, o.y0)
        return w * h if w > 0 and h > 0 else 0

    def intersect(self, o: "Rect") -> "Rect | None":
        r = Rect(max(self.x0, o.x0), max(self.y0, o.y0), min(self.x1, o.x1), min(self.y1, o.y1))
        return r if r.w > 0 and r.h > 0 else None

    def inflate(self, d: int) -> "Rect":
        return Rect(self.x0 - d, self.y0 - d, self.x1 + d, self.y1 + d)

    def distance(self, o: "Rect") -> float:
        dx = max(o.x0 - self.x1, self.x0 - o.x1, 0)
        dy = max(o.y0 - self.y1, self.y0 - o.y1, 0)
        return hypot(dx, dy)

    @staticmethod
    def bounds(pts: list[tuple[float, float]]) -> "Rect":
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        return Rect(round(min(xs)), round(min(ys)), round(max(xs)), round(max(ys)))


def side_length(room: Rect, side: Side) -> int:
    return room.w if side in ("N", "S") else room.h


def local_to_world(room: Rect, side: Side, t0: int, t1: int, d0: int, d1: int) -> Rect:
    """Участок вдоль стороны [t0, t1] на глубину [d0, d1] от стены, в координатах плана."""
    if side == "N":
        return Rect(room.x0 + t0, room.y0 + d0, room.x0 + t1, room.y0 + d1)
    if side == "E":
        return Rect(room.x1 - d1, room.y0 + t0, room.x1 - d0, room.y0 + t1)
    if side == "S":
        return Rect(room.x1 - t1, room.y1 - d1, room.x1 - t0, room.y1 - d0)
    return Rect(room.x0 + d0, room.y1 - t1, room.x0 + d1, room.y1 - t0)


def to_side(room: Rect, side: Side, p: tuple[float, float]) -> int:
    """Координата t точки p вдоль стороны."""
    x, y = p
    if side == "N":
        return round(x - room.x0)
    if side == "E":
        return round(y - room.y0)
    if side == "S":
        return round(room.x1 - x)
    return round(room.y1 - y)


def fixed_rect(f: Fixed) -> Rect:
    """Габарит оборудования на плане (position: центр, поворот кратен 90)."""
    w, d = (f.size.w, f.size.d) if f.rotation % 180 == 0 else (f.size.d, f.size.w)
    cx, cy = f.position.x, f.position.y
    return Rect(cx - w // 2, cy - d // 2, cx - w // 2 + w, cy - d // 2 + d)


def world_to_local(room: Rect, side: Side, r: Rect) -> tuple[int, int, int, int]:
    """Обратное к local_to_world: (t0, t1, d0, d1) прямоугольника r относительно стороны."""
    if side == "N":
        return r.x0 - room.x0, r.x1 - room.x0, r.y0 - room.y0, r.y1 - room.y0
    if side == "E":
        return r.y0 - room.y0, r.y1 - room.y0, room.x1 - r.x1, room.x1 - r.x0
    if side == "S":
        return room.x1 - r.x1, room.x1 - r.x0, room.y1 - r.y1, room.y1 - r.y0
    return room.y1 - r.y1, room.y1 - r.y0, r.x0 - room.x0, r.x1 - room.x0


def side_point(room: Rect, side: Side, t: int) -> tuple[int, int]:
    """Точка на грани стороны в t от её начала."""
    if side == "N":
        return room.x0 + t, room.y0
    if side == "E":
        return room.x1, room.y0 + t
    if side == "S":
        return room.x1 - t, room.y1
    return room.x0, room.y1 - t
