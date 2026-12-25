"""Шаг 9 пайплайна: развёртки стен (план G5, задача 3; docs/GENERATOR.md 3).

Вид стены изнутри помещения: x вдоль стены слева направо (как сторона помещения по часовой
стрелке), y вверх от чистого пола. Всё берётся из DesignModel, вид пересчитывается при отрисовке.
Развёртки раскладываются по листам 23-28 полками; если не помещаются при 1:25, пробуем 1:30.
"""

from dataclasses import dataclass, field

from app.domain.apartment.model import ApartmentModel
from app.generator.analyze import RoomPlan
from app.generator.checks import footprint
from app.generator.design import DesignModel, Elevation
from app.generator.finish import NO_FLOOR, counter_spans, openings_on, wall_height
from app.generator.geom import SIDES, Rect, Side, side_length, to_side, world_to_local
from app.generator.lighting import _handle_end
from app.generator.rules import rule
from app.generator.sockets import BATH_ROOMS
from app.generator.walls import NEAR_WALL, from_wall

ALL_WALLS = (*BATH_ROOMS, "kitchen", "kitchen_living")
SHOWN = ("wardrobe", "wardrobe_sliding", "tv_unit", "bed_double", "desk", "kids_desk", "shelving")
FIRST_SHEET = 23
# как на листах 19-20: вывод кабеля и слаботочка не розетки 220 В
SOCKET_MARK = {
    "ac": "output",
    "hood": "output",
    "mirror": "output",
    "thermostat": "output",
    "lan": "low",
    "tv_antenna": "low",
}
# поля вокруг развёртки на листе, мм бумаги: слева и справа размеры и подписи, сверху заголовок
PAD_X, PAD_TOP, PAD_BOTTOM, GAP = 6.0, 10.0, 12.0, 6.0


@dataclass
class Box:
    x0: int
    y0: int
    x1: int
    y1: int
    label: str = ""
    kind: str = ""
    area: float = 0.0
    hinge: int | None = None  # x края с петлями у двери; None у раздвижных и без полотна


@dataclass
class Mark:
    x: int
    h: int
    kind: str  # socket, output, low, switch, cold, hot, sewer, light
    label: str = ""
    anchor: int | None = None  # x привязки в цепочке, если знак нарисован со сдвигом от неё

    @property
    def at(self) -> int:
        return self.x if self.anchor is None else self.anchor


@dataclass
class View:
    room_id: str
    side: Side
    wall_id: str
    length: int
    height: int
    zones: list[Box] = field(default_factory=list)  # label: код ОТ-n, kind: зона
    openings: list[Box] = field(default_factory=list)  # kind: door, window, …
    furniture: list[Box] = field(default_factory=list)
    marks: list[Mark] = field(default_factory=list)


def _r(path: str) -> int:
    return int(rule("finish", path))


def side_order(plan: RoomPlan) -> list[Side]:
    """Стены по часовой стрелке, начиная со стены с дверью (как дизайнер входит в комнату)."""
    sides = [s for s in SIDES if s in plan.wall_ids]
    doors = [g.side for g in plan.gaps if g.kind in ("door", "arch")]
    if doors and doors[0] in sides:
        i = sides.index(doors[0])
        sides = sides[i:] + sides[:i]
    return sides


def view(m: ApartmentModel, plan: RoomPlan, side: Side, design: DesignModel) -> View:
    rid = plan.room.id
    L = side_length(plan.rect, side)
    H = wall_height(m, design, rid)
    wall_id = plan.wall_ids[side]
    v = View(rid, side, wall_id, L, H)
    for w in design.walls_finish:
        if w.room_id == rid and w.wall_id == wall_id:
            v.zones.append(Box(w.a, w.h0, w.b, w.h1, w.code, w.zone, w.area_m2))
    ops = {o.id: o for o in m.openings}
    for g, shape in zip(
        [g for g in plan.gaps if g.side == side and g.opening_id in ops],
        openings_on(m, plan, side),
        strict=True,
    ):
        x0, y0, x1, y1 = (round(c) for c in shape.bounds)
        handle = _handle_end(m, plan, g) if g.kind in ("door", "balcony_door") else None
        hinge = None if handle is None else (x0 if handle == g.t1 else x1)
        v.openings.append(Box(x0, y0, x1, y1, kind=g.kind, hinge=hinge))
    for f in design.furniture:
        if f.room_id != rid:
            continue
        t0, t1, d0, _ = world_to_local(plan.rect, side, footprint(f))
        if d0 > NEAR_WALL or t1 <= 0 or t0 >= L:
            continue
        v.furniture.append(Box(max(t0, 0), 0, min(t1, L), f.size.h, kind=f.type))
    if design.kitchen:  # верхние шкафы над фартуком, только вдоль этой стены
        k = design.kitchen
        y0 = k.counter_h + _r("walls.backsplash_h")
        for a, b in counter_spans(plan, side, design):
            v.furniture.append(Box(a, y0, b, min(y0 + k.upper_h, H), kind="kitchen_upper"))
    el = design.electric
    for s in el.sockets:
        got = from_wall(m, plan, s.wall_id, s.offset) if s.room_id == rid else None
        if got and got[0] == side:
            kind = SOCKET_MARK.get(s.purpose, "socket")
            v.marks.append(Mark(got[1], s.h, kind, f"{s.count}×" if s.count > 1 else ""))
    for sw in el.switches:
        got = from_wall(m, plan, sw.wall_id, sw.offset) if sw.room_id == rid else None
        if got and got[0] == side:
            v.marks.append(Mark(got[1], sw.h, "switch"))
    for p in design.plumbing:
        got = from_wall(m, plan, p.wall_id, p.offset) if p.room_id == rid and p.wall_id else None
        if not got or got[0] != side:
            continue
        # в модели у прибора одна точка: холодную и горячую рисуем рядом, чтобы обе были
        # видны, а привязку в цепочке даём к центру прибора, как на листе 12
        water = [o for o in p.outlets if o.kind != "sewer"]
        for o in p.outlets:
            dx = 0 if o.kind == "sewer" else round((water.index(o) - (len(water) - 1) / 2) * 150)
            at = min(max(got[1] + dx, 0), L)  # у угла знак не уходит за стену
            v.marks.append(Mark(at, o.h, o.kind, anchor=got[1] if at != got[1] else None))
    for x in el.lights:
        if x.room_id != rid or x.kind != "wall" or x.h is None:
            continue
        q = (x.position.x, x.position.y)
        _, _, d0, _ = world_to_local(plan.rect, side, Rect(q[0], q[1], q[0] + 1, q[1] + 1))
        if d0 <= _r("elevations.wall_light_near"):
            t = to_side(plan.rect, side, q)
            # свет зеркала и его вывод в одной точке: показываем вывод, его и делает электрик
            if not any(
                k.kind == "output" and k.h == x.h and abs(k.x - t) <= SAME_X for k in v.marks
            ):
                v.marks.append(Mark(t, x.h, "light"))
    return v


def pick(
    plans: dict[str, RoomPlan], design: DesignModel, m: ApartmentModel
) -> list[tuple[str, Side, int]]:
    """Кандидаты в развёртки с приоритетом: 0 кухня и санузлы целиком, 1 стены с акцентом,
    фартуком, ТВ, шкафами, 2 с сантехникой или несколькими розетками, 3 с одной розеткой."""
    out: list[tuple[str, Side, int]] = []
    for rid, plan in plans.items():
        if not plan.is_rect or plan.room.type in NO_FLOOR:
            continue
        for side in side_order(plan):
            if plan.room.type in ALL_WALLS:
                out.append((rid, side, 0))
                continue
            v = view(m, plan, side, design)
            sockets = sum(1 for mk in v.marks if mk.kind in ("socket", "output", "low"))
            if any(z.kind in ("accent", "backsplash") for z in v.zones) or any(
                f.kind in SHOWN for f in v.furniture
            ):
                out.append((rid, side, 1))
            elif sockets >= 2 or any(mk.kind in ("cold", "hot", "sewer") for mk in v.marks):
                out.append((rid, side, 2))
            elif sockets:
                out.append((rid, side, 3))
    return out


CHAIN_GAP, ROW_STEP = 6, 5  # мм бумаги: меньше размер не поместится; шаг рядов цепочки
SAME_X = 10  # мм: знаки над одной точкой (розетка под бра) делят одну привязку
MAX_ROWS = 3  # больше рядов развёртку не раздуваем, остальное дизайнеру


def _thin(xs: list[int], min_gap: int) -> list[int]:
    """Точки цепочки ближе min_gap друг к другу сливаются (размер не поместится)."""
    out = [xs[0]]
    for x in xs[1:-1]:
        if x - out[-1] >= min_gap:
            out.append(x)
    if xs[-1] - out[-1] < min_gap and len(out) > 1:
        out.pop()
    out.append(xs[-1])
    return out


def chain(v: View, scale: int) -> tuple[list[list[int]], list[int]]:
    """Ряды размерной цепочки привязок по низу стены и точки без привязки. Точки, которые в
    ряду не помещаются (соседние знаки ближе CHAIN_GAP мм на бумаге), уходят в следующий ряд
    (ревью G5, п. 7), но не дальше MAX_ROWS: оставшиеся возвращаются, их даёт дизайнер.
    Знак у угла (ближе CHAIN_GAP) встаёт в ряд коротким крайним размером, подпись которого
    выносится за стену (plan/elevation.py), если до соседней точки ряда не меньше CHAIN_GAP.
    Без знаков рядов нет: цепочка повторила бы общий размер."""
    L, gap = v.length, CHAIN_GAP * scale
    left = sorted({mk.at for mk in v.marks if 0 < mk.at < L})
    rows: list[list[int]] = []
    while left and len(rows) < MAX_ROWS:
        mid = [x for x in left if gap <= x <= L - gap]
        row = _thin([0, *mid, L], gap)
        lo = [x for x in left if x < gap]
        if lo and row[1] - lo[-1] >= gap:
            row.insert(1, lo[-1])
        hi = [x for x in left if x > L - gap]
        if hi and hi[0] - row[-2] >= gap:
            row.insert(len(row) - 1, hi[0])
        placed = row[1:-1]
        if not placed:  # две точки у одного угла ближе gap друг к другу: дальше не поставить
            break
        rows.append(row)
        # знак в пределах SAME_X от уже привязанного читается по той же размерной линии
        left = [x for x in left if all(abs(x - p) > SAME_X for p in placed)]
    return rows, left


def chain_rows(v: View, scale: int) -> list[list[int]]:
    return chain(v, scale)[0]


def size_mm(v: View, scale: int) -> tuple[float, float]:
    """Место развёртки на листе с полями, мм бумаги; каждый лишний ряд цепочки ниже на шаг."""
    extra = ROW_STEP * max(len(chain_rows(v, scale)) - 1, 0)
    return v.length / scale + 2 * PAD_X, v.height / scale + PAD_TOP + PAD_BOTTOM + extra


def pack(
    views: list[View], scale: int, w: float, h: float
) -> list[list[tuple[View, float, float]]]:
    """Полки: развёртки слева направо, новая полка, когда не влезает по ширине, новый лист по высоте.
    Возвращает листы: [(вид, x, y мм от левого верхнего угла поля)]."""
    sheets: list[list[tuple[View, float, float]]] = [[]]
    x = y = row_h = 0.0
    for v in views:
        vw, vh = size_mm(v, scale)
        if x > 0 and x + vw > w:
            x, y, row_h = 0.0, y + row_h + GAP, 0.0
        if y > 0 and y + vh > h:
            sheets.append([])
            x = y = row_h = 0.0
        sheets[-1].append((v, x, y))
        x += vw + GAP
        row_h = max(row_h, vh)
    return [s for s in sheets if s]


def pack_dense(
    views: list[View], scale: int, w: float, h: float
) -> list[list[tuple[View, float, float]]]:
    """То же плотнее: развёртка встаёт на первую полку, где ещё есть место, в том числе на
    прежних листах. Порядок помещений при этом сбивается, поэтому только если иначе не влезает.
    Виды листа идут полка за полкой: pack() по ним на листе повторяет ту же укладку."""
    sheets: list[list[list[View]]] = []

    def fits(shelves: list[list[View]]) -> bool:
        sizes = [[size_mm(v, scale) for v in s] for s in shelves]
        wide = all(sum(vw for vw, _ in s) + GAP * (len(s) - 1) <= w for s in sizes)
        high = sum(max(vh for _, vh in s) for s in sizes) + GAP * (len(sizes) - 1)
        return wide and high <= h

    for v in views:
        for sheet in sheets:
            shelf = next(
                (i for i, s in enumerate(sheet) if fits([*sheet[:i], [*s, v], *sheet[i + 1 :]])),
                None,
            )
            if shelf is not None:
                sheet[shelf].append(v)
                break
            if fits([*sheet, [v]]):
                sheet.append([v])
                break
        else:
            sheets.append([[v]])
    return [pack([v for shelf in sheet for v in shelf], scale, w, h)[0] for sheet in sheets]


def run(
    m: ApartmentModel,
    plans: dict[str, RoomPlan],
    design: DesignModel,
    field_mm: tuple[float, float],
) -> tuple[list[Elevation], list[str]]:
    """Набирает стены по приоритету, пока они помещаются на листы 23-28 в мелком масштабе;
    потом берёт крупный масштаб, если всё влезает и в нём. Порядок на листах по помещениям."""
    order = {r.id: i for i, r in enumerate(m.rooms)}
    cands = pick(plans, design, m)
    views = {(rid, side): view(m, plans[rid], side, design) for rid, side, _ in cands}
    limit = _r("elevations.sheets")
    big, small = _r("elevations.scale"), _r("elevations.min_scale")
    w, h = field_mm
    names = {rid: p.room.name for rid, p in plans.items()}

    def ordered(keys: list[tuple[str, Side]]) -> list[View]:
        pos = {k: i for i, (rid, side, _) in enumerate(cands) for k in [(rid, side)]}
        return [views[k] for k in sorted(keys, key=lambda k: (order.get(k[0], 99), pos[k]))]

    def fit(vs: list[View], scale: int) -> list[list[tuple[View, float, float]]] | None:
        """Укладка не больше limit листов: по порядку помещений, а не вышло, то плотная."""
        for how in (pack, pack_dense):
            sheets = how(vs, scale, w, h)
            if len(sheets) <= limit:
                return sheets
        return None

    chosen: list[tuple[str, Side]] = []
    missed: list[str] = []
    for prio in range(4):
        for rid, side, p in cands:
            if p != prio:
                continue
            trial = [*chosen, (rid, side)]
            if fit(ordered(trial), small) is not None:
                chosen = trial
            elif prio <= 1 or (
                prio == 2
                and any(mk.kind in ("cold", "hot", "sewer") for mk in views[(rid, side)].marks)
            ):  # кухня, санузлы, акцент и выводы воды без развёртки уходят дизайнеру
                missed.append(names.get(rid, rid))
    todo = (
        ["Развёртки не поместились на листы 23-28: " + ", ".join(dict.fromkeys(missed))]
        if missed
        else []
    )
    vs = ordered(chosen)
    scale, sheets = big, fit(vs, big)
    if sheets is None:
        scale, sheets = small, fit(vs, small)
    out: list[Elevation] = []
    for i, sheet in enumerate(sheets or []):
        for v, _, _ in sheet:
            out.append(
                Elevation(
                    id=f"e{len(out) + 1}",
                    room_id=v.room_id,
                    wall_id=v.wall_id,
                    side=v.side,
                    number=f"Р{len(out) + 1}",
                    sheet=str(FIRST_SHEET + i),
                    scale=scale,
                )
            )
    for e in out:
        _, lost = chain(views[(e.room_id, e.side)], scale)
        if lost:
            todo.append(
                f"Развёртка {e.number} ({names.get(e.room_id, e.room_id)}): привязка знаков "
                f"не поместилась в цепочку, дать отдельно: {', '.join(map(str, lost))} мм от "
                "левого угла"
            )
    return out, todo


def wall_number(plan: RoomPlan, side: Side) -> int:
    """Номер стены в помещении по часовой от двери, начиная с 1."""
    return side_order(plan).index(side) + 1
