"""Шаг 7 пайплайна без стен: полы, тёплый пол, плинтусы, потолки (план G4, задача 3).

Материал пола по помещениям из анкеты и концепции, направление укладки вдоль света от окна,
пороги у дверей между разными покрытиями. Тёплый пол по анкете там, где пол не закрыт мебелью,
терморегулятор рядом с выключателем. Плинтус по стенам минус двери и встроенная мебель. Потолок по
анкете с отметкой от чистого пола и нишей для штор.
"""

from typing import Any

from shapely.geometry import Polygon, box
from shapely.ops import unary_union

from app.domain.apartment.model import ApartmentModel
from app.generator.analyze import RoomPlan
from app.generator.checks import footprint
from app.generator.design import (
    Ceiling,
    DesignModel,
    Floor,
    Group,
    Point,
    Skirting,
    Socket,
    WarmFloor,
)
from app.generator.geom import SIDES, Rect, local_to_world, side_length, world_to_local
from app.generator.plan.measure import room_inner
from app.generator.rules import rule
from app.generator.sockets import BATH_ROOMS, HALL_ROOMS, _Room
from app.generator.walls import NEAR_WALL, cut, from_wall
from app.generator.zoning import HABITABLE

FLOOR_NAMES = {
    "laminate": "ламинат",
    "engineered_wood": "инженерная доска",
    "lvt": "кварцвинил",
    "tile": "керамогранит",
}
TILE = "керамогранит"
WOOD = ("laminate", "engineered_wood")  # не любят воду: у входа и мойки плитка
BUILT_IN = ("wardrobe", "wardrobe_sliding", "wardrobe_room")
NO_FLOOR = ("balcony", "loggia")
WARM_ROOMS = {
    "bathroom": BATH_ROOMS,
    "kitchen": ("kitchen", "kitchen_living"),
    "hallway": HALL_ROOMS,
    "kids": ("kids",),
}
CEILING = {"stretch_matte": "stretch", "painted": "paint", "drywall_lit": "gkl", "auto": "stretch"}


def _r(path: str) -> int:
    return int(rule("finish", path))


def _m2(area: float) -> float:
    return round(area / 1_000_000, 2)


def _poly(m: ApartmentModel, plan: RoomPlan) -> Polygon:
    return Polygon(room_inner(m, plan.room))


def _pts(p: Polygon) -> list[Point]:
    return [Point(x=round(x), y=round(y)) for x, y in list(p.exterior.coords)[:-1]]


def _kitchen_work(plan: RoomPlan, design: DesignModel) -> Polygon | None:
    """Гарнитур и полоса перед ним."""
    depth = _r("floor.kitchen_work_depth")
    parts = []
    for f in design.furniture:
        if f.room_id == plan.room.id and f.type.startswith("kitchen_"):
            r = footprint(f)
            parts.append(box(r.x0, r.y0, r.x1, r.y1).buffer(depth, join_style="mitre"))
    if not parts:
        return None
    area = unary_union(parts).envelope.intersection(box(*_rect_t(plan.rect)))
    return area if isinstance(area, Polygon) and area.area > 0 else None


def _rect_t(r: Rect) -> tuple[int, int, int, int]:
    return r.x0, r.y0, r.x1, r.y1


def _direction(plan: RoomPlan) -> int:
    """Доска вдоль света: от окна вглубь комнаты; без окна вдоль длинной стороны."""
    wins = [g for g in plan.gaps if g.kind in ("window", "balcony_door")]
    if wins:
        side = max(wins, key=lambda g: g.t1 - g.t0).side
        return 90 if side in ("N", "S") else 0
    return 0 if plan.rect.w >= plan.rect.h else 90


def floors(
    m: ApartmentModel, plans: dict[str, RoomPlan], design: DesignModel, ctx: Any
) -> list[Floor]:
    mats = (ctx.concept or {}).get("materials", {})
    choice = ctx.profile.get("finish", {}).get("floor", "auto")
    base = mats.get("floor", "ламинат") if choice == "auto" else FLOOR_NAMES.get(choice, "ламинат")
    wood = choice in WOOD or (choice == "auto" and any(w in base for w in ("ламинат", "доска")))
    wet_mat = mats.get("bath_tile", TILE)
    out: list[Floor] = []
    for rid, plan in plans.items():
        t = plan.room.type
        if t in NO_FLOOR or not plan.is_rect:
            continue
        poly = _poly(m, plan)
        if t in BATH_ROOMS:
            out.append(Floor(room_id=rid, material=wet_mat, zone="wet", area_m2=_m2(poly.area)))
            continue
        material = TILE if t in HALL_ROOMS and wood else base
        direction = 0 if material == TILE else _direction(plan)
        work = _kitchen_work(plan, design) if t == "kitchen_living" and wood else None
        if work is not None:
            rest = poly.difference(work)
            out.append(Floor(room_id=rid, material=base, direction_deg=direction,
                             area_m2=_m2(rest.area)))  # fmt: skip
            out.append(Floor(room_id=rid, material=TILE, zone="kitchen_work", polygon=_pts(work),
                             area_m2=_m2(work.area)))  # fmt: skip
            continue
        if t == "kitchen" and wood:
            material, direction = TILE, 0
        out.append(Floor(room_id=rid, material=material, direction_deg=direction,  # type: ignore[arg-type]
                         area_m2=_m2(poly.area)))  # fmt: skip
    _thresholds(m, plans, out)
    return out


def _thresholds(m: ApartmentModel, plans: dict[str, RoomPlan], out: list[Floor]) -> None:
    """Порог-стык у двери, где по разные стороны разные покрытия (записывается в помещение)."""
    main = {f.room_id: f for f in out if f.zone != "kitchen_work"}
    by_opening: dict[str, list[str]] = {}
    for rid, plan in plans.items():
        for g in plan.gaps:
            if g.kind in ("door", "arch"):
                by_opening.setdefault(g.opening_id, []).append(rid)
    names = {r.id: r.name for r in m.rooms}
    for rooms in by_opening.values():
        if len(rooms) != 2 or not all(r in main for r in rooms):
            continue
        a, b = (main[r] for r in rooms)
        if a.material != b.material:
            # стык пишем со стороны помещения с плиткой (оно определяет высоту пирога)
            own, other = (a, b) if a.zone == "wet" or a.material == TILE else (b, a)
            text = f"стык с «{names[other.room_id]}»"
            own.threshold = f"{own.threshold}; {text}" if own.threshold else text


def _wanted(profile: dict[str, Any], plan: RoomPlan, design: DesignModel) -> bool:
    keys = profile.get("climate", {}).get("warm_floor") or []
    t = plan.room.type
    for k in keys:
        if t in WARM_ROOMS.get(k, ()):
            return True
        if k == "kids" and any(
            f.room_id == plan.room.id and f.type in ("kids_bed", "bunk_bed", "cot")
            for f in design.furniture
        ):
            return True
    return False


def warm_floors(
    m: ApartmentModel, plans: dict[str, RoomPlan], design: DesignModel, profile: dict[str, Any]
) -> tuple[list[WarmFloor], list[str]]:
    """Зоны тёплого пола и терморегуляторы (розетки в design.electric, группы с УЗО)."""
    off = _r("warm.offset")
    out: list[WarmFloor] = []
    notes: list[str] = []
    el = design.electric
    for rid, plan in plans.items():
        if not plan.is_rect or not _wanted(profile, plan, design):
            continue
        area = _poly(m, plan).buffer(-off, join_style="mitre")
        if plan.room.type == "kitchen_living":
            work = _kitchen_work(plan, design)
            area = area.intersection(work) if work is not None else area
        blocks = [
            box(*_rect_t(footprint(f))).buffer(off, join_style="mitre")
            for f in design.furniture
            if f.room_id == rid
        ]
        if blocks:
            area = area.difference(unary_union(blocks))
        pieces = [area] if isinstance(area, Polygon) else list(getattr(area, "geoms", []))
        pieces = [p for p in pieces if p.area > 250_000]  # меньше 0,25 м² мат не кладут
        if not pieces:
            notes.append(f"«{plan.room.name}»: под тёплый пол не осталось свободного пола")
            continue
        sock = _thermostat(m, plans, plan, design)
        if sock is None:
            notes.append(f"«{plan.room.name}»: нет места под терморегулятор тёплого пола")
        for p in pieces:
            out.append(
                WarmFloor(
                    room_id=rid,
                    polygon=_pts(p),
                    area_m2=_m2(p.area),
                    thermostat_socket_id=sock.id if sock else None,
                )
            )
        if sock:
            gid = f"g{len(el.groups) + 1}"
            el.groups.append(
                Group(
                    id=gid,
                    kind="appliance",
                    title=f"Тёплый пол: {plan.room.name}",
                    rcd_ma=int(rule("electric", "safety.rcd_wet_ma")),
                )
            )
            sock.group = gid
    return out, notes


def _thermostat(
    m: ApartmentModel, plans: dict[str, RoomPlan], plan: RoomPlan, design: DesignModel
) -> Socket | None:
    """Терморегулятор рядом с выключателем света этого помещения (у санузла он снаружи)."""
    el = design.electric
    mine = {x.id for x in el.lights if x.room_id == plan.room.id}
    h = _r("warm.thermostat_h")
    for k in el.switches:
        if not mine & set(k.controls):
            continue
        host = plans.get(k.room_id)
        got = from_wall(m, host, k.wall_id, k.offset) if host else None
        if host is None or got is None:
            continue
        side, t = got
        r = _Room(m, host, design.furniture, el.sockets, [])
        spans = r.spans(h).get(side, [])
        for s in el.switches:
            if s.room_id == host.room.id:
                g2 = from_wall(m, host, s.wall_id, s.offset)
                if g2 and g2[0] == side:
                    spans = cut(spans, g2[1] - 90, g2[1] + 90)
        sock = r.put(side, t + 200, h, 1, "thermostat", "терморегулятор тёплого пола",
                     limit=600, spans=spans)  # fmt: skip
        if sock:
            return sock
    # у выключателя места нет: внутри помещения у двери (в санузле IP44, вне 600 мм от воды)
    r = _Room(m, plan, design.furniture, el.sockets, [])
    for g in plan.gaps:
        if g.kind not in ("door", "arch"):
            continue
        for t in (g.t1 + 300, g.t0 - 300):
            sock = r.put(g.side, t, h, 1, "thermostat", "терморегулятор тёплого пола", limit=800)
            if sock:
                return sock
    return None


def skirting(m: ApartmentModel, plans: dict[str, RoomPlan], design: DesignModel) -> list[Skirting]:
    h = _r("skirting.h")
    tile_rooms = {f.room_id for f in design.floors if f.material == TILE and f.zone == "room"}
    out: list[Skirting] = []
    for rid, plan in plans.items():
        t = plan.room.type
        if not plan.is_rect or t in BATH_ROOMS or t in NO_FLOOR:
            continue
        kind = "из керамогранита" if rid in tile_rooms else "МДФ под покраску"
        for side in SIDES:
            if side not in plan.wall_ids:
                continue
            L = side_length(plan.rect, side)
            spans = [(0, L)]
            for g in plan.gaps:
                if g.side == side and g.kind in ("door", "arch", "balcony_door"):
                    spans = cut(spans, g.t0, g.t1)
            for f in design.furniture:
                if f.room_id != rid or not (f.type in BUILT_IN or f.type.startswith("kitchen_")):
                    continue
                t0, t1, d0, _ = world_to_local(plan.rect, side, footprint(f))
                if d0 <= NEAR_WALL:
                    spans = cut(spans, t0, t1)
            length = sum(b - a for a, b in spans)
            if length > 0:
                out.append(Skirting(wall_id=plan.wall_ids[side], type=kind, h=h, room_id=rid,
                                    length_mm=length))  # fmt: skip
    return out


def skirting_spans(plan: RoomPlan, design: DesignModel) -> dict[str, list[Rect]]:
    """Отрезки плинтуса по сторонам для листа 15 (полосы шириной 1 мм у стены)."""
    out: dict[str, list[Rect]] = {}
    for side in SIDES:
        if side not in plan.wall_ids:
            continue
        L = side_length(plan.rect, side)
        spans = [(0, L)]
        for g in plan.gaps:
            if g.side == side and g.kind in ("door", "arch", "balcony_door"):
                spans = cut(spans, g.t0, g.t1)
        for f in design.furniture:
            if f.room_id != plan.room.id:
                continue
            if not (f.type in BUILT_IN or f.type.startswith("kitchen_")):
                continue
            t0, t1, d0, _ = world_to_local(plan.rect, side, footprint(f))
            if d0 <= NEAR_WALL:
                spans = cut(spans, t0, t1)
        out[side] = [local_to_world(plan.rect, side, a, b, 0, 1) for a, b in spans]
    return out


def ceilings(
    m: ApartmentModel, plans: dict[str, RoomPlan], ctx: Any
) -> tuple[list[Ceiling], list[str]]:
    fin = ctx.profile.get("finish", {})
    kind = CEILING.get(fin.get("ceiling", "auto"), "stretch")
    niche = fin.get("curtains") == "hidden_niche"
    meta = m.meta
    base = meta.ceiling_height - (
        _r("floor.build_up") if meta.ceiling_height_ref == "rough_floor" else 0
    )
    drop = {"stretch": _r("ceiling.stretch_drop"), "gkl": _r("ceiling.gkl_drop"), "paint": 0}
    low = _r("ceiling.min_level")
    out: list[Ceiling] = []
    notes: list[str] = []
    for rid, plan in plans.items():
        if plan.room.type in NO_FLOOR or not plan.is_rect:
            continue
        typ = kind
        level = base - drop[typ]
        if level < low:
            typ, level = "paint", base
            notes.append(
                f"«{plan.room.name}»: потолок низкий ({base} мм от чистого пола), "
                "вместо натяжного окраска"
            )
        has_window = any(g.kind in ("window", "balcony_door") for g in plan.gaps)
        out.append(
            Ceiling(
                room_id=rid,
                type=typ,  # type: ignore[arg-type]
                level_mm=level,
                cove=typ == "gkl",
                curtain_niche=niche
                and has_window
                and plan.room.type in (*HABITABLE, "kitchen_living"),
                area_m2=_m2(_poly(m, plan).area),
            )
        )
    return out, notes


def run(ctx: Any, plans: dict[str, RoomPlan]) -> list[str]:
    """Заполняет полы, тёплый пол, плинтусы и потолки; возвращает мягкие замечания."""
    d: DesignModel = ctx.design
    m: ApartmentModel = ctx.model
    d.floors = floors(m, plans, d, ctx)
    d.warm_floors, notes = warm_floors(m, plans, d, ctx.profile)
    warm = {w.room_id for w in d.warm_floors}
    split = {f.room_id for f in d.floors if f.zone == "kitchen_work"}
    for f in d.floors:
        # в кухне-гостиной тёплый пол только в рабочей зоне кухни
        f.warm = f.room_id in warm and (f.room_id not in split or f.zone == "kitchen_work")
    d.skirting = skirting(m, plans, d)
    d.ceilings, c_notes = ceilings(m, plans, ctx)
    return notes + c_notes
