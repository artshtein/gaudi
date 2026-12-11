"""Лист 1: титульный. Без имени и адреса клиента."""

import pymupdf

from app.generator.context import Context
from app.generator.design import GENERATOR_VERSION
from app.generator.drawing.sheet import SheetMeta, new_sheet
from app.generator.drawing.style import PT_PER_MM, rgb, style
from app.generator.drawing.text import fit_text

TITLE = "Титульный лист"


def render(doc: pymupdf.Document, ctx: Context, meta: SheetMeta) -> None:
    page, lay = new_sheet(doc, meta)
    f = lay.field
    mm = PT_PER_MM
    x, y = f.x0 + 15 * mm, f.y0 + 25 * mm
    fit_text(page, pymupdf.Rect(x, y, f.x1 - 10 * mm, y + 18 * mm), "Дизайн-проект", 30, bold=True)
    y += 20 * mm
    sub = f"{ctx.flat_label}, {ctx.area_m2:.2f} м²".replace(".", ",")
    fit_text(page, pymupdf.Rect(x, y, f.x1 - 10 * mm, y + 10 * mm), sub, 16)
    y += 14 * mm
    name = ctx.concept.get("name", "")
    fit_text(page, pymupdf.Rect(x, y, f.x1 - 10 * mm, y + 9 * mm), f"Концепция «{name}»", 13)
    y += 14 * mm

    # палитра концепции: плашки с названием и кодом
    thin = style("frame_thin")
    sw, gap = 36 * mm, 4 * mm
    for i, c in enumerate(ctx.concept.get("palette", [])[:6]):
        r = pymupdf.Rect(x + i * (sw + gap), y, x + i * (sw + gap) + sw, y + 24 * mm)
        page.draw_rect(r, color=rgb(thin.stroke or "#000000"), fill=rgb(c["hex"]), width=0.3)
        cap = pymupdf.Rect(r.x0 - 1.2 * mm, r.y1, r.x1, r.y1 + 12 * mm)
        fit_text(page, cap, f"{c.get('name', '')}\n{c.get('code') or c['hex']}", 7)
    y += 45 * mm

    lines = [
        f"Высота потолков {ctx.model.meta.ceiling_height} мм от чернового пола.",
        f"Номер проекта {ctx.code}, дата {ctx.date}.",
        f"Подготовлено сервисом gAudI, генератор {GENERATOR_VERSION}. Перед ремонтом проект "
        "проверяет дизайнер команды.",
    ]
    fit_text(page, pymupdf.Rect(x, y, f.x1 - 10 * mm, y + 30 * mm), "\n".join(lines), 9)
