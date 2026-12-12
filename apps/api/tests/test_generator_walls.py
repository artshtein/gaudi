"""Точки на стенах помещения (план G3, задача 1)."""

import pytest

from app.generator import furnish
from app.generator.analyze import analyze
from app.generator.cases import build_case
from app.generator.checks import footprint
from app.generator.context import make_context
from app.generator.design import Furniture, Point, Size3, empty_design
from app.generator.geom import local_to_world, side_length, world_to_local
from app.generator.walls import Spot, face_point, fit, free_spans, from_wall, to_wall
from tests.test_generator_furnish import NO_LLM

SLUGS = ("demo-studio-27", "demo-1k-38", "demo-euro2-44", "demo-2k-54", "demo-3k-68")


def ctx_for(slug: str, family: str = "couple_euro2"):
    return make_context(build_case(slug, family), empty_design("case", 1, 1, ""))


@pytest.mark.parametrize("slug", SLUGS)
def test_to_wall_and_back(slug: str) -> None:
    ctx = ctx_for(slug)
    for plan in analyze(ctx.model).values():
        if not plan.is_rect:
            continue
        for side in plan.wall_ids:
            L = side_length(plan.rect, side)
            for t in (L // 4, L // 2, 3 * L // 4):
                wid, off = to_wall(ctx.model, plan, Spot(side, t))
                back = from_wall(ctx.model, plan, wid, off)
                assert back is not None, (plan.room.id, side, t)
                assert back[0] == side and abs(back[1] - t) <= 1
                x, y = face_point(ctx.model, wid, off, plan.room.id)
                r = plan.rect
                assert r.x0 - 1 <= x <= r.x1 + 1 and r.y0 - 1 <= y <= r.y1 + 1


@pytest.mark.parametrize("slug", SLUGS)
def test_spans_keep_off_corners_and_openings(slug: str) -> None:
    ctx = ctx_for(slug)
    for plan in analyze(ctx.model).values():
        if not plan.is_rect:
            continue
        for side, spans in free_spans(plan, [], 300).items():
            L = side_length(plan.rect, side)
            for a, b in spans:
                assert a >= 100 and b <= L - 100
                for g in plan.gaps:
                    if g.side == side:
                        assert b <= g.t0 - 100 or a >= g.t1 + 100


def _bedroom(ctx):
    plans = analyze(ctx.model)
    return next(p for p in plans.values() if p.room.type == "bedroom" and p.is_rect)


ROT = {"N": 0, "E": 90, "S": 180, "W": 270}


def _blind_side(plan):
    return next(
        s
        for s in plan.wall_ids
        if side_length(plan.rect, s) >= 2000 and not any(g.side == s for g in plan.gaps)
    )


def _along(plan, side, typ: str, h: int) -> Furniture:
    r = local_to_world(plan.rect, side, 600, 1600, 0, 500)
    return Furniture(
        id=typ,
        type=typ,
        room_id=plan.room.id,
        position=Point(x=r.x0, y=r.y0),
        rotation=ROT[side],
        size=Size3(w=1000, d=500, h=h),
    )


def _covers(spans, a: int, b: int) -> bool:
    return any(s0 < b and s1 > a for s0, s1 in spans)


def test_wardrobe_blocks_wall_dresser_does_not_above_it() -> None:
    ctx = ctx_for("demo-2k-54")
    plan = _bedroom(ctx)
    s = _blind_side(plan)
    wardrobe = _along(plan, s, "wardrobe", 2400)
    assert not _covers(free_spans(plan, [wardrobe], 300)[s], 600, 1600)
    assert not _covers(free_spans(plan, [wardrobe], 2300)[s], 600, 1600)
    dresser = _along(plan, s, "dresser", 800)
    assert not _covers(free_spans(plan, [dresser], 300)[s], 600, 1600)
    assert _covers(free_spans(plan, [dresser], 900)[s], 700, 1500)
    desk = _along(plan, s, "desk", 750)
    assert _covers(free_spans(plan, [desk], 300)[s], 700, 1500)


def test_kitchen_wall_closed_below_counter_open_above() -> None:
    ctx = ctx_for("demo-2k-54", "family_2kids_cat")
    furnish.run(ctx, NO_LLM)
    plans = analyze(ctx.model)
    base = [f for f in ctx.design.furniture if f.type in ("kitchen_base", "kitchen_sink")]
    assert base
    f = base[0]
    plan = plans[f.room_id]
    low = free_spans(plan, ctx.design.furniture, 300)
    high = free_spans(plan, ctx.design.furniture, 1050)
    for side in low:
        t0, t1, d0, _ = world_to_local(plan.rect, side, footprint(f))
        if d0 <= 100:
            assert not _covers(low[side], t0 + 1, t1 - 1)
            assert _covers(high[side], t0 + 1, t1 - 1)
            break
    else:
        raise AssertionError("модуль не у стены")


def test_fit_keeps_block_inside_span() -> None:
    assert fit([(100, 500)], 0, 80) == 140
    assert fit([(100, 500)], 300, 80) == 300
    assert fit([(100, 150)], 300, 80) is None
    assert fit([(100, 300), (800, 1000)], 700, 80) == 840


def test_wall_notes_follow_rules(monkeypatch) -> None:
    """Примечание листа 21 берёт числа из правил; без плитки до потолка пишет высоту плитки
    (ревью G5, п. 11)."""
    from app.generator.sheets import walls as sheet

    real = sheet.rule
    assert any("плитка до потолка" in n and "200 мм" in n for n in sheet.wall_notes())

    def tile_2000(name: str, path: str):
        return 0 if path == "walls.bath_tile_full" else real(name, path)

    monkeypatch.setattr(sheet, "rule", tile_2000)
    notes = sheet.wall_notes()
    assert not any("до потолка" in n for n in notes)
    assert any("плитка до 2000 мм" in n for n in notes)
