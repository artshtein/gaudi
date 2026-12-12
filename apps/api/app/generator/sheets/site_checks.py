"""Лист 31: что проверить по месту и почему так (план G6, задача 3).

Слева пункты по разделам из design.site_checks, справа «почему так» по помещениям из design.notes
листа 31. Тексты собирает texts.run.
"""

import pymupdf

from app.generator.context import Context
from app.generator.drawing.sheet import SheetMeta, new_sheet
from app.generator.drawing.style import PT_PER_MM
from app.generator.sheets.furniture import side_text
from app.generator.texts import SITE_SHEET

TITLE = "Что проверить по месту"
MM = PT_PER_MM


def _flow(
    page: pymupdf.Page,
    x0: float,
    y: float,
    x1: float,
    bottom: float,
    text: str,
    size: float,
    bold: bool = False,
) -> float | None:
    """Текст абзацем с переносами от y вниз; новый y или None, если не влез."""
    rect = pymupdf.Rect(x0, y, x1, bottom)
    rest = page.insert_textbox(rect, text, fontsize=size, fontname="gnb" if bold else "gn")
    if rest < 0:
        return None
    return y + rect.height - rest + 1.5 * MM


def render(doc: pymupdf.Document, ctx: Context, meta: SheetMeta) -> list[str]:
    page, lay = new_sheet(doc, meta)
    f = lay.field
    mid = f.x0 + f.width * 0.55
    soft: list[str] = []

    y: float | None = f.y0 + 4 * MM
    x0, x1 = f.x0 + 6 * MM, mid - 6 * MM
    sections: dict[str, list[str]] = {}
    for item in ctx.design.site_checks:
        sec, _, text = item.partition(": ")
        sections.setdefault(sec, []).append(text)
    n = 0
    for sec, items in sections.items():
        if y is None:
            break
        y = _flow(page, x0, y, x1, f.y1, sec, 10, bold=True)
        for text in items:
            n += 1
            if y is None:
                break
            y = _flow(page, x0, y, x1, f.y1, f"{n}. {text}", 8.5)
        y = y + 2 * MM if y is not None else None
    if y is None:
        soft.append("Лист 31: пункты «что проверить» не поместились")

    x0, x1 = mid + 2 * MM, f.x1 - 6 * MM
    y2 = _flow(page, x0, f.y0 + 4 * MM, x1, f.y1, "Почему так", 10, bold=True)
    for note in (nt for nt in ctx.design.notes if nt.sheet == SITE_SHEET):
        if y2 is None:
            break
        room, _, text = note.text.partition(": ")
        y2 = _flow(page, x0, y2, x1, f.y1, room, 8.5, bold=True)
        if y2 is not None:
            y2 = _flow(page, x0, y2 - 1 * MM, x1, f.y1, text, 8.5)
    if y2 is None:
        soft.append("Лист 31: пояснения «почему так» не поместились")

    side = lay.side
    notes = [
        "1. Пункты собраны по решениям этого проекта. Пройдите их с прорабом до начала работ.",
        "2. Если размер на месте отличается от проекта, сначала сообщите дизайнеру, потом заказывайте мебель.",
        "3. Стены пронумерованы по часовой стрелке от двери, как на развёртках.",
    ]
    side_text(
        page,
        side.x0 + 3 * MM,
        side.y0 + 3 * MM,
        side.width - 6 * MM,
        side.y1 - 2 * MM,
        "Примечание",
        notes,
    )
    return soft
