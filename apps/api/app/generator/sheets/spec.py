"""Лист 29: мебель и свет в трёх ценовых уровнях (план G6, задача 2, D-002).

Одна таблица по каталогу-заглушке: позиция, помещения, типоразмер, количество, исполнение в эконом,
стандарте и премиуме. Ориентировочные цены на листе 33 (D-090).
"""

import pymupdf

from app.generator import catalog
from app.generator.context import Context
from app.generator.drawing.sheet import SheetMeta, new_sheet
from app.generator.drawing.style import PT_PER_MM
from app.generator.drawing.text import table
from app.generator.sheets.furniture import side_text
from app.generator.sheets.zones import renamed

TITLE = "Мебель и свет в трёх ценовых уровнях"
MM = PT_PER_MM
COLS = (
    ("Поз.", 9),
    ("Наименование", 36),
    ("Помещения", 34),
    ("Размер, мм", 26),
    ("Кол.", 10),
    ("Эконом", 56),
    ("Стандарт", 56),
    ("Премиум", 56),
)


def table_rows(ctx: Context) -> list[list[str]]:
    names = {r.id: r.name for r in renamed(ctx).rooms}  # как на листах 5 и 31
    return [
        [str(i), r.name, ", ".join(r.rooms), r.size, str(r.count), r.budget, r.mid, r.premium]
        for i, r in enumerate(catalog.rows(ctx.design, names), start=1)
    ]


def render(doc: pymupdf.Document, ctx: Context, meta: SheetMeta) -> list[str]:
    page, lay = new_sheet(doc, meta)
    f = lay.field
    rows = table_rows(ctx)
    avail = f.height - 8 * MM
    row_h = min(9 * MM, avail / (len(rows) + 1))
    cols = [(t, w * MM) for t, w in COLS]
    _, fits = table(page, f.x0 + 1 * MM, f.y0 + 4 * MM, cols, rows, row_h, 7)
    side = lay.side
    notes = [
        "1. Уровни показывают, как может быть сделана позиция. Модели подбираются после "
        "утверждения проекта, ориентировочные цены на листе 33.",
        "2. Размер: ширина × глубина × высота; кухня по длине нижнего ряда с техникой.",
        "3. Отделочные материалы в сводной ведомости, лист 30.",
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
    soft = []
    if row_h < 6 * MM or not fits:
        soft.append(f"Лист 29: {len(rows)} позиций не помещаются в таблицу, текст мелкий")
    return soft
