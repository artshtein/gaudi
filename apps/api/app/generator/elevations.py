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
from app.generator.faces import Face, FaceGap
from app.generator.finish import NO_FLOOR, counter_spans, openings_on, wall_height
from app.generator.geom import Rect, Side, side_length
from app.generator.plan.measure import along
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
    face: Face | None = None


def _r(path: str) -> int:
    return int(rule("finish", path))


def developed(plan: RoomPlan, face: Face) -> bool:
    """Стену можно развернуть. Нельзя узкий выступ, размер которого на листе не поместится, и
    вторую грань той же стены модели с той же стороны: её не отличить в Elevation."""
    if plan.is_rect:
        return True
    twin = next(f for f in plan.faces if (f.wall_id, f.side) == (face.wall_id, face.side))
    return face.length >= CHAIN_GAP * _r("elevations.min_scale") and twin is face


def wall_order(plan: RoomPlan) -> list[Face]:
    """Стены по часовой стрелке, начиная со стены с дверью (как дизайнер входит в комнату)."""
    faces = [f for f in plan.faces if developed(plan, f)]
    doors = [
        (g.order, i) for i, f in enumerate(faces) for g in f.gaps if g.kind in ("door", "arch")
    ]
    i = min(doors)[1] if doors else 0
    return faces[i:] + faces[:i]


def wall_number(plan: RoomPlan, face: Face) -> int:
    """Номер стены в помещении по часовой от двери, начиная с 1."""
    return wall_order(plan).index(face) + 1


def face_of(plan: RoomPlan, e: Elevation) -> Face:
    """Стена, которую показывает развёртка."""
    return next(f for f in plan.faces if (f.wall_id, f.side) == (e.wall_id, e.side))


def spot(m: ApartmentModel, plan: RoomPlan, wall_id: str, offset: int) -> tuple[Face, int] | None:
    """Стена помещения и место на ней для точки, которая в модели задана стеной и отступом."""
    if got := from_wall(m, plan, wall_id, offset):
        side, t = got
        for f in plan.faces:
            if f.on_zone and f.side == side and 0 <= t - f.shift <= f.length:
                return f, t - f.shift
    w = next((x for x in m.walls if x.id == wall_id), None)
    for f in plan.faces if w else []:
        t = f.t_of(along(w, offset)) if w else 0
        if wall_id in f.walls and 0 <= t <= f.length:
            return f, t
    return None


def _hinge(m: ApartmentModel, face: Face, g: FaceGap) -> int | None:
    """Край проёма с петлями; None у раздвижных и проёмов без полотна."""
    o = next(x for x in m.openings if x.id == g.opening_id)
    if g.kind not in ("door", "balcony_door") or o.swing in ("sliding", "none"):
        return None
    w = next(x for x in m.walls if x.id == o.wall_id)
    t = face.t_of(along(w, o.offset if o.swing.startswith("left") else o.offset + o.width))
    return g.t0 if abs(t - g.t0) <= abs(t - g.t1) else g.t1


def view(m: ApartmentModel, plan: RoomPlan, where: Side | Face, design: DesignModel) -> View:
    """Вид стены; для стороны комнаты: самая длинная стена на ней."""
    rid = plan.room.id
    face = (
        where if isinstance(where, Face) else plan.face_at(where, 0, side_length(plan.rect, where))
    )
    if face is None:
        raise ValueError(f"у стороны {where} помещения {rid} нет стены")
    L = face.length
    H = wall_height(m, design, rid)
    v = View(rid, face.side, face.wall_id, L, H, face=face)
    for w in design.walls_finish:
        if w.room_id == rid and plan.face_with(w.wall_id, w.a) == face:
            a, b = w.a - face.base, w.b - face.base
            v.zones.append(Box(a, w.h0, b, w.h1, w.code, w.zone, w.area_m2))
    ops = {o.id for o in m.openings}
    for g, shape in zip(
        [g for g in face.gaps if g.opening_id in ops], openings_on(m, plan, face), strict=True
    ):
        x0, y0, x1, y1 = (round(c) for c in shape.bounds)
        v.openings.append(Box(x0, y0, x1, y1, kind=g.kind, hinge=_hinge(m, face, g)))
    for f in design.furniture:
        if f.room_id == rid and (near := face.near(footprint(f), NEAR_WALL)):
            v.furniture.append(Box(near[0], 0, near[1], f.size.h, kind=f.type))
    if design.kitchen:  # верхние шкафы над фартуком, только вдоль этой стены
        k = design.kitchen
        y0 = k.counter_h + _r("walls.backsplash_h")
        for a, b in counter_spans(plan, face, design):
            v.furniture.append(Box(a, y0, b, min(y0 + k.upper_h, H), kind="kitchen_upper"))
    el = design.electric
    for s in el.sockets:
        got = spot(m, plan, s.wall_id, s.offset) if s.room_id == rid else None
        if got and got[0] == face:
            kind = SOCKET_MARK.get(s.purpose, "socket")
            v.marks.append(Mark(got[1], s.h, kind, f"{s.count}×" if s.count > 1 else ""))
    for sw in el.switches:
        got = spot(m, plan, sw.wall_id, sw.offset) if sw.room_id == rid else None
        if got and got[0] == face:
            v.marks.append(Mark(got[1], sw.h, "switch"))
    for p in design.plumbing:
        got = spot(m, plan, p.wall_id, p.offset) if p.room_id == rid and p.wall_id else None
        if not got or got[0] != face:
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
        if face.near(Rect(q[0], q[1], q[0] + 1, q[1] + 1), _r("elevations.wall_light_near")):
            t = min(max(face.t_of(q), 0), L)
            # свет зеркала и его вывод в одной точке: показываем вывод, его и делает электрик
            if not any(
                k.kind == "output" and k.h == x.h and abs(k.x - t) <= SAME_X for k in v.marks
            ):
                v.marks.append(Mark(t, x.h, "light"))
    return v


def pick(
    plans: dict[str, RoomPlan], design: DesignModel, m: ApartmentModel
) -> list[tuple[str, Face, int]]:
    """Кандидаты в развёртки с приоритетом: 0 кухня и санузлы целиком, 1 стены с акцентом,
    фартуком, ТВ, шкафами, 2 с сантехникой или несколькими розетками, 3 с одной розеткой.
    Комнату сложной формы разворачиваем целиком: пустые стены у неё тоже 3."""
    out: list[tuple[str, Face, int]] = []
    for rid, plan in plans.items():
        if plan.room.type in NO_FLOOR:
            continue
        for face in wall_order(plan):
            if plan.room.type in ALL_WALLS:
                out.append((rid, face, 0))
                continue
            v = view(m, plan, face, design)
            sockets = sum(1 for mk in v.marks if mk.kind in ("socket", "output", "low"))
            if any(z.kind in ("accent", "backsplash") for z in v.zones) or any(
                f.kind in SHOWN for f in v.furniture
            ):
                out.append((rid, face, 1))
            elif sockets >= 2 or any(mk.kind in ("cold", "hot", "sewer") for mk in v.marks):
                out.append((rid, face, 2))
            elif sockets or not plan.is_rect:
                out.append((rid, face, 3))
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
    views = {(rid, i): view(m, plans[rid], face, design) for i, (rid, face, _) in enumerate(cands)}
    limit = _r("elevations.sheets")
    big, small = _r("elevations.scale"), _r("elevations.min_scale")
    w, h = field_mm
    names = {rid: p.room.name for rid, p in plans.items()}

    def ordered(keys: list[tuple[str, int]]) -> list[View]:
        return [views[k] for k in sorted(keys, key=lambda k: (order.get(k[0], 99), k[1]))]

    def fit(vs: list[View], scale: int) -> list[list[tuple[View, float, float]]] | None:
        """Укладка не больше limit листов: по порядку помещений, а не вышло, то плотная."""
        for how in (pack, pack_dense):
            sheets = how(vs, scale, w, h)
            if len(sheets) <= limit:
                return sheets
        return None

    chosen: list[tuple[str, int]] = []
    missed: list[tuple[str, int]] = []
    for prio in range(4):
        for i, (rid, _, p) in enumerate(cands):
            if p != prio:
                continue
            trial = [*chosen, (rid, i)]
            if fit(ordered(trial), small) is not None:
                chosen = trial
            elif (
                prio <= 1
                or not plans[rid].is_rect
                or (
                    prio == 2
                    and any(mk.kind in ("cold", "hot", "sewer") for mk in views[(rid, i)].marks)
                )
            ):  # кухня, санузлы, акцент, выводы воды и сложные комнаты без развёртки: дизайнеру
                missed.append((rid, i))
    todo = _missed(plans, cands, missed)
    for rid, plan in plans.items():
        narrow = [f for f in plan.faces if not developed(plan, f)]
        if narrow and plan.room.type not in NO_FLOOR:
            sizes = ", ".join(str(f.length) for f in narrow)
            todo.append(
                f"«{names[rid]}»: развёртки нет у выступов стен шириной {sizes} мм, отделка "
                "посчитана, раскладку на них показать отдельно"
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
        _, lost = chain(view(m, plans[e.room_id], face_of(plans[e.room_id], e), design), scale)
        if lost:
            todo.append(
                f"Развёртка {e.number} ({names.get(e.room_id, e.room_id)}): привязка знаков "
                f"не поместилась в цепочку, дать отдельно: {', '.join(map(str, lost))} мм от "
                "левого угла"
            )
    return out, todo


def _missed(
    plans: dict[str, RoomPlan], cands: list[tuple[str, Face, int]], missed: list[tuple[str, int]]
) -> list[str]:
    """Задача дизайнеру про стены без развёртки; у комнаты сложной формы с их номерами."""
    if not missed:
        return []
    parts = []
    for rid in dict.fromkeys(rid for rid, _ in missed):
        plan = plans[rid]
        if plan.is_rect:
            parts.append(plan.room.name)
            continue
        nums = sorted(wall_number(plan, cands[i][1]) for r, i in missed if r == rid)
        word = "стена" if len(nums) == 1 else "стены"
        parts.append(f"{plan.room.name} ({word} {', '.join(map(str, nums))})")
    return ["Развёртки не поместились на листы 23-28: " + ", ".join(dict.fromkeys(parts))]
