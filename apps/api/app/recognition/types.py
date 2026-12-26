"""Примитивы векторного PDF для распознавания (SPEC 6.3). Координаты в пунктах видимого листа:
начало слева сверху, поворот страницы уже применён."""

from dataclasses import dataclass, field

Pt = tuple[float, float]
Rgb = tuple[float, float, float]


@dataclass(frozen=True)
class Seg:
    a: Pt
    b: Pt
    width: float
    color: Rgb | None


@dataclass(frozen=True)
class Poly:
    points: list[Pt]
    fill: Rgb
    hatch: bool = False


@dataclass(frozen=True)
class Arc:
    center: Pt
    radius: float
    start_deg: float  # углы в видимых координатах, ось y вниз
    end_deg: float
    fitted: bool = False  # окружность подобрана по пикселям растра: центр гуляет на px


@dataclass(frozen=True)
class Text:
    text: str
    bbox: tuple[float, float, float, float]
    angle: int  # 0 горизонтально, 90/270 вертикально


@dataclass(frozen=True)
class Mark:
    """Пятно проёма от модели сегментации (растр). `kind`: "window", "door" (с полотном),
    "arch" (без полотна) или "hole": модель до круга 3 дверь и арку не различала."""

    kind: str
    box: tuple[float, float, float, float]  # x0, y0, x1, y1


@dataclass
class Prims:
    segs: list[Seg] = field(default_factory=list)
    polys: list[Poly] = field(default_factory=list)
    arcs: list[Arc] = field(default_factory=list)
    texts: list[Text] = field(default_factory=list)
    marks: list[Mark] = field(default_factory=list)
    page_w: float = 0
    page_h: float = 0
