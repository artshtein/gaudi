"""Лист 6: план расстановки мебели и оборудования со спецификацией (SPEC 14, D-031)."""

from dataclasses import dataclass, field

import pymupdf

from app.generator.checks import footprint, names
from app.generator.context import Context
from app.generator.design import Furniture
from app.generator.drawing.layout import overlaps
from app.generator.drawing.pdf import place
from app.generator.drawing.primitives import Drawing, Text
from app.generator.drawing.sheet import SheetMeta, new_sheet
from app.generator.drawing.style import PT_PER_MM
from app.generator.drawing.text import fit_text, table
from app.generator.plan.draw import base_drawing
from app.generator.plan.furniture import KITCHEN_FILL, symbol

TITLE = "План расстановки мебели и оборудования"
NUM_SIZE = 2.5
# места номера внутри предмета в долях от полуразмера, от центра к краям
SPOTS = [(0, 0), (0, 0.5), (0.5, 0), (-0.5, 0), (0, -0.5), (0, 1), (1, 0), (-1, 0), (0, -1)]
SPOTS += [(0.7, 0.7), (-0.7, 0.7), (0.7, -0.7), (-0.7, -0.7)]
EXTRA_NAMES = {"bedside": "тумба прикроватная", "shower_small": "душевой поддон"}
LAYOUT = {"linear": "прямой", "corner": "угловой", "u": "П-образный", "parallel": "двухрядный"}


@dataclass
class Position:
    """Строка спецификации: номер, наименование, размер, количество и предметы на плане."""

    num: int
    name: str
    size: str
    items: list[Furniture] = field(default_factory=list)


def positions(ctx: Context) -> list[Position]:
    """Номера позиций: одинаковые предметы одного размера под одним номером, гарнитур целиком."""
    labels = {**names(), **EXTRA_NAMES}
    out: list[Position] = []
    by_key: dict[tuple[str, int, int], Position] = {}
    kitchen: Position | None = None
    for f in ctx.design.furniture:
        if f.type.startswith("kitchen_"):
            if kitchen is None:
                k = ctx.design.kitchen
                run = sum(m.w for m in k.run) if k else 0
                layout = LAYOUT.get(k.layout, "") if k else ""
                kitchen = Position(0, f"кухонный гарнитур {layout}".strip(), f"{run}")
                out.append(kitchen)
            kitchen.items.append(f)
            continue
        key = (f.type, f.size.w, f.size.d)
        if key not in by_key:
            by_key[key] = Position(0, labels.get(f.type, f.type), f"{f.size.w}×{f.size.d}")
            out.append(by_key[key])
        by_key[key].items.append(f)
    for i, p in enumerate(out, 1):
        p.num = i
    return out


def _anchor(p: Position) -> list[Furniture]:
    """Куда ставить номер: у гарнитура на самую широкую тумбу без техники, иначе на каждый предмет."""
    if not p.items or not p.items[0].type.startswith("kitchen_"):
        return p.items
    plain = [f for f in p.items if f.type.removeprefix("kitchen_") in KITCHEN_FILL]
    pool = plain or p.items
    return [max(pool, key=lambda f: f.size.w * f.size.d)]


def number_spots(ctx: Context, scale: int) -> list[list[Text]]:
    """Места номера позиции: центр предмета, потом в стороны, но не за его контур."""
    out = []
    for p in positions(ctx):
        for f in _anchor(p):
            r = footprint(f)
            cx, cy = r.center
            x = max(r.w / 2 - 2 * scale, 0)
            y = max(r.h / 2 - 1.5 * scale, 0)
            out.append(
                [
                    Text(
                        (round(cx + x * dx), round(cy + y * dy + NUM_SIZE * 0.35 * scale)),
                        str(p.num),
                        NUM_SIZE,
                        anchor="middle",
                        bold=True,
                    )
                    for dx, dy in SPOTS
                ]
            )
    return out


def furniture_drawing(ctx: Context, scale: int, numbers: bool = True) -> tuple[Drawing, list[Text]]:
    d = base_drawing(ctx.model, scale)
    for f in ctx.design.furniture:
        d.add(*symbol(f))
    texts: list[Text] = []
    if numbers:
        for p in positions(ctx):
            for f in _anchor(p):
                cx, cy = footprint(f).center
                y = round(cy + NUM_SIZE * 0.35 * scale)
                texts.append(Text((cx, y), str(p.num), NUM_SIZE, anchor="middle", bold=True))
    d.add(*texts)
    return d, texts


def side_text(
    page: pymupdf.Page, x0: float, y: float, w: float, bottom: float, title: str, lines: list[str]
) -> float:
    mm = PT_PER_MM
    fit_text(page, pymupdf.Rect(x0, y, x0 + w, y + 7 * mm), title, 9.5, bold=True)
    y += 7 * mm
    fit_text(page, pymupdf.Rect(x0, y, x0 + w, bottom), "\n".join(lines), 7.5)
    return y


def render(doc: pymupdf.Document, ctx: Context, meta: SheetMeta) -> list[str]:
    page, lay = new_sheet(doc, meta)
    scale = meta.scale or 50
    drawing, texts = furniture_drawing(ctx, scale)
    soft = [
        f"Лист 6: номера «{a.text}» и «{b.text}» налезают друг на друга"
        for a, b in overlaps(texts, scale)
    ]
    place(page, drawing, lay.field, scale)

    mm = PT_PER_MM
    side = lay.side
    x0, w = side.x0 + 3 * mm, side.width - 6 * mm
    y = side.y0 + 3 * mm
    fit_text(page, pymupdf.Rect(x0, y, x0 + w, y + 7 * mm), "Спецификация мебели", 9.5, bold=True)
    y += 7 * mm
    rows = [
        [
            str(p.num),
            p.name,
            p.size,
            str(len(p.items) if p.num and not p.items[0].type.startswith("kitchen_") else 1),
        ]
        for p in positions(ctx)
    ]
    cols = [
        ("№", 8 * mm),
        ("Наименование", w - 50 * mm),
        ("Размер, мм", 30 * mm),
        ("Кол.", 12 * mm),
    ]
    y, _ = table(page, x0, y, cols, rows, row_h=5 * mm, size=7)
    y += 6 * mm
    notes = [
        "1. Мебель показана условно, размеры по спецификации.",
        "2. Модели и цены в трёх уровнях в каталоге мебели.",
        "3. Расстановку уточнить после замеров по факту.",
    ]
    side_text(page, x0, y, w, side.y1 - 2 * mm, "Примечание", notes)
    return soft
