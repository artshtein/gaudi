"""Обмерный план как чертёж (скилл gaudi-drawing): стены, проёмы, размеры, метки, оборудование."""

import itertools
from math import atan2, degrees, hypot, pi

from shapely.geometry import Polygon
from shapely.ops import polylabel

from app.domain.apartment.model import ApartmentModel, Fixed, Opening, Room, Wall
from app.generator.drawing.layout import text_box
from app.generator.drawing.primitives import Circle, Drawing, Line, Path, Poly, Text, arc_points
from app.generator.plan.measure import (
    XY,
    Chain,
    along,
    dim_chains,
    rings,
    room_inner,
    wall_dir,
    wall_normal,
    wall_shapes,
)

# мм на бумаге
DIM_ROW1 = 4.0
DIM_ROW2 = 9.0
TICK = 1.0
EXT_OVER = 1.0
TEXT_GAP = 0.6
DIM_TEXT = 2.5
LABEL = 3.0
SMALL = 2.0

FIXED_LABEL = {
    "electric_panel": "ЩК",
    "lowvoltage_panel": "СЩ",
    "gas_pipe": "Г",
    "ac_outlet": "К",
    "water_meter": "СВ",
}


def _pt(x: float, y: float) -> tuple[int, int]:
    return round(x), round(y)


def _add(p: XY, v: XY, k: float) -> XY:
    return p[0] + v[0] * k, p[1] + v[1] * k


def readable(u: XY) -> tuple[XY, float]:
    """Направление строки, которое читается без поворота головы, и его угол против часовой."""
    deg = degrees(atan2(-u[1], u[0]))
    if deg <= -90 + 1e-6 or deg > 90 + 1e-6:
        u = (-u[0], -u[1])
        deg = degrees(atan2(-u[1], u[0]))
    return u, round(deg, 3)


def text_on_line(
    at: XY, u: XY, side: XY, text: str, size: float, scale: int, gap: float = TEXT_GAP
) -> Text:
    """Подпись по центру точки на линии, тело текста по сторону side."""
    td, ang = readable(u)
    up = (td[1], -td[0])
    g = gap * scale
    if up[0] * side[0] + up[1] * side[1] > 0:
        base = _add(at, side, g)
    else:
        base = _add(at, side, g + size * 0.75 * scale)
    return Text(_pt(*base), text, size, anchor="middle", angle=ang)


# ------------------------------------------------------------------ размеры
def _chain_items(c: Chain, scale: int) -> tuple[list, list[list[Text]]]:
    u = c.direction
    n = c.inward
    items: list = []
    texts: list[list[Text]] = []
    rows = [(DIM_ROW1, c.marks)]
    if len(c.marks) > 2:
        rows.append((DIM_ROW2, [0, c.total]))
    tw_unit = DIM_TEXT * 0.55 * scale  # ширина одной цифры, мм модели (с запасом)
    for ri, (off, marks) in enumerate(rows):
        o = off * scale
        p0, p1 = _add(_add(c.a, u, marks[0]), n, o), _add(_add(c.a, u, marks[-1]), n, o)
        items.append(Line(_pt(*p0), _pt(*p1), "dim"))
        for t in marks:
            face = _add(c.a, u, t)
            on_line = _add(face, n, o)
            k = TICK * scale
            tick_v = ((u[0] + n[0]) / 1.414, (u[1] + n[1]) / 1.414)
            items.append(
                Line(_pt(*_add(on_line, tick_v, -k)), _pt(*_add(on_line, tick_v, k)), "dim")
            )
            if ri == 0 or t in (0, c.total):
                items.append(
                    Line(
                        _pt(*_add(face, n, 0.5 * scale)),
                        _pt(*_add(on_line, n, EXT_OVER * scale)),
                        "dim",
                    )
                )
        outside_prev = False
        for s0, s1 in itertools.pairwise(marks):
            val = s1 - s0
            mid_t = (s0 + s1) / 2
            mid = _add(_add(c.a, u, mid_t), n, o)
            short = val < len(str(val)) * tw_unit + 0.8 * scale
            # короткое звено: подпись к стене, соседние короткие по очереди
            outside = short and not outside_prev and ri == 0
            outside_prev = outside
            inner_side, outer_side = n, (-n[0], -n[1])
            first, second = (outer_side, inner_side) if outside else (inner_side, outer_side)
            label = str(val)
            # запасные места: за краем звена вдоль линии
            shift = val / 2 + len(label) * tw_unit * 0.6 + 0.8 * scale
            cands = [
                text_on_line(mid, u, first, label, DIM_TEXT, scale),
                text_on_line(mid, u, second, label, DIM_TEXT, scale),
                text_on_line(_add(mid, u, -shift), u, first, label, DIM_TEXT, scale),
                text_on_line(_add(mid, u, shift), u, first, label, DIM_TEXT, scale),
                text_on_line(_add(mid, u, -shift), u, second, label, DIM_TEXT, scale),
                text_on_line(_add(mid, u, shift), u, second, label, DIM_TEXT, scale),
            ]
            texts.append(cands)
    return items, texts


# ------------------------------------------------------------------ проёмы
def _room_side(w: Wall, m: ApartmentModel) -> int:
    """+1, если по нормали стены есть помещение, иначе -1."""
    from shapely.geometry import Point

    mid = along(w, (hypot(w.end.x - w.start.x, w.end.y - w.start.y)) / 2)
    nx, ny = wall_normal(w)
    probe = Point(mid[0] + nx * (w.thickness / 2 + 300), mid[1] + ny * (w.thickness / 2 + 300))
    return (
        1 if any(Polygon([(p.x, p.y) for p in r.polygon]).contains(probe) for r in m.rooms) else -1
    )


def _opening_items(
    o: Opening, w: Wall, m: ApartmentModel, scale: int
) -> tuple[list, list[list[Text]]]:
    u, n = wall_dir(w), wall_normal(w)
    h = w.thickness / 2
    a, b = along(w, o.offset), along(w, o.offset + o.width)
    items: list = [
        Line(_pt(*_add(a, n, h)), _pt(*_add(a, n, -h)), "opening"),
        Line(_pt(*_add(b, n, h)), _pt(*_add(b, n, -h)), "opening"),
    ]
    texts: list[list[Text]] = []
    is_window = o.type == "window"
    if is_window or o.type == "balcony_door":
        for k in (-0.6, 0.0, 0.6) if is_window else (-0.6, 0.6):
            items.append(Line(_pt(*_add(a, n, h * k)), _pt(*_add(b, n, h * k)), "thin"))
    if o.type in ("door", "balcony_door") and o.swing not in ("sliding", "none"):
        inward = 1 if o.swing.endswith("_in") else -1
        hinge_at_start = o.swing.startswith("left")
        hinge, other = (a, b) if hinge_at_start else (b, a)
        face = _add(hinge, n, h * inward)
        tip = _add(face, n, o.width * inward)
        items.append(Line(_pt(*face), _pt(*tip), "opening"))
        a_tip = atan2(tip[1] - face[1], tip[0] - face[0])
        other_face = _add(other, n, h * inward)
        a_other = atan2(other_face[1] - face[1], other_face[0] - face[0])
        da = (a_other - a_tip + pi) % (2 * pi) - pi
        items.append(
            Poly(arc_points(_pt(*face), o.width, a_tip, a_tip + da), "swing", closed=False)
        )
    # подпись высот: окно наружу (где нет помещения), дверь в сторону, куда полотно не открывается
    if is_window:
        label = f"h ок {o.height} / h под {o.sill_height}"
        side_k = -_room_side(w, m)
    else:
        label = f"h пр {o.height}"
        side_k = (
            -(1 if o.swing.endswith("_in") else -1) if o.swing not in ("sliding", "none") else -1
        )
    side = (n[0] * side_k, n[1] * side_k)
    other = (-side[0], -side[1])
    mid = along(w, o.offset + o.width / 2)
    gap = 1.0 if is_window else 0.5
    texts.append(
        [
            text_on_line(_add(mid, side, h), u, side, label, SMALL, scale, gap=gap),
            text_on_line(_add(mid, side, h), u, side, label, SMALL, scale, gap=gap + 3.5),
            text_on_line(_add(mid, other, h), u, other, label, SMALL, scale, gap=gap),
        ]
    )
    return items, texts


# ------------------------------------------------------------------ оборудование
def _rect(f: Fixed) -> list[tuple[int, int]]:
    from math import cos, radians, sin

    cx, cy = f.position.x, f.position.y
    w, d = f.size.w / 2, f.size.d / 2
    a = radians(f.rotation)
    out = []
    for x, y in ((-w, -d), (w, -d), (w, d), (-w, d)):
        out.append(_pt(cx + x * cos(a) - y * sin(a), cy + x * sin(a) + y * cos(a)))
    return out


def fixed_items(f: Fixed, scale: int) -> tuple[list, list[Text]]:
    c = (f.position.x, f.position.y)
    r = _rect(f)
    t = f.type
    items: list = []
    texts: list[Text] = []
    if t in ("riser_sewer", "riser_water"):
        items.append(Circle(_pt(*c), max(f.size.w // 2, 50), t))
    elif t == "gas_pipe":
        items.append(Circle(_pt(*c), max(f.size.w // 2, 40), "gas"))
    elif t == "column":
        items.append(Poly(r, "column"))
    elif t == "vent_shaft":
        items += [Poly(r, "thin"), Poly([r[3], r[2], r[1]], "vent")]
    elif t == "vent_hole":
        items += [Poly(r, "thin"), Poly([r[0], r[1], r[3], r[2]], "vent")]
    elif t in ("radiator", "convector"):
        items += [Poly(r, "thin"), Line(r[0], r[2], "thin")]
        if t == "convector":
            items.append(Line(r[1], r[3], "thin"))
    elif t == "electric_panel":
        items.append(Poly(r, "panel"))
    elif t == "lowvoltage_panel":
        items.append(Poly(r, "panel_low"))
    else:
        items.append(Poly(r, "thin"))
    if t in FIXED_LABEL and min(f.size.w, f.size.d) / scale >= 2:
        texts.append(
            Text(
                _pt(c[0], c[1] + SMALL * 0.35 * scale), FIXED_LABEL[t], SMALL * 0.9, anchor="middle"
            )
        )
    return items, texts


# ------------------------------------------------------------------ метки помещений
def room_number(m: ApartmentModel, room: Room) -> str:
    return room.number or f"{m.rooms.index(room) + 1:02d}"


def _num_frame(t: Text, num: str, scale: int) -> Poly:
    """Рамка вокруг номера помещения в начале строки t (якорь middle)."""
    x0 = text_box(t, scale).bounds[0]
    nb = text_box(Text(t.at, num, t.size_mm, anchor="start"), scale)
    w = nb.bounds[2] - nb.bounds[0]
    pad = 0.4 * scale
    hb = t.size_mm * 0.75 * scale
    return Poly(
        [
            _pt(x0 - pad, t.at[1] + pad),
            _pt(x0 + w + pad, t.at[1] + pad),
            _pt(x0 + w + pad, t.at[1] - hb - pad),
            _pt(x0 - pad, t.at[1] - hb - pad),
        ],
        "thin",
    )


def _room_label(
    m: ApartmentModel, room: Room, scale: int, taken: list[Text]
) -> tuple[list, list[Text]]:
    """Метка: название, номер в рамке и площадь. Если не помещается, короче: номер и площадь,
    потом только номер (полностью помещение есть в экспликации)."""
    inner = Polygon(room_inner(m, room))
    if not inner.is_valid or inner.area <= 0:
        return [], []
    c = polylabel(inner, tolerance=10)
    area = f"{room.area_m2 or 0:.2f}".replace(".", ",")
    num = room_number(m, room)
    lim = 0.3 * scale * scale
    taken_boxes = [text_box(t, scale) for t in taken]

    def free(ts: list[Text]) -> bool:
        for t in ts:
            b = text_box(t, scale)
            if not inner.contains(b):
                return False
            if any(b.intersects(x) and b.intersection(x).area > lim for x in taken_boxes):
                return False
        return True

    step = 4 * scale
    shifts = [(0, 0), (0, -step), (0, step), (-step, 0), (step, 0), (0, -2 * step), (0, 2 * step)]
    for size in (LABEL, 2.5, 2.0):
        for dx, dy in shifts:
            x, y = c.x + dx, c.y + dy
            name = Text(_pt(x, y - 0.3 * size * scale), room.name, size, anchor="middle", bold=True)
            info = Text(
                _pt(x, y + 1.2 * size * scale), f"{num}   {area} м²", size * 0.85, anchor="middle"
            )
            if free([name, info]):
                return [_num_frame(info, num, scale)], [name, info]
    for size in (2.5, 2.0):
        for dx, dy in shifts:
            info = Text(_pt(c.x + dx, c.y + dy), f"{num}   {area} м²", size, anchor="middle")
            if free([info]):
                return [_num_frame(info, num, scale)], [info]
            only = Text(_pt(c.x + dx, c.y + dy), num, size, anchor="middle")
            if free([only]):
                return [_num_frame(only, num, scale)], [only]
    only = Text(_pt(c.x, c.y), num, 2.0, anchor="middle")
    return [_num_frame(only, num, scale)], [only]


# ------------------------------------------------------------------ лист целиком
def place_labels(candidates: list[list[Text]], scale: int, taken: list[Text]) -> list[Text]:
    """Жадно: каждой подписи первое место, где она не налезает на уже поставленные."""
    lim = 0.3 * scale * scale
    boxes = [text_box(t, scale) for t in taken]
    placed: list[Text] = []
    for cands in candidates:
        choice = cands[0]
        for c in cands:
            b = text_box(c, scale)
            if not any(b.intersects(x) and b.intersection(x).area > lim for x in boxes):
                choice = c
                break
        placed.append(choice)
        boxes.append(text_box(choice, scale))
    return placed


def measure_drawing(m: ApartmentModel, scale: int) -> tuple[Drawing, list[Text]]:
    """Чертёж обмерного плана и список всех подписей (для проверки наложений)."""
    d = Drawing()
    shapes = wall_shapes(m)
    for r in rings(shapes.partition):
        d.add(Path(r, "wall_partition"))
    for r in rings(shapes.bearing):
        d.add(Path(r, "wall_bearing"))
    walls = {w.id: w for w in m.walls}
    fixed_texts: list[Text] = []
    for f in m.fixed:
        items, ts = fixed_items(f, scale)
        d.add(*items)
        fixed_texts += ts
    candidates: list[list[Text]] = []
    for o in m.openings:
        if o.wall_id in walls:
            items, cs = _opening_items(o, walls[o.wall_id], m, scale)
            d.add(*items)
            candidates += cs
    for c in dim_chains(m):
        items, cs = _chain_items(c, scale)
        d.add(*items)
        candidates += cs
    texts = fixed_texts + place_labels(candidates, scale, fixed_texts)
    for room in m.rooms:
        items, ts = _room_label(m, room, scale, texts)
        d.add(*items)
        texts += ts
    d.add(*texts)
    return d, texts


def base_drawing(m: ApartmentModel, scale: int) -> Drawing:
    """Подложка для листов 5-7: стены, проёмы с распашкой, оборудование, без размеров и подписей."""
    d = Drawing()
    shapes = wall_shapes(m)
    for r in rings(shapes.partition):
        d.add(Path(r, "wall_partition"))
    for r in rings(shapes.bearing):
        d.add(Path(r, "wall_bearing"))
    walls = {w.id: w for w in m.walls}
    for f in m.fixed:
        items, _ = fixed_items(f, scale)
        d.add(*items)
    for o in m.openings:
        if o.wall_id in walls:
            items, _ = _opening_items(o, walls[o.wall_id], m, scale)
            d.add(*items)
    return d


def room_labels(m: ApartmentModel, scale: int, taken: list[Text]) -> tuple[list, list[Text]]:
    """Метки помещений (название, номер, площадь), не налезающие на уже поставленные подписи."""
    items: list = []
    texts: list[Text] = []
    for room in m.rooms:
        its, ts = _room_label(m, room, scale, taken + texts)
        items += its
        texts += ts
    return items, texts
