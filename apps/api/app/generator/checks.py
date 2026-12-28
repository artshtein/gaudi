"""Жёсткие проверки расстановки H1-H6, H9, H11 (docs/GENERATOR.md 6.1).

Проверки не верят решателю: геометрию считают заново по DesignModel и правилам
из packages/rules. Нарушение уходит в hard_violations, а то, что проверить
нельзя (нет стояка, помещение не прямоугольное), в designer_todo.
"""

from dataclasses import dataclass
from math import hypot
from typing import Any

from shapely.geometry import Polygon, box
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union

from app.generator.analyze import LOW_OBSTACLES, RoomPlan
from app.generator.design import DesignModel, Furniture
from app.generator.geom import Rect, Side, local_to_world
from app.generator.inside import TOUCH_MM, WALL_KIND, bodies
from app.generator.needs import room_passage, size
from app.generator.rules import rule

ROT_SIDE: dict[int, Side] = {0: "N", 90: "E", 180: "S", 270: "W"}

DOUBLE_BEDS = ("bed_double",)
SINGLE_BEDS = ("bed_single", "kids_bed", "cot", "bunk_bed")
WARDROBES = {
    "wardrobe": "wardrobe.front_clear_hinged",
    "wardrobe_sliding": "wardrobe.front_clear_sliding",
}
# предмет → правило глубины зоны перед фасадом (для H2: к ней должен быть проход)
FRONT = {
    **WARDROBES,
    "desk": "desk.chair_clear",
    "kids_desk": "desk.chair_clear",
    "sofa_2": "sofa.front_clear",
    "sofa_3": "sofa.front_clear",
    "sofa_bed": "sofa.front_clear",
    "bath": "bathroom.front_of_bath",
    "shower": "bathroom.front_of_bath",
    "shower_small": "bathroom.front_of_bath",
    "toilet_wall_hung": "bathroom.front_of_toilet",
    "toilet_floor": "bathroom.front_of_toilet",
    "bath_sink": "bathroom.front_of_sink",
    "washer": "bathroom.front_of_sink",
    "hallway_bench": "hallway.front_clear",
    "rack": "passage.min",
    "kitchen_sink": "kitchen.aisle_one_cook",
    "kitchen_hob": "kitchen.aisle_one_cook",
    "kitchen_fridge": "kitchen.aisle_one_cook",
}
# сток в канализацию и предельное расстояние от стояка (H6)
DRAINS = {
    "toilet_wall_hung": "riser.toilet_max",
    "toilet_floor": "riser.toilet_max",
    "bath_sink": "riser.sink_max",
    "washer": "riser.washer_max",
    "kitchen_sink": "riser.sink_max",
    "kitchen_dishwasher": "riser.dishwasher_max",
    "kitchen_washer": "riser.washer_max",
}
KITCHEN_TALL = ("fridge",)


@dataclass(frozen=True)
class Violation:
    code: str
    room_id: str
    text: str
    item_ids: tuple[str, ...] = ()
    todo: bool = False  # проверить нельзя: в designer_todo, а не в нарушения


# ------------------------------------------------------------------ геометрия предмета
def footprint(f: Furniture) -> Rect:
    """Занятый прямоугольник: position это левый верхний угол, w вдоль стены (D-019)."""
    w, d = (f.size.w, f.size.d) if f.rotation in (0, 180) else (f.size.d, f.size.w)
    return Rect(f.position.x, f.position.y, f.position.x + w, f.position.y + d)


def local(f: Furniture, x: int, y: int, w: int, d: int) -> Rect:
    """Прямоугольник в системе предмета: x вдоль стены, y от спинки к фасаду."""
    return local_to_world(footprint(f), ROT_SIDE[f.rotation], x, x + w, y, y + d)


def front(f: Furniture, depth: int) -> Rect:
    return local(f, 0, f.size.d, f.size.w, depth)


def _bed_zones(f: Furniture) -> tuple[list[Rect], Rect]:
    """Полосы вдоль боков кровати (после тумбочек у изголовья) и полоса у изножья."""
    side = int(rule("placement", "bed.side_clear"))
    foot = int(rule("placement", "bed.foot_clear"))
    head = size("bedside")[1] if f.type in DOUBLE_BEDS else 0
    length = f.size.d - head
    sides = [local(f, -side, head, side, length), local(f, f.size.w, head, side, length)]
    return sides, local(f, 0, f.size.d, f.size.w, foot)


def service(f: Furniture) -> list[Rect]:
    """Зоны, к которым нужен подход (H2). Пусто: подход не нужен (тумба, ТВ)."""
    if f.type in DOUBLE_BEDS or f.type in SINGLE_BEDS:
        sides, foot = _bed_zones(f)
        return [*sides, foot]
    key = FRONT.get(f.type)
    if key is None:
        return []
    return [front(f, int(rule("placement", key)))]


# ------------------------------------------------------------------ проход H2
def unreachable(
    plan: RoomPlan, bodies: list[Rect], targets: dict[str, list[Rect]], passage: int
) -> list[str]:
    """Зоны дверей связаны проходом шириной passage, и к каждой цели есть подход.

    Возвращает ключи недоступных целей; "doors", если двери в разных несвязанных частях.
    """
    doors = [box(z.x0, z.y0, z.x1, z.y1) for z in plan.door_zones]
    if not doors:
        return []
    room = box(plan.rect.x0, plan.rect.y0, plan.rect.x1, plan.rect.y1)
    solid = [box(r.x0, r.y0, r.x1, r.y1) for r in [*bodies, *plan.obstacles]]
    free = room.difference(unary_union(solid)) if solid else room
    r = passage / 2 - 1
    walk = free.buffer(-r, join_style="mitre").buffer(r, join_style="mitre")
    comps: list[Polygon] = list(getattr(walk, "geoms", [walk])) if not walk.is_empty else []
    main = [c for c in comps if any(c.intersects(d) for d in doors)]
    if not main:
        return ["doors", *targets]
    bad = ["doors"] if len(main) > 1 else []
    hub = unary_union(main)
    for key, zones in targets.items():
        if zones and not any(box(z.x0, z.y0, z.x1, z.y1).intersects(hub) for z in zones):
            bad.append(key)
    return bad


# ------------------------------------------------------------------ проверки
def _free(zone: Rect, plan: RoomPlan, others: list[tuple[Furniture, Rect]]) -> bool:
    """Зона внутри помещения и не занята корпусами и стенками (батарея и стояк допустимы)."""
    if zone.overlap(plan.rect) != zone.area:
        return False
    if any(zone.overlap(z) for z in _inside_walls(plan)):
        return False
    return not any(zone.overlap(r) for _, r in others)


def _inside_walls(plan: RoomPlan) -> list[Rect]:
    kinds = zip(plan.obstacles, plan.obstacle_kinds, strict=True)
    return [z for z, kind in kinds if kind == WALL_KIND]


def _through_walls(
    items: list[Furniture], plan: RoomPlan, solid: BaseGeometry, names: dict[str, str]
) -> list[Violation]:
    """H1: корпус не стоит сквозь стену модели и не заходит в замкнутый стенками короб."""
    out = []
    for f in items:
        r = footprint(f)
        core = box(r.x0, r.y0, r.x1, r.y1).buffer(-TOUCH_MM, join_style="mitre")
        if core.intersects(solid) or any(r.overlap(z) for z in _inside_walls(plan)):
            out.append(
                Violation("H1", plan.room.id, f"{names[f.type]} стоит сквозь стену", (f.id,))
            )
    return out


def _room(
    plan: RoomPlan, items: list[Furniture], profile: dict[str, Any], names: dict[str, str]
) -> list[Violation]:
    rid = plan.room.id
    out: list[Violation] = []
    rects = [(f, footprint(f)) for f in items]
    tall = int(rule("placement", "window.furniture_max_h"))

    # H1: внутри стен и без пересечений
    for i, (f, r) in enumerate(rects):
        if r.overlap(plan.rect) != r.area:
            out.append(Violation("H1", rid, f"{names[f.type]} выходит за стены", (f.id,)))
        for g, q in rects[i + 1 :]:
            if r.overlap(q):
                out.append(
                    Violation(
                        "H1", rid, f"{names[f.type]} пересекает {names[g.type]}", (f.id, g.id)
                    )
                )

    # H3: распашка двери, окно, оборудование
    for f, r in rects:
        if any(r.overlap(z) for z in plan.door_zones):
            out.append(Violation("H3", rid, f"{names[f.type]} в зоне двери", (f.id,)))
        if f.size.h > tall and any(r.overlap(z) for z in plan.window_zones):
            out.append(Violation("H3", rid, f"{names[f.type]} закрывает окно", (f.id,)))
        for z, kind in zip(plan.obstacles, plan.obstacle_kinds, strict=True):
            if kind != WALL_KIND and r.overlap(z):  # стенки проверены в H1
                what = "батарею" if kind in LOW_OBSTACLES else "стояк или оборудование"
                out.append(Violation("H3", rid, f"{names[f.type]} закрывает {what}", (f.id,)))

    # H4: перед шкафом
    for f, _ in rects:
        if f.type in WARDROBES:
            depth = int(rule("placement", WARDROBES[f.type]))
            others = [(g, q) for g, q in rects if g is not f]
            if not _free(front(f, depth), plan, others):
                out.append(
                    Violation(
                        "H4", rid, f"перед шкафом меньше {depth} мм свободного места", (f.id,)
                    )
                )

    # H5: проходы у кровати
    for f, _ in rects:
        if f.type not in DOUBLE_BEDS and f.type not in SINGLE_BEDS:
            continue
        others = [(g, q) for g, q in rects if g is not f and g.type != "bedside"]
        sides, foot = _bed_zones(f)
        ok_sides = [_free(s, plan, others) for s in sides]
        need = 2 if f.type in DOUBLE_BEDS else 1
        side = int(rule("placement", "bed.side_clear"))
        if sum(ok_sides) < need:
            where = "с двух сторон" if need == 2 else "с одной стороны"
            out.append(Violation("H5", rid, f"у кровати нет прохода {side} мм {where}", (f.id,)))
        if f.type != "bunk_bed" and not _free(foot, plan, others):
            out.append(
                Violation(
                    "H5",
                    rid,
                    f"у изножья кровати меньше {rule('placement', 'bed.foot_clear')} мм",
                    (f.id,),
                )
            )

    # H6: сток до стояка
    drains = [f for f, _ in rects if f.type in DRAINS]
    if drains and plan.sewer is None:
        out.append(
            Violation(
                "H6",
                rid,
                f"«{plan.room.name}»: стояк канализации не найден в обмере,"
                " привязку сантехники проверить по месту",
                todo=True,
            )
        )
    elif plan.sewer is not None:
        for f in drains:
            cx, cy = footprint(f).center
            dist = hypot(cx - plan.sewer[0], cy - plan.sewer[1])
            limit = float(rule("placement", DRAINS[f.type]))
            if dist > limit:
                out.append(
                    Violation(
                        "H6",
                        rid,
                        f"{names[f.type]} в {round(dist)} мм от стояка, допустимо {round(limit)}",
                        (f.id,),
                    )
                )

    # H2: проход от двери до зон обслуживания
    targets = {f.id: service(f) for f, _ in rects}
    for key in unreachable(plan, [r for _, r in rects], targets, room_passage(plan, profile)):
        if key == "doors":
            out.append(Violation("H2", rid, "двери помещения отрезаны друг от друга мебелью"))
        else:
            f = next(g for g in items if g.id == key)
            out.append(Violation("H2", rid, f"к предмету «{names[f.type]}» не пройти", (f.id,)))
    return out


def _kitchen(design: DesignModel, plans: dict[str, RoomPlan]) -> list[Violation]:
    """H9: рабочая поверхность между мойкой и плитой, плита не в углу и не у окна."""
    k = design.kitchen
    if k is None or not k.run:
        return []
    names = [m.module for m in k.run]
    if "sink" not in names or "hob" not in names:
        return []
    hob_f = next((f for f in design.furniture if f.type == "kitchen_hob"), None)
    rid = hob_f.room_id if hob_f else ""
    out: list[Violation] = []
    i, j = sorted((names.index("sink"), names.index("hob")))
    work = sum(m.w for m in k.run[i + 1 : j] if m.module not in KITCHEN_TALL)
    need = int(rule("placement", "kitchen.sink_hob_min"))
    if work < need:
        out.append(
            Violation("H9", rid, f"между мойкой и плитой {work} мм столешницы, нужно {need}")
        )
    edge = int(rule("placement", "kitchen.hob_edge_min"))
    h = names.index("hob")
    for step in (-1, 1):
        acc, n = 0, h + step
        while 0 <= n < len(k.run) and k.run[n].wall == k.run[h].wall:
            if k.run[n].module in KITCHEN_TALL or k.run[n].module == "corner":
                break
            acc += k.run[n].w
            n += step
        if acc < edge:
            out.append(Violation("H9", rid, f"плита ближе {edge} мм к углу, торцу или колонне"))
            break
    if hob_f is not None and rid in plans:
        r = footprint(hob_f).inflate(edge)
        if any(r.overlap(z) for z in plans[rid].window_zones):
            out.append(Violation("H9", rid, "плита вплотную к окну", (hob_f.id,)))
    return out


def hard(design: DesignModel, plans: dict[str, RoomPlan], ctx: Any) -> list[Violation]:
    """Все жёсткие проверки. Порядок: по помещениям, кухня, электрика (H7, H8, H10), перегородки."""
    profile = ctx.profile
    labels = {**{t: t for t in {f.type for f in design.furniture}}, **names()}
    out: list[Violation] = []
    by_room: dict[str, list[Furniture]] = {}
    for f in design.furniture:
        by_room.setdefault(f.room_id, []).append(f)
    solid = unary_union(list(bodies(ctx.model).values()))
    for rid, items in by_room.items():
        plan = plans.get(rid)
        if plan is None:
            continue
        if not plan.has_zone:
            out.append(
                Violation(
                    "H1",
                    rid,
                    f"«{plan.room.name}» сложной формы: расстановку проверит дизайнер",
                    todo=True,
                )
            )
            continue
        out += _through_walls(items, plan, solid, labels)
        out += _room(plan, items, profile, labels)
    out += _kitchen(design, plans)
    from app.generator import electric  # электрика импортирует checks: импорт здесь

    out += electric.check(ctx.model, plans, design)
    # H11: перегородки только с разрешения клиента
    allowed = profile.get("spaces", {}).get("partitions_allowed") == "yes"
    if design.partitions and not allowed:
        out.append(Violation("H11", "", "перегородки поставлены без разрешения клиента"))
    return out


def names() -> dict[str, str]:
    return {
        "bed_double": "двуспальная кровать",
        "bed_single": "кровать",
        "kids_bed": "детская кровать",
        "cot": "кроватка",
        "bunk_bed": "двухъярусная кровать",
        "bedside": "тумба",
        "wardrobe": "шкаф",
        "wardrobe_sliding": "шкаф-купе",
        "desk": "рабочий стол",
        "kids_desk": "детский стол",
        "sofa_2": "диван",
        "sofa_3": "диван",
        "sofa_bed": "диван-кровать",
        "tv_unit": "тумба под ТВ",
        "dining_2": "обеденный стол",
        "dining_4": "обеденный стол",
        "dining_6": "обеденный стол",
        "bath": "ванна",
        "shower": "душ",
        "shower_small": "душ",
        "toilet_wall_hung": "унитаз",
        "toilet_floor": "унитаз",
        "bath_sink": "раковина",
        "washer": "стиральная машина",
        "hallway_bench": "банкетка",
        "rack": "стеллаж",
        "kitchen_sink": "мойка",
        "kitchen_hob": "плита",
        "kitchen_fridge": "холодильник",
        "kitchen_dishwasher": "посудомойка",
        "kitchen_washer": "стиральная машина",
    }
