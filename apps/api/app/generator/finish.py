"""Шаг 7 пайплайна без стен: полы, тёплый пол, плинтусы, потолки (план G4, задача 3).

Материал пола по помещениям из анкеты и концепции, направление укладки вдоль света от окна,
пороги у дверей между разными покрытиями. Тёплый пол по анкете там, где пол не закрыт мебелью,
терморегулятор рядом с выключателем. Плинтус по стенам минус двери и встроенная мебель. Потолок по
анкете с отметкой от чистого пола и нишей для штор.
"""

import re
from typing import Any

from shapely.geometry import Polygon, box
from shapely.ops import unary_union

from app.domain.apartment.geometry import round_area
from app.domain.apartment.model import ApartmentModel
from app.generator.analyze import RoomPlan
from app.generator.checks import ROT_SIDE, footprint
from app.generator.design import (
    Ceiling,
    Color,
    DesignModel,
    Floor,
    Group,
    Point,
    Skirting,
    Socket,
    WallFinish,
    WarmFloor,
)
from app.generator.faces import Face, FaceGap, rect_face
from app.generator.geom import Rect, Side
from app.generator.plan.measure import room_inner
from app.generator.rules import rule
from app.generator.sockets import BATH_ROOMS, HALL_ROOMS, _Room
from app.generator.walls import NEAR_WALL, cut, from_wall
from app.generator.workzone import outline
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
    return round_area(area)  # как в экспликации: половина вверх


def bath_materials(text: str) -> tuple[str, str]:
    """Материалы стен и пола санузла из строки концепции. «плитка белая и пол под терраццо»: в
    ведомостях это две позиции, иначе плиточник не поймёт, что куда. Без слов о поле или стенах
    материал один на всё."""
    if m := re.search(r"(?:,| и) пол (.+)$", text):
        return text[: m.start()], f"плитка {m[1]}"
    if m := re.search(r" и (\w+ пол)$", text):
        return text[: m.start()], f"плитка, {m[1]}"
    if m := re.search(r" и (\w+ стены)$", text):
        return m[1], text[: m.start()]
    return text, text


def _poly(m: ApartmentModel, plan: RoomPlan) -> Polygon:
    return outline(room_inner(m, plan.room))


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
    wet_mat = bath_materials(mats.get("bath_tile", TILE))[1]
    out: list[Floor] = []
    for rid, plan in plans.items():
        t = plan.room.type
        if t in NO_FLOOR:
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
            out.append(
                Floor(room_id=rid, material=base, direction_deg=direction, area_m2=_m2(rest.area))
            )
            out.append(
                Floor(
                    room_id=rid,
                    material=TILE,
                    zone="kitchen_work",
                    polygon=_pts(work),
                    area_m2=_m2(work.area),
                )
            )
            continue
        if t == "kitchen" and wood:
            material, direction = TILE, 0
        out.append(
            Floor(
                room_id=rid,
                material=material,
                direction_deg=direction,  # type: ignore[arg-type]
                area_m2=_m2(poly.area),
            )
        )
    _thresholds(m, plans, out)
    return out


def door_sides(
    m: ApartmentModel, plans: dict[str, RoomPlan]
) -> dict[str, list[tuple[str, Face, FaceGap]]]:
    """Двери и арки: помещения по обе стороны и место проёма на их стенах. Берём все стены
    помещения, а не стороны рабочей зоны: у комнаты сложной формы дверь бывает и в остатке.
    Край чужой двери, задевший угол помещения, не в счёт: нужна хотя бы половина проёма."""
    width = {o.id: o.width for o in m.openings}
    out: dict[str, list[tuple[str, Face, FaceGap]]] = {}
    for rid, plan in plans.items():
        found = [
            (g, f)
            for f in plan.faces
            for g in f.gaps
            if g.kind in ("door", "arch") and 2 * (g.t1 - g.t0) >= width[g.opening_id]
        ]
        for g, f in sorted(found, key=lambda v: v[0].order):
            sides = out.setdefault(g.opening_id, [])
            if all(r != rid for r, _, _ in sides):
                sides.append((rid, f, g))
    return out


def _thresholds(m: ApartmentModel, plans: dict[str, RoomPlan], out: list[Floor]) -> None:
    """Порог-стык у двери, где по разные стороны разные покрытия (записывается в помещение)."""
    main = {f.room_id: f for f in out if f.zone != "kitchen_work"}
    by_opening = {k: [rid for rid, _, _ in v] for k, v in door_sides(m, plans).items()}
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
        if not plan.has_zone or not _wanted(profile, plan, design):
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
        # мастер у входа гасит весь свет, но к этому помещению не относится
        if k.kind == "master" or not mine & set(k.controls):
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
        sock = r.put(
            side, t + 200, h, 1, "thermostat", "терморегулятор тёплого пола", limit=600, spans=spans
        )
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


def skirting_spans(plan: RoomPlan, design: DesignModel) -> list[tuple[Face, list[tuple[int, int]]]]:
    """Участки плинтуса [t0, t1] по стенам: стена минус двери, арки и шкафы у неё."""
    out = []
    for face in plan.faces:
        spans = [(0, face.length)]
        for g in face.gaps:
            if g.kind in ("door", "arch", "balcony_door"):
                spans = cut(spans, g.t0, g.t1)
        for f in design.furniture:
            if f.room_id != plan.room.id:
                continue
            if not (f.type in BUILT_IN or f.type.startswith("kitchen_")):
                continue
            if near := face.near(footprint(f), NEAR_WALL):
                spans = cut(spans, *near)
        if spans:
            out.append((face, spans))
    return out


def has_skirting(plan: RoomPlan) -> bool:
    t = plan.room.type
    return t not in BATH_ROOMS and t not in NO_FLOOR


def skirting(m: ApartmentModel, plans: dict[str, RoomPlan], design: DesignModel) -> list[Skirting]:
    h = _r("skirting.h")
    tile_rooms = {f.room_id for f in design.floors if f.material == TILE and f.zone == "room"}
    out: list[Skirting] = []
    for rid, plan in plans.items():
        if not has_skirting(plan):
            continue
        kind = "из керамогранита" if rid in tile_rooms else "МДФ под покраску"
        for face, spans in skirting_spans(plan, design):
            length = sum(b - a for a, b in spans)
            if length > 0:
                out.append(
                    Skirting(wall_id=face.wall_id, type=kind, h=h, room_id=rid, length_mm=length)
                )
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
        if plan.room.type in NO_FLOOR:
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
    d.walls_finish = walls(m, plans, d, ctx)
    *_, wall_todo = wall_finish(ctx.concept or {})
    d.designer_todo += wall_todo
    return notes + c_notes


# ── стены ────────────────────────────────────────────────────────────────────

WALL_ZONE_ORDER = ("tile", "backsplash", "accent", "main")  # кто кого перекрывает на стене
COUNTER_MAX_H = int(rule("finish", "walls.counter_max_h"))  # ниже стоит под столешницей


def wall_height(m: ApartmentModel, design: DesignModel, room_id: str) -> int:
    """Высота стены под отделку: до отметки потолка помещения от чистого пола."""
    for c in design.ceilings:
        if c.room_id == room_id:
            return c.level_mm
    meta = m.meta
    return meta.ceiling_height - (
        _r("floor.build_up") if meta.ceiling_height_ref == "rough_floor" else 0
    )


def openings_on(m: ApartmentModel, plan: RoomPlan, where: Side | Face) -> list[Polygon]:
    """Проёмы стены или стороны в координатах вида: x вдоль стены, y от пола."""
    ops = {o.id: o for o in m.openings}
    gaps = where.gaps if isinstance(where, Face) else [g for g in plan.gaps if g.side == where]
    out = []
    for g in gaps:
        o = ops.get(g.opening_id)
        if o is None:
            continue
        h0 = o.sill_height if o.type == "window" else 0
        out.append(box(g.t0, h0, g.t1, h0 + o.height))
    return out


def _runs(spans: list[tuple[int, int]]) -> list[tuple[int, int]]:
    out: list[tuple[int, int]] = []
    for a, b in sorted(spans):
        if out and a <= out[-1][1] + 10:
            out[-1] = (out[-1][0], max(out[-1][1], b))
        else:
            out.append((a, b))
    return out


def counter_spans(plan: RoomPlan, where: Side | Face, design: DesignModel) -> list[tuple[int, int]]:
    """Участки стены над столешницей: модули ниже COUNTER_MAX_H, стоящие спинкой к этой стене
    (угловой модуль к обеим). Торец гарнитура у соседней стены фартука не даёт."""
    face = where if isinstance(where, Face) else rect_face(plan.rect, where)
    spans = []
    for f in design.furniture:
        if f.room_id != plan.room.id or not f.type.startswith("kitchen_"):
            continue
        if f.size.h > COUNTER_MAX_H or (
            ROT_SIDE[f.rotation] != face.side and f.type != "kitchen_corner"
        ):
            continue
        if near := face.near(footprint(f), NEAR_WALL):
            spans.append(near)
    return _runs(spans)


def wall_finish(concept: dict[str, Any]) -> tuple[str, Color | None, str, Color | None, list[str]]:
    """Материалы и цвета основных и акцентной стен из concept.wall_finish (номера цветов в palette).
    Без блока берём materials.walls целиком и первый и второй цвет палитры, дизайнеру задача."""
    palette = concept.get("palette") or []
    wf = concept.get("wall_finish") or {}

    def color(i: int) -> Color | None:
        if not palette:
            return None
        p = palette[min(max(i, 0), len(palette) - 1)]
        return Color(hex=p["hex"], code=p.get("code"))

    todo: list[str] = []
    main = wf.get("main")
    if not main:
        main = str((concept.get("materials") or {}).get("walls") or "краска матовая")
        todo.append(
            f"у концепции нет разбивки материалов стен, в ведомость взято «{main}»: проверить"
        )
    accent = wf.get("accent") or main
    return (
        main,
        color(int(wf.get("main_color", 0))),
        accent,
        color(int(wf.get("accent_color", 1))),
        todo,
    )


def _accent_face(plan: RoomPlan, design: DesignModel) -> Face | None:
    """Стена за изголовьем двуспальной кровати, иначе за ТВ."""
    mine = [f for f in design.furniture if f.room_id == plan.room.id]
    for types in (("bed_double",), ("tv_unit",)):
        for f in mine:
            if f.type in types:
                behind = [
                    (near[1] - near[0], i)
                    for i, x in enumerate(plan.faces)
                    if x.on_zone and x.side == ROT_SIDE[f.rotation]
                    if (near := x.near(footprint(f), NEAR_WALL))
                ]
                if behind:
                    return plan.faces[max(behind)[1]]
    return None


def walls(
    m: ApartmentModel, plans: dict[str, RoomPlan], design: DesignModel, ctx: Any
) -> list[WallFinish]:
    concept = ctx.concept or {}
    mats = concept.get("materials", {})
    wall_mat, main_c, acc_mat, acc_c, _ = wall_finish(concept)
    accents = concept.get("accents", "none") != "none" and acc_c is not None
    accent_rooms = tuple(rule("finish", "walls.accent_rooms"))
    counter_h = design.kitchen.counter_h if design.kitchen else _r("walls.counter_h")
    splash_h = _r("walls.backsplash_h")
    out: list[WallFinish] = []
    for rid, plan in plans.items():
        t = plan.room.type
        if t in NO_FLOOR:
            continue
        H = wall_height(m, design, rid)
        accent = _accent_face(plan, design) if accents and t in accent_rooms else None
        if accent is not None and counter_spans(plan, accent, design):
            accent = None  # стена с фартуком акцентом не красится
        for face in plan.faces:
            L = face.length
            zones: list[tuple[str, str, Color | None, int, int, int, int]] = []
            if t in BATH_ROOMS:
                top = H if _r("walls.bath_tile_full") else min(H, _r("walls.bath_tile_h"))
                tile = bath_materials(mats.get("bath_tile", TILE))[0]
                zones.append(("tile", tile, None, 0, L, 0, top))
                if top < H:
                    zones.append(("main", wall_mat, main_c, 0, L, top, H))
            else:
                if t in ("kitchen", "kitchen_living"):
                    for a, b in counter_spans(plan, face, design):
                        zones.append(
                            (
                                "backsplash",
                                mats.get("backsplash", TILE),
                                None,
                                a,
                                b,
                                counter_h,
                                counter_h + splash_h,
                            )
                        )
                if face is accent:
                    zones.append(("accent", acc_mat, acc_c, 0, L, 0, H))
                else:
                    zones.append(("main", wall_mat, main_c, 0, L, 0, H))
            holes = unary_union(openings_on(m, plan, face))
            taken = Polygon()
            for kind in WALL_ZONE_ORDER:
                for z in zones:
                    if z[0] != kind:
                        continue
                    _, mat, col, a, b, h0, h1 = z
                    shape = box(a, h0, b, h1).difference(holes).difference(taken)
                    taken = taken.union(box(a, h0, b, h1))
                    out.append(
                        WallFinish(
                            room_id=rid,
                            wall_id=face.wall_id,
                            material=mat,
                            color=col,
                            area_m2=_m2(shape.area),
                            zone=kind,  # type: ignore[arg-type]
                            tile_h=h1 if kind == "tile" else None,
                            a=face.base + a,
                            b=face.base + b,
                            h0=h0,
                            h1=h1,
                        )
                    )
    codes: dict[tuple[str, str], str] = {}
    for w in out:
        key = (w.material, w.color.hex if w.color else "")
        codes.setdefault(key, f"ОТ-{len(codes) + 1}")
        w.code = codes[key]
    return out
