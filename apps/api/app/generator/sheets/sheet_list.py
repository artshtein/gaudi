"""Лист 2: ведомость чертежей и общие примечания."""

from typing import Any

import pymupdf

from app.generator.context import Context, PlanContext
from app.generator.drawing.sheet import SheetMeta, new_sheet
from app.generator.drawing.style import PT_PER_MM
from app.generator.drawing.text import fit_text, table

TITLE = "Ведомость чертежей и общие примечания"


def notes(ctx: PlanContext) -> list[str]:
    """Стандартное примечание (скилл gaudi-drawing)."""
    area = f"{ctx.area_m2:.2f}".replace(".", ",")
    return [
        f"1. Высота помещений {ctx.model.meta.ceiling_height} мм от уровня чернового пола. "
        f"Общая площадь {area} м².",
        "2. Все размеры указаны от черновой отделки в мм и округлены до 5 мм.",
        "3. Размеры уточнить по месту до начала работ.",
        "4. Расхождения с фактом согласовать до начала работ.",
    ]


def skipped(plan: list[dict[str, Any]]) -> list[str]:
    """Нумерация у всех проектов общая: объясняем пропуски, чтобы лист не считали потерянным."""
    have: set[int] = set()
    for s in plan:
        a, _, b = str(s["number"]).partition("-")
        have |= set(range(int(a), int(b or a) + 1))
    gaps = [str(n) for n in range(1, max(have, default=0) + 1) if n not in have]
    if not gaps:
        return []
    return [f"5. Номера листов единые для всех проектов. В этом нет листов: {', '.join(gaps)}."]


def render(
    doc: pymupdf.Document, ctx: Context, meta: SheetMeta, plan: list[dict[str, Any]]
) -> None:
    page, lay = new_sheet(doc, meta)
    mm = PT_PER_MM
    f = lay.field
    cols = [("№", 14 * mm), ("Наименование", 170 * mm), ("Масштаб", 25 * mm)]
    rows = [
        [s["number"], s["title"], s["scale"] or "", "" if s["rendered"] else "выдаётся позже"]
        for s in plan
    ]
    if all(s["rendered"] for s in plan):  # пустая колонка ни к чему
        rows = [r[:3] for r in rows]
    else:
        cols.append(("Готовность", 30 * mm))
    table(page, f.x0 + 8 * mm, f.y0 + 4 * mm, cols, rows, row_h=6.4 * mm, size=8)
    side = lay.side
    fit_text(
        page,
        pymupdf.Rect(side.x0, side.y0 + 2 * mm, side.x1, side.y0 + 10 * mm),
        "Примечание",
        10,
        bold=True,
    )
    fit_text(
        page,
        pymupdf.Rect(side.x0, side.y0 + 11 * mm, side.x1, side.y0 + 60 * mm),
        "\n".join(notes(ctx) + skipped(plan)),
        8,
    )
