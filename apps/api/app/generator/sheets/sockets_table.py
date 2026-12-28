"""Лист 20: ведомость розеток и выключателей (docs/EXAMPLES.md, Пример D л.19).

Сводка по классу защиты и типу блока сверху, подробный перечень по помещениям ниже.
Выключатель в санузле считается IP44 по помещению (D-039).
"""

from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass

import pymupdf

from app.generator.context import Context
from app.generator.design import Socket, Switch
from app.generator.drawing.sheet import SheetMeta, new_sheet
from app.generator.drawing.style import PT_PER_MM
from app.generator.drawing.text import fit_text, table
from app.generator.sheets.furniture import side_text
from app.generator.sheets.zones import renamed
from app.generator.sockets import BATH_ROOMS

TITLE = "Ведомость розеток и выключателей"
PURPOSE = {
    "bedside": "у кровати",
    "desk": "у рабочего стола",
    "tv": "за телевизором",
    "kitchen_counter": "над столешницей",
    "appliance": "под технику",
    "general": "общая",
    "window": "у окна",
    "router": "роутер",
    "vacuum": "робот-пылесос",
    "washer": "стиральная машина",
    "boiler": "бойлер",
    "ac": "кондиционер",
    "lan": "интернет (LAN)",
    "tv_antenna": "ТВ-антенна",
    "mirror": "зеркало с подсветкой",
    "hood": "вытяжка",
    "hair_dryer": "фен",
    "heater": "обогреватель",
    "thermostat": "терморегулятор тёплого пола",
}
SWITCH_KIND = {"single": "выключатель", "pass": "проходной", "cross": "перекрёстный",
               "master": "мастер-выключатель"}  # fmt: skip


@dataclass(frozen=True)
class Row:
    room: str
    kind: str
    purpose: str
    h: int
    ip: str
    count: int
    group: str


def _socket_kind(s: Socket) -> str:
    if s.purpose in ("lan", "tv_antenna"):
        return "слаботочная розетка"
    if s.purpose in ("ac", "hood", "mirror"):
        return "электровывод"
    if s.purpose == "thermostat":
        return "терморегулятор"
    return "розетка 220 В"


def rows(ctx: Context) -> list[Row]:
    el = ctx.design.electric
    names = {r.id: r.name for r in renamed(ctx).rooms}
    types = {r.id: r.type for r in ctx.model.rooms}
    groups = {g.id: g.title for g in el.groups}
    out = [
        Row(names.get(s.room_id, s.room_id), _socket_kind(s), PURPOSE.get(s.purpose, s.purpose),
            s.h, s.ip, s.count, groups.get(s.group or "", "")) for s in el.sockets
    ]  # fmt: skip
    lit = {x.id: x.room_id for x in el.lights}
    out += [_switch_row(k, names, types, lit) for k in el.switches]
    return out


def _switch_row(
    k: Switch, names: Mapping[str, str], types: Mapping[str, str], lit: Mapping[str, str]
) -> Row:
    ip = "IP44" if types.get(k.room_id) in BATH_ROOMS else "IP20"
    kind = f"{SWITCH_KIND.get(k.kind, k.kind)}, {k.keys} кл."
    where = list(dict.fromkeys(lit[c] for c in k.controls if c in lit))
    if k.kind == "master":
        purpose = "весь свет"
    elif where in ([], [k.room_id]):
        purpose = "свет"
    else:  # выключатель стоит не там, где свет: санузел снаружи, кухня из прихожей
        purpose = "свет: " + ", ".join(names.get(r, r) for r in where)
    return Row(names.get(k.room_id, k.room_id), kind, purpose, k.h, ip, 1, "")


def summary(rs: list[Row]) -> list[list[str]]:
    """Сводка: класс защиты, тип блока, рамка (сколько гнёзд), количество блоков."""
    c: Counter[tuple[str, str, int]] = Counter((r.ip, r.kind, r.count) for r in rs)
    return [[ip, kind, f"x{n}", str(q)] for (ip, kind, n), q in sorted(c.items())]


def render(doc: pymupdf.Document, ctx: Context, meta: SheetMeta) -> list[str]:
    page, lay = new_sheet(doc, meta)
    mm = PT_PER_MM
    rs = rows(ctx)
    soft: list[str] = []
    f = lay.field
    x0, w = f.x0 + 4 * mm, f.width - 8 * mm
    y = f.y0 + 2 * mm
    fit_text(
        page, pymupdf.Rect(x0, y, x0 + w, y + 6 * mm), "Перечень по помещениям", 9.5, bold=True
    )
    y += 7 * mm
    cols = [
        ("№", 9 * mm),
        ("Помещение", 38 * mm),
        ("Тип", 42 * mm),
        ("Назначение", 38 * mm),
        ("h, мм", 14 * mm),
        ("IP", 13 * mm),
        ("Рамка", 13 * mm),
        ("Группа", w - 167 * mm),
    ]
    body = [
        [str(i), r.room, r.kind, r.purpose, str(r.h), r.ip, f"x{r.count}", r.group]
        for i, r in enumerate(rs, 1)
    ]
    row_h = min(4.5 * mm, (f.y1 - y - 2 * mm) / (len(body) + 1))
    size = 6.5 if row_h >= 4 * mm else 5.5
    _, fits = table(page, x0, y, cols, body, row_h=row_h, size=size)
    if not fits:
        soft.append("Лист 20: текст в ведомости не помещается в ячейки")

    side = lay.side
    sx, sw = side.x0 + 3 * mm, side.width - 6 * mm
    sy = side.y0 + 3 * mm
    fit_text(page, pymupdf.Rect(sx, sy, sx + sw, sy + 7 * mm), "Сводка блоков", 9.5, bold=True)
    sy += 7 * mm
    scols = [("IP", 13 * mm), ("Тип блока", sw - 41 * mm), ("Рамка", 14 * mm), ("Шт.", 14 * mm)]
    srows = summary(rs)
    sy, _ = table(page, sx, sy, scols, srows, row_h=5 * mm, size=7)
    blocks = len(rs)
    sockets = sum(r.count for r in rs if r.kind == "розетка 220 В")
    notes = [
        f"1. Всего блоков: {blocks}, гнёзд 220 В: {sockets}.",
        "2. Рамка x2 и больше: блок из нескольких механизмов в общей рамке.",
        "3. Производителя и серию выбирает клиент; механизмы и рамки одной серии.",
        "4. Расположение по листам 18 и 19.",
    ]
    side_text(page, sx, sy + 6 * mm, sw, side.y1 - 2 * mm, "Примечание", notes)
    return soft
