"""Шаги 1-5 пайплайна (docs/GENERATOR.md 3): разбор квартиры, зонирование, потребности,
кухня, расстановка и ревью. Пишет design.zones, design.furniture, design.kitchen.
"""

import os
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Any

from app.domain.apartment.model import Point
from app.generator import kitchen, layouts, review, zoning
from app.generator.analyze import RoomPlan, analyze
from app.generator.checks import Violation, names
from app.generator.context import Context
from app.generator.design import Furniture, Kitchen, Size3, Zone
from app.generator.geom import Rect
from app.generator.needs import ItemSpec, items_for, room_passage
from app.generator.place import ROTATION, Variant, place_room
from app.generator.rules import rule
from app.llm.client import LlmClient

MAX_THREADS = 4  # комнат одновременно
KITCHEN_TALL = {"fridge": 2000}  # высота модулей гарнитура; остальное по столешнице


@dataclass
class Furnished:
    plans: dict[str, RoomPlan]
    soft: list[str] = field(default_factory=list)
    missing: list[Violation] = field(default_factory=list)  # обязательное не поместилось
    reviewed: int = 0  # комнат, где вариант выбрала модель
    why: dict[str, str] = field(default_factory=dict)  # объяснение ревью по комнатам
    layouts: list[dict[str, Any]] = field(default_factory=list)  # варианты комнат (D-092)


def _furniture(
    plan: RoomPlan, items: list[ItemSpec], v: Variant, counter_h: int
) -> list[Furniture]:
    """Варианты решателя → предметы DesignModel (D-019, D-031)."""
    spec = {it.id: it for it in items}
    out: list[Furniture] = []
    for p in v.placements:
        for k, (typ, r) in enumerate(p.parts):
            if p.type == "kitchen":
                side = p.ref.placed[k][1]
                rot = ROTATION[side]
                typ = f"kitchen_{typ}"
                h = KITCHEN_TALL.get(p.ref.placed[k][0], counter_h)
            else:
                side = p.side
                rot = p.rotation
                h = spec[p.item_id].parts[k].h
            w, d = (r.w, r.h) if rot in (0, 180) else (r.h, r.w)
            out.append(
                Furniture(
                    id=f"{p.item_id}-{k}",
                    type=typ,
                    room_id=plan.room.id,
                    zone_id=f"{plan.room.id}-{spec[p.item_id].zone_kind}",
                    position=Point(x=r.x0, y=r.y0),
                    rotation=rot,  # type: ignore[arg-type]
                    size=Size3(w=w, d=d, h=max(h, 1)),
                    against_wall=plan.wall_ids.get(side) if side else None,
                )
            )
    return out


def _zones(plan: RoomPlan, items: list[ItemSpec], v: Variant, labels: list[str]) -> list[Zone]:
    """Зона на каждый вид предметов: прямоугольник вокруг корпусов и зон обслуживания."""
    spec = {it.id: it for it in items}
    rects: dict[str, list[Rect]] = {}
    for p in v.placements:
        kind = spec[p.item_id].zone_kind
        rects.setdefault(kind, []).extend([r for _, r in p.parts] + p.clears)
    label = ", ".join(labels)
    out = []
    for kind, rs in rects.items():
        if kind not in Zone.model_fields["kind"].annotation.__args__:  # type: ignore[union-attr]
            continue
        whole = Rect(
            min(r.x0 for r in rs),
            min(r.y0 for r in rs),
            max(r.x1 for r in rs),
            max(r.y1 for r in rs),
        )
        b = whole.intersect(plan.rect)
        if b is None or b.area == 0:
            continue
        out.append(
            Zone(
                id=f"{plan.room.id}-{kind}",
                room_id=plan.room.id,
                kind=kind,  # type: ignore[arg-type]
                polygon=[
                    Point(x=b.x0, y=b.y0),
                    Point(x=b.x1, y=b.y0),
                    Point(x=b.x1, y=b.y1),
                    Point(x=b.x0, y=b.y1),
                ],
                why=label,
            )
        )
    return out


@dataclass
class _Room:
    plan: RoomPlan
    items: list[ItemSpec]
    fns: list[str]
    variants: list[Variant]


def _required_dropped(r: _Room) -> int:
    if not r.variants:
        return 0
    v = r.variants[0]
    return sum(
        1
        for key in v.dropped
        if any(it.required for it in r.items if it.id == key or it.alt_group == key)
    )


def _solve(
    ctx: Context,
    plans: dict[str, RoomPlan],
    option: zoning.Option,
    todo: list[str],
    cache: dict[str, list[Variant]],
    quick: bool = False,
) -> list[_Room]:
    """Расстановка всех помещений при данном зонировании. Одинаковые задачи из кеша.
    quick: только оценка (один вариант, половина времени), чтобы сравнить зонирования."""
    k = 1 if quick else int(rule("placement", "solver.variants"))
    limit = float(rule("placement", "solver.room_time_limit_s")) * (0.5 if quick else 1)
    found: list[tuple[str, RoomPlan, list[ItemSpec], list[str]]] = []
    for rid, its in items_for(ctx, plans, option).items():
        plan = plans[rid]
        fns = option.rooms.get(rid, [])
        if not plan.has_zone:
            todo.append(f"«{plan.room.name}» сложной формы: мебель расставит дизайнер")
            continue
        if "kitchen" in fns:
            kopts = kitchen.options(plan, ctx.profile)
            if kopts:
                its = [kitchen.kitchen_item(plan, kopts), *its]
            else:
                todo.append(
                    f"«{plan.room.name}»: гарнитур не поместился, кухню спроектирует дизайнер"
                )
        if not its:
            continue
        key = f"{rid}{k}{limit}{its!r}"
        found.append((key, plan, its, fns))

    def place(task: tuple[str, RoomPlan, list[ItemSpec], list[str]]) -> list[Variant]:
        _, plan, its, _ = task
        passage = room_passage(plan, ctx.profile)
        return place_room(plan, its, passage, k, limit, ctx.design.generator.seed)

    # комнаты независимы, решатель однопоточный и считает шаги, а не секунды: считаем их
    # одновременно, результат тот же. Потоков не больше ядер, иначе сработает срок по часам
    new = [t for t in found if t[0] not in cache]
    if new:
        with ThreadPoolExecutor(min(len(new), MAX_THREADS, os.cpu_count() or 1)) as pool:
            for task, variants in zip(new, pool.map(place, new), strict=True):
                cache[task[0]] = variants
    return [_Room(plan, its, fns, cache[key]) for key, plan, its, fns in found]


def run(ctx: Context, llm: LlmClient) -> Furnished:
    design = ctx.design
    plans = analyze(ctx.model)
    res = Furnished(plans)
    opts = zoning.options(ctx, plans)
    if not opts:
        design.designer_todo.append(
            "зонирование не сложилось: функции по комнатам назначит дизайнер"
        )
        return res
    option, _why, _by_llm = zoning.choose(opts, ctx, llm)
    cache: dict[str, list[Variant]] = {}
    todo: list[str] = []
    rooms = _solve(ctx, plans, option, todo, cache)
    lost = sum(_required_dropped(r) for r in rooms)
    # обязательное не встало: пробуем другие варианты зонирования (Review Focus 1)
    for alt in opts[: int(rule("needs", "zoning.retry_options"))]:
        if lost == 0:
            break
        if alt is option:
            continue
        alt_rooms = _solve(ctx, plans, alt, [], cache, quick=True)
        alt_lost = sum(_required_dropped(r) for r in alt_rooms)
        if alt_lost < lost:
            alt_todo: list[str] = []
            alt_rooms = _solve(ctx, plans, alt, alt_todo, cache)
            alt_lost = sum(_required_dropped(r) for r in alt_rooms)
        if alt_lost < lost:
            res.soft.append(
                f"зонирование «{zoning.describe(alt, {r.id: r for r in ctx.model.rooms}, ctx.profile)}» "
                f"выбрано вместо лучшего по оценке: в нём помещается вся обязательная мебель"
                if alt_lost == 0
                else "выбрано зонирование, где не помещается меньше обязательной мебели"
            )
            option, rooms, todo, lost = alt, alt_rooms, alt_todo, alt_lost
    design.designer_todo += todo
    res.soft += option.notes
    labels = names()
    not_reviewed: list[str] = []
    # дальше комнаты зовутся как на листах: гостиная могла стать спальней, детских может быть две
    main = {
        r.plan.room.id: zoning.labels(r.fns, ctx.profile)[0] for r in rooms if r.variants and r.fns
    }
    for rid, name in zoning.room_names(ctx.model.rooms, main).items():
        if rid in plans:
            plans[rid].room = plans[rid].room.model_copy(update={"name": name})
    for r in rooms:
        plan, its, variants = r.plan, r.items, r.variants
        if not variants:
            continue
        wanted = ctx.package.get("layout_picks", {}).get(plan.room.id)
        found = layouts.find(variants, wanted) if wanted else None
        if found is not None:  # выбор дизайнера главнее модели
            idx, why = found, ""
        else:
            idx, why = review.pick(plan, variants, llm)
            if wanted:
                design.designer_todo.append(
                    f"«{plan.room.name}»: выбранная расстановка не повторилась, взята другая"
                )
        if options := layouts.report(plan, its, variants, idx, found is not None):
            res.layouts.append(options)
        if why:
            res.reviewed += 1
        elif found is None and len(variants) > 1 and plan.room.type in review.REVIEWED:
            not_reviewed.append(plan.room.name)
        v = variants[idx]
        design.furniture += _furniture(plan, its, v, _counter_h(design))
        design.zones += _zones(plan, its, v, zoning.labels(r.fns, ctx.profile))
        for p in v.placements:
            if p.type == "kitchen":
                design.kitchen = Kitchen(layout=p.ref.layout, run=list(p.ref.modules))  # type: ignore[arg-type]
                res.soft += [f"«{plan.room.name}»: {n}" for n in p.ref.notes]
        if why:
            res.soft.append(f"«{plan.room.name}»: {why}")
            res.why[plan.room.id] = why
        res.missing += _dropped(plan, its, v, labels, res.soft)
        res.soft += compact_notes(plan, its, v, labels)
    if not_reviewed:
        design.designer_todo.append(
            "расстановку выбрал алгоритм без ревью модели, проверить: " + ", ".join(not_reviewed)
        )
    return res


def _counter_h(design: Any) -> int:
    return design.kitchen.counter_h if design.kitchen else 900


def compact_notes(
    plan: RoomPlan, items: list[ItemSpec], v: Variant, labels: dict[str, str]
) -> list[str]:
    """Предмет поставлен меньше, чем нужно по анкете: дизайнер должен это видеть."""
    by_id = {it.id: it for it in items}
    out = []
    for p in v.placements:
        it = by_id[p.item_id]
        if not it.prefer.get("step"):
            continue
        full = next(o for o in items if o.alt_group == it.alt_group and not o.prefer.get("step"))
        out.append(
            f"«{plan.room.name}»: {labels.get(it.type, it.type)} меньше обычного, чтобы поместился: "
            f"{it.w}×{it.d} мм вместо {full.w}×{full.d}"
        )
    return out


def _dropped(
    plan: RoomPlan, items: list[ItemSpec], v: Variant, labels: dict[str, str], soft: list[str]
) -> list[Violation]:
    """Не поместившееся: обязательное в нарушения, необязательное в мягкие замечания."""
    out: list[Violation] = []
    for key in v.dropped:
        group = [it for it in items if it.id == key or it.alt_group == key]
        if not group:
            continue
        it = group[0]
        what = "гарнитур" if it.type == "kitchen" else labels.get(it.type, it.type)
        if it.required:
            out.append(
                Violation(
                    "NEED", plan.room.id, f"«{plan.room.name}»: не поместилось: {what}", (key,)
                )
            )
        else:
            soft.append(f"«{plan.room.name}»: не поместилось: {what}")
    return out
