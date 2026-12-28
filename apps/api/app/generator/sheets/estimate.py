"""Лист 33: ориентировочная смета мебели, света, техники и сантехники (D-090, D-107)."""

import pymupdf

from app.generator import estimate
from app.generator.context import Context
from app.generator.drawing.sheet import SheetMeta, new_sheet
from app.generator.drawing.style import PT_PER_MM
from app.generator.drawing.text import table
from app.generator.sheets.furniture import side_text
from app.generator.sheets.zones import renamed

TITLE = "Ориентировочная смета мебели и оборудования"
MM = PT_PER_MM
COLS = (
    ("Поз.", 10),
    ("Наименование", 74),
    ("Размер, мм", 38),
    ("Кол.", 14),
    ("Эконом", 49),
    ("Стандарт", 49),
    ("Премиум", 49),
)


def build(ctx: Context) -> estimate.Estimate:
    return estimate.build(ctx.design, {r.id: r.name for r in renamed(ctx).rooms})


def _total(t: estimate.Total) -> str:
    if not t.hi:
        return "уточнить"
    text = estimate.span(t.span)
    return f"{text} без «уточнить»" if t.missing else text


def table_rows(est: estimate.Estimate) -> list[list[str]]:
    rows = [
        [str(i), ln.name, ln.size, str(ln.count), *(estimate.span(ln.prices[t]) for t in estimate.TIERS)]
        for i, ln in enumerate(est.lines, start=1)
    ]  # fmt: skip
    for name, group in (
        ("Итого мебель, свет и техника", est.furniture),
        ("Итого сантехника", est.plumbing),
    ):
        rows.append(["", name, "", "", *(_total(group[t]) for t in estimate.TIERS)])
    return rows


def render(doc: pymupdf.Document, ctx: Context, meta: SheetMeta) -> list[str]:
    page, lay = new_sheet(doc, meta)
    f, side = lay.field, lay.side
    est = build(ctx)
    rows = table_rows(est)
    row_h = min(8 * MM, (f.height - 8 * MM) / (len(rows) + 1))
    cols = [(t, w * MM) for t, w in COLS]
    bottom, fits = table(page, f.x0 + 1 * MM, f.y0 + 4 * MM, cols, rows, row_h, 7.5)
    data = estimate.load()
    day = data["collected"].strftime("%d.%m.%Y")
    shops = ", ".join(s["name"] for s in data["sources"].values())
    notes = [
        f"1. Цены розничные, собраны к {day}: {shops}. Это ориентир, а не предложение магазина.",
        "2. Вилка по каждому уровню посчитана по ценам похожих товаров. У ванны, подвесного "
        "унитаза и раковины она общая для всех уровней. Премиум здесь верхняя треть цен обычных магазинов, "
        "мебель на заказ и европейские бренды дороже.",
        "3. Кухонный гарнитур посчитан за погонный метр по классам фабрики, цена премиума названа "
        "только «от». Лента считается с профилем по длине столешницы, без блока питания. Для сверки: "
        "проектная кухня со средним набором техники, доставкой и сборкой стоит в среднем "
        f"{estimate.money(data['kitchen_reference']['price'])}.",
        "4. Не входят доставка, сборка, матрасы, текстиль, отделочные материалы и работы.",
    ]
    if any(None in ln.prices.values() for ln in est.lines):
        notes.append(
            f"{len(notes) + 1}. «Уточнить»: надёжной цены пока нет, в итог позиция не входит."
        )
    if v := estimate.verdict(est, ctx.profile.get("budget", {})):
        notes.append(f"{len(notes) + 1}. {v}")
    side_text(
        page,
        side.x0 + 3 * MM,
        side.y0 + 3 * MM,
        side.width - 6 * MM,
        side.y1 - 2 * MM,
        "Примечание",
        notes,
    )
    if row_h < 5 * MM or not fits or bottom > f.y1:
        return [f"Лист 33: {len(est.lines)} позиций не помещаются в таблицу"]
    return []
