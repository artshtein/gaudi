"""Шаг 6 пайплайна: электрика и свет (план G3, задача 4; docs/GENERATOR.md 3.2, 6.1).

run() ставит розетки, свет и выключатели, раскладывает их по группам. check() заново по
DesignModel проверяет H7 (где стоят розетки), H8 (выключатели) и H10 (сколько розеток).
"""

from typing import Any

from app.domain.apartment.model import ApartmentModel
from app.generator import lighting, sockets
from app.generator.analyze import RoomPlan
from app.generator.checks import DOUBLE_BEDS, Violation, footprint
from app.generator.design import DesignModel, Group, Socket
from app.generator.furnish import Furnished
from app.generator.geom import side_length, world_to_local
from app.generator.lighting import BEDS, _bed_ends, _handle_end
from app.generator.rules import rule
from app.generator.sheets.zones import renamed
from app.generator.sockets import BATH_ROOMS, KITCHEN_NEIGHBOURS, WET_ITEMS, counted, norm
from app.generator.walls import NEAR_WALL, OPEN_BELOW, face_point, from_wall
from app.generator.zoning import HABITABLE

WET_GROUP_ROOMS = (*BATH_ROOMS, "kitchen", "kitchen_living")
HEAVY = ("под варочную панель", "под духовой шкаф", "под посудомойку", "под стиральную машину")
LOW_VOLTAGE = ("lan", "tv_antenna")
APPLIANCE_TITLES = {
    "под варочную панель": "варочная панель",
    "под духовой шкаф": "духовой шкаф",
    "под посудомойку": "посудомоечная машина",
    "под стиральную машину": "стиральная машина",
    "кондиционер": "кондиционер",
}
COUNTER = ("kitchen_counter", "hood")
LIGHT_ROOMS_PER_GROUP = 3


def _r(path: str) -> int:
    return int(rule("electric", path))


def groups(design: DesignModel, plans: dict[str, RoomPlan], names: dict[str, str]) -> list[Group]:
    """Группы щита: свет по 2-3 помещения, розетки по помещению, столешница и мощные приборы
    отдельно; влажные помещения, кухня и стиральная с УЗО 30 мА."""
    el = design.electric
    rcd = _r("safety.rcd_wet_ma")
    out: list[Group] = []

    def add(kind: str, title: str, wet: bool) -> str:
        gid = f"g{len(out) + 1}"
        out.append(Group(id=gid, kind=kind, title=title, rcd_ma=rcd if wet else None))  # type: ignore[arg-type]
        return gid

    order = [rid for rid in plans if any(x.room_id == rid for x in el.lights)]
    for i in range(0, len(order), LIGHT_ROOMS_PER_GROUP):
        chunk = order[i : i + LIGHT_ROOMS_PER_GROUP]
        gid = add("light", "Свет: " + ", ".join(names[r] for r in chunk), False)
        for x in el.lights:
            if x.room_id in chunk:
                x.group = gid
    by_room: dict[str, str] = {}
    counter: str | None = None
    for s in el.sockets:
        if s.purpose in LOW_VOLTAGE:
            continue
        room_type = plans[s.room_id].room.type
        wet = room_type in WET_GROUP_ROOMS
        if (s.purpose == "appliance" and s.why in HEAVY) or s.purpose in ("washer", "ac"):
            title = f"{names[s.room_id]}: {APPLIANCE_TITLES.get(s.why, s.why)}"
            heavy_wet = s.purpose == "washer" or "посудомойку" in s.why or "стиральную" in s.why
            s.group = add("appliance", title, heavy_wet or room_type in BATH_ROOMS)
        elif s.purpose in COUNTER or (s.purpose == "appliance" and room_type != "bathroom"):
            if counter is None:
                counter = add("sockets", "Кухня: розетки над столешницей", True)
            s.group = counter
        else:
            if s.room_id not in by_room:
                by_room[s.room_id] = add("sockets", f"Розетки: {names[s.room_id]}", wet)
            s.group = by_room[s.room_id]
    return out


def run(ctx: Any, furnished: Furnished) -> list[str]:
    design: DesignModel = ctx.design
    m: ApartmentModel = ctx.model
    plans = furnished.plans
    for p in plans.values():
        if not p.has_zone and p.room.type in (*HABITABLE, "kitchen", "kitchen_living"):
            design.designer_todo.append(
                f"«{p.room.name}» сложной формы: электрику расставит дизайнер"
            )
    out, notes = sockets.place(m, plans, design, ctx.profile)
    lights = lighting.lights(m, plans, design, out, ctx.profile)
    switches, sw_notes = lighting.switches(m, plans, design, out, lights, ctx.profile)
    design.electric.sockets = out
    design.electric.lights = lights
    design.electric.switches = switches
    names = {r.id: r.name for r in renamed(ctx).rooms}  # группы щита подписаны как на листах
    design.electric.groups = groups(design, plans, names)
    return notes + sw_notes


# ── проверки H7, H8, H10 ────────────────────────────────────────────────────


def _h7(m: ApartmentModel, plans: dict[str, RoomPlan], design: DesignModel) -> list[Violation]:
    out: list[Violation] = []
    corner = _r("socket.from_corner_min")
    water = _r("socket.from_water_min")
    sink_min = _r("socket.from_sink_kitchen_min")
    above = _r("socket.above_furniture_min")
    for s in design.electric.sockets:
        plan = plans.get(s.room_id)
        if plan is None or not plan.has_zone:
            continue
        name = plan.room.name

        def bad(text: str, s: Socket = s, name: str = name) -> None:
            out.append(Violation("H7", s.room_id, f"«{name}»: розетка {text}", (s.id,)))

        got = from_wall(m, plan, s.wall_id, s.offset)
        if got is None:
            bad("не на стене помещения")
            continue
        side, t = got
        L = side_length(plan.rect, side)
        if t < corner or t > L - corner:
            bad(f"ближе {corner} мм к углу")
        if any(g.side == side and g.t0 - corner < t < g.t1 + corner for g in plan.gaps):
            bad(f"ближе {corner} мм к откосу")
        x, y = face_point(m, s.wall_id, s.offset, s.room_id)
        for f in design.furniture:
            if f.room_id != s.room_id:
                continue
            r = footprint(f)
            dist = max(r.x0 - x, x - r.x1, r.y0 - y, y - r.y1, 0)
            if f.type in WET_ITEMS and s.purpose != "mirror" and dist < water:
                bad(f"ближе {water} мм к воде", s)
            if f.type == "kitchen_sink" and dist < sink_min:
                bad(f"над мойкой или ближе {sink_min} мм к ней")
            if f.size.h + above <= s.h or (f.type in OPEN_BELOW and s.h < f.size.h):
                continue
            if s.purpose == "appliance" and f.type in KITCHEN_NEIGHBOURS:
                continue
            t0, t1, d0, _ = world_to_local(plan.rect, side, r)
            if d0 <= NEAR_WALL and t0 < t < t1:
                bad("за мебелью")
    return out


def _h8(m: ApartmentModel, plans: dict[str, RoomPlan], design: DesignModel) -> list[Violation]:
    out: list[Violation] = []
    el = design.electric
    max_keys = _r("switch.max_keys")
    for k in el.switches:
        plan = plans.get(k.room_id)
        if plan is None:
            continue
        name = plan.room.name
        if k.keys > max_keys:
            out.append(Violation("H8", k.room_id, f"«{name}»: у выключателя больше {max_keys} клавиш", (k.id,)))  # fmt: skip
        got = from_wall(m, plan, k.wall_id, k.offset)
        if got is None:
            out.append(Violation("H8", k.room_id, f"«{name}»: выключатель не на стене", (k.id,)))
            continue
        side, t = got
        for g in plan.gaps:
            handle = _handle_end(m, plan, g) if g.kind == "door" else None
            if g.side != side or handle is None or not g.swing_in:
                continue
            hinge = g.t0 if handle == g.t1 else g.t1
            behind = (t < g.t0) if hinge == g.t0 else (t > g.t1)
            if behind and abs(t - hinge) < (g.t1 - g.t0) + 50:
                out.append(Violation("H8", k.room_id, f"«{name}»: выключатель за открытой дверью, не со стороны ручки", (k.id,)))  # fmt: skip
    for bed in design.furniture:
        if bed.type not in DOUBLE_BEDS:
            continue
        plan = plans.get(bed.room_id)
        if plan is None or not plan.has_zone:
            continue
        general = {x.id for x in el.lights if x.room_id == bed.room_id and x.scenario == "general"}
        r = footprint(bed).inflate(800)
        ok = False
        for k in el.switches:
            if k.room_id != bed.room_id or not general & set(k.controls):
                continue
            x, y = face_point(m, k.wall_id, k.offset, k.room_id)
            ok = ok or (r.x0 <= x <= r.x1 and r.y0 <= y <= r.y1)
        if not ok:
            out.append(Violation("H8", bed.room_id, f"«{plan.room.name}»: свет не выключить от кровати", (bed.id,)))  # fmt: skip
    return out


def _h10(plans: dict[str, RoomPlan], design: DesignModel) -> list[Violation]:
    out: list[Violation] = []
    el = design.electric
    for rid, plan in plans.items():
        if not plan.has_zone:
            continue
        name = plan.room.name
        need, have = norm(plan), counted(el.sockets, rid)
        if have < need:
            out.append(Violation("H10", rid, f"«{name}»: розеток {have}, по норме {need}"))
        mine = [s for s in el.sockets if s.room_id == rid]
        own = [f for f in design.furniture if f.room_id == rid]

        def short(what: str, have: int, need: int, name: str = name, rid: str = rid) -> None:
            if have < need:
                out.append(Violation("H10", rid, f"«{name}»: {what}: {have} из {need}"))

        sides = sum(len(_bed_ends(plan.rect, f)) for f in own if f.type in BEDS)
        short("розетки у кроватей", sum(s.purpose == "bedside" for s in mine), sides)
        desks = sum(f.type in ("desk", "kids_desk") for f in own)
        short("розетки у рабочих столов", sum(s.purpose == "desk" for s in mine), desks)
        tvs = sum(f.type == "tv_unit" for f in own)
        short("розетки за телевизором", sum(s.purpose == "tv" for s in mine), tvs)
        if any(f.type.startswith("kitchen_") for f in own):
            need_k = int(rule("electric", "count.kitchen_counter_min"))
            have_k = sum(s.count for s in mine if s.purpose == "kitchen_counter")
            short("гнёзд над столешницей", have_k, need_k)
    return out


def check(m: ApartmentModel, plans: dict[str, RoomPlan], design: DesignModel) -> list[Violation]:
    if not (design.electric.sockets or design.electric.switches):
        return []
    return _h7(m, plans, design) + _h8(m, plans, design) + _h10(plans, design)
