"""Листы 23-28: развёртки стен по помещениям (план G5, задача 4).

Развёртки стоят на листе полками, как их разложил elevations.run; справа коды отделки этого листа,
знаки и примечание.
"""

import pymupdf
from shapely.geometry import Polygon, box

from app.generator.analyze import analyze
from app.generator.context import Context
from app.generator.design import Elevation, WallFinish
from app.generator.drawing.layout import overlaps
from app.generator.drawing.pdf import place
from app.generator.drawing.primitives import Circle, Item, Poly
from app.generator.drawing.sheet import SheetMeta, new_sheet
from app.generator.drawing.style import PT_PER_MM
from app.generator.elevations import View, face_of, pack, size_mm, view, wall_number
from app.generator.plan.elevation import MARK_STYLE, code_style, drawing
from app.generator.sheets.electric import _legend, _side, place_padded
from app.generator.sheets.furniture import side_text
from app.generator.sheets.zones import renamed

TITLE = "Развёртки стен по помещениям"
ZONE_NAMES = {
    "main": "стены",
    "accent": "акцентная стена",
    "backsplash": "фартук",
    "tile": "плитка",
}
MARK_NAMES = {
    "socket": "розетка, h от пола до центра",
    "output": "электровывод или терморегулятор",
    "low": "интернет (LAN) или ТВ",
    "switch": "выключатель",
    "cold": "вывод холодной воды",
    "hot": "вывод горячей воды",
    "sewer": "вывод канализации",
    "light": "настенный светильник",
}


def code_label(w: WallFinish) -> str:
    color = f", {w.color.code}" if w.color and w.color.code else ""
    return f"{w.code}: {w.material}{color}"


def render(doc: pymupdf.Document, ctx: Context, meta: SheetMeta) -> list[str]:
    """Один лист развёрток: meta.number задаёт, какой (23-28)."""
    page, lay = new_sheet(doc, meta)
    plans = analyze(ctx.model)
    mine = [e for e in ctx.design.elevations if e.sheet == str(meta.number)]
    if not mine:
        return []
    scale = mine[0].scale
    names = {r.id: r.name for r in renamed(ctx).rooms}
    faces = [face_of(plans[e.room_id], e) for e in mine]
    views = [
        view(ctx.model, plans[e.room_id], f, ctx.design) for e, f in zip(mine, faces, strict=True)
    ]
    mm = PT_PER_MM
    w, h = lay.field.width / mm, lay.field.height / mm
    slots = pack(views, scale, w, h)[0]
    soft: list[str] = []
    for e, face, (v, x, y) in zip(mine, faces, slots, strict=True):
        number = wall_number(plans[e.room_id], face)
        title = f"{e.number}. {names.get(e.room_id, e.room_id)}, стена {number}"
        d, texts, cands, marks = drawing(v, scale, title)
        wall = box(0, -v.height, v.length, 0)
        avoid = [_mark_box(c) for c in marks]
        labels = place_padded(cands, scale, pad_mm=0.5, avoid=avoid, inside=[wall] * len(cands))
        d.add(*texts, *labels)
        vw, vh = size_mm(v, scale)
        slot = pymupdf.Rect(
            lay.field.x0 + x * mm,
            lay.field.y0 + y * mm,
            lay.field.x0 + (x + vw) * mm,
            lay.field.y0 + (y + vh) * mm,
        )
        place(page, d, slot, scale)
        soft += [
            f"Лист {meta.number}, {e.number}: подписи «{a.text}» и «{b.text}» налезают"
            for a, b in overlaps(texts + labels, scale)
        ]
    _side_column(page, lay.side, ctx, mine, views)
    return soft


def _mark_box(c: Item) -> Polygon:
    if isinstance(c, Circle):
        x, y = c.center
        return box(x - c.r, y - c.r, x + c.r, y + c.r)
    assert isinstance(c, Poly)
    xs, ys = [p[0] for p in c.points], [p[1] for p in c.points]
    return box(min(xs), min(ys), max(xs), max(ys))


def _side_column(
    page: pymupdf.Page, side: pymupdf.Rect, ctx: Context, mine: list[Elevation], views: list[View]
) -> None:
    mm = PT_PER_MM
    x0, w, y = _side(side)
    walls = {(e.room_id, e.wall_id) for e in mine}
    used: dict[str, WallFinish] = {}
    for f in ctx.design.walls_finish:
        if (f.room_id, f.wall_id) in walls:
            used.setdefault(f.code, f)
    swatch = [(0, 60), (600, 60), (600, 240), (0, 240)]
    rows: list[tuple[list[Item], str]] = [
        ([Poly(swatch, code_style(c))], code_label(f))
        for c, f in sorted(used.items(), key=lambda kv: int(kv[0].split("-")[-1] or 0))
    ]
    marks = {mk.kind for v in views for mk in v.marks}
    rows += [
        (
            [Poly([(240, 90), (360, 90), (360, 210), (240, 210)], MARK_STYLE[k])]
            if k in ("switch", "output")
            else [Circle((300, 150), 60, MARK_STYLE[k])],
            MARK_NAMES[k],
        )
        for k in MARK_NAMES
        if k in marks
    ]
    y = _legend(page, x0, y, w, rows)
    notes = [
        "1. Вид на стену изнутри помещения, номер стены по часовой стрелке от двери.",
        "2. Высоты от чистого пола до центра знака, мм; привязки от левого угла стены.",
        "3. Площади отделки за вычетом проёмов, без запаса.",
        "4. Раскладку плитки уточнить по выбранному формату.",
    ]
    side_text(page, x0, y, w, side.y1 - 2 * mm, "Примечание", notes)
