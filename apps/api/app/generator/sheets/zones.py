"""Лист 5: планировочное решение, зоны по помещениям (SPEC 14, D-033)."""

import pymupdf

from app.domain.apartment.model import ApartmentModel
from app.generator.context import Context
from app.generator.drawing.layout import overlaps
from app.generator.drawing.pdf import place
from app.generator.drawing.primitives import Drawing, Poly
from app.generator.drawing.sheet import SheetMeta, new_sheet
from app.generator.drawing.style import PT_PER_MM
from app.generator.drawing.text import fit_text
from app.generator.plan.draw import base_drawing, room_labels, room_number
from app.generator.sheets.furniture import side_text
from app.generator.zoning import HABITABLE

TITLE = "Планировочное решение (зоны)"
ZONE_NAMES = {
    "sleep": "Зона сна",
    "living": "Гостиная зона",
    "dining": "Обеденная зона",
    "work": "Рабочее место",
    "kids_play": "Игровая зона",
    "storage": "Хранение",
    "kitchen_work": "Рабочая зона кухни",
    "entry": "Прихожая",
    "bath": "Санузел",
    "laundry": "Постирочная",
}


def zones_drawing(ctx: Context, scale: int) -> tuple[Drawing, list]:
    d = Drawing()
    # крупные зоны снизу, мелкие поверх
    for z in sorted(ctx.design.zones, key=lambda z: -_area(z.polygon)):
        d.add(Poly([(p.x, p.y) for p in z.polygon], f"zone_{z.kind}"))
    d.add(*base_drawing(ctx.model, scale).items)
    items, texts = room_labels(renamed(ctx), scale, [])
    d.add(*items, *texts)
    return d, texts


def functions(ctx: Context) -> dict[str, list[str]]:
    """Функции помещения по зонированию (первая главная), из подписей зон."""
    out: dict[str, list[str]] = {}
    for z in ctx.design.zones:
        if z.why and z.room_id not in out:
            out[z.room_id] = z.why.split(", ")
    return out


def renamed(ctx: Context) -> ApartmentModel:
    """Модель с названиями помещений по новой функции (гостиная стала детской и т. п.)."""
    fns = functions(ctx)
    rooms = [
        r.model_copy(update={"name": fns[r.id][0].capitalize()})
        if r.id in fns and r.type in HABITABLE
        else r
        for r in ctx.model.rooms
    ]
    return ctx.model.model_copy(update={"rooms": rooms})


def _area(poly: list) -> int:
    xs, ys = [p.x for p in poly], [p.y for p in poly]
    return (max(xs) - min(xs)) * (max(ys) - min(ys))


def _swatch(kind: str) -> Drawing:
    return Drawing([Poly([(0, 5), (100, 5), (100, 45), (0, 45)], f"zone_{kind}")])


def render(doc: pymupdf.Document, ctx: Context, meta: SheetMeta) -> list[str]:
    page, lay = new_sheet(doc, meta)
    scale = meta.scale or 50
    drawing, texts = zones_drawing(ctx, scale)
    soft = [
        f"Лист 5: подписи «{a.text}» и «{b.text}» налезают друг на друга"
        for a, b in overlaps(texts, scale)
    ]
    place(page, drawing, lay.field, scale)

    mm = PT_PER_MM
    side = lay.side
    x0, w = side.x0 + 3 * mm, side.width - 6 * mm
    y = side.y0 + 3 * mm
    fit_text(page, pymupdf.Rect(x0, y, x0 + w, y + 7 * mm), "Условные обозначения", 9.5, bold=True)
    y += 8 * mm
    present = {z.kind for z in ctx.design.zones}
    for kind, label in ZONE_NAMES.items():
        if kind not in present:
            continue
        place(page, _swatch(kind), pymupdf.Rect(x0, y, x0 + 12 * mm, y + 6 * mm), 10)
        fit_text(page, pymupdf.Rect(x0 + 14 * mm, y + 0.5 * mm, x0 + w, y + 6 * mm), label, 7.5)
        y += 6.5 * mm
    y += 4 * mm
    lines = [
        "1. Границы зон условные, по расстановке мебели на листе 6.",
        "2. Назначение помещений:",
    ]
    fns = functions(ctx)
    for r in ctx.model.rooms:
        if r.id in fns:
            lines.append(f"   {room_number(ctx.model, r)} {r.name}: {', '.join(fns[r.id])}")
    side_text(page, x0, y, w, side.y1 - 2 * mm, "Примечание", lines)
    return soft
