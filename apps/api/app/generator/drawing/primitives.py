"""Примитивы чертежа. Координаты в мм модели (целые), ось Y вниз. Толщины и высота текста
задаются в мм на бумаге и от масштаба не зависят."""

from dataclasses import dataclass, field
from typing import Literal

P = tuple[int, int]
Anchor = Literal["start", "middle", "end"]


@dataclass(frozen=True)
class Line:
    a: P
    b: P
    style: str = "thin"


@dataclass(frozen=True)
class Poly:
    points: list[P]
    style: str = "thin"
    closed: bool = True


@dataclass(frozen=True)
class Path:
    """Несколько замкнутых контуров одной фигурой, заливка even-odd (стена с проёмами и дырами)."""

    rings: list[list[P]]
    style: str = "thin"


@dataclass(frozen=True)
class Circle:
    center: P
    r: int
    style: str = "thin"


@dataclass(frozen=True)
class Text:
    at: P
    text: str
    size_mm: float = 2.5
    style: str = "text"
    anchor: Anchor = "start"
    bold: bool = False
    angle: float = 0  # градусы против часовой стрелки на листе; 90 = текст снизу вверх
    halo: bool = False  # белая подложка: линии под подписью прерываются, число читается


Item = Line | Poly | Path | Circle | Text


@dataclass
class Drawing:
    items: list[Item] = field(default_factory=list)

    def add(self, *items: Item) -> "Drawing":
        self.items.extend(items)
        return self

    def bbox(self) -> tuple[int, int, int, int] | None:
        """Габарит геометрии без учёта текста (текст масштабу не подчиняется)."""
        xs: list[int] = []
        ys: list[int] = []
        for it in self.items:
            if isinstance(it, Line):
                xs += [it.a[0], it.b[0]]
                ys += [it.a[1], it.b[1]]
            elif isinstance(it, Poly):
                xs += [p[0] for p in it.points]
                ys += [p[1] for p in it.points]
            elif isinstance(it, Path):
                xs += [p[0] for r in it.rings for p in r]
                ys += [p[1] for r in it.rings for p in r]
            elif isinstance(it, Circle):
                xs += [it.center[0] - it.r, it.center[0] + it.r]
                ys += [it.center[1] - it.r, it.center[1] + it.r]
            elif isinstance(it, Text):
                xs.append(it.at[0])
                ys.append(it.at[1])
        if not xs:
            return None
        return (min(xs), min(ys), max(xs), max(ys))


def arc_points(center: P, r: int, a0: float, a1: float, steps: int = 16) -> list[P]:
    """Точки дуги окружности от угла a0 до a1 (радианы, в координатах модели)."""
    from math import cos, sin

    return [
        (
            round(center[0] + r * cos(a0 + (a1 - a0) * i / steps)),
            round(center[1] + r * sin(a0 + (a1 - a0) * i / steps)),
        )
        for i in range(steps + 1)
    ]
