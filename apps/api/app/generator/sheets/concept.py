"""Листы 8-11: мудборд концепции и коллажи помещений (план G6, задача 1).

Цвета из палитры концепции, материалы из её materials. Картинок в библиотеке пока нет: на их месте
рамка с подписью, фото вставляется, когда фронтендер положит файл по пути из images. Коллаж: главная
стена помещения в цветах концепции с выносками материалов и мини-план с направлением взгляда.
"""

import re
from math import ceil
from pathlib import Path
from typing import Any

import pymupdf

from app.core.config import get_settings
from app.domain.apartment.model import ApartmentModel
from app.generator.analyze import RoomPlan, analyze
from app.generator.checks import DOUBLE_BEDS, footprint, names
from app.generator.context import Context
from app.generator.design import DesignModel
from app.generator.drawing.pdf import place
from app.generator.drawing.primitives import Drawing, Poly
from app.generator.drawing.sheet import SheetMeta, new_sheet
from app.generator.drawing.style import PT_PER_MM, rgb
from app.generator.drawing.text import fit_text, table
from app.generator.elevations import Box, View, side_order, view, wall_number
from app.generator.finish import NO_FLOOR, TILE
from app.generator.geom import side_length, side_point
from app.generator.plan.electric import ALONG, INWARD
from app.generator.plan.measure import room_inner
from app.generator.sheets.furniture import side_text
from app.generator.sheets.zones import renamed
from app.generator.sockets import BATH_ROOMS

MOOD = "Мудборд концепции: палитра и материалы"
COLLAGE = "Коллаж помещения"
MM = PT_PER_MM
MATERIALS = (
    ("floor", "Пол"),
    ("walls", "Стены"),
    ("kitchen_fronts", "Фасады кухни"),
    ("backsplash", "Фартук"),
    ("bath_tile", "Плитка санузла"),
    ("textile", "Текстиль"),
    ("metal", "Металл и фурнитура"),
)
# что показать коллажем после кухни, спальни и санузла
FILL_ORDER = {"living": 0, "kids": 1, "bedroom": 2, "office": 3, "hallway": 4, "corridor": 5}
IMAGE_KEY = {"kitchen": "kitchen_living", "kitchen_living": "kitchen_living", "bedroom": "bedroom"}
SANITARY = (
    "bath",
    "shower",
    "shower_small",
    "toilet_wall_hung",
    "toilet_floor",
    "bath_sink",
    "washer",
)
SOFT_GOODS = (
    "bed_double",
    "bed_single",
    "kids_bed",
    "cot",
    "bunk_bed",
    "sofa_2",
    "sofa_3",
    "sofa_bed",
)
STROKE = "#5a5a5a"
FLOOR_H = 120  # полоса пола под стеной коллажа, мм модели


def image_path(concept: dict[str, Any], key: str) -> Path | None:
    """Файл картинки концепции из apps/web/public; нет файла или путь уходит за папку: None."""
    rel = (concept.get("images") or {}).get(key)
    if not rel:
        return None
    root = (Path(get_settings().packages_dir).parent / "apps" / "web" / "public").resolve()
    p = (root / str(rel).lstrip("/")).resolve()
    return p if p.is_file() and root in p.parents else None


def _picture(page: pymupdf.Page, r: pymupdf.Rect, path: Path | None, caption: str) -> bool:
    """Фото в рамку или рамка-заглушка. True, если фото вставлено."""
    if path is not None:
        try:
            page.insert_image(r, filename=str(path), keep_proportion=True)
            return True
        except (RuntimeError, ValueError):  # битый файл: рамка вместо фото
            pass
    page.draw_rect(r, color=rgb("#9a9a9a"), fill=rgb("#f4f2ee"), width=0.3 * MM, dashes="[3 2] 0")
    mid = r.y0 + r.height / 2
    box = pymupdf.Rect(r.x0, mid - 6 * MM, r.x1, mid + 6 * MM)
    fit_text(page, box, caption, 8, align=pymupdf.TEXT_ALIGN_CENTER)
    return False


def _palette(ctx: Context) -> list[str]:
    pal = [str(p["hex"]) for p in ctx.concept.get("palette") or []]
    return pal or ["#EEEEEE", "#DDDDDD", "#BBBBBB", "#C9B49A", "#333333"]


def _pal(pal: list[str], i: int) -> str:
    return pal[min(i, len(pal) - 1)]


# ── лист 8 ───────────────────────────────────────────────────────────────────


def render_mood(doc: pymupdf.Document, ctx: Context, meta: SheetMeta) -> list[str]:
    page, lay = new_sheet(doc, meta)
    c = ctx.concept
    f = lay.field
    x0, y = f.x0 + 6 * MM, f.y0 + 4 * MM
    left_w = f.width * 0.6 - 6 * MM
    pal = c.get("palette") or []
    fit_text(
        page, pymupdf.Rect(x0, y, x0 + left_w, y + 8 * MM), str(c.get("name", "")), 12, bold=True
    )
    y += 10 * MM
    if pal:
        gap = 3 * MM
        sw = (left_w - gap * (len(pal) - 1)) / len(pal)
        for i, p in enumerate(pal):
            r = pymupdf.Rect(x0 + i * (sw + gap), y, x0 + i * (sw + gap) + sw, y + 45 * MM)
            page.draw_rect(r, color=rgb("#8a8a8a"), fill=rgb(str(p["hex"])), width=0.2 * MM)
            lines = [
                (str(p.get("name", "")), True),
                (str(p.get("code") or ""), False),
                (str(p["hex"]), False),
            ]
            for j, (text, bold) in enumerate(lines):
                ty = r.y1 + (1 + 5 * j) * MM
                fit_text(
                    page,
                    pymupdf.Rect(r.x0 - 1.2 * MM, ty, r.x1 + 1.2 * MM, ty + 5.5 * MM),
                    text,
                    7.5,
                    bold,
                )
        y += 45 * MM + 19 * MM
    mats = c.get("materials") or {}
    used = [(key, title) for key, title in MATERIALS if mats.get(key)]
    rows = [["", title, str(mats[key])] for key, title in used]
    if rows:
        fit_text(page, pymupdf.Rect(x0, y, x0 + left_w, y + 7 * MM), "Материалы", 9.5, bold=True)
        y += 8 * MM
        row_h, sample = 7.5 * MM, 12 * MM
        cols = [("", sample), ("Поверхность", 34 * MM), ("Материал", left_w - 34 * MM - sample)]
        top = y
        y, _ = table(page, x0, y, cols, rows, row_h)
        pal_hex = _palette(ctx)
        for i, (key, _) in enumerate(used, start=1):  # плашка цвета материала в первом столбце
            default = _wood(ctx) if key == "floor" else _pal(pal_hex, 0)
            pad = 1.5 * MM
            y_i = top + i * row_h
            page.draw_rect(
                pymupdf.Rect(x0 + pad, y_i + pad, x0 + sample - pad, y_i + row_h - pad),
                color=rgb("#8a8a8a"),
                fill=rgb(material_color(str(mats[key]), ctx, default)),
                width=0.2 * MM,
            )
        y += 6 * MM
    mood = c.get("mood") or []
    if mood:
        fit_text(
            page, pymupdf.Rect(x0, y, x0 + left_w, y + 7 * MM), "Настроение: " + ", ".join(mood), 9
        )
    pic = pymupdf.Rect(x0 + left_w + 8 * MM, f.y0 + 14 * MM, f.x1 - 6 * MM, f.y1 - 8 * MM)
    shown = _picture(page, pic, image_path(c, "moodboard"), "Место для фото-референса концепции")

    side = lay.side
    sx, sw2 = side.x0 + 3 * MM, side.width - 6 * MM
    yy = side_text(
        page,
        sx,
        side.y0 + 3 * MM,
        sw2,
        side.y0 + 120 * MM,
        "Концепция",
        [str(c.get("description", ""))],
    )
    notes = [
        "1. Коды NCS подобраны по оттенку: перед покупкой краски сверить по веерам.",
        "2. На печати и на экране цвета отличаются от образцов.",
        "3. Как материалы стоят в помещениях, показано на коллажах, листы 9-11.",
    ]
    side_text(
        page, sx, max(yy + 70 * MM, side.y0 + 125 * MM), sw2, side.y1 - 2 * MM, "Примечание", notes
    )
    return (
        [] if shown else ["картинки концепции нет: на листе 8 рамка вместо фото, вставить референс"]
    )


# ── листы 9-11 ───────────────────────────────────────────────────────────────


def _area(p: RoomPlan) -> int:
    return p.rect.w * p.rect.h


def pick_rooms(plans: dict[str, RoomPlan], design: DesignModel) -> list[str]:
    """Три помещения для коллажей: кухня или кухня-гостиная, спальня (двуспальная кровать),
    санузел; чего нет, добираем гостиной, детской, кабинетом, прихожей."""
    ok = [rid for rid, p in plans.items() if p.has_zone and p.room.type not in NO_FLOOR]
    by_area = sorted(ok, key=lambda r: -_area(plans[r]))

    def typed(*types: str) -> list[str]:
        return [r for r in by_area if plans[r].room.type in types]

    beds = [
        r
        for r in by_area
        if any(f.room_id == r and f.type == "bed_double" for f in design.furniture)
    ]
    groups = [typed("kitchen_living") or typed("kitchen"), beds, typed(*BATH_ROOMS)]
    out: list[str] = []
    for g in groups:
        if g and g[0] not in out:
            out.append(g[0])
    rest = sorted(
        (r for r in ok if r not in out),  # потом кладовая, гардеробная: лишь бы прямоугольные
        key=lambda r: (FILL_ORDER.get(plans[r].room.type, 9), -_area(plans[r])),
    )
    return (out + rest)[:3]


def main_wall(m: ApartmentModel, plan: RoomPlan, design: DesignModel) -> View:
    """Стена, которая лучше всего показывает стиль: фартук или акцент, сантехника, больше мебели."""

    def score(v: View) -> int:
        special = any(z.kind in ("accent", "backsplash") for z in v.zones)
        wet = sum(1 for mk in v.marks if mk.kind in ("cold", "hot", "sewer"))
        tub = sum(1 for b in v.furniture if b.kind in ("bath", "shower", "shower_small"))
        return 5000 * special + 6000 * tub + 1500 * wet + sum(b.x1 - b.x0 for b in v.furniture)

    views = [view(m, plan, s, design) for s in side_order(plan)]
    return max(views, key=score)


WOOD_WORDS = ("дуб", "дерев", "орех", "тик", "бук", "ясен", "шпон", "сосн", "берёз", "махагон")
WALNUT = "#7B5B3E"


def _wood(ctx: Context) -> str:
    """Цвет дерева мебели: дерево из палитры, иначе по полу (орех темнее дуба), иначе светлый дуб."""
    named = {
        str(p.get("name", "")).lower(): str(p["hex"]) for p in ctx.concept.get("palette") or []
    }
    hit = next((h for n, h in named.items() if any(w in n for w in WOOD_WORDS)), None)
    if hit:
        return hit
    floor = str((ctx.concept.get("materials") or {}).get("floor", "")).lower()
    return WALNUT if "орех" in floor or "тёмн" in floor else "#C8A97E"


def _textile(ctx: Context, pal: list[str]) -> str:
    """Текстиль в цвет акцента: последний из средних цветов палитры, не дерево."""
    mid = [h for h in pal[1:-1] if h != _wood(ctx)]
    return mid[-1] if mid else _pal(pal, 2)


def material_color(text: str, ctx: Context, default: str) -> str:
    """Цвет образца по названию материала: белый, дуб, графит; иначе цвет по умолчанию."""
    t = text.lower().split(" или ")[0]  # «паркет тёмный или мрамор»: берём первый вариант
    for p in ctx.concept.get("palette") or []:  # «краска изумрудная» -> цвет «Изумруд» палитры
        stem = str(p.get("name", "")).lower().split(" ")[-1][:5]
        if len(stem) >= 4 and re.search(rf"\b{re.escape(stem)}", t):
            return str(p["hex"])
    wood = _wood(ctx)
    for keys, color in (
        (("чёрн", "черн"), "#2B2B2B"),
        (("графит", "антрацит"), "#45474A"),
        (("тёмн", "темн"), "#5A4A3E"),
        (("бел",), "#F7F7F5"),
        (("орех",), WALNUT),
        (("дуб", "дерев", "шпон", "ясен"), wood),
        (("бетон", "серы"), "#B8B5AE"),
        (("терраццо", "травертин", "мрамор", "камен"), "#E6E1D8"),
    ):
        if any(k in t for k in keys):
            return color
    return default


SEAMLESS = ("микроцемент", "краск", "штукатур", "стекл", "панел")
TILE_SIZE = re.compile(r"(\d+(?:[.,]\d+)?)\s*[×xх]\s*(\d+(?:[.,]\d+)?)")


def tile_step(material: str, kind: str) -> tuple[int, int] | None:
    """Шаг сетки плитки в мм: размер из названия («20×20» в см), у бесшовных покрытий сетки нет."""
    t = material.lower()
    if any(w in t for w in SEAMLESS):
        return None
    m = TILE_SIZE.search(t)
    if m:
        a, b = (round(float(g.replace(",", ".")) * 10) for g in m.groups())
        if a >= 50 and b >= 50:
            return _hog((a, b), t)
    return (300, 75) if kind == "backsplash" or "кабанчик" in t else (150, 150)


def _hog(step: tuple[int, int], material: str) -> tuple[int, int]:
    """Кабанчик кладут горизонтально: большая сторона вдоль стены."""
    return (max(step), min(step)) if "кабанчик" in material.lower() else step


def _fill(kind: str, ctx: Context, pal: list[str]) -> str:
    mats = ctx.concept.get("materials") or {}
    if kind.startswith("kitchen_"):
        return material_color(str(mats.get("kitchen_fronts", "")), ctx, _pal(pal, 1))
    if kind in SANITARY:
        return "#FFFFFF"
    if kind in SOFT_GOODS:
        return _textile(ctx, pal)
    return _wood(ctx)


def _top(covers: list[Box], x: int, floor: int) -> int:
    """Верх самого высокого предмета или проёма над точкой x стены."""
    return max([b.y1 for b in covers if b.x0 <= x <= b.x1] + [floor])


def _callouts(ctx: Context, v: View, floor_text: str) -> list[tuple[tuple[int, int], str]]:
    """Точки на стене (мм модели: x вдоль стены, h от пола) и подписи материалов."""
    mats = ctx.concept.get("materials") or {}
    by_code = {w.code: w for w in ctx.design.walls_finish if w.room_id == v.room_id}
    out: list[tuple[tuple[int, int], str]] = []
    seen: set[str] = set()
    for z in sorted(v.zones, key=lambda z: -(z.x1 - z.x0) * (z.y1 - z.y0)):
        if z.label in seen or (z.kind == "main" and (z.x1 - z.x0) < 300):
            continue
        seen.add(z.label)
        w = by_code.get(z.label)
        text = w.material if w else str(mats.get("walls", ""))
        if w and w.color and w.color.code:
            text += f", {w.color.code}"
        # точка там, где над мебелью и проёмами больше всего зоны
        covers = [
            b
            for b in [
                *v.furniture,
                *v.openings,
                *(o for o in v.zones if o.kind != "main" and o is not z and z.kind == "main"),
            ]
            if z.kind == "main" or (b.y0 < z.y1 and b.y1 > z.y0 and b.y0 <= z.y0 + 50)
        ]
        mid = (z.x0 + z.x1) // 2
        spots = [
            (min(_top(covers, x, z.y0), z.y1), abs(x - mid), x)
            for x in range(z.x0 + 100, z.x1 - 99, 50)
        ]
        x = min(spots)[2] if spots else mid
        out.append(((x, (min(_top(covers, x, z.y0), z.y1) + z.y1) // 2), text))
    out.append(((v.length // 5, -FLOOR_H // 2), f"пол: {floor_text}"))
    kinds: set[str] = set()
    for b in sorted(v.furniture, key=lambda b: -(b.x1 - b.x0)):
        group = "kitchen" if b.kind.startswith("kitchen_") else b.kind
        if group in kinds:
            continue
        kinds.add(group)
        lift = 0.35 + 0.3 * (len(kinds) % 2)  # соседние предметы: точки на разной высоте
        at = ((b.x0 + b.x1) // 2, round(b.y0 + (b.y1 - b.y0) * lift))
        if group == "kitchen" and mats.get("kitchen_fronts"):
            out.append((at, f"фасады: {mats['kitchen_fronts']}"))
        elif b.kind in SOFT_GOODS and mats.get("textile"):
            out.append((at, f"{names().get(b.kind, b.kind)}, текстиль: {mats['textile']}"))
        elif b.kind in ("bath_sink", "kitchen_sink") and mats.get("metal"):
            out.append((at, f"{names().get(b.kind, b.kind)}, смеситель: {mats['metal']}"))
        elif b.kind in names():
            out.append((at, names()[b.kind]))
    return out[:9]


def _draw_wall(
    page: pymupdf.Page, ctx: Context, v: View, area: pymupdf.Rect, floor_text: str, tiled: bool
) -> tuple[float, list[tuple[pymupdf.Point, str]]]:
    """Стена в цветах концепции слева в area. Возвращает правый край стены и точки выносок."""
    pal = _palette(ctx)
    scale = max(15.0, v.length / (area.width / MM), (v.height + FLOOR_H) / (area.height / MM))
    k = MM / scale  # коллаж без масштаба: стена на всё поле
    ox = area.x0
    base = area.y0 + (area.height - (v.height + FLOOR_H) * k) / 2 + v.height * k  # линия пола

    def R(x0: float, y0: float, x1: float, y1: float) -> pymupdf.Rect:
        return pymupdf.Rect(ox + x0 * k, base - y1 * k, ox + x1 * k, base - y0 * k)

    def P(x: float, h: float) -> pymupdf.Point:
        return pymupdf.Point(ox + x * k, base - h * k)

    def rect(r: pymupdf.Rect, fill: str, width: float = 0.25) -> None:
        page.draw_rect(r, color=rgb(STROKE), fill=rgb(fill), width=width * MM)

    colors = {w.code: w.color.hex for w in ctx.design.walls_finish if w.color}
    mats = {w.code: w.material for w in ctx.design.walls_finish}
    rect(R(0, -FLOOR_H, v.length, 0), material_color(floor_text, ctx, _pal(pal, 1 if tiled else 3)))
    rect(R(0, 0, v.length, v.height), _pal(pal, 0))
    grid = rgb("#c9c6c0")
    for z in sorted(v.zones, key=lambda z: z.kind != "main"):  # фартук и плитка поверх стены
        base_c = colors.get(z.label, _pal(pal, 0))
        tiled_zone = z.kind in ("backsplash", "tile")
        mat = mats.get(z.label, "")
        fill = material_color(mat, ctx, base_c) if tiled_zone else base_c
        rect(R(z.x0, z.y0, z.x1, z.y1), fill, 0.1)
        step = tile_step(mat, z.kind) if tiled_zone else None
        if step:  # раскладка плитки условно, по размеру из названия
            sw, sh = step
            for h in range(z.y0 + sh, z.y1, sh):
                page.draw_line(P(z.x0, h), P(z.x1, h), color=grid, width=0.1 * MM)
            for x in range(z.x0 + sw, z.x1, sw):
                page.draw_line(P(x, z.y0), P(x, z.y1), color=grid, width=0.1 * MM)
    for o in v.openings:
        r = R(o.x0, o.y0, o.x1, o.y1)
        if o.kind == "window":
            rect(r, "#E4EEF3")
            page.draw_line(r.tl, r.br, color=rgb(STROKE), width=0.15 * MM)
            page.draw_line(r.tr, r.bl, color=rgb(STROKE), width=0.15 * MM)
        elif o.kind == "arch":
            rect(r, "#FFFFFF")
        else:
            rect(r, _pal(pal, 0) if o.kind == "door" else "#E4EEF3")
            page.draw_line(
                r.tl, pymupdf.Point(r.x1, r.y0 + r.height / 2), color=rgb(STROKE), width=0.15 * MM
            )
            page.draw_line(
                r.bl, pymupdf.Point(r.x1, r.y0 + r.height / 2), color=rgb(STROKE), width=0.15 * MM
            )
    for b in sorted(v.furniture, key=lambda b: b.y1 - b.y0, reverse=True):
        rect(R(b.x0, b.y0, b.x1, b.y1), _fill(b.kind, ctx, pal))
    page.draw_rect(R(0, 0, v.length, v.height), color=rgb("#000000"), width=0.5 * MM)
    pts = [(P(x, h), text) for (x, h), text in _callouts(ctx, v, floor_text)]
    return ox + v.length * k, pts


def _leaders(
    page: pymupdf.Page,
    pts: list[tuple[pymupdf.Point, str]],
    x_wall: float,
    x_label: float,
    x1: float,
    y0: float,
    y1: float,
) -> bool:
    """Подписи столбиком справа от стены, по порядку высоты точек, с линиями-выносками."""
    step = 8 * MM
    pts = sorted(pts, key=lambda p: p[0].y)
    ys: list[float] = []
    for p, _ in pts:
        ys.append(max(p.y, ys[-1] + step if ys else y0))
    over = ys[-1] - (y1 - step) if ys else 0
    if over > 0:  # не влезли снизу: поднимаем столбик
        ys = [max(y0, y - over) for y in ys]
        for i in range(1, len(ys)):
            ys[i] = max(ys[i], ys[i - 1] + step)
    color = rgb("#333333")
    white = rgb("#FFFFFF")
    for (p, text), ly in zip(pts, ys, strict=True):
        knee = pymupdf.Point(x_wall + 3 * MM, p.y)  # по горизонтали за край стены, потом к подписи
        bend = pymupdf.Point(x_label - 3 * MM, ly)
        line = [p, knee, bend, pymupdf.Point(x_label - 0.5 * MM, ly)]
        page.draw_polyline(line, color=white, width=0.6 * MM)  # подложка: видно на тёмном
        page.draw_polyline(line, color=color, width=0.2 * MM)
        page.draw_circle(p, 1.1 * MM, color=white, fill=white)
        page.draw_circle(p, 0.7 * MM, color=color, fill=color)
        fit_text(page, pymupdf.Rect(x_label - 1.2 * MM, ly - 2.6 * MM, x1, ly + 5 * MM), text, 8)
    return not ys or ys[-1] <= y1


def _mini_plan(
    page: pymupdf.Page,
    plan: RoomPlan,
    m: ApartmentModel,
    design: DesignModel,
    side: str,
    r: pymupdf.Rect,
) -> None:
    room = plan.room
    d = Drawing([Poly([(round(x), round(y)) for x, y in room_inner(m, room)], "elev_wall")])
    for f in design.furniture:
        if f.room_id == room.id:
            q = footprint(f)
            d.add(Poly([(q.x0, q.y0), (q.x1, q.y0), (q.x1, q.y1), (q.x0, q.y1)], "furniture"))
    box = d.bbox()
    assert box is not None
    scale = max(
        20,
        ceil(
            max((box[2] - box[0]) / (r.width / MM - 8), (box[3] - box[1]) / (r.height / MM - 8))
            / 10
        )
        * 10,
    )
    s = side  # треугольник взгляда: вершиной к стене, по середине стены
    L = side_length(plan.rect, s)  # type: ignore[arg-type]
    cx, cy = side_point(plan.rect, s, L // 2)  # type: ignore[arg-type]
    n, a = INWARD[s], ALONG[s]  # type: ignore[index]
    tip, size = 250, round(3.5 * scale)
    apex = (cx + n[0] * tip, cy + n[1] * tip)
    back = (apex[0] + n[0] * size, apex[1] + n[1] * size)
    d.add(
        Poly(
            [
                apex,
                (back[0] + a[0] * size // 2, back[1] + a[1] * size // 2),
                (back[0] - a[0] * size // 2, back[1] - a[1] * size // 2),
            ],
            "elev_marker",
        )
    )
    place(page, d, r, scale)


def elevation_sheets(ctx: Context) -> str:
    nums = sorted({int(e.sheet) for e in ctx.design.elevations})
    if not nums:
        return "листы 23-28"
    return f"лист {nums[0]}" if len(nums) == 1 else f"листы {nums[0]}-{nums[-1]}"


def collage_image(ctx: Context, plan: RoomPlan) -> Path | None:
    key = "bathroom" if plan.room.type in BATH_ROOMS else IMAGE_KEY.get(plan.room.type, "moodboard")
    # гостиная, которая стала спальней: фото по мебели, а не по обмерному типу
    if key == "moodboard" and any(
        f.room_id == plan.room.id and f.type in DOUBLE_BEDS for f in ctx.design.furniture
    ):
        key = "bedroom"
    return image_path(ctx.concept, key)


def render_collage(doc: pymupdf.Document, ctx: Context, meta: SheetMeta, room_id: str) -> list[str]:
    page, lay = new_sheet(doc, meta)
    plans = analyze(ctx.model)
    plan = plans[room_id]
    v = main_wall(ctx.model, plan, ctx.design)
    floors = [fl for fl in ctx.design.floors if fl.room_id == room_id]
    floor_text = (
        floors[0].material if floors else str((ctx.concept.get("materials") or {}).get("floor", ""))
    )
    tiled = any(fl.material == TILE for fl in floors)
    f = lay.field
    name = next(r.name for r in renamed(ctx).rooms if r.id == room_id)
    head = f"{name}, стена {wall_number(plan, v.side)}"
    fit_text(
        page, pymupdf.Rect(f.x0 + 6 * MM, f.y0 + 2 * MM, f.x1, f.y0 + 9 * MM), head, 10, bold=True
    )
    area = pymupdf.Rect(f.x0 + 8 * MM, f.y0 + 14 * MM, f.x1 - 82 * MM, f.y1 - 8 * MM)
    right, pts = _draw_wall(page, ctx, v, area, floor_text, tiled)
    fits = _leaders(page, pts, right, right + 16 * MM, f.x1 - 4 * MM, area.y0, f.y1 - 4 * MM)

    side = lay.side
    sx, sw = side.x0 + 3 * MM, side.width - 6 * MM
    fit_text(
        page,
        pymupdf.Rect(sx, side.y0 + 3 * MM, sx + sw, side.y0 + 10 * MM),
        "План помещения",
        9.5,
        bold=True,
    )
    _mini_plan(
        page,
        plan,
        ctx.model,
        ctx.design,
        v.side,
        pymupdf.Rect(sx, side.y0 + 11 * MM, sx + sw, side.y0 + 81 * MM),
    )
    pic = pymupdf.Rect(sx, side.y0 + 86 * MM, sx + sw, side.y0 + 156 * MM)
    _picture(page, pic, collage_image(ctx, plan), "Место для фото-референса помещения")
    notes = [
        "1. Коллаж показывает стиль: цвета и материалы концепции на главной стене помещения.",
        "2. Мебель условная, модели и цены по уровням на листе 29.",
        f"3. Размеры, розетки и выводы на развёртках, {elevation_sheets(ctx)}.",
    ]
    side_text(page, sx, side.y0 + 160 * MM, sw, side.y1 - 2 * MM, "Примечание", notes)
    return [] if fits else [f"Лист {meta.number}: выноски материалов не поместились по высоте"]
