"""Шаг 5 пайплайна: расстановка на CP-SAT (план G2, задача 4)."""

from dataclasses import replace
from math import hypot

import pytest

from app.generator.analyze import LOW_OBSTACLES, RoomPlan
from app.generator.furnish import compact_notes
from app.generator.geom import Rect
from app.generator.kitchen import kitchen_item
from app.generator.kitchen import options as kitchen_options
from app.generator.needs import (
    ItemSpec,
    _Ids,
    double_bed,
    items_for,
    room_passage,
    sofas,
    wardrobes,
)
from app.generator.place import Placement, Variant, clear_passage, place_room, reachable
from app.generator.rules import rule
from app.generator.zoning import options
from tests.test_generator_needs import setup
from tests.test_generator_plan import SLUGS

LIMIT_S = float(rule("placement", "solver.room_time_limit_s"))


def check(plan: RoomPlan, items: list[ItemSpec], v: Variant) -> None:
    """Инварианты варианта: H1, зоны обслуживания, двери, окна, стояк."""
    by_id = {it.id: it for it in items}
    bodies = [(p, r) for p in v.placements for _, r in p.parts]
    hard = [
        r
        for r, k in zip(plan.obstacles, plan.obstacle_kinds, strict=True)
        if k not in LOW_OBSTACLES
    ]
    for i, (p, r) in enumerate(bodies):
        assert r.overlap(plan.rect) == r.area, f"{p.item_id} вне помещения"
        for q, o in bodies[i + 1 :]:
            assert r.overlap(o) == 0, f"{p.item_id} пересекает {q.item_id}"
        for z in plan.door_zones + plan.obstacles:
            assert r.overlap(z) == 0, f"{p.item_id} в зоне двери или на оборудовании"
        if by_id[p.item_id].tall:
            for z in plan.window_zones:
                assert r.overlap(z) == 0, f"{p.item_id} закрывает окно"
    for p in v.placements:
        for c in p.clears:
            for q, o in bodies:
                if q.item_id != p.item_id:
                    assert c.overlap(o) == 0, f"проход {p.item_id} занят {q.item_id}"
            for z in hard:
                assert c.overlap(z) == 0, f"проход {p.item_id} на оборудовании"
        limit = by_id[p.item_id].prefer.get("sewer_max")
        if limit and plan.sewer and p.parts:
            cx, cy = p.parts[0][1].center
            assert hypot(cx - plan.sewer[0], cy - plan.sewer[1]) <= limit, p.item_id


def bedroom():
    ctx, plans = setup("demo-2k-54", "couple_euro2")
    plan = next(p for p in plans.values() if p.room.type == "bedroom")
    ids = _Ids(plan.room.id)
    items = [double_bed(ids, plan.room.id, 1800), *wardrobes(ids, plan.room.id, 1800)]
    return ctx, plan, items


def test_bedroom_bed_and_wardrobe_fit() -> None:
    _, plan, items = bedroom()
    assert (plan.rect.w, plan.rect.h) == (3200, 3750)
    vs = place_room(plan, items, 600, 8, LIMIT_S, 42)
    assert vs
    v = vs[0]
    types = [p.type for p in v.placements]
    assert "bed_double" in types and {"wardrobe", "wardrobe_sliding"} & set(types)
    assert not v.dropped and not v.unreachable
    for x in vs:
        check(plan, items, x)
    bed = next(p for p in v.placements if p.type == "bed_double")
    windows = {g.side for g in plan.gaps if g.kind == "window"}
    assert bed.side not in windows, "изголовье у окна"


def _signature(v: Variant) -> tuple:
    return tuple(sorted((p.item_id, p.side, p.x // 300, p.y // 300) for p in v.placements))


def test_variants_differ_and_sorted() -> None:
    _, plan, items = bedroom()
    vs = place_room(plan, items, 600, 8, LIMIT_S, 42)
    assert len(vs) >= 2
    assert len({_signature(v) for v in vs}) == len(vs)
    assert [v.score for v in vs] == sorted((v.score for v in vs), reverse=True)


def test_optional_items_dropped_when_no_room() -> None:
    _, plan, items = bedroom()
    ids = _Ids("x")
    extra = []
    for _ in range(4):
        for w in wardrobes(ids, plan.room.id, 2400):
            w.required = False
            extra.append(w)
    vs = place_room(plan, items + extra, 600, 2, LIMIT_S, 42)
    v = vs[0]
    assert v.dropped, "лишние шкафы не поместились бы"
    assert any(p.type == "bed_double" for p in v.placements)
    check(plan, items + extra, v)


def test_same_seed_same_result() -> None:
    _, plan, items = bedroom()
    a = place_room(plan, items, 600, 3, LIMIT_S, 42)
    b = place_room(plan, items, 600, 3, LIMIT_S, 42)
    assert [_signature(v) for v in a] == [_signature(v) for v in b]


def test_slow_machine_gives_the_same_variants(monkeypatch: pytest.MonkeyPatch) -> None:
    """D-110: перебор вариантов останавливает условное время решателя, а не часы."""
    _, plan, items = bedroom()
    usual = place_room(plan, items, 600, 8, LIMIT_S, 42)
    clock = iter(range(0, 10_000, 2))  # между двумя взглядами на часы проходит 2 с
    monkeypatch.setattr("app.generator.place.time.monotonic", lambda: float(next(clock)))
    slow = place_room(plan, items, 600, 8, LIMIT_S, 42)
    assert len(usual) > 3
    assert [_signature(v) for v in slow] == [_signature(v) for v in usual]


def test_reachable_detects_blocked_zone() -> None:
    _, plan, _ = bedroom()
    r = plan.rect
    door = plan.door_zones[0]
    # перегородка-шкаф поперёк комнаты отрезает дальнюю половину от двери
    far_top = door.y0 > (r.y0 + r.y1) // 2
    wall_y = (r.y0 + r.y1) // 2
    wall = Rect(r.x0, wall_y, r.x1, wall_y + 100)
    far = (
        Rect(r.x0, r.y0, r.x0 + 600, r.y0 + 600)
        if far_top
        else Rect(r.x0, r.y1 - 600, r.x0 + 600, r.y1)
    )
    v = Variant(
        [
            Placement("wall", "wardrobe", None, wall.x0, wall.y0, 0, [("wardrobe", wall)], []),
            Placement("far", "desk", None, far.x0, far.y0, 0, [], [far]),
        ],
        0,
    )
    assert reachable(plan, v, 600) == ["far"]
    v.placements.pop(0)
    assert reachable(plan, v, 600) == []


@pytest.mark.parametrize("slug", SLUGS)
def test_whole_flat_respects_rules(slug: str) -> None:
    ctx, plans = setup(slug, "family_2kids_cat")
    o = options(ctx, plans)[0]
    items = items_for(ctx, plans, o)
    for rid, its in items.items():
        plan = plans[rid]
        if "kitchen" in o.rooms[rid]:
            its = [kitchen_item(plan, kitchen_options(plan, ctx.profile)), *its]
        vs = place_room(plan, its, room_passage(plan, ctx.profile), 8, LIMIT_S, 42)
        if not its:
            continue
        assert vs, plan.room.name
        for v in vs:
            check(plan, its, v)
        placed = {p.item_id for p in vs[0].placements}
        if "kitchen" in o.rooms[rid]:
            assert f"{rid}-kitchen-1" in placed, "гарнитур выпал"


def test_always_returns_variant_even_without_time() -> None:
    """Медленная машина: решатель не успел, но вариант есть, а невставшее в dropped."""
    ctx, plans = setup("demo-studio-27", "family_2kids_cat")
    o = options(ctx, plans)[0]
    items = items_for(ctx, plans, o)
    rid = next(r for r, fs in o.rooms.items() if "kitchen" in fs)
    plan = plans[rid]
    its = [kitchen_item(plan, kitchen_options(plan, ctx.profile)), *items[rid]]
    vs = place_room(plan, its, room_passage(plan, ctx.profile), 8, 0.05, 42)
    assert len(vs) == 1
    placed = {p.item_id for p in vs[0].placements}
    groups = {it.alt_group or it.id for it in its if it.id in placed}
    assert groups | set(vs[0].dropped) >= {it.alt_group or it.id for it in its}
    check(plan, its, vs[0])


def _empty_room(w: int, h: int) -> RoomPlan:
    _, plan, _ = bedroom()
    return replace(
        plan,
        rect=Rect(0, 0, w, h),
        gaps=[],
        door_zones=[],
        window_zones=[],
        obstacles=[],
        obstacle_kinds=[],
    )


@pytest.mark.parametrize(("side", "width", "noted"), [(3000, 2200, False), (2000, 1700, True)])
def test_sofa_shrinks_only_when_the_usual_one_does_not_fit(side, width, noted) -> None:
    plan = _empty_room(side, side)
    items = sofas(_Ids(plan.room.id), plan.room.id, 3, bed=False)
    v = place_room(plan, items, 600, 1, LIMIT_S, 42)[0]
    assert not v.dropped
    [(_, r)] = v.placements[0].parts
    assert max(r.w, r.h) == width
    notes = compact_notes(plan, items, v, {"sofa_2": "диван"})
    assert bool(notes) == noted
    if noted:
        assert "диван" in notes[0] and "1700×900 мм вместо 2200×950" in notes[0]


def test_blocked_room_keeps_everything_except_the_blocker() -> None:
    """Раньше комната без прохода получала одни кровати, остальное выпадало."""
    _, plan, _ = bedroom()
    plan = replace(_empty_room(4000, 3000), door_zones=[Rect(0, 2100, 900, 3000)], room=plan.room)
    ids = _Ids("r")
    bed = double_bed(ids, "r", 1600)
    [near, far] = [wardrobes(ids, "r", 900)[0] for _ in range(2)]
    v = Variant(
        [
            Placement(bed.id, bed.type, "N", 1500, 0, 0, [("bed_double", Rect(1500, 0, 3100, 2000))],
                      [Rect(3100, 400, 3800, 2000)]),
            Placement(near.id, near.type, None, 1000, 2100, 0,
                      [("wardrobe", Rect(1000, 2100, 1600, 3000))], [Rect(900, 2100, 1000, 3000)]),
            Placement(far.id, far.type, None, 0, 0, 0, [("wardrobe", Rect(0, 0, 900, 600))],
                      [Rect(0, 600, 900, 1300)]),
        ],
        7000.0,
        {"required": 2000.0},
    )  # fmt: skip
    assert reachable(plan, v, 600), "шкаф у двери перекрывает проход к кровати"
    eased = clear_passage(plan, [bed, near, far], v, 600)
    assert eased is not None and not reachable(plan, eased, 600)
    assert {p.item_id for p in eased.placements} == {bed.id, far.id}
    assert eased.dropped == [near.alt_group]
    assert eased.score == 6000.0 and eased.terms["required"] == 1000.0
