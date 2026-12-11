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


Item = Line | Poly | Circle | Text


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
            elif isinstance(it, Circle):
                xs += [it.center[0] - it.r, it.center[0] + it.r]
                ys += [it.center[1] - it.r, it.center[1] + it.r]
            elif isinstance(it, Text):
                xs.append(it.at[0])
                ys.append(it.at[1])
        if not xs:
            return None
        return (min(xs), min(ys), max(xs), max(ys))
