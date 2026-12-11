"""Шаги 1-5 пайплайна (docs/GENERATOR.md 3): разбор квартиры, зонирование, потребности,
кухня, расстановка и ревью. Пишет design.zones, design.furniture, design.kitchen.
"""

from dataclasses import dataclass, field
from typing import Any

from app.domain.apartment.model import Point
from app.generator import kitchen, review, zoning
from app.generator.analyze import RoomPlan, analyze
from app.generator.checks import Violation, names
from app.generator.context import Context
from app.generator.design import Furniture, Kitchen, Size3, Zone
from app.generator.geom import Rect
from app.generator.needs import ItemSpec, items_for, room_passage
from app.generator.place import ROTATION, Variant, place_room
from app.generator.rules import rule
from app.llm.client import LlmClient

KITCHEN_TALL = {"fridge": 2000}  # высота модулей гарнитура; остальное по столешнице


@dataclass
class Furnished:
    plans: dict[str, RoomPlan]
    soft: list[str] = field(default_factory=list)
    missing: list[Violation] = field(default_factory=list)  # обязательное не поместилось
    reviewed: int = 0  # комнат, где вариант выбрала модель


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


def _zones(plan: RoomPlan, items: list[ItemSpec], v: Variant, fns: list[str]) -> list[Zone]:
    """Зона на каждый вид предметов: прямоугольник вокруг корпусов и зон обслуживания."""
    spec = {it.id: it for it in items}
    rects: dict[str, list[Rect]] = {}
    for p in v.placements:
        kind = spec[p.item_id].zone_kind
        rects.setdefault(kind, []).extend([r for _, r in p.parts] + p.clears)
    label = ", ".join(zoning.LABEL.get(f, f) for f in fns)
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
    res.soft += option.notes
    items = items_for(ctx, plans, option)
    k = int(rule("placement", "solver.variants"))
    limit = float(rule("placement", "solver.room_time_limit_s"))
    labels = names()
    not_reviewed: list[str] = []
    for rid, its in items.items():
        plan = plans[rid]
        fns = option.rooms.get(rid, [])
        if not plan.is_rect:
            design.designer_todo.append(
                f"«{plan.room.name}» сложной формы: мебель расставит дизайнер"
            )
            continue
        if "kitchen" in fns:
            kopts = kitchen.options(plan, ctx.profile)
            if kopts:
                its = [kitchen.kitchen_item(plan, kopts), *its]
            else:
                design.designer_todo.append(
                    f"«{plan.room.name}»: гарнитур не поместился, кухню спроектирует дизайнер"
                )
        if not its:
            continue
        variants = place_room(
            plan, its, room_passage(plan, ctx.profile), k, limit, design.generator.seed
        )
        if not variants:
            continue
        idx, why = review.pick(plan, variants, llm)
        if why:
            res.reviewed += 1
        elif len(variants) > 1 and plan.room.type in review.REVIEWED:
            not_reviewed.append(plan.room.name)
        v = variants[idx]
        design.furniture += _furniture(plan, its, v, _counter_h(design))
        design.zones += _zones(plan, its, v, fns)
        for p in v.placements:
            if p.type == "kitchen":
                design.kitchen = Kitchen(layout=p.ref.layout, run=list(p.ref.modules))  # type: ignore[arg-type]
                res.soft += [f"«{plan.room.name}»: {n}" for n in p.ref.notes]
        if why:
            res.soft.append(f"«{plan.room.name}»: {why}")
        res.missing += _dropped(plan, its, v, labels, res.soft)
    if not_reviewed:
        design.designer_todo.append(
            "расстановку выбрал алгоритм без ревью модели, проверить: " + ", ".join(not_reviewed)
        )
    return res


def _counter_h(design: Any) -> int:
    return design.kitchen.counter_h if design.kitchen else 900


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
