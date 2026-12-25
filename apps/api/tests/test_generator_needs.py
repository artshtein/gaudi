"""Шаги 2-3 пайплайна: функции комнат и состав мебели (план G2, задача 2)."""

import pytest

from app.core.config import Settings
from app.generator.analyze import analyze
from app.generator.cases import build_case, case_ids
from app.generator.context import make_context
from app.generator.design import empty_design
from app.generator.needs import (
    ItemSpec,
    _Ids,
    desks,
    dining,
    double_bed,
    items_for,
    passage,
    room_passage,
    sleep_capacity,
    sofas,
    wardrobes,
)
from app.generator.rules import rule
from app.generator.zoning import choose, options, wants
from app.llm.client import LlmClient


def setup(slug: str, family: str):
    ctx = make_context(build_case(slug, family), empty_design("t", 1, 1, ""))
    plans = analyze(ctx.model)
    return ctx, plans


def household_size(profile: dict) -> int:
    hh = profile["household"]
    return int(hh["adults_count"]) + int(hh["kids_count"]) + int(hh.get("elderly_count") or 0)


@pytest.mark.parametrize(("slug", "family"), case_ids())
def test_everyone_has_a_bed(slug: str, family: str) -> None:
    ctx, plans = setup(slug, family)
    opts = options(ctx, plans)
    assert opts and opts[0].id == "z1"
    items = items_for(ctx, plans, opts[0])
    assert sleep_capacity(items) >= household_size(ctx.profile)
    # у каждого помещения свой список, ids уникальны
    ids = [it.id for its in items.values() for it in its]
    assert len(ids) == len(set(ids))
    assert set(items) == {r.id for r in ctx.model.rooms}


@pytest.mark.parametrize(("slug", "family"), case_ids())
def test_every_room_function_assigned_once(slug: str, family: str) -> None:
    ctx, plans = setup(slug, family)
    o = options(ctx, plans)[0]
    want_room, want_zone = wants(ctx.profile)
    everywhere = [f for fs in o.rooms.values() for f in fs]
    for fn in set(want_room) | set(want_zone):
        assert fn in everywhere, fn
    for r in ctx.model.rooms:
        if r.type in ("kitchen", "kitchen_living"):
            assert o.rooms[r.id][0] == "kitchen"


def test_family_with_kids_in_two_room_flat_gets_kids_room_and_desk() -> None:
    ctx, plans = setup("demo-2k-54", "family_2kids_cat")
    o = options(ctx, plans)[0]
    mains = [fs[0] for fs in o.rooms.values()]
    assert "kids" in mains and "sleep_parents" in mains
    items = items_for(ctx, plans, o)
    flat = [it for its in items.values() for it in its]
    assert any(it.zone_kind == "work" and it.type == "desk" for it in flat)
    kids_room = next(rid for rid, fs in o.rooms.items() if fs[0] == "kids")
    assert sum(it.type == "kids_desk" for it in items[kids_room]) >= 1  # старшему 9 лет


def test_single_in_studio_has_no_kids_items() -> None:
    ctx, plans = setup("demo-studio-27", "single_studio")
    o = options(ctx, plans)[0]
    assert all("kids" not in fs for fs in o.rooms.values())
    items = items_for(ctx, plans, o)
    flat = [it for its in items.values() for it in its]
    assert not any(it.type in ("kids_bed", "cot", "bunk_bed", "kids_desk") for it in flat)
    room = next(r for r in ctx.model.rooms if r.type == "kitchen_living")
    assert {"kitchen", "living", "sleep_parents"} <= set(o.rooms[room.id])


def test_double_bed_has_side_and_foot_clearances() -> None:
    from app.generator.needs import _Ids

    bed = double_bed(_Ids("r"), "r", 1800)
    side = rule("placement", "bed.side_clear")
    foot = rule("placement", "bed.foot_clear")
    body = next(p for p in bed.parts if p.type == "bed_double")
    assert body.w == 1800
    sides = [c for c in bed.clears if c.w == side]
    assert len(sides) == 2
    assert sides[0].x + sides[0].w <= body.x and sides[1].x >= body.x + body.w
    feet = [c for c in bed.clears if c.d == foot and c.y == body.y + body.d]
    assert len(feet) == 1 and feet[0].w == body.w


def test_passage_for_elderly() -> None:
    assert (
        passage({"household": {"elderly_count": 1}}) == rule("placement", "passage.elderly") == 1000
    )
    assert passage({"household": {"elderly_count": 0}}) == rule("placement", "passage.min") == 600
    ctx, _ = setup("demo-1k-38", "rent_out")
    assert passage(ctx.profile) == (1000 if ctx.profile["household"].get("elderly_count") else 600)


def test_bathroom_has_toilet_sink_and_wash() -> None:
    ctx, plans = setup("demo-2k-54", "couple_euro2")
    items = items_for(ctx, plans, options(ctx, plans)[0])
    bath = next(r for r in ctx.model.rooms if r.type == "bathroom_combined")
    types = [it.type for it in items[bath.id]]
    assert "toilet" in types and "bath_sink" in types
    assert {"bath", "shower"} & set(types)
    toilet = next(it for it in items[bath.id] if it.type == "toilet")
    assert toilet.prefer["sewer_max"] == rule("placement", "riser.toilet_max")


def test_tall_flag_from_window_rule() -> None:
    ctx, plans = setup("demo-2k-54", "couple_euro2")
    flat: list[ItemSpec] = [
        it for its in items_for(ctx, plans, options(ctx, plans)[0]).values() for it in its
    ]
    assert any(it.tall for it in flat if it.type == "wardrobe")
    assert not any(it.tall for it in flat if it.type == "bath_sink")


def test_choose_without_llm_takes_best() -> None:
    ctx, plans = setup("demo-2k-54", "family_2kids_cat")
    opts = options(ctx, plans)
    picked, why, by_llm = choose(opts, ctx, LlmClient(Settings(llm_provider="none")))
    assert picked is opts[0] and not by_llm and why


def test_notes_are_unique_and_shared_kids_room_is_named() -> None:
    ctx, plans = setup("demo-2k-54", "big_family_2k")
    o = options(ctx, plans)[0]
    assert len(o.notes) == len(set(o.notes))
    assert any(n.startswith("дети вместе в одной детской") for n in o.notes)


def _groups(items: list[ItemSpec]) -> dict[str, list[ItemSpec]]:
    out: dict[str, list[ItemSpec]] = {}
    for it in items:
        if it.alt_group:
            out.setdefault(it.alt_group, []).append(it)
    return out


def test_alternatives_for_tight_rooms() -> None:
    """Шкаф распашной или купе, стол со стульями с трёх или двух сторон,
    раковина обычная или мини, ванна или душ разных размеров: одна группа, один предмет."""
    ctx, plans = setup("demo-2k-54", "family_2kids_cat")
    flat = [it for its in items_for(ctx, plans, options(ctx, plans)[0]).values() for it in its]
    groups = _groups(flat)
    wardrobe = next(g for g in groups.values() if g[0].type == "wardrobe")
    assert {it.type for it in wardrobe} == {"wardrobe", "wardrobe_sliding"}
    assert wardrobe[0].clears[0].d > wardrobe[1].clears[0].d, "перед купе проход меньше"
    dining = next(g for g in groups.values() if g[0].type.startswith("dining"))
    assert sorted(len(it.clears) for it in dining if not it.prefer["step"]) == [2, 2, 3]
    sinks = next(g for g in groups.values() if g[0].type == "bath_sink")
    assert sinks[0].w > sinks[1].w and sinks[0].prefer["rank"] < sinks[1].prefer["rank"]
    wash = next(g for g in groups.values() if g[0].type in ("bath", "shower"))
    assert len(wash) == 3


def test_room_passage_capped_in_bathroom() -> None:
    ctx, plans = setup("demo-2k-54", "couple_euro2")
    ctx.profile.setdefault("household", {})["elderly_count"] = 1
    bath = next(p for p in plans.values() if p.room.type == "bathroom_combined")
    room = next(p for p in plans.values() if p.room.type == "bedroom")
    assert room_passage(room, ctx.profile) == rule("placement", "passage.elderly")
    assert room_passage(bath, ctx.profile) == rule("placement", "passage.wet_max")


def test_default_door_swing_into_rooms_and_out_of_bathrooms() -> None:
    _, plans = setup("demo-2k-54", "couple_euro2")
    doors = {p.room.type: [g.swing_in for g in p.gaps if g.kind == "door"] for p in plans.values()}
    assert doors["bedroom"] == [True]
    assert doors["bathroom_combined"] == [False]


def test_smaller_sizes_go_down_from_the_wanted_one() -> None:
    """Запасные размеры: первым обычный, каждый следующий шаг уже, группа одна."""
    ids = _Ids("r")
    for its in (
        sofas(ids, "r", 3, bed=False),
        sofas(ids, "r", 2, bed=True),
        desks(ids, "r"),
        desks(ids, "r", "kids_desk"),
        wardrobes(ids, "r", 1800),
        dining(ids, "r", 6),
    ):
        assert len({it.alt_group for it in its}) == 1
        assert len({it.id for it in its}) == len(its)
        widths: dict[int, set[int]] = {}
        for it in its:
            widths.setdefault(it.prefer["step"], set()).add(it.w)
        order = [next(iter(widths[k])) for k in sorted(widths)]
        assert all(len(v) == 1 for v in widths.values())
        assert order == sorted(order, reverse=True) and len(order) >= 2


def test_sofa_bed_stays_a_sofa_bed() -> None:
    """Раскладной диван попадал в спецификацию как обычный."""
    for it in sofas(_Ids("r"), "r", 3, bed=True):
        assert it.type == "sofa_bed" and it.parts[0].type == "sofa_bed"
