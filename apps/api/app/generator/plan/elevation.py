"""Чертёж развёртки стены (листы 23-28; docs/EXAMPLES.md, Пример C л.18).

Вид из elevations.View в мм модели: x вдоль стены, Y вниз (Y = −высота от пола), пол на Y = 0.
Знаки в мм бумаги × масштаб, как на планах.
"""

from itertools import pairwise

from shapely.geometry import box
from shapely.ops import polylabel, unary_union

from app.generator.drawing.primitives import Circle, Drawing, Item, Line, Poly, Text
from app.generator.elevations import Box, View
from app.generator.sheets.furniture_dims import _dim

MARK_STYLE = {
    "socket": "el_socket",
    "switch": "el_switch",
    "cold": "pl_cold",
    "hot": "pl_hot",
    "sewer": "pl_sewer",
    "light": "el_light_fill",
}
MARK_R = {"socket": 1.2, "switch": 0.9, "cold": 0.8, "hot": 0.8, "sewer": 1.1, "light": 1.2}
LABEL = 1.8


def code_style(code: str, line: bool = False) -> str:
    n = int(code.split("-")[-1]) - 1 if code.startswith("ОТ-") else 0
    return f"fin_line_{n % 6}" if line else f"fin_{n % 6}"


def _rect(b: Box, style: str) -> Poly:
    return Poly([(b.x0, -b.y0), (b.x1, -b.y0), (b.x1, -b.y1), (b.x0, -b.y1)], style)


def drawing(
    v: View, scale: int, title: str
) -> tuple[Drawing, list[Text], list[list[Text]], list[Item]]:
    """Чертёж стены. Возвращает чертёж, поставленные подписи (заголовок, размеры), варианты мест
    для подписей знаков и зон (их расставляет лист, чтобы не налезали) и сами знаки."""
    k = scale
    L, H = v.length, v.height
    d = Drawing()
    for z in sorted(v.zones, key=lambda z: z.kind == "main", reverse=True):
        d.add(_rect(z, code_style(z.label)))
    for f in v.furniture:
        d.add(_rect(f, "elev_furniture"))
    for o in v.openings:
        d.add(_rect(o, "elev_opening"))
        if o.kind in ("door", "balcony_door"):  # линии открывания: от углов к середине
            mid = (o.x1, -(o.y0 + o.y1) // 2)
            d.add(Line((o.x0, -o.y0), mid, "thin"), Line((o.x0, -o.y1), mid, "thin"))
        if o.kind == "window":
            d.add(
                Line((o.x0, -o.y0), (o.x1, -o.y1), "thin"),
                Line((o.x0, -o.y1), (o.x1, -o.y0), "thin"),
            )
    d.add(Poly([(0, 0), (L, 0), (L, -H), (0, -H)], "elev_wall"))
    marks: list[Item] = []
    cands: list[list[Text]] = []
    for mk in v.marks:
        r = round(MARK_R[mk.kind] * k)
        c = (mk.x, -mk.h)
        if mk.kind == "switch":
            x, y = c
            marks.append(
                Poly([(x - r, y - r), (x + r, y - r), (x + r, y + r), (x - r, y + r)], "el_switch")
            )
        else:
            marks.append(Circle(c, r, MARK_STYLE[mk.kind]))
        text = f"{mk.label}h{mk.h}"
        cands.append(_around(c, text, r, k))
    d.add(*marks)
    texts: list[Text] = [
        Text((0, round(-H - 4 * k)), title, 3.0, bold=True),
        Text((L, round(-H - 4 * k)), f"М 1:{scale}", 2.5, anchor="end"),
    ]
    # размерная цепочка привязок по низу и общая длина, высота слева
    xs = sorted({0, L, *(mk.x for mk in v.marks if 0 < mk.x < L)})
    xs = _thin(xs, round(6 * k))
    row = round(4 * k)
    for a, b in pairwise(xs if len(xs) > 2 else []):  # без знаков цепочка повторила бы общий размер
        its, ts = _dim((a, row), (b, row), scale)
        d.add(*its)
        texts.append(max(ts, key=lambda t: t.at[1]))  # подпись под линией
    its, ts = _dim((0, round(9 * k)), (L, round(9 * k)), scale)
    d.add(*its)
    texts.append(max(ts, key=lambda t: t.at[1]))
    its, ts = _dim((round(-4 * k), 0), (round(-4 * k), -H), scale)
    d.add(*its)
    texts.append(min(ts, key=lambda t: t.at[0]))
    covers = [box(b.x0, b.y0, b.x1, b.y1) for b in (*v.furniture, *v.openings)]
    for z in v.zones:
        if z.area < 0.2:
            continue
        label = f"{z.label}  {z.area:.2f} м²".replace(".", ",")
        above = [
            box(o.x0, o.y0, o.x1, o.y1) for o in v.zones if z.kind == "main" and o.kind != "main"
        ]
        free = box(z.x0, z.y0, z.x1, z.y1).difference(unary_union(covers + above))
        pieces = sorted(getattr(free, "geoms", [free]), key=lambda g: -g.area)
        spots = [
            polylabel(g, tolerance=20)
            for g in pieces[:2]
            if g.area > 0 and g.geom_type == "Polygon"
        ]
        if not spots:
            continue
        tries = [
            Text((round(p.x), round(-p.y + (0.7 + dy) * k)), label, 2.0, anchor="middle", bold=True)
            for p in spots
            for dy in (0, -6, 6, -12, 12)
            if z.y0 + 3 * k < p.y - dy * k < z.y1 - 3 * k
        ]
        cands.append(
            tries
            or [
                Text(
                    (round(spots[0].x), round(-spots[0].y)), label, 2.0, anchor="middle", bold=True
                )
            ]
        )
    return d, texts, cands, marks


def _around(c: tuple[int, int], text: str, r: int, k: int) -> list[Text]:
    x, y = c
    h = round(LABEL * 0.35 * k)
    gap = r + round(1.0 * k)
    return [
        Text((x + gap, y + h), text, LABEL),
        Text((x - gap, y + h), text, LABEL, anchor="end"),
        Text((x, y - gap), text, LABEL, anchor="middle"),
        Text((x, y + gap + 2 * h), text, LABEL, anchor="middle"),
        Text((x + gap, y - gap), text, LABEL),
        Text((x - gap, y - gap), text, LABEL, anchor="end"),
    ]


def _thin(xs: list[int], min_gap: int) -> list[int]:
    """Точки цепочки ближе min_gap друг к другу сливаются (размер не поместится)."""
    out = [xs[0]]
    for x in xs[1:-1]:
        if x - out[-1] >= min_gap:
            out.append(x)
    if xs[-1] - out[-1] < min_gap and len(out) > 1:
        out.pop()
    out.append(xs[-1])
    return out
