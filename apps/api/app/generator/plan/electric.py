"""Условные знаки электрики на плане (листы 17-19; скилл gaudi-drawing, docs/EXAMPLES.md).

Размеры знаков заданы в мм на бумаге и умножаются на масштаб: на плане 1:50 розетка всегда
около 3 мм, как бы ни был велик план. Настенные знаки стоят на грани стены и смотрят в помещение.
"""

from dataclasses import dataclass, replace
from math import cos, pi, sin

from app.domain.apartment.model import ApartmentModel
from app.generator.analyze import RoomPlan
from app.generator.design import Furniture, Light, Socket, Switch
from app.generator.drawing.primitives import Circle, Item, Line, Poly, Text
from app.generator.geom import Rect, Side, side_length, side_point
from app.generator.plan.furniture import symbol
from app.generator.walls import from_wall

INWARD: dict[Side, tuple[int, int]] = {"N": (0, 1), "E": (-1, 0), "S": (0, -1), "W": (1, 0)}
ALONG: dict[Side, tuple[int, int]] = {"N": (1, 0), "E": (0, 1), "S": (-1, 0), "W": (0, -1)}
LABEL = 1.8  # высота подписей у знаков, мм на бумаге
OUTPUT_NAMES = {
    "ac": "конд.",
    "hood": "вытяжка",
    "mirror": "зеркало",
    "router": "роутер",
    "thermostat": "т/рег.",
}


@dataclass(frozen=True)
class Mount:
    """Точка на грани стены: где она, куда смотрит помещение, вдоль чего идёт стена."""

    side: Side
    t: int
    at: tuple[int, int]
    n: tuple[int, int]
    u: tuple[int, int]


def mount(m: ApartmentModel, plan: RoomPlan, wall_id: str, offset: int) -> Mount | None:
    got = from_wall(m, plan, wall_id, offset)
    if got is None:
        return None
    side, t = got
    return Mount(side, t, side_point(plan.rect, side, t), INWARD[side], ALONG[side])


def _p(o: tuple[int, int], *vs: tuple[tuple[float, float], float]) -> tuple[int, int]:
    x, y = float(o[0]), float(o[1])
    for (vx, vy), k in vs:
        x += vx * k
        y += vy * k
    return round(x), round(y)


def _arc(c: tuple[int, int], r: float, a0: float, a1: float, n: int = 10) -> list[tuple[int, int]]:
    return [
        (
            round(c[0] + r * cos(a0 + (a1 - a0) * i / n)),
            round(c[1] + r * sin(a0 + (a1 - a0) * i / n)),
        )
        for i in range(n + 1)
    ]


def underlay(furniture: list[Furniture]) -> list[Item]:
    """Мебель серой тонкой линией: подложка для листов электрики."""
    out: list[Item] = []
    for f in furniture:
        for it in symbol(f):
            out.append(replace(it, style="underlay") if not isinstance(it, Text) else it)
    return out


def socket_items(s: Socket, mt: Mount, scale: int) -> list[Item]:
    """Розетка: полукруг на стене (IP44 залит), вывод: квадрат с крестом, слаботочка пунктиром."""
    k = scale
    if s.purpose in OUTPUT_NAMES and s.purpose != "router":
        a = 1.3 * k
        c = _p(mt.at, (mt.n, a))
        pts = [
            _p(c, (mt.u, sx * a), (mt.n, sy * a)) for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))
        ]
        return [
            Poly(pts, "el_output"),
            Line(pts[0], pts[2], "el_output"),
            Line(pts[1], pts[3], "el_output"),
        ]
    r = 1.6 * k
    ang = _angle(mt.n)
    style = "el_socket_wet" if s.ip == "IP44" else "el_socket"
    if s.purpose in ("lan", "tv_antenna"):
        style = "el_low"
    pts = _arc(mt.at, r, ang - pi / 2, ang + pi / 2)
    out: list[Item] = [Poly(pts, style)]
    tip = _p(mt.at, (mt.n, r))
    out.append(Line(tip, _p(tip, (mt.n, 0.9 * k)), "el_socket"))
    return out


def socket_label(s: Socket) -> str:
    head = OUTPUT_NAMES.get(s.purpose) or {"lan": "LAN", "tv_antenna": "TV"}.get(s.purpose, "")
    count = f"{s.count}×" if s.count > 1 else ""
    return f"{head} {count}h{s.h}".strip()


def label_spots(mt: Mount, text: str, scale: int, depth: float = 4.0) -> list[Text]:
    """Варианты места подписи: перед знаком в помещении, левее и правее вдоль стены."""
    k = scale
    w = len(text) * LABEL * 0.5 * k
    out = []
    for along, d in (
        (0.0, depth),
        (-(w / 2 + 2.5 * k), 2.0),
        (w / 2 + 2.5 * k, 2.0),
        (0.0, depth + 3),
        (0.0, depth + 6),
        (-(w / 2 + 2.5 * k), 5.0),
        (w / 2 + 2.5 * k, 5.0),
        (-(w / 2 + 2.5 * k), 8.0),
        (w / 2 + 2.5 * k, 8.0),
        (0.0, depth + 9),
        (0.0, depth + 12),
    ):
        x, y = _p(mt.at, (mt.n, d * k), (mt.u, along))
        out.append(Text((x, round(y + LABEL * 0.35 * k)), text, LABEL, anchor="middle", halo=True))
    return out


def switch_items(sw: Switch, mt: Mount, scale: int) -> list[Item]:
    """Выключатель: кружок у стены, клавиши черточками, проходной с черточками в обе стороны."""
    k = scale
    r = 1.0 * k
    c = _p(mt.at, (mt.n, r + 0.3 * k))
    style = "el_switch_master" if sw.kind == "master" else "el_switch"
    out: list[Item] = [Circle(c, round(r), style)]
    diag = ((mt.n[0] + mt.u[0]) * 0.7071, (mt.n[1] + mt.u[1]) * 0.7071)
    back = (-diag[0], -diag[1])
    for i in range(sw.keys):
        shift = (i - (sw.keys - 1) / 2) * 0.6 * k
        a = _p(c, (diag, r), (mt.u, shift))
        out.append(Line(a, _p(a, (diag, 1.8 * k)), "el_switch"))
        if sw.kind in ("pass", "cross"):
            b = _p(c, (back, r), (mt.u, shift))
            out.append(Line(b, _p(b, (back, 1.8 * k)), "el_switch"))
    return out


def switch_point(mt: Mount, scale: int) -> tuple[int, int]:
    return _p(mt.at, (mt.n, 1.3 * scale))


def _angle(v: tuple[float, float]) -> float:
    from math import atan2

    return atan2(v[1], v[0])


def _nearest_side(rect: Rect, p: tuple[int, int]) -> Side:
    x, y = p
    d: dict[Side, int] = {"N": y - rect.y0, "S": rect.y1 - y, "W": x - rect.x0, "E": rect.x1 - x}
    return min(d.items(), key=lambda kv: kv[1])[0]


def light_items(x: Light, rect: Rect, scale: int) -> list[Item]:
    k = scale
    c = (x.position.x, x.position.y)
    if x.kind == "ceiling":
        r = 2.8 * k
        d = r * 0.7071
        return [
            Circle(c, round(r), "el_light"),
            Line(_p(c, ((1, 1), -d)), _p(c, ((1, 1), d)), "el_light"),
            Line(_p(c, ((1, -1), -d)), _p(c, ((1, -1), d)), "el_light"),
        ]
    if x.kind == "spot":
        return [Circle(c, round(1.2 * k), "el_light"), Circle(c, round(0.35 * k), "el_light_fill")]
    if x.kind == "pendant":
        return [Circle(c, round(2.4 * k), "el_light"), Circle(c, round(0.9 * k), "el_light_fill")]
    if x.kind == "floor":
        return [Circle(c, round(1.8 * k), "el_light"), Circle(c, round(0.7 * k), "el_light")]
    if x.kind == "track":
        horiz = rect.w >= rect.h
        half = max(min((rect.w if horiz else rect.h) - 1000, 2000), 600) // 2
        v = (1, 0) if horiz else (0, 1)
        a, b = _p(c, (v, -half)), _p(c, (v, half))
        return [
            Line(a, b, "el_track"),
            Circle(a, round(0.6 * k), "el_light"),
            Circle(b, round(0.6 * k), "el_light"),
        ]
    side = _nearest_side(rect, c)
    u, n = ALONG[side], INWARD[side]
    if x.kind == "led_strip":
        length = min(1200, side_length(rect, side) - 400)
        base = _p(c, (n, -300 + 0.8 * k))
        return [Line(_p(base, (u, -length / 2)), _p(base, (u, length / 2)), "el_led")]
    # настенный: полукруг у стены
    wall = _p(c, (n, -50))
    r = 1.5 * k
    pts = _arc(wall, r, _angle(n) - pi / 2, _angle(n) + pi / 2)
    return [Poly(pts, "el_light_fill")]


def link(a: tuple[int, int], b: tuple[int, int], style: str, bend: float = 0.18) -> Poly:
    """Дуга группы включения от выключателя к светильнику (квадратичная кривая)."""
    mx, my = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
    dx, dy = b[0] - a[0], b[1] - a[1]
    cx, cy = mx - dy * bend, my + dx * bend
    pts = []
    for i in range(17):
        t = i / 16
        x = (1 - t) ** 2 * a[0] + 2 * (1 - t) * t * cx + t * t * b[0]
        y = (1 - t) ** 2 * a[1] + 2 * (1 - t) * t * cy + t * t * b[1]
        pts.append((round(x), round(y)))
    return Poly(pts, style, closed=False)
