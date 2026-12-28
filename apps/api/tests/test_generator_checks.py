"""Жёсткие проверки H1-H6, H9, H11 (план G2, задача 5): пары «нарушение есть / нет»."""

from app.domain.apartment.model import Point
from app.generator.checks import Violation, footprint, hard
from app.generator.design import DesignModel, Furniture, Kitchen, KitchenModule, Partition, Size3
from app.generator.geom import Rect, Side, local_to_world
from app.generator.needs import size
from app.generator.rules import rule
from tests.test_generator_needs import setup

ROT = {"N": 0, "E": 90, "S": 180, "W": 270}
N = 0


def put(
    room: Rect, rid: str, typ: str, side: Side, t: int, dims: tuple[int, int, int], d0: int = 0
) -> Furniture:
    """Предмет спиной к стороне side, начиная с t вдоль неё, на отступе d0 от стены."""
    global N
    N += 1
    w, d, h = dims
    r = local_to_world(room, side, t, t + w, d0, d0 + d)
    return Furniture(
        id=f"f{N}",
        type=typ,
        room_id=rid,
        position=Point(x=r.x0, y=r.y0),
        rotation=ROT[side],  # type: ignore[arg-type]
        size=Size3(w=w, d=d, h=h),
    )


def flat():
    ctx, plans = setup("demo-2k-54", "couple_euro2")
    return ctx, plans


def run(ctx, plans, furniture: list[Furniture], **kw) -> list[Violation]:
    design: DesignModel = ctx.design.model_copy(update={"furniture": furniture, **kw})
    return hard(design, plans, ctx)


def codes(vs: list[Violation]) -> list[str]:
    return sorted(v.code for v in vs if not v.todo)


def bedroom(plans):
    p = plans["r1"]  # 3200×3750, окно на N, дверь на S у восточного угла
    assert (p.rect.w, p.rect.h) == (3200, 3750)
    return p


def bed_on_west(p, t: int | None = None) -> Furniture:
    w, d, h = 1600, size("bed_double")[1], size("bed_double")[2]
    t = (p.rect.h - w) // 2 if t is None else t
    return put(p.rect, "r1", "bed_double", "W", t, (w, d, h))


# ------------------------------------------------------------------ геометрия
def test_footprint_rotates_size() -> None:
    _, plans = flat()
    p = bedroom(plans)
    f = put(p.rect, "r1", "desk", "E", 100, (1200, 600, 750))
    r = footprint(f)
    assert (r.w, r.h) == (600, 1200) and r.x1 == p.rect.x1 and r.y0 == p.rect.y0 + 100


# ------------------------------------------------------------------ чисто
def test_clean_bedroom_has_no_violations() -> None:
    ctx, plans = flat()
    p = bedroom(plans)
    assert run(ctx, plans, [bed_on_west(p)]) == []


# ------------------------------------------------------------------ H1
def test_h1_outside_walls() -> None:
    ctx, plans = flat()
    p = bedroom(plans)
    bed = bed_on_west(p)
    bed = bed.model_copy(update={"position": Point(x=bed.position.x - 100, y=bed.position.y)})
    assert "H1" in codes(run(ctx, plans, [bed]))


def test_h1_overlap() -> None:
    ctx, plans = flat()
    p = bedroom(plans)
    bed = bed_on_west(p)
    desk = put(p.rect, "r1", "desk", "W", 1500, (1000, 600, 750))
    vs = run(ctx, plans, [bed, desk])
    assert any(v.code == "H1" and set(v.item_ids) == {bed.id, desk.id} for v in vs)


# ------------------------------------------------------------------ H3
def test_h3_tall_furniture_blocks_window_and_radiator() -> None:
    ctx, plans = flat()
    p = bedroom(plans)
    wardrobe = put(p.rect, "r1", "wardrobe", "N", 800, (1500, 600, 2200))
    texts = [v.text for v in run(ctx, plans, [wardrobe]) if v.code == "H3"]
    assert any("окно" in t for t in texts) and any("батарею" in t for t in texts)


def test_h3_low_furniture_under_window_is_fine() -> None:
    ctx, plans = flat()
    p = bedroom(plans)
    tv = put(p.rect, "r1", "tv_unit", "N", 900, (1200, 400, 500), d0=150)
    assert "H3" not in codes(run(ctx, plans, [tv]))


def test_h3_door_zone() -> None:
    ctx, plans = flat()
    p = bedroom(plans)
    rack = put(p.rect, "r1", "rack", "E", p.rect.h - 500, (500, 400, 1800))
    assert any(v.code == "H3" and "двери" in v.text for v in run(ctx, plans, [rack]))


# ------------------------------------------------------------------ H4
def test_h4_wardrobe_front() -> None:
    ctx, plans = flat()
    p = bedroom(plans)
    wardrobe = put(p.rect, "r1", "wardrobe", "E", 900, (1800, 600, 2200))
    assert "H4" not in codes(run(ctx, plans, [wardrobe]))
    desk = put(p.rect, "r1", "desk", "E", 1000, (1200, 600, 750), d0=600 + 500)
    vs = run(ctx, plans, [wardrobe, desk])
    assert any(v.code == "H4" and v.item_ids == (wardrobe.id,) for v in vs)


def test_h4_sliding_needs_less() -> None:
    ctx, plans = flat()
    p = bedroom(plans)
    gap = int(rule("placement", "wardrobe.front_clear_sliding"))
    sliding = put(p.rect, "r1", "wardrobe_sliding", "E", 900, (1800, 600, 2200))
    hinged = sliding.model_copy(update={"type": "wardrobe"})
    desk = put(p.rect, "r1", "desk", "E", 1000, (1200, 600, 750), d0=600 + gap)
    assert "H4" not in codes(run(ctx, plans, [sliding, desk]))
    assert "H4" in codes(run(ctx, plans, [hinged, desk]))


# ------------------------------------------------------------------ H5
def test_h5_double_bed_against_side_wall() -> None:
    ctx, plans = flat()
    p = bedroom(plans)
    corner = bed_on_west(p, t=p.rect.h - 1600)
    assert any(v.code == "H5" and "двух" in v.text for v in run(ctx, plans, [corner]))


def test_h5_single_bed_in_corner_is_fine() -> None:
    ctx, plans = flat()
    p = bedroom(plans)
    w, d, h = size("bed_single")
    bed = put(p.rect, "r1", "bed_single", "W", p.rect.h - w, (w, d, h))
    assert "H5" not in codes(run(ctx, plans, [bed]))


def test_h5_foot_blocked() -> None:
    ctx, plans = flat()
    p = bedroom(plans)
    bed = bed_on_west(p)
    blocker = put(
        p.rect,
        "r1",
        "desk",
        "E",
        1300,
        (1200, 600, 750),
        d0=p.rect.w - size("bed_double")[1] - 600 - 300,
    )
    vs = run(ctx, plans, [bed, blocker])
    assert any(v.code == "H5" and "изножья" in v.text for v in vs)


# ------------------------------------------------------------------ H6
def test_h6_toilet_far_from_riser() -> None:
    ctx, plans = flat()
    p = plans["r4"]  # санузел, стояк в СВ углу
    dims = tuple(size("toilet_wall_hung"))
    near = put(p.rect, "r4", "toilet_wall_hung", "N", 1300, dims)  # type: ignore[arg-type]
    far = put(p.rect, "r4", "toilet_wall_hung", "S", 1600, dims)  # type: ignore[arg-type]
    assert "H6" not in codes(run(ctx, plans, [near]))
    assert "H6" in codes(run(ctx, plans, [far]))


def test_h6_no_riser_goes_to_todo() -> None:
    ctx, plans = flat()
    p = plans["r2"]  # гостиная без стояка
    washer = put(p.rect, "r2", "washer", "E", 300, (600, 600, 850))
    vs = run(ctx, plans, [washer])
    assert "H6" not in codes(vs)
    assert any(v.code == "H6" and v.todo for v in vs)


# ------------------------------------------------------------------ H2
def test_h2_cut_off_by_furniture() -> None:
    ctx, plans = flat()
    p = bedroom(plans)
    barrier = put(p.rect, "r1", "rack", "W", 0, (p.rect.h, 600, 1800), d0=0)
    barrier = barrier.model_copy(
        update={
            "position": Point(x=p.rect.x0, y=p.rect.y0 + 1800),
            "rotation": 0,
            "size": Size3(w=p.rect.w, d=600, h=1800),
        }
    )
    desk = put(p.rect, "r1", "desk", "N", 0, (1000, 600, 750))
    vs = run(ctx, plans, [barrier, desk])
    assert any(v.code == "H2" and v.item_ids == (desk.id,) for v in vs)
    assert "H2" not in codes(run(ctx, plans, [desk]))


# ------------------------------------------------------------------ H9
def kitchen_run(between: int, hob_first: bool = False) -> Kitchen:
    m = [
        KitchenModule(module="fridge", w=600, wall="w", offset=0),
        KitchenModule(module="f", w=300, wall="w", offset=600),
        KitchenModule(module="sink", w=600, wall="w", offset=900),
        KitchenModule(module="g", w=between, wall="w", offset=1500),
        KitchenModule(module="hob", w=600, wall="w", offset=1500 + between),
        KitchenModule(module="h", w=300, wall="w", offset=2100 + between),
    ]
    if hob_first:
        m = [m[4], m[3], m[2], m[1], m[0]]
    return Kitchen(layout="linear", run=m)


def test_h9_worktop_between_sink_and_hob() -> None:
    ctx, plans = flat()
    need = int(rule("placement", "kitchen.sink_hob_min"))
    assert "H9" not in codes(run(ctx, plans, [], kitchen=kitchen_run(need)))
    assert "H9" in codes(run(ctx, plans, [], kitchen=kitchen_run(need - 100)))


def test_h9_hob_at_run_end() -> None:
    ctx, plans = flat()
    vs = run(ctx, plans, [], kitchen=kitchen_run(600, hob_first=True))
    assert any(v.code == "H9" and "углу" in v.text for v in vs)


def test_h9_hob_next_to_window() -> None:
    ctx, plans = flat()
    p = plans["r3"]  # кухня, окно на N
    under = put(p.rect, "r3", "kitchen_hob", "N", 900, (600, 600, 900))
    away = put(p.rect, "r3", "kitchen_hob", "E", 1500, (600, 600, 900))
    k = kitchen_run(600)
    assert any("окну" in v.text for v in run(ctx, plans, [under], kitchen=k))
    assert not any("окну" in v.text for v in run(ctx, plans, [away], kitchen=k))


# ------------------------------------------------------------------ H11 и сложная форма
def test_h11_partitions_need_permission() -> None:
    ctx, plans = flat()
    wall = Partition(id="p1", start=Point(x=150, y=2000), end=Point(x=1500, y=2000), thickness=75)
    assert "H11" in codes(run(ctx, plans, [], partitions=[wall]))
    ctx.profile.setdefault("spaces", {})["partitions_allowed"] = "yes"
    assert "H11" not in codes(run(ctx, plans, [], partitions=[wall]))


def test_non_rect_room_goes_to_todo() -> None:
    ctx, plans = flat()
    p = bedroom(plans)
    p.has_zone = False
    bed = bed_on_west(p)
    bed = bed.model_copy(update={"position": Point(x=bed.position.x - 100, y=bed.position.y)})
    vs = run(ctx, plans, [bed])
    assert codes(vs) == [] and any(v.todo for v in vs)


def test_h2_elderly_need_wider_passage() -> None:
    """Щель 800 мм: обычной семье хватает, для пожилых нужно 1000."""
    ctx, plans = flat()
    p = bedroom(plans)
    barrier = Furniture(
        id="barrier",
        type="rack",
        room_id="r1",
        position=Point(x=p.rect.x0, y=p.rect.y0 + 1800),
        rotation=0,
        size=Size3(w=p.rect.w - 800, d=600, h=1800),
    )
    desk = put(p.rect, "r1", "desk", "N", 0, (1000, 600, 750))
    assert "H2" not in codes(run(ctx, plans, [barrier, desk]))
    ctx.profile.setdefault("household", {})["elderly_count"] = 1
    assert "H2" in codes(run(ctx, plans, [barrier, desk]))


def test_h1_furniture_through_an_inner_wall() -> None:
    ctx, plans = flat()
    p = bedroom(plans)
    bed = bed_on_west(p)
    r = footprint(bed)
    assert "H1" not in codes(run(ctx, plans, [bed]))
    w = ctx.model.walls[0].model_copy(
        update={
            "id": "inside",
            "start": Point(x=r.x0 + 500, y=r.y0 + 300),
            "end": Point(x=r.x0 + 1500, y=r.y0 + 300),
            "thickness": 100,
        }
    )
    ctx.model = ctx.model.model_copy(update={"walls": [*ctx.model.walls, w]})
    vs = run(ctx, plans, [bed])
    assert [v.item_ids for v in vs if v.code == "H1"] == [(bed.id,)]
