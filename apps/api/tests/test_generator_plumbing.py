"""Выводы воды и канализации (план G4, задача 2)."""

import pytest

from app.generator import plumbing
from app.generator.checks import footprint
from app.generator.geom import world_to_local
from app.generator.rules import rule
from app.generator.walls import from_wall
from tests.test_generator_sockets import SLUGS, run

WET = ("bath", "shower", "bath_sink", "toilet_wall_hung", "toilet_floor", "washer", "kitchen_sink")


@pytest.mark.parametrize("slug", SLUGS)
@pytest.mark.parametrize("family", ["couple_euro2", "family_2kids_cat"])
def test_every_fixture_has_outlets_on_its_wall(slug: str, family: str) -> None:
    ctx, plans, _, _ = run(slug, family)
    out = plumbing.place(ctx.model, plans, ctx.design, ctx.profile)
    for f in ctx.design.furniture:
        if f.type not in WET:
            continue
        plan = plans[f.room_id]
        mine = [p for p in out if p.room_id == f.room_id and p.fixture == plumbing.FIXTURE[f.type]]
        assert mine, f.type
        p = mine[0]
        sewer = [o for o in p.outlets if o.kind == "sewer"]
        assert len(sewer) == 1 and p.riser_id
        key = plumbing.RULE_KEY.get(f.type, f.type)
        assert sewer[0].h == rule("plumbing", f"outlet.{key}.sewer_h")
        if f.type.startswith("toilet"):
            assert sewer[0].d_mm == 110
            assert [o.kind for o in p.outlets if o.kind != "sewer"] == ["cold"]
        got = from_wall(ctx.model, plan, p.wall_id, p.offset)
        assert got is not None
        side, t = got
        t0, t1, _, _ = world_to_local(plan.rect, side, footprint(f))
        assert t0 <= t <= t1, (f.type, t0, t, t1)


def test_dishwasher_next_to_sink_goes_under_sink() -> None:
    ctx, plans, _, _ = run("demo-2k-54", "family_2kids_cat")
    out = plumbing.place(ctx.model, plans, ctx.design, ctx.profile)
    dw = [p for p in out if p.fixture == "dishwasher"]
    assert dw and all(p.outlets == [] and "мойкой" in p.why for p in dw)


def test_no_riser_leaves_riser_empty() -> None:
    """Без стояка выводы всё равно ставятся; задачу дизайнеру пишет H6 (test_generator_checks)."""
    ctx, plans, _, _ = run("demo-2k-54", "family_2kids_cat")
    model = ctx.model.model_copy(deep=True)
    model.fixed = [f for f in model.fixed if f.type != "riser_sewer"]
    out = plumbing.place(model, plans, ctx.design, ctx.profile)
    assert out and all(p.riser_id is None for p in out)
