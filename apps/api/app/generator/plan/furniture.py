"""Условные изображения мебели и оборудования на плане (листы 6, 7; скилл gaudi-drawing).

Каждый знак рисуется в системе предмета: x вдоль стены (0…w), y от спинки к фасаду (0…d),
и переводится в план по повороту (D-019). Толщина линий: стиль furniture (0,25 мм).
"""

from math import cos, pi, sin

from app.generator.checks import footprint
from app.generator.design import Furniture
from app.generator.drawing.primitives import Circle, Item, Line, Poly

S = "furniture"
T = "thin"
KITCHEN_FILL = ("f", "g", "h", "ca", "cb", "base", "corner")


class Local:
    """Перевод точек из системы предмета в координаты плана."""

    def __init__(self, f: Furniture) -> None:
        self.f = f
        self.r = footprint(f)
        self.w, self.d = f.size.w, f.size.d

    def p(self, x: float, y: float) -> tuple[int, int]:
        r, rot = self.r, self.f.rotation
        if rot == 0:
            return round(r.x0 + x), round(r.y0 + y)
        if rot == 90:
            return round(r.x1 - y), round(r.y0 + x)
        if rot == 180:
            return round(r.x1 - x), round(r.y1 - y)
        return round(r.x0 + y), round(r.y1 - x)

    def rect(self, x0: float, y0: float, x1: float, y1: float, style: str = S) -> Poly:
        return Poly([self.p(x0, y0), self.p(x1, y0), self.p(x1, y1), self.p(x0, y1)], style)

    def line(self, x0: float, y0: float, x1: float, y1: float, style: str = T) -> Line:
        return Line(self.p(x0, y0), self.p(x1, y1), style)

    def ellipse(self, cx: float, cy: float, rx: float, ry: float, style: str = T) -> Poly:
        pts = [
            self.p(cx + rx * cos(2 * pi * i / 24), cy + ry * sin(2 * pi * i / 24))
            for i in range(24)
        ]
        return Poly(pts, style)

    def circle(self, cx: float, cy: float, r: float, style: str = T) -> Circle:
        return Circle(self.p(cx, cy), round(r), style)


def _bed(q: Local, pillows: int) -> list[Item]:
    w, d = q.w, q.d
    out: list[Item] = [q.rect(0, 0, w, d)]
    pad = 80
    pw = (w - pad * (pillows + 1)) / pillows
    for i in range(pillows):
        x = pad + i * (pw + pad)
        out.append(q.rect(x, 60, x + pw, 360, T))
    fold = d * 0.3
    out += [q.line(0, fold, w, fold), q.line(w * 0.65, fold, w, fold + w * 0.2)]
    return out


def _sofa(q: Local) -> list[Item]:
    w, d = q.w, q.d
    arm, back = min(180, w / 8), min(220, d / 4)
    out: list[Item] = [q.rect(0, 0, w, d), q.line(arm, back, w - arm, back)]
    out += [q.line(arm, back, arm, d), q.line(w - arm, back, w - arm, d)]
    seats = max(2, round((w - 2 * arm) / 700))
    step = (w - 2 * arm) / seats
    for i in range(1, seats):
        out.append(q.line(arm + i * step, back, arm + i * step, d))
    return out


def _wardrobe(q: Local, sliding: bool) -> list[Item]:
    w, d = q.w, q.d
    out: list[Item] = [q.rect(0, 0, w, d), q.line(0, 0, w, d)]
    if sliding:
        out += [q.line(0, d - 60, w * 0.55, d - 60), q.line(w * 0.45, d - 120, w, d - 120)]
    return out


def _chairs(q: Local, n: int) -> list[Item]:
    """Стулья перед фасадом стола."""
    w, d = q.w, q.d
    cw = 420
    step = w / n
    return [
        q.rect(step * (i + 0.5) - cw / 2, d + 60, step * (i + 0.5) + cw / 2, d + 60 + cw, T)
        for i in range(n)
    ]


def _toilet(q: Local) -> list[Item]:
    w, d = q.w, q.d
    tank = min(180, d / 3)
    return [
        q.rect(0, 0, w, tank),
        q.ellipse(w / 2, tank + (d - tank) / 2, w * 0.42, (d - tank) / 2, S),
    ]


def _shower(q: Local) -> list[Item]:
    w, d = q.w, q.d
    return [q.rect(0, 0, w, d), q.line(0, 0, w, d), q.line(w, 0, 0, d), q.circle(w - 120, 120, 35)]


def _kitchen(q: Local, module: str) -> list[Item]:
    w, d = q.w, q.d
    out: list[Item] = [q.rect(0, 0, w, d)]
    if module == "sink":
        out += [q.rect(70, 80, w - 70, d - 120, T), q.circle(w / 2, d * 0.45, 30)]
    elif module == "hob":
        for cx in (w * 0.3, w * 0.7):
            for cy in (d * 0.3, d * 0.68):
                out.append(q.circle(cx, cy, min(w, d) * 0.14))
    elif module == "fridge":
        out += [q.line(0, 0, w, d), q.line(w, 0, 0, d)]
    elif module in ("washer", "dishwasher"):
        out.append(q.circle(w / 2, d / 2, min(w, d) * 0.32))
    return out


def symbol(f: Furniture) -> list[Item]:
    """Знак предмета на плане."""
    q = Local(f)
    w, d, t = q.w, q.d, f.type
    if t == "bed_double":
        return _bed(q, 2)
    if t in ("bed_single", "kids_bed", "cot"):
        return _bed(q, 1)
    if t == "bunk_bed":
        return [*_bed(q, 1), q.line(0, 0, w, d), q.line(w, 0, 0, d)]
    if t in ("sofa_2", "sofa_3", "sofa_bed"):
        return _sofa(q)
    if t in ("wardrobe", "wardrobe_sliding"):
        return _wardrobe(q, t == "wardrobe_sliding")
    if t == "tv_unit":
        return [q.rect(0, 0, w, d), q.rect(w * 0.15, 20, w * 0.85, 70, T)]
    if t in ("desk", "kids_desk"):
        return [q.rect(0, 0, w, d), *_chairs(q, 1)]
    if t.startswith("dining_"):
        return [q.rect(0, 0, w, d), *_chairs(q, max(1, round(w / 600)))]
    if t == "bath":
        return [q.rect(0, 0, w, d), q.rect(80, 80, w - 80, d - 80, T), q.circle(w - 220, d / 2, 35)]
    if t in ("shower", "shower_small"):
        return _shower(q)
    if t.startswith("toilet"):
        return _toilet(q)
    if t == "bath_sink":
        return [q.rect(0, 0, w, d), q.ellipse(w / 2, d * 0.55, w * 0.35, d * 0.3)]
    if t == "washer":
        return [q.rect(0, 0, w, d), q.circle(w / 2, d / 2, min(w, d) * 0.32)]
    if t == "rack":
        return [q.rect(0, 0, w, d), *[q.line(0, y, w, y) for y in (d / 3, 2 * d / 3)]]
    if t == "hallway_bench":
        return [q.rect(0, 0, w, d), q.line(0, d * 0.5, w, d * 0.5)]
    if t.startswith("kitchen_"):
        return _kitchen(q, t.removeprefix("kitchen_"))
    return [q.rect(0, 0, w, d)]
