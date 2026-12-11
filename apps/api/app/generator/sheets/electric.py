"""Листы 17-19: план освещения, выключатели с группами включения, розетки и электровыводы.

Подложка: стены и проёмы как на листе 6, мебель серой тонкой линией. Знаки из plan/electric.py.
"""

from collections import Counter
from collections.abc import Callable, Collection, Sequence

import pymupdf
from shapely.geometry.base import BaseGeometry

from app.generator.analyze import RoomPlan, analyze
from app.generator.context import Context
from app.generator.drawing.layout import overlaps, text_box
from app.generator.drawing.pdf import place
from app.generator.drawing.primitives import Drawing, Item, Text
from app.generator.drawing.sheet import SheetMeta, new_sheet
from app.generator.drawing.style import PT_PER_MM
from app.generator.drawing.text import fit_text, table
from app.generator.geom import side_length, side_point
from app.generator.plan.draw import base_drawing, place_labels
from app.generator.plan.electric import (
    INWARD,
    Mount,
    label_spots,
    light_items,
    link,
    mount,
    socket_items,
    socket_label,
    switch_items,
    switch_point,
    underlay,
)
from app.generator.sheets.furniture import side_text
from app.generator.sheets.furniture_dims import _dim

LIGHTING = "План освещения"
SWITCHES = "План выключателей с группами"
SOCKETS = "План розеток и электровыводов"
KIND_NAMES = {
    "ceiling": "люстра или потолочный светильник",
    "spot": "точечный светильник",
    "pendant": "подвесной светильник",
    "track": "трековая система",
    "wall": "бра, настенный светильник",
    "led_strip": "светодиодная лента",
    "floor": "торшер",
}
SCENE_NAMES = {"general": "общий", "work": "рабочий", "local": "локальный", "evening": "вечерний"}


def _base(ctx: Context, scale: int) -> Drawing:
    d = base_drawing(ctx.model, scale)
    d.add(*underlay(ctx.design.furniture))
    return d


def _legend(
    page: pymupdf.Page, x0: float, y: float, w: float, rows: list[tuple[list[Item], str]]
) -> float:
    mm = PT_PER_MM
    fit_text(page, pymupdf.Rect(x0, y, x0 + w, y + 7 * mm), "Условные обозначения", 9.5, bold=True)
    y += 8 * mm
    for items, label in rows:
        place(page, Drawing(list(items)), pymupdf.Rect(x0, y, x0 + 12 * mm, y + 6 * mm), 50)
        fit_text(page, pymupdf.Rect(x0 + 14 * mm, y + 0.5 * mm, x0 + w, y + 6 * mm), label, 7.5)
        y += 6.5 * mm
    return y + 3 * mm


def _sample_mount() -> Mount:
    return Mount("N", 0, (0, 0), INWARD["N"], (1, 0))


def _side(lay: pymupdf.Rect) -> tuple[float, float, float]:
    mm = PT_PER_MM
    return lay.x0 + 3 * mm, lay.width - 6 * mm, lay.y0 + 3 * mm


# ── лист 17 ──────────────────────────────────────────────────────────────────


def render_lighting(doc: pymupdf.Document, ctx: Context, meta: SheetMeta) -> list[str]:
    page, lay = new_sheet(doc, meta)
    scale = meta.scale or 50
    plans = analyze(ctx.model)
    d = _base(ctx, scale)
    el = ctx.design.electric
    for x in el.lights:
        if x.room_id in plans:
            d.add(*light_items(x, plans[x.room_id].rect, scale))
    place(page, d, lay.field, scale)
    lighting_side(page, lay.side, ctx)
    return []


def _light_sample(kind: str) -> list[Item]:
    from app.generator.design import Light, Point
    from app.generator.geom import Rect

    x = Light(id="x", room_id="x", kind=kind, position=Point(x=300, y=150))  # type: ignore[arg-type]
    return light_items(x, Rect(0, 100, 600, 400), 50)


def lighting_side(page: pymupdf.Page, lay: pymupdf.Rect, ctx: Context) -> None:
    mm = PT_PER_MM
    x0, w, y = _side(lay)
    el = ctx.design.electric
    kinds = [k for k in KIND_NAMES if any(x.kind == k for x in el.lights)]
    y = _legend(page, x0, y, w, [(_light_sample(k), KIND_NAMES[k]) for k in kinds])
    names = {r.id: r.name for r in ctx.model.rooms}
    rows = []
    for rid in dict.fromkeys(x.room_id for x in el.lights):
        mine = [x for x in el.lights if x.room_id == rid]
        scenes = ", ".join(SCENE_NAMES[s] for s in dict.fromkeys(x.scenario for x in mine))
        temps = "/".join(str(t) for t in sorted({x.cct_k for x in mine}))
        rows.append([names.get(rid, rid), str(len(mine)), scenes, temps])
    cols = [("Помещение", w - 62 * mm), ("Шт.", 10 * mm), ("Сценарии", 34 * mm), ("K", 18 * mm)]
    y, _ = table(page, x0, y, cols, rows, row_h=5 * mm, size=7)
    notes = [
        "1. Положение светильников условное, уточнить по плану потолков.",
        "2. Цветовая температура по анкете: тёплый свет для отдыха, нейтральный для работы.",
        "3. Подсветка столешницы под верхними шкафами, h 2500.",
    ]
    side_text(page, x0, y + 6 * mm, w, lay.y1 - 2 * mm, "Примечание", notes)


# ── лист 18 ──────────────────────────────────────────────────────────────────


def render_switches(doc: pymupdf.Document, ctx: Context, meta: SheetMeta) -> list[str]:
    page, lay = new_sheet(doc, meta)
    scale = meta.scale or 50
    plans = analyze(ctx.model)
    d = _base(ctx, scale)
    el = ctx.design.electric
    lights = {x.id: x for x in el.lights}
    for x in el.lights:
        if x.room_id in plans:
            d.add(*light_items(x, plans[x.room_id].rect, scale))
    cands: list[list[Text]] = []
    links: list[Item] = []
    for i, sw in enumerate(el.switches):
        plan = plans.get(sw.room_id)
        mt = mount(ctx.model, plan, sw.wall_id, sw.offset) if plan else None
        if mt is None:
            continue
        d.add(*switch_items(sw, mt, scale))
        p = switch_point(mt, scale)
        style = f"link_{i % 6}"
        for lid in sw.controls:
            if lid in lights and sw.kind != "master":
                q = lights[lid].position
                links.append(link(p, (q.x, q.y), style))
        if sw.h != 900:
            cands.append(label_spots(mt, f"h{sw.h}", scale, depth=6))
    d.add(*links)
    labels = place_labels(cands, scale, [])
    d.add(*labels)
    place(page, d, lay.field, scale)
    soft = [
        f"Лист 18: подписи «{a.text}» и «{b.text}» налезают" for a, b in overlaps(labels, scale)
    ]

    mm = PT_PER_MM
    x0, w, y = _side(lay.side)
    sm = _sample_mount()
    from app.generator.design import Switch

    def sample(kind: str, keys: int) -> list[Item]:
        s = Switch(id="x", room_id="x", wall_id="x", offset=0, keys=keys, kind=kind)  # type: ignore[arg-type]
        return switch_items(s, sm, 50)

    rows: list[tuple[list[Item], str]] = [
        (sample("single", 1), "выключатель одноклавишный, h 900"),
        (sample("single", 2), "выключатель двухклавишный"),
        (sample("pass", 1), "проходной выключатель"),
        (sample("master", 1), "мастер-выключатель «выключить всё»"),
        ([link((0, 150), (600, 150), "link_0", 0.3)], "группа включения: выключатель и его свет"),
    ]
    present = {(s.kind, s.keys) for s in el.switches}
    rows = [r for r in rows if r[1].startswith("группа") or _present(r[1], present)]
    y = _legend(page, x0, y, w, rows)
    counts = Counter(s.kind for s in el.switches)
    notes = [
        "1. Выключатели h 900 от чистого пола, у кровати h 700, со стороны ручки двери,"
        " не ближе 100 мм к наличнику.",
        "2. Санузел: выключатель снаружи у двери; если внутри, то IP44 и дальше 600 мм от воды.",
        f"3. Всего: одиночных {counts['single']}, проходных {counts['pass']},"
        f" мастер {counts['master']}.",
    ]
    side_text(page, x0, y, w, lay.side.y1 - 2 * mm, "Примечание", notes)
    return soft


def _present(label: str, present: Collection[tuple[str, int]]) -> bool:
    kinds = {k for k, _ in present}
    if label.startswith("проходной"):
        return "pass" in kinds
    if label.startswith("мастер"):
        return "master" in kinds
    if label.startswith("выключатель двух"):
        return any(n == 2 for _, n in present)
    return True


# ── лист 19 ──────────────────────────────────────────────────────────────────


def render_sockets(doc: pymupdf.Document, ctx: Context, meta: SheetMeta) -> list[str]:
    page, lay = new_sheet(doc, meta)
    scale = meta.scale or 50
    plans = analyze(ctx.model)
    d = _base(ctx, scale)
    el = ctx.design.electric
    cands: list[list[Text]] = []
    dims: list[tuple[Mount, tuple[int, int]]] = []
    for s in el.sockets:
        plan = plans.get(s.room_id)
        mt = mount(ctx.model, plan, s.wall_id, s.offset) if plan else None
        if plan is None or mt is None:
            continue
        d.add(*socket_items(s, mt, scale))
        cands.append(label_spots(mt, socket_label(s), scale))
        dims += corner_of(plan, mt)
    labels = place_padded(cands, scale)
    d.add(*corner_dims(dims, labels, scale))
    d.add(*labels)
    place(page, d, lay.field, scale)
    soft = [
        f"Лист 19: подписи «{a.text}» и «{b.text}» налезают" for a, b in overlaps(labels, scale)
    ]

    mm = PT_PER_MM
    x0, w, y = _side(lay.side)
    sm = _sample_mount()
    from app.generator.design import Socket

    def sample(purpose: str, ip: str = "IP20") -> list[Item]:
        s = Socket(id="x", room_id="x", wall_id="x", offset=0, h=300, purpose=purpose, ip=ip)  # type: ignore[arg-type]
        return socket_items(s, sm, 50)

    rows: list[tuple[list[Item], str]] = [
        (sample("general"), "розетка 220 В, «2×» сдвоенная"),
        (sample("general", "IP44"), "розетка влагозащищённая IP44"),
        (sample("lan"), "интернет (LAN) или ТВ"),
        (sample("ac"), "электровывод с подписью назначения"),
    ]
    y = _legend(page, x0, y, w, rows)
    groups = {g.id: g for g in el.groups}
    rcd = sorted({g.title for g in groups.values() if g.rcd_ma})
    notes = [
        "1. h: высота от чистого пола до центра блока, мм.",
        "2. Привязки от угла по черновой стене до центра блока, мм.",
        "3. Розетки в санузле IP44, не ближе 600 мм к ванне, душу и раковине.",
        "4. С УЗО 30 мА: " + "; ".join(rcd) + "." if rcd else "4. Группы УЗО по ведомости.",
        "5. Сечения и номиналы автоматов подбирает электрик.",
    ]
    side_text(page, x0, y, w, lay.side.y1 - 2 * mm, "Примечание", notes)
    return soft


def corner_of(plan: RoomPlan, mt: Mount) -> list[tuple[Mount, tuple[int, int]]]:
    """Привязка к ближайшему углу вдоль стены; у самого угла (до 150 мм) не нужна."""
    L = side_length(plan.rect, mt.side)
    corner_t = 0 if mt.t <= L - mt.t else L
    if abs(mt.t - corner_t) < 150:
        return []
    return [(mt, side_point(plan.rect, mt.side, corner_t))]


def corner_dims(
    dims: list[tuple[Mount, tuple[int, int]]],
    labels: list[Text],
    scale: int,
    avoid: Sequence[BaseGeometry] = (),
) -> list[Item]:
    """Размерные линии от угла до знака в одном из трёх рядов от стены, где подпись размера
    не налезает на другие. Если места нет, размер пропускается. Подписи размеров дописываются
    в labels."""
    out: list[Item] = []
    lim = 0.3 * scale * scale
    boxes = [text_box(t, scale) for t in labels] + list(avoid)
    for mt, corner in dims:
        choice: tuple[list[Item], Text] | None = None
        for row in (0.9, 2.8, 4.7):  # ряды размерных линий от стены, мм на бумаге
            off = row * scale
            a = (round(corner[0] + mt.n[0] * off), round(corner[1] + mt.n[1] * off))
            b = (round(mt.at[0] + mt.n[0] * off), round(mt.at[1] + mt.n[1] * off))
            its, ts = _dim(a, b, scale)
            for t in ts:
                box = text_box(t, scale)
                if not any(box.intersects(x) and box.intersection(x).area > lim for x in boxes):
                    choice = (its, t)
                    break
            if choice:
                break
        if choice is None:
            continue
        out += choice[0]
        boxes.append(text_box(choice[1], scale))
        labels.append(choice[1])
    return out


def place_padded(
    cands: list[list[Text]],
    scale: int,
    pad_mm: float = 0.8,
    avoid: Sequence[BaseGeometry] = (),
    inside: Sequence[BaseGeometry | None] = (),
) -> list[Text]:
    """Как place_labels, но подписи держат зазор pad_mm: вплотную они читаются слитно.
    avoid: знаки, на которые подписи не ложатся; inside[i]: где должна стоять i-я подпись."""
    pad = pad_mm * scale
    boxes: list = [a.buffer(pad / 2) for a in avoid]
    out: list[Text] = []
    for i, cs in enumerate(cands):
        area = inside[i] if i < len(inside) else None
        if area is not None:
            cs = [c for c in cs if area.contains(text_box(c, scale))] or cs
        choice = cs[0]
        for c in cs:
            b = text_box(c, scale).buffer(pad)
            if not any(b.intersects(x) for x in boxes):
                choice = c
                break
        out.append(choice)
        boxes.append(text_box(choice, scale).buffer(pad))
    return out


RENDER: dict[str, tuple[str, Callable[..., list[str]]]] = {
    "17": (LIGHTING, render_lighting),
    "18": (SWITCHES, render_switches),
    "19": (SOCKETS, render_sockets),
}
