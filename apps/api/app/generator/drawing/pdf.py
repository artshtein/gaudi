"""Вывод чертежа на страницу PDF в заданном масштабе (1:scale), по центру области."""

from functools import lru_cache
from math import cos, radians, sin
from typing import Any

import pymupdf

from app.generator.drawing.primitives import Circle, Drawing, Line, Path, Poly, Text
from app.generator.drawing.style import PT_PER_MM, Style, font_path, rgb, style

SCALES = (50, 75, 100)
HALO = 0.25  # поле белой подложки вокруг подписи, мм на бумаге
FONTS = {False: ("gn", "narrow"), True: ("gnb", "narrow_bold")}


def pick_scale(
    bbox_mm: tuple[int, int], field_mm: tuple[float, float], scales: tuple[int, ...] = SCALES
) -> int:
    """Крупнейший масштаб из ряда, в котором план помещается в поле листа."""
    w, h = bbox_mm
    for s in scales:
        if w / s <= field_mm[0] and h / s <= field_mm[1]:
            return s
    return scales[-1]


def ensure_fonts(page: pymupdf.Page) -> None:
    for name, kind in FONTS.values():
        page.insert_font(fontname=name, fontfile=str(font_path(kind)))


def _stroke_kwargs(st: Style) -> dict:
    return {
        "color": rgb(st.stroke) if st.stroke else None,
        "fill": rgb(st.fill) if st.fill else None,
        "width": st.width * PT_PER_MM,
        "dashes": "[" + " ".join(f"{d * PT_PER_MM:.2f}" for d in st.dash) + "] 0"
        if st.dash
        else None,
    }


@lru_cache
def _font(bold: bool) -> pymupdf.Font:
    return pymupdf.Font(fontfile=str(font_path(FONTS[bold][1])))


@lru_cache(maxsize=4096)
def text_width_pt(text: str, size_pt: float, bold: bool = False) -> float:
    return float(_font(bold).text_length(text, size_pt))


def place(page: pymupdf.Page, d: Drawing, area: pymupdf.Rect, scale: int) -> None:
    box = d.bbox()
    if box is None:
        return
    ensure_fonts(page)
    k = PT_PER_MM / scale  # мм модели → pt
    w, h = (box[2] - box[0]) * k, (box[3] - box[1]) * k
    ox = area.x0 + (area.width - w) / 2 - box[0] * k
    oy = area.y0 + (area.height - h) / 2 - box[1] * k

    def pt(p: tuple[int, int]) -> pymupdf.Point:
        return pymupdf.Point(ox + p[0] * k, oy + p[1] * k)

    shape = page.new_shape()
    for it in d.items:
        if isinstance(it, Text):
            continue
        st = style(it.style)
        if isinstance(it, Line):
            shape.draw_line(pt(it.a), pt(it.b))
        elif isinstance(it, Poly):
            shape.draw_polyline(
                [pt(p) for p in it.points] + ([pt(it.points[0])] if it.closed else [])
            )
        elif isinstance(it, Path):
            for ring in it.rings:
                shape.draw_polyline([pt(p) for p in ring] + [pt(ring[0])])
        elif isinstance(it, Circle):
            shape.draw_circle(pt(it.center), it.r * k)
        kw = _stroke_kwargs(st)
        shape.finish(
            color=kw["color"],
            fill=kw["fill"],
            width=kw["width"],
            dashes=kw["dashes"],
            closePath=False,
            even_odd=isinstance(it, Path),
        )
    # белые подложки одним слоем до всех букв: подложка не закрывает соседнюю подпись
    for it in d.items:
        if isinstance(it, Text) and it.halo:
            from app.generator.drawing.layout import text_box  # layout меряет текст этим модулем

            ring = list(
                text_box(it, scale).buffer(HALO * scale, join_style="mitre").exterior.coords
            )
            shape.draw_polyline([pt((round(x), round(y))) for x, y in ring])
            shape.finish(color=None, fill=(1, 1, 1), width=0, closePath=False)
    shape.commit()

    for it in d.items:
        if isinstance(it, Text):
            size = it.size_mm * PT_PER_MM
            p = pt(it.at)
            tw = text_width_pt(it.text, size, it.bold)
            shift = {"start": 0.0, "middle": -tw / 2, "end": -tw}[it.anchor]
            a = radians(it.angle)
            # направление строки на листе (ось Y вниз): угол против часовой
            ux, uy = cos(a), -sin(a)
            start = pymupdf.Point(p.x + ux * shift, p.y + uy * shift)
            st = style(it.style)
            tkw: dict[str, Any] = {}
            if it.angle % 90 == 0:
                tkw["rotate"] = int(it.angle) % 360
            else:
                tkw["morph"] = (start, pymupdf.Matrix(it.angle))
            page.insert_text(
                start,
                it.text,
                fontsize=size,
                fontname=FONTS[it.bold][0],
                color=rgb(st.fill or "#000000"),
                **tkw,
            )
