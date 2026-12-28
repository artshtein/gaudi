"""Шаг 4 пайплайна: варианты кухонного гарнитура (план G2, задача 3)."""

import itertools
from dataclasses import replace
from math import hypot

import pytest

from app.core.config import Settings
from app.domain.apartment.builder import build
from app.domain.apartment.geometry import recompute
from app.generator import furnish
from app.generator.analyze import RoomPlan, analyze
from app.generator.cases import case_of
from app.generator.checks import hard
from app.generator.context import make_context
from app.generator.design import empty_design
from app.generator.geom import Rect, side_length
from app.generator.kitchen import appliances, free_segments, options, split_fill
from app.generator.rules import rule
from app.llm.client import LlmClient
from tests.test_generator_plan import SLUGS, model

PROFILE = {
    "kitchen": {"appliances": ["fridge", "dw45", "oven"], "hob": "induction4"},
    "laundry": {"washer_place": "bathroom"},
}


def kitchen_plan(slug: str):
    plans = analyze(model(slug))
    return next(p for p in plans.values() if p.room.type in ("kitchen", "kitchen_living"))


@pytest.mark.parametrize("x", [150, 300, 850, 900, 950, 1800, 2350])
def test_split_fill_modules(x: int) -> None:
    parts = split_fill(x)
    assert parts is not None and sum(parts) == x
    assert all(150 <= p <= 900 and p % 50 == 0 for p in parts)


def test_split_fill_rejects_odd_sizes() -> None:
    assert split_fill(0) == []
    assert split_fill(100) is None
    assert split_fill(175) is None


@pytest.mark.parametrize("slug", SLUGS)
def test_kitchen_has_options(slug: str) -> None:
    plan = kitchen_plan(slug)
    opts = options(plan, PROFILE)
    assert opts, plan.room.name
    assert opts == sorted(opts, key=lambda o: -o.score)


@pytest.mark.parametrize("slug", SLUGS)
def test_modules_cover_run_without_gaps(slug: str) -> None:
    plan = kitchen_plan(slug)
    step = rule("placement", "kitchen.module_step")
    for o in options(plan, PROFILE):
        by_side: dict[str, list[tuple[int, int]]] = {}
        for name, side, t0, t1 in o.placed:
            by_side.setdefault(side, []).append((t0, t1))
            assert (t1 - t0) % step == 0 and t0 % step == 0, name
            if name == "base":
                assert 150 <= t1 - t0 <= 900
        for side, spans in by_side.items():
            spans.sort()
            for (_, b), (a, _) in itertools.pairwise(spans):
                assert a == b, f"{side}: зазор или нахлёст"
            assert spans[-1][1] <= side_length(plan.rect, side)
        assert [m.w for m in o.modules] == [t1 - t0 for _, _, t0, t1 in o.placed]
        assert all(m.wall for m in o.modules)


@pytest.mark.parametrize("slug", SLUGS)
def test_h9_and_h6(slug: str) -> None:
    plan = kitchen_plan(slug)
    gap = rule("placement", "kitchen.sink_hob_min")
    edge = rule("placement", "kitchen.hob_edge_min")
    for o in options(plan, PROFILE):
        names = [p[0] for p in o.placed]
        i, j = sorted((names.index("sink"), names.index("hob")))
        assert sum(p[3] - p[2] for p in o.placed[i + 1 : j]) >= gap
        # плита не у торца ряда и не в углу: с обеих сторон столешница не меньше edge
        h = names.index("hob")
        same = [p for p in o.placed if p[1] == o.placed[h][1]]
        k = same.index(o.placed[h])
        left = sum(p[3] - p[2] for p in same[:k] if p[0] in ("base", "corner"))
        right = sum(p[3] - p[2] for p in same[k + 1 :] if p[0] == "base")
        assert min(left, right) >= edge or (k > 0 and same[k - 1][0] == "base" and left >= edge)
        assert plan.sewer is not None
        d = hypot(o.sink_at[0] - plan.sewer[0], o.sink_at[1] - plan.sewer[1])
        assert d <= rule("placement", "riser.sink_max")


@pytest.mark.parametrize("slug", SLUGS)
def test_bodies_avoid_doors_obstacles_and_fridge_avoids_windows(slug: str) -> None:
    plan = kitchen_plan(slug)
    for o in options(plan, PROFILE):
        for r in o.body:
            assert not any(r.overlap(z) for z in plan.door_zones + plan.obstacles)
            assert r.overlap(plan.rect) == r.area
        fridge = o.body[[p[0] for p in o.placed].index("fridge")]
        assert not any(fridge.overlap(z) for z in plan.window_zones)


def test_dishwasher_and_washer_follow_profile() -> None:
    a = appliances({"kitchen": {"appliances": ["dw60", "washer_kitchen"], "hob": "induction2"}})
    assert a["dishwasher"] == 600 and a["washer"] == 600 and a["hob"] == 450
    assert "dishwasher" not in appliances({"kitchen": {"appliances": []}})


def test_without_sewer_options_carry_note() -> None:
    plan = kitchen_plan("demo-2k-54")
    plan.sewer = None
    opts = options(plan, PROFILE)
    assert opts
    assert all(any("стояк" in n for n in o.notes) for o in opts)


def test_free_segments_skip_doors() -> None:
    plan = kitchen_plan("demo-2k-54")
    door = next(g for g in plan.gaps if g.kind == "door")
    for a, b in free_segments(plan, door.side):
        assert b <= door.t0 or a >= door.t1


def test_small_kitchen_drops_dishwasher_with_note() -> None:
    plan = kitchen_plan("demo-3k-68")  # одна свободная стена 2800, окно с низким подоконником
    opts = options(plan, PROFILE)
    assert opts
    assert all("dishwasher" not in [p[0] for p in o.placed] for o in opts)
    assert all("посудомойка не поместилась в гарнитур" in o.notes for o in opts)


@pytest.mark.parametrize("slug", SLUGS)
def test_module_bodies_do_not_overlap(slug: str) -> None:
    plan = kitchen_plan(slug)
    for o in options(plan, PROFILE):
        for i, a in enumerate(o.body):
            for b in o.body[i + 1 :]:
                assert a.overlap(b) == 0, o.layout


def test_corner_layout_found_where_two_walls_meet_freely() -> None:
    opts = options(kitchen_plan("demo-2k-54"), PROFILE)
    corner = [o for o in opts if o.layout == "corner"]
    assert corner
    o = corner[0]
    assert len(o.sides) == 2 and [p[0] for p in o.placed].count("corner") == 1


# ------------------------------------------------------------------ H9: окно на соседней стене
def narrow_flat():
    """Узкая кухня-гостиная: окно в торце на N, дверь на длинной стене W. Гарнитур от двери
    доходит до угла с окном."""
    return recompute(
        build(
            {
                "slug": "narrow",
                "spine_y": 3000,
                "rooms": [
                    {"id": "r1", "type": "bedroom", "x0": 0, "y0": 0, "x1": 3200, "y1": 3000},
                    {"id": "r2", "type": "hallway", "x0": 0, "y0": 3000, "x1": 3200, "y1": 5800},
                    {"id": "r3", "type": "kitchen_living", "x0": 3200, "y0": 0, "x1": 5800,
                     "y1": 5800},
                ],
                "openings": [
                    {"type": "window", "room": "r1", "side": "N", "width": 1400},
                    {"type": "window", "room": "r3", "side": "N", "width": 1500},
                    {"type": "door", "between": ["r2", "r1"], "width": 800},
                    {"type": "door", "between": ["r2", "r3"], "width": 900,
                     "shift": -600},
                    {"type": "door", "room": "r2", "side": "S", "width": 900},
                ],
                "fixed": [],
            }
        )
    )  # fmt: skip


def narrow_plan() -> RoomPlan:
    plan = analyze(narrow_flat())["r3"]
    # E без стены, как у комнаты сложной формы: гарнитуру остаётся только W
    return replace(plan, open_spans={"E": [(0, plan.rect.h)]})


def hob_by_window(o, plan: RoomPlan) -> bool:
    edge = int(rule("placement", "kitchen.hob_edge_min"))
    hob: Rect = o.body[[p[0] for p in o.placed].index("hob")]
    return any(hob.inflate(edge).overlap(z) for z in plan.window_zones)


def test_hob_keeps_away_from_window_on_adjacent_wall() -> None:
    plan = narrow_plan()
    opts = options(plan, PROFILE)
    assert opts
    assert not [o.placed for o in opts if hob_by_window(o, plan)]
    # техника та же: модули переставлены, а не выброшены
    assert all("dishwasher" in [p[0] for p in o.placed] for o in opts)


def test_narrow_kitchen_passes_h9_end_to_end(monkeypatch) -> None:
    monkeypatch.setattr(furnish, "analyze", lambda m: {**analyze(m), "r3": narrow_plan()})
    pkg = case_of(narrow_flat(), "narrow", "couple_euro2")
    ctx = make_context(pkg, empty_design("case", 1, 1, ""))
    res = furnish.run(ctx, LlmClient(Settings(llm_provider="none")))
    assert ctx.design.kitchen is not None
    assert not [v.text for v in hard(ctx.design, res.plans, ctx) if v.code == "H9"]


def test_kitchen_kept_with_note_when_window_cannot_be_avoided() -> None:
    plan = narrow_plan()
    # полоса окна вдоль всего ряда, сразу за холодильником: плите некуда отойти
    plan.window_zones = [Rect(plan.rect.x0 + 650, plan.rect.y0, plan.rect.x1, plan.rect.y1)]
    opts = options(plan, PROFILE)
    assert opts
    assert all("плиту не удалось отодвинуть от окна" in o.notes for o in opts)
    assert all("dishwasher" in [p[0] for p in o.placed] for o in opts)
