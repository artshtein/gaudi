"""Сборка 3D-сцены из модели квартиры и проекта (план docs/plans/2026-12-16-viewer3d.md)."""

from shapely.geometry import Point as SPoint
from shapely.geometry import Polygon

from app.core.config import Settings
from app.domain.apartment.model import ApartmentModel, Fixed
from app.generator.cases import build_case, case_ids
from app.generator.design import DesignModel, Furniture, Kitchen, Partition, Size3
from app.generator.pipeline import generate
from app.llm.client import LlmClient
from app.scene.build import build_scene
from app.scene.model import Box


def _apt(walls, openings=(), rooms=(), ceiling=2700) -> ApartmentModel:
    return ApartmentModel.model_validate(
        {
            "meta": {"ceiling_height": ceiling},
            "walls": [
                {
                    "id": f"w{i}",
                    "start": {"x": a[0], "y": a[1]},
                    "end": {"x": b[0], "y": b[1]},
                    "thickness": t,
                    **extra,
                }
                for i, (a, b, t, extra) in enumerate(walls)
            ],
            "openings": list(openings),
            "rooms": list(rooms),
        }
    )


def _op(kind, offset, width, height, sill=0, wall="w0"):
    return {
        "id": f"o{offset}",
        "type": kind,
        "wall_id": wall,
        "offset": offset,
        "width": width,
        "height": height,
        "sill_height": sill,
    }


def _walls(scene) -> list[Box]:
    return [b for b in scene.boxes if b.kind == "wall"]


def _design(**kw) -> DesignModel:
    return DesignModel(order_id="o", apartment_version=1, profile_version=1, concept_slug="c", **kw)


def test_plain_wall_one_box():
    s = build_scene(_apt([((0, 0), (4000, 0), 200, {})]), None)
    (b,) = _walls(s)
    assert (b.x, b.z, b.y0, b.w, b.d, b.h, b.yaw) == (2000, 0, 0, 4000, 200, 2700, 0)


def test_door_cuts_wall():
    s = build_scene(_apt([((0, 0), (4000, 0), 200, {})], [_op("door", 1000, 900, 2100)]), None)
    ws = sorted(_walls(s), key=lambda b: (b.y0, b.x))
    assert [(b.w, b.y0, b.h) for b in ws] == [(1000, 0, 2700), (2100, 0, 2700), (900, 2100, 600)]
    assert ws[2].x == 1450


def test_window_has_sill():
    s = build_scene(
        _apt([((0, 0), (4000, 0), 200, {})], [_op("window", 1000, 1200, 1500, sill=800)]), None
    )
    ws = sorted(_walls(s), key=lambda b: (b.y0, b.x))
    assert len(ws) == 4
    over = [(b.y0, b.h) for b in ws if b.w == 1200]
    assert sorted(over) == [(0, 800), (2300, 400)]


def test_opening_at_end_and_full_length():
    s = build_scene(_apt([((0, 0), (4000, 0), 200, {})], [_op("door", 0, 900, 2100)]), None)
    assert all(b.w > 0 and b.h > 0 for b in _walls(s))
    s = build_scene(_apt([((0, 0), (4000, 0), 200, {})], [_op("arch", 0, 4000, 2100)]), None)
    assert [(b.w, b.y0) for b in _walls(s)] == [(4000, 2100)]


def test_overlapping_openings():
    """Ошибка распознавания: проёмы внахлёст. Сцена строится, куски стены не перекрываются."""
    s = build_scene(
        _apt(
            [((0, 0), (5000, 0), 200, {})],
            [_op("door", 1000, 1000, 2100), _op("window", 1500, 1500, 1500, sill=800)],
        ),
        None,
    )
    full = [b for b in _walls(s) if b.y0 == 0 and b.h == 2700]
    spans = sorted((b.x - b.w / 2, b.x + b.w / 2) for b in full)
    assert spans == [(0, 1000), (3000, 5000)]


def test_oblique_wall_yaw():
    (b,) = _walls(build_scene(_apt([((0, 0), (3000, 3000), 200, {})]), None))
    assert (b.yaw, b.w, b.x, b.z) == (4500, 4243, 1500, 1500)


def test_wall_height_override():
    (b,) = _walls(build_scene(_apt([((0, 0), (4000, 0), 200, {"height": 3000})]), None))
    assert b.h == 3000


def test_furniture_rotated():
    """Габарит как в generator/checks.footprint: при повороте 90 ширина и глубина меняются."""
    f = Furniture(
        id="f1",
        type="wardrobe",
        room_id="r1",
        position={"x": 100, "y": 200},
        rotation=90,
        size=Size3(w=1200, d=600, h=2200),
    )
    s = build_scene(_apt([((0, 0), (4000, 0), 200, {})]), _design(furniture=[f]), 3)
    (b,) = [b for b in s.boxes if b.kind == "furniture"]
    assert (b.x, b.z, b.w, b.d, b.h, b.yaw, b.ref) == (400, 800, 1200, 600, 2200, 9000, "wardrobe")
    assert s.design_version == 3


def test_partitions_from_design():
    p = Partition(id="p1", start={"x": 0, "y": 1000}, end={"x": 2000, "y": 1000}, thickness=100)
    s = build_scene(_apt([((0, 0), (4000, 0), 200, {})], ceiling=2800), _design(partitions=[p]))
    (b,) = [b for b in s.boxes if b.kind == "partition"]
    assert (b.x, b.z, b.w, b.d, b.h) == (1000, 1000, 2000, 100, 2800)


ROOM = {
    "id": "r1",
    "name": "Комната",
    "type": "living",
    "polygon": [{"x": 0, "y": 0}, {"x": 4000, "y": 0}, {"x": 4000, "y": 3000}, {"x": 0, "y": 3000}],
}


def test_floors_per_room():
    s = build_scene(_apt([((0, 0), (4000, 0), 200, {})], rooms=[ROOM]), None)
    (f,) = s.floors
    assert f.room_id == "r1" and f.type == "living" and len(f.points) == 4


def test_no_rooms_scene():
    s = build_scene(_apt([((0, 0), (4000, 0), 200, {}), ((0, 0), (0, 3000), 200, {})]), None)
    assert s.floors == [] and len(_walls(s)) == 3  # две стены и узел угла
    cam = next(c for c in s.cameras if c.name == "entrance")
    # входа нет: камера в центре габарита, смотрит вдоль +x чуть вниз
    assert (cam.pos.x, cam.pos.y, cam.pos.z) == (1950, 1600, 1450)
    assert (cam.target.x, cam.target.y, cam.target.z) == (2950, 1200, 1450)
    assert (s.bounds.x0, s.bounds.z0, s.bounds.x1, s.bounds.z1) == (-100, -100, 4000, 3000)


def test_top_camera_above_center():
    s = build_scene(_apt([((0, 0), (4000, 0), 200, {}), ((0, 0), (0, 3000), 200, {})]), None)
    top = next(c for c in s.cameras if c.name == "top")
    assert (top.pos.x, top.pos.z, top.target.y) == (1950, 1450, 0)
    assert top.pos.y == round(1.2 * 4100)


def test_entrance_camera_in_hallway():
    pkg = build_case(*case_ids()[0])
    r = generate(pkg, LlmClient(Settings(llm_provider="none")))
    apt = ApartmentModel.model_validate(pkg["apartment"]["model"])
    s = build_scene(apt, r.design, 1)
    cam = next(c for c in s.cameras if c.name == "entrance")
    halls = [
        Polygon([(p.x, p.y) for p in rm.polygon])
        for rm in apt.rooms
        if rm.type in ("hallway", "corridor")
    ]
    assert any(h.contains(SPoint(cam.pos.x, cam.pos.z)) for h in halls)
    assert cam.pos.y == 1600
    assert any(b.kind == "furniture" for b in s.boxes)


def test_sill_clipped_to_wall():
    s = build_scene(
        _apt([((0, 0), (4000, 0), 200, {})], [_op("window", 1000, 1200, 1500, sill=3000)]), None
    )
    assert all(b.y0 + b.h <= 2700 for b in _walls(s))


def test_empty_top_camera_not_degenerate():
    top = next(c for c in build_scene(_apt([]), None).cameras if c.name == "top")
    assert top.pos.y >= 3000


BOX = [
    ((0, 0), (6000, 0), 600, {}),
    ((6000, 0), (6000, 4000), 200, {}),
    ((6000, 4000), (0, 4000), 200, {}),
    ((0, 4000), (0, 0), 200, {}),
    ((2000, 0), (2000, 4000), 100, {}),
]


def _room(rid, kind, x0, x1):
    return {
        "id": rid,
        "name": rid,
        "type": kind,
        "polygon": [
            {"x": x0, "y": 0},
            {"x": x1, "y": 0},
            {"x": x1, "y": 4000},
            {"x": x0, "y": 4000},
        ],
    }


def test_entrance_balcony_door_is_not_entrance():
    """Балконная дверь из коридора на улицу (балкона в модели нет) не вход."""
    apt = _apt(
        BOX,
        [_op("balcony_door", 500, 800, 2100, wall="w0")],
        rooms=[_room("h", "corridor", 0, 2000), _room("l", "living", 2000, 6000)],
    )
    cam = next(c for c in build_scene(apt, None).cameras if c.name == "entrance")
    assert cam.target.x - cam.pos.x == 1000  # запасной вид, а не от балконной двери


def test_entrance_door_in_merged_room():
    """Прихожая слита с гостиной: единственная наружная дверь всё равно вход.
    Отступ считается от толщины стены двери (600), а не от самой толстой стены."""
    walls = [*BOX[:4], ((2000, 0), (2000, 4000), 900, {})]
    apt = _apt(
        walls,
        [_op("door", 3000, 900, 2100, wall="w0")],
        rooms=[_room("k", "kitchen_living", 0, 6000)],
    )
    cam = next(c for c in build_scene(apt, None).cameras if c.name == "entrance")
    assert (cam.pos.x, cam.pos.z) == (3450, 900)


def _fixed(kind, x, y, w, d, rotation=0):
    return {"id": f"{kind}{x}", "type": kind, "position": {"x": x, "y": y},
            "size": {"w": w, "d": d}, "rotation": rotation}  # fmt: skip


def test_fixed_boxes_heights():
    """Оборудование коробками: стояк до потолка, щит на 1500-1900, радиатор на 150-650,
    центр по `position`, поворот по `rotation`."""
    apt = _apt([((0, 0), (4000, 0), 200, {})], ceiling=2800)
    apt.fixed = [
        Fixed.model_validate(f)
        for f in (
            _fixed("riser_sewer", 300, 300, 110, 110),
            _fixed("electric_panel", 1000, 120, 400, 120),
            _fixed("radiator", 2000, 150, 800, 100, rotation=90),
            _fixed("water_meter", 3000, 200, 200, 100),
        )
    ]
    s = build_scene(apt, None)
    got = {b.ref: b for b in s.boxes if b.kind == "fixed"}
    assert set(got) == {"riser_sewer", "electric_panel", "radiator", "water_meter"}
    r = got["riser_sewer"]
    assert (r.x, r.z, r.w, r.d, r.y0, r.h) == (300, 300, 110, 110, 0, 2800)
    p = got["electric_panel"]
    assert (p.y0, p.h) == (1500, 400)
    rad = got["radiator"]
    assert (rad.x, rad.z, rad.w, rad.d, rad.y0, rad.h, rad.yaw) == (
        2000,
        150,
        800,
        100,
        150,
        500,
        9000,
    )
    m = got["water_meter"]
    assert (m.y0, m.y0 + m.h) == (1200, 1500)


def _kitchen_module(x, y, rotation=0, h=850, w=600, kind="kitchen_base"):
    return Furniture(
        id=f"k{x}-{y}",
        type=kind,
        room_id="k",
        position={"x": x, "y": y},
        rotation=rotation,
        size=Size3(w=w, d=600, h=h),
    )


def test_upper_cabinets_over_kitchen_run():
    """Над каждым модулем ниже столешницы шкаф той же длины у стены за спинкой модуля,
    глубиной 350, низ на counter_h + фартук. Высокий модуль (пенал) шкафа не даёт."""
    mods = [
        _kitchen_module(0, 200),
        _kitchen_module(600, 200),
        _kitchen_module(1200, 200, h=2100, kind="kitchen_tall"),
        _kitchen_module(3000, 1000, rotation=90),
    ]
    d = _design(furniture=mods, kitchen=Kitchen(layout="corner", counter_h=900, upper_h=720))
    s = build_scene(_apt([((0, 0), (4000, 0), 200, {})]), d)
    up = sorted((b for b in s.boxes if b.kind == "kitchen_upper"), key=lambda b: (b.x, b.z))
    assert [(b.x, b.z, b.w, b.d, b.y0, b.h, b.yaw) for b in up] == [
        (300, 375, 600, 350, 1500, 720, 0),
        (900, 375, 600, 350, 1500, 720, 0),
        # поворот 90: спинка у восточной стороны габарита (x 3000-3600), шкаф у x 3600
        (3425, 1300, 600, 350, 1500, 720, 9000),
    ]


def test_upper_cabinets_clip_to_ceiling():
    """Низкий потолок обрезает высоту шкафа, низ остаётся над фартуком; без места шкафа нет."""
    d = _design(furniture=[_kitchen_module(0, 200)], kitchen=Kitchen(layout="linear"))
    s = build_scene(_apt([((0, 0), (4000, 0), 200, {})], ceiling=2000), d)
    (b,) = [b for b in s.boxes if b.kind == "kitchen_upper"]
    assert (b.y0, b.h) == (1500, 500)
    high = _design(
        furniture=[_kitchen_module(0, 200)],
        kitchen=Kitchen(layout="linear", counter_h=1000, upper_h=720),
    )
    high.kitchen.counter_h = 1450  # столешница с фартуком выше потолка 2000
    s = build_scene(_apt([((0, 0), (4000, 0), 200, {})], ceiling=2000), high)
    assert not [b for b in s.boxes if b.kind == "kitchen_upper"]


def _footprints(boxes):
    from shapely import affinity
    from shapely.geometry import box as sbox
    from shapely.ops import unary_union

    return unary_union(
        [
            affinity.rotate(
                sbox(b.x - b.w / 2, b.z - b.d / 2, b.x + b.w / 2, b.z + b.d / 2),
                b.yaw / 100,
                origin=(b.x, b.z),
            )
            for b in boxes
        ]
    )


def test_upper_cabinets_corner_module_both_walls():
    """Над угловым модулем шкаф у обеих стен, как на развёртке (`counter_spans` даёт углу
    участок на двух стенах). Вторая стена с того конца модуля, где он касается стены
    помещения, а не по соглашению о порядке ряда (ревью)."""
    from shapely.geometry import box as sbox

    apt = _apt([((0, 0), (4000, 0), 200, {})], rooms=[_room("k", "kitchen", 0, 4000)])
    for x, strip_b in ((3400, sbox(3650, 0, 4000, 600)), (0, sbox(0, 0, 350, 600))):
        corner = _kitchen_module(x, 0, kind="kitchen_corner")
        d = _design(furniture=[corner], kitchen=Kitchen(layout="corner"))
        up = [b for b in build_scene(apt, d).boxes if b.kind == "kitchen_upper"]
        cover = _footprints(up)
        strip_a = sbox(x, 0, x + 600, 350)
        assert cover.intersection(strip_a).area == strip_a.area
        assert cover.intersection(strip_b).area == strip_b.area
        assert cover.area == strip_a.area + strip_b.area - strip_a.intersection(strip_b).area


def test_upper_corner_with_axis_contour_and_thick_wall():
    """Контур помещения по осям стен (так строят распознавание и builder): за спинкой
    перегородка 100, сбоку наружная стена 400, угол на конце t = 0. Шкаф второй стены у
    наружной стены, а не на открытом конце (ревью)."""
    from shapely.geometry import box as sbox

    apt = _apt(
        [((0, 0), (4000, 0), 100, {}), ((0, 0), (0, 4000), 400, {})],
        rooms=[_room("k", "kitchen", 0, 4000)],
    )
    corner = _kitchen_module(200, 50, kind="kitchen_corner")
    d = _design(furniture=[corner], kitchen=Kitchen(layout="corner"))
    cover = _footprints([b for b in build_scene(apt, d).boxes if b.kind == "kitchen_upper"])
    strip_b = sbox(200, 50, 550, 650)
    assert cover.intersection(strip_b).area == strip_b.area


def test_corner_node_fills_outer_square():
    """Стены от оси до оси оставляют снаружи Г-угла пустой квадрат t_B/2 × t_A/2. Узел
    закрывает ровно его, на высоту большей стены (ревью задачи 2), и в стены не заходит:
    грани узла продолжают грани стен встык, без нахлёста (ревью задачи 3, швы на листе)."""
    from shapely.geometry import box as sbox

    apt = _apt(
        [((0, 0), (4000, 0), 400, {}), ((0, 0), (0, 3000), 100, {"height": 2500})],
        ceiling=2700,
    )
    s = build_scene(apt, None)
    nodes = [b for b in s.boxes if b.kind == "wall" and b.ref.startswith("node")]
    assert len(nodes) == 1
    n = nodes[0]
    assert (n.y0, n.h) == (0, 2700)
    assert _footprints(nodes).equals(sbox(-50, -200, 0, 0))
    cover = _footprints(_walls(s))
    assert cover.contains(sbox(-50, -200, 0, 0))
    # конец стены, а не начало: тот же угол, стены заданы к узлу
    apt = _apt([((4000, 0), (0, 0), 400, {}), ((0, 3000), (0, 0), 100, {})])
    nodes = [b for b in build_scene(apt, None).boxes if b.ref.startswith("node")]
    assert _footprints(nodes).equals(sbox(-50, -200, 0, 0))


def test_no_node_at_free_end_straight_joint_or_tee():
    """Свободный торец, продолжение стены по прямой и Т-узел (торец на середине другой
    стены или три конца в одной точке, как режет builder) узла не дают: там пустоты нет."""
    apt = _apt(
        [
            ((0, 0), (2000, 0), 200, {}),
            ((2000, 0), (4000, 0), 200, {}),  # по прямой
            ((1000, 0), (1000, 3000), 100, {}),  # Т-узел на середине первой стены
            ((2000, 0), (2000, 3000), 100, {}),  # Т-узел из трёх концов в (2000, 0)
        ]
    )
    s = build_scene(apt, None)
    assert not [b for b in s.boxes if b.ref.startswith("node")]


# ── отделка (план docs/plans/2026-12-17-viewer3d-3.md) ───────────────────────

SQUARE = [
    ((0, 0), (4000, 0), 200, {}),
    ((4000, 0), (4000, 3000), 200, {}),
    ((4000, 3000), (0, 3000), 200, {}),
    ((0, 3000), (0, 0), 200, {}),
]


def _wf(zone, a, b, h0, h1, color=None, wall="w0", room="r1"):
    from app.generator.design import WallFinish

    return WallFinish(
        room_id=room,
        wall_id=wall,
        material="краска",
        color={"hex": color} if color else None,
        area_m2=0,
        zone=zone,
        a=a,
        b=b,
        h0=h0,
        h1=h1,
    )


def _finish(scene) -> list[Box]:
    return sorted((b for b in scene.boxes if b.kind == "finish"), key=lambda b: (b.y0, b.x))


def test_finish_panels_on_room_side():
    """Участок на северной стене: панель 10 мм перед внутренней гранью (контур по осям, грань
    на y = 100), длина и высота участка, цвет из ведомости в нижнем регистре."""
    apt = _apt(SQUARE, rooms=[ROOM])
    s = build_scene(apt, _design(walls_finish=[_wf("accent", 0, 3800, 0, 2700, "#A0B1C2")]))
    (p,) = _finish(s)
    assert (p.x, p.z, p.y0, p.w, p.d, p.h, p.yaw) == (2000, 105, 0, 3800, 10, 2700, 0)
    assert (p.ref, p.color) == ("accent", "#a0b1c2")


def test_finish_panel_on_east_side_and_clipped_to_ceiling():
    apt = _apt(SQUARE, rooms=[ROOM], ceiling=2600)
    s = build_scene(apt, _design(walls_finish=[_wf("main", 0, 2800, 0, 2700, "#ffffff", "w1")]))
    (p,) = _finish(s)
    # по 10 мм у концов отданы панелям N и S (угол помещения не общий)
    assert (p.x, p.z, p.w, p.d, p.h) == (3895, 1500, 10, 2780, 2600)


def test_finish_up_to_room_ceiling_reaches_wall_top():
    """Отделка до отметки потолка помещения (от чистого пола, 2590) тянется до верха стены
    сцены (2700), иначе под потолком полоса голой стены; плитка ниже потолка своей высоты."""
    from app.generator.design import Ceiling

    apt = _apt(SQUARE, rooms=[ROOM], ceiling=2700)
    wf = [_wf("tile", 0, 3800, 0, 2000, "#ffffff"), _wf("main", 0, 3800, 2000, 2590, "#eeeeee")]
    design = _design(
        walls_finish=wf, ceilings=[Ceiling(room_id="r1", type="stretch", level_mm=2590)]
    )
    ps = _finish(build_scene(apt, design))
    assert [(p.ref, p.y0, p.y0 + p.h) for p in ps] == [("tile", 0, 2000), ("main", 2000, 2700)]


def test_finish_panel_cut_by_openings():
    """Окно в середине участка оставляет подоконную часть и перемычку, дверь у края режет
    панель до пола; проёмы стороны те же, что у `finish.openings_on`."""
    apt = _apt(
        SQUARE,
        [_op("window", 1000, 1200, 1500, sill=800), _op("door", 3000, 800, 2100)],
        rooms=[ROOM],
    )
    s = build_scene(apt, _design(walls_finish=[_wf("main", 0, 3800, 0, 2700, "#ffffff")]))
    ps = _finish(s)
    area = sum(p.w * p.h for p in ps)
    # грань от x = 100: окно на t 900-2100, дверь на t 2900-3700
    assert area == 3800 * 2700 - 1200 * 1500 - 800 * 2100
    under = [p for p in ps if p.y0 == 0 and p.h == 800]
    assert [(p.x, p.w) for p in under] == [(1600, 1200)]
    over = [p for p in ps if p.y0 == 2300]
    assert any(p.x == 1600 and p.w == 1200 and p.h == 400 for p in over)


def test_finish_zones_do_not_overlap_and_grey_without_color():
    """Фартук без цвета серый по зоне и вырезан из основной окраски той же стены."""
    apt = _apt(SQUARE, rooms=[ROOM])
    wf = [_wf("main", 0, 3800, 0, 2700, "#ffffff"), _wf("backsplash", 1000, 2000, 900, 1500)]
    ps = _finish(build_scene(apt, _design(walls_finish=wf)))
    splash = [p for p in ps if p.ref == "backsplash"]
    assert [(p.w, p.y0, p.h, p.color) for p in splash] == [(1000, 900, 600, "#cfd3d6")]
    assert sum(p.w * p.h for p in ps) == 3800 * 2700


def test_finish_non_rect_room_by_its_contour_and_unknown_wall():
    l_room = {
        **ROOM,
        "polygon": [
            {"x": 0, "y": 0},
            {"x": 4000, "y": 0},
            {"x": 4000, "y": 1500},
            {"x": 2000, "y": 1500},
            {"x": 2000, "y": 3000},
            {"x": 0, "y": 3000},
        ],
    }
    wf = [_wf("main", 0, 3800, 0, 2700, "#ffffff")]
    (p,) = _finish(build_scene(_apt(SQUARE, rooms=[l_room]), _design(walls_finish=wf)))
    assert (p.x, p.z, p.w, p.d) == (2000, 105, 3800, 10)
    wf = [_wf("main", 0, 3800, 0, 2700, "#ffffff", wall="nope")]
    assert _finish(build_scene(_apt(SQUARE, rooms=[ROOM]), _design(walls_finish=wf))) == []


def test_finish_panel_not_inside_furniture_at_wall():
    """За модулями кухни и верхними шкафами у грани панели нет: коробки не пересекаются,
    иначе ломается порядок граней на аксонометрии (ревью задачи 1)."""
    from app.generator.design import Kitchen

    mods = [_kitchen_module(100 + 600 * i, 100) for i in range(3)]
    design = _design(
        furniture=mods,
        walls_finish=[_wf("main", 0, 3800, 0, 2700, "#ffffff")],
        kitchen=Kitchen(layout="linear", counter_h=850, upper_h=700),
    )
    s = build_scene(_apt(SQUARE, rooms=[ROOM]), design)
    solid = [b for b in s.boxes if b.kind in ("furniture", "kitchen_upper")]
    assert len(solid) == 6
    for p in _finish(s):
        for b in solid:
            plan = _footprints([p]).intersection(_footprints([b])).area
            height = min(p.y0 + p.h, b.y0 + b.h) - max(p.y0, b.y0)
            assert plan < 1 or height <= 0, (p, b)
    # за гарнитуром (x 100-1900, 0-850, и шкафы выше фартука) панели нет, остальное есть
    assert sum(p.w * p.h for p in _finish(s)) < 3800 * 2700 - 1800 * 850


def test_floor_color_by_material():
    from app.generator.design import Floor
    from app.scene.build import floor_tone

    assert floor_tone("кварцвинил светлый дуб без фаски") == "#d8c3a0"
    assert floor_tone("ламинат дуб натуральный") == "#c4a27a"
    assert floor_tone("Керамогранит матовый") == "#cfd8dc"
    assert floor_tone("наливной пол") is None
    # из концепций: оттенок важнее породы (ревью ветки, первое совпадение давало средний дуб)
    assert floor_tone("паркет орех") == "#8a6a4f"
    assert floor_tone("инженерная доска дуб тёмный копчёный") == "#8a6a4f"
    assert floor_tone("паркет светлый ёлочкой") == "#d8c3a0"
    assert floor_tone("ламинат беленый дуб") == "#d8c3a0"
    assert floor_tone("керамогранит под бетон 60×120") == "#b9b8b4"
    assert floor_tone("мрамор или керамогранит чёрно-белый в шахматку") == "#cfd8dc"
    apt = _apt(SQUARE, rooms=[ROOM])
    floors = [
        Floor(
            room_id="r1",
            material="керамогранит",
            zone="kitchen_work",
            polygon=[{"x": 0, "y": 0}, {"x": 1, "y": 0}, {"x": 1, "y": 1}],
        ),
        Floor(room_id="r1", material="паркет дуб"),
    ]
    (f,) = build_scene(apt, _design(floors=floors)).floors
    assert f.color == "#c4a27a"
    (f,) = build_scene(apt, None).floors
    assert f.color is None


def test_no_finish_without_walls_finish():
    s = build_scene(_apt(SQUARE, rooms=[ROOM]), _design())
    assert _finish(s) == [] and s.floors[0].color is None


def test_generated_finish_panels_inside_rooms():
    """На планировке из генератора панели есть и каждая лежит у границы своего помещения."""
    pkg = build_case(*case_ids()[16])
    design = generate(pkg, LlmClient(Settings(llm_provider="none"))).design
    apt = ApartmentModel.model_validate(pkg["apartment"]["model"])
    s = build_scene(apt, design)
    ps = _finish(s)
    assert len(ps) > 10
    rooms = [Polygon([(p.x, p.y) for p in r.polygon]).buffer(300) for r in apt.rooms]
    assert all(any(r.contains(SPoint(p.x, p.z)) for r in rooms) for p in ps)
    assert any(f.color for f in s.floors)
    # панели не пересекаются ни между собой (углы помещений), ни с мебелью и стояками у стен:
    # у пересекающихся коробок порядок граней аксонометрии ошибался
    solid = [b for b in s.boxes if b.kind in ("furniture", "kitchen_upper", "fixed", "finish")]
    for p in ps:
        for b in solid:
            if b is p:
                continue
            cut = _footprints([p]).intersection(_footprints([b]))
            height = min(p.y0 + p.h, b.y0 + b.h) - max(p.y0, b.y0)
            # длина панели чётная, центр целый: даже касания внахлёст на 0,5 мм нет
            assert cut.area < 1e-6 or height <= 0, (p, b)
