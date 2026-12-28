"""Аксонометрия сцены для листа PDF (план docs/plans/2026-12-16-viewer3d-2.md, задача 2)."""

import pytest

from app.scene.axo import Face, axo
from app.scene.model import Bounds, Box, FloorPoly, Scene


def _scene(*boxes: Box, floors=()) -> Scene:
    return Scene(
        boxes=list(boxes),
        floors=list(floors),
        bounds=Bounds(x0=0, z0=0, x1=4000, z1=4000),
        ceiling_height=2700,
    )


def _box(kind="furniture", ref="wardrobe", x=0, z=0, w=1000, d=500, h=800, y0=0, yaw=0) -> Box:
    return Box(kind=kind, ref=ref, x=x, z=z, y0=y0, w=w, d=d, h=h, yaw=yaw)


def _order(faces: list[Face], ref: str) -> list[int]:
    return [i for i, f in enumerate(faces) if f.ref == ref]


def test_unit_box_three_faces():
    """У отдельной коробки видны верх и две боковые грани к зрителю, верх светлее."""
    for corner in ("ne", "nw", "se", "sw"):
        faces = axo(_scene(_box()), corner)
        assert len(faces) == 3
        top = [f for f in faces if f.shade == 1.0]
        assert len(top) == 1
        assert all(0 < f.shade < 1 for f in faces if f is not top[0])
        assert all(len(f.points) == 4 for f in faces)


def test_furniture_behind_wall_hidden_order():
    """Шкаф за стеной (дальше от зрителя) рисуется раньше стены, шкаф перед стеной позже.
    Зритель с юго-востока (+x, +z): стена по оси x на z 2000, «за ней» значит z меньше."""
    wall = _box(kind="wall", ref="w0", x=2000, z=2000, w=4000, d=200, h=2700)
    behind = _box(ref="behind", x=2000, z=1600, h=2200)
    front = _box(ref="front", x=2000, z=2400, h=2200)
    faces = axo(_scene(front, wall, behind), "se", wall_cut=3000)
    assert max(_order(faces, "behind")) < min(_order(faces, "w0"))
    assert max(_order(faces, "w0")) < min(_order(faces, "front"))
    # с северо-запада наоборот
    faces = axo(_scene(front, wall, behind), "nw", wall_cut=3000)
    assert max(_order(faces, "front")) < min(_order(faces, "w0"))
    assert max(_order(faces, "w0")) < min(_order(faces, "behind"))


def test_long_wall_and_small_box_order():
    """Порядок не по глубине центра: длинная стена у дальнего края и тумба у её конца перед
    ней. Центр стены ближе к зрителю, чем центр тумбы, а рисоваться тумба должна позже."""
    wall = _box(kind="wall", ref="w0", x=3000, z=0, w=6000, d=200, h=2700)
    stand = _box(ref="stand", x=300, z=400, w=600, d=400, h=800)
    faces = axo(_scene(wall, stand), "se", wall_cut=3000)
    assert max(_order(faces, "w0")) < min(_order(faces, "stand"))


def test_upper_box_in_front_of_lower():
    """Шкаф над тумбой (по высоте разделены): зритель сверху, верхний рисуется позже."""
    low = _box(ref="low", h=850)
    up = _box(ref="up", y0=1500, h=720, d=350)
    faces = axo(_scene(up, low), "sw")
    assert max(_order(faces, "low")) < min(_order(faces, "up"))


def test_wall_cut():
    """Стены, перегородки и оборудование выше среза срезаются, перемычка над дверью целиком
    выше среза пропадает, мебель и верхние шкафы остаются в полную высоту."""
    wall = _box(kind="wall", ref="w0", h=2700, d=200)
    lintel = _box(kind="wall", ref="lintel", x=3000, y0=2100, h=600, d=200)
    riser = _box(kind="fixed", ref="riser_sewer", x=-2000, w=110, d=110, h=2700)
    tall = _box(ref="wardrobe", x=0, z=1500, h=2200)
    faces = axo(_scene(wall, lintel, riser, tall), "se", wall_cut=1500)
    assert not _order(faces, "lintel")
    top_y = {f.ref: max(p[1] for p in f.points) for f in faces if f.shade == 1.0}
    cut = axo(_scene(_box(kind="wall", ref="w0", h=1500, d=200)), "se")
    full = axo(_scene(_box(ref="wardrobe", x=0, z=1500, h=2200)), "se")
    assert top_y["w0"] == pytest.approx(max(p[1] for f in cut if f.shade == 1.0 for p in f.points))
    assert top_y["wardrobe"] == pytest.approx(
        max(p[1] for f in full if f.shade == 1.0 for p in f.points)
    )
    riser_top = max(p[1] for f in faces if f.ref == "riser_sewer" for p in f.points)
    riser_cut = axo(
        _scene(_box(kind="fixed", ref="riser_sewer", x=-2000, w=110, d=110, h=1500)), "se"
    )
    assert riser_top == pytest.approx(max(p[1] for f in riser_cut for p in f.points))


def test_corners_mirror():
    """Сцена, отражённая по x, из отражённого угла даёт зеркальную картинку в том же порядке:
    x бумаги со знаком минус, тон боковых граней меняется местами, верх остаётся 1.0."""
    a = _scene(_box(x=1000, z=500, yaw=3000), _box(ref="bed", x=-800, z=-300, w=1600, d=2000))
    b = _scene(_box(x=-1000, z=500, yaw=15000), _box(ref="bed", x=800, z=-300, w=1600, d=2000))
    swap = {1.0: 1.0, 0.82: 0.64, 0.64: 0.82}

    def key(f, sign):
        pts = sorted((round(sign * x, 3), round(y, 3)) for x, y in f.points)
        return f.ref, swap[f.shade] if sign < 0 else f.shade, pts

    for c, m in (("se", "sw"), ("ne", "nw")):
        fa, fb = axo(a, c), axo(b, m)
        assert [f.ref for f in fa] == [f.ref for f in fb]
        assert sorted(key(f, 1) for f in fa) == sorted(key(f, -1) for f in fb)


def _who(kind: str, ref: str) -> str:
    """Стены и узлы одного цвета: верх и грани в одной плоскости дают ничью, на бумаге это
    одно и то же, поэтому стены сравниваем по виду, остальное по ref."""
    return kind if kind in ("wall", "partition") else ref


def _traced(scene: Scene, corner, wall_cut: int, step: float = 37.3):
    """Трассировка лучей: для точек бумаги по сетке луч вдоль −d, видимая призма та, чей
    выход ближе к зрителю, тон по грани выхода. Возвращает (совпало, всего), точки у рёбер
    граней (ближе 1 мм) пропускаются."""
    from shapely.geometry import Point, Polygon

    from app.scene import axo as A

    d, r, u = A.view(corner)
    prisms = A._cut(scene.boxes, wall_cut)
    faces = [f for f in axo(scene, corner, wall_cut) if f.kind != "floor"]
    polys = [Polygon(f.points) for f in faces]
    xs = [x for f in faces for x, _ in f.points]
    ys = [y for f in faces for _, y in f.points]
    ok = total = 0
    x = min(xs)
    while x < max(xs):
        y = min(ys)
        while y < max(ys):
            pt = Point(x, y)
            if any(pg.exterior.distance(pt) < 1 for pg in polys):
                y += step
                continue
            o = tuple(x * r[k] + y * u[k] for k in range(3))
            best = None
            for p in prisms:
                lo, hi, face = -1e12, 1e12, None
                # слой по высоте
                if abs(d[1]) > 1e-12:
                    t0, t1 = (p.y0 - o[1]) / d[1], (p.y1 - o[1]) / d[1]
                    lo, hi, face = max(lo, min(t0, t1)), min(hi, max(t0, t1)), ("top", 1.0)
                n = len(p.base)
                cx = sum(q[0] for q in p.base) / n
                cz = sum(q[1] for q in p.base) / n
                for i in range(n):
                    (x0, z0), (x1, z1) = p.base[i], p.base[(i + 1) % n]
                    nx, nz = z1 - z0, -(x1 - x0)
                    if nx * ((x0 + x1) / 2 - cx) + nz * ((z0 + z1) / 2 - cz) < 0:
                        nx, nz = -nx, -nz
                    den = nx * d[0] + nz * d[2]
                    num = nx * (x0 - o[0]) + nz * (z0 - o[2])
                    if abs(den) < 1e-12:
                        if num < 0:
                            lo, hi = 1, 0
                        continue
                    t = num / den
                    if den > 0:  # выход по нормали к зрителю
                        if t < hi:
                            hi = t
                            shade = A.SIDE_LIGHT if nx * r[0] + nz * r[2] > 0 else A.SIDE_DARK
                            face = ("side", shade)
                    else:
                        lo = max(lo, t)
                if lo < hi and (best is None or hi > best[0] + 1e-6):
                    best = (hi, _who(p.box.kind, p.box.ref), face[1] if face else 1.0)
            drawn = next(
                (
                    (_who(f.kind, f.ref), f.shade)
                    for f, pg in zip(reversed(faces), reversed(polys), strict=True)
                    if pg.contains(pt)
                ),
                None,
            )
            if best is not None or drawn is not None:
                total += 1
                ok += best is not None and drawn == (best[1], best[2])
            y += step
        x += step
    return ok, total


def test_wall_joint_faces_match_ray_trace():
    """В Г-узле коробки стен проникают друг в друга, и кусок боковой грани одной стены внутри
    другой ложился поверх видимой грани соседки полосой чужого тона (1% точек на виде).
    Куски внутри других стен не ниже этой не рисуются: картинка совпадает с трассировкой
    лучей во всех точках, с любого угла, и с мебелью у угла (ревью). Без правки 1% точек."""
    from app.scene.build import build_scene
    from tests.scene.test_build import _apt

    apt = _apt([((0, 0), (4000, 0), 100, {}), ((0, 0), (0, 4000), 400, {})])
    scene = build_scene(apt, None)
    scene.boxes.append(_box(ref="wardrobe", x=900, z=400, w=1200, d=600, h=2200))
    for corner in ("ne", "nw", "se", "sw"):
        ok, total = _traced(scene, corner, 3000)
        assert total > 1000 and ok == total, (corner, total - ok)


def test_floors_first():
    """Пол помещений лежит на нуле под всем, его грани идут первыми."""
    floor = FloorPoly(
        room_id="r1",
        type="kitchen",
        points=[{"x": 0, "y": 0}, {"x": 4000, "y": 0}, {"x": 4000, "y": 4000}, {"x": 0, "y": 4000}],
    )
    faces = axo(_scene(_box(x=2000, z=2000), floors=[floor]), "ne")
    assert faces[0].kind == "floor" and faces[0].ref == "kitchen"
    assert all(f.kind != "floor" for f in faces[1:])


def test_wall_strokes_skip_shared_edge_of_collinear_walls():
    """Две соосные стены встык: на общем ребре их боковых граней штриха нет (на листе 32 это
    читалось швом), внешний контур остаётся (ревью задачи 3)."""
    from shapely.geometry import LineString

    from app.generator.sheets.axonometry import _wall_strokes

    a = _box(kind="wall", ref="w0", x=1000, z=0, w=2000, d=200, h=1500)
    b = _box(kind="wall", ref="w1", x=3000, z=0, w=2000, d=200, h=1500)
    faces = axo(_scene(a, b), "se", wall_cut=1500)
    strokes = _wall_strokes(faces)
    front = [i for i, f in enumerate(faces) if f.shade < 1 and f.ref in ("w0", "w1")]
    joint = None
    for i in front:
        for j in front:
            if faces[i].ref == "w0" and faces[j].ref == "w1" and faces[i].shade == faces[j].shade:
                shared = set(
                    map(lambda p: (round(p[0], 3), round(p[1], 3)), faces[i].points)
                ) & set(map(lambda p: (round(p[0], 3), round(p[1], 3)), faces[j].points))
                if len(shared) == 2:
                    joint = LineString(sorted(shared))
    assert joint is not None
    drawn = [LineString(s) for i in front for s in strokes[i]]
    assert not any(
        ln.buffer(0.01).contains(joint.interpolate(0.5, normalized=True)) for ln in drawn
    )
    total = sum(ln.length for ln in drawn)
    assert total > 2 * 4000 * 0.7  # верх и низ фасада по всей длине остались


def test_wall_joints_from_face_and_thickness_step_match_ray_trace():
    """Перегородка от грани стены (не от оси) и смена толщины на одной прямой: грань стены
    и уступ фасада видны везде, кроме места, где за ними вплотную соседка (ревью ветки:
    проба по середине куска гасила грань целиком)."""
    from app.scene.build import build_scene
    from tests.scene.test_build import _apt

    cases = [
        [((0, 0), (4000, 0), 200, {}), ((2000, 100), (2000, 3000), 100, {})],
        [((0, 0), (2000, 0), 300, {}), ((2000, 0), (4000, 0), 100, {})],
    ]
    for walls in cases:
        scene = build_scene(_apt(walls), None)
        for corner in ("ne", "nw", "se", "sw"):
            ok, total = _traced(scene, corner, 1500)
            assert total > 1000 and ok == total, (walls[1], corner, total - ok)


def test_end_face_pressed_into_neighbour_not_drawn():
    """Торец стены, целиком упёртый в соседнюю той же толщины, не рисуется: из se у
    одиночной стены верх и две боковые, у стены со стеной встык только верх и фасад."""
    alone = axo(_scene(_box(kind="wall", ref="w0", x=1000, w=2000, d=200, h=1500)), "se")
    a = _box(kind="wall", ref="w0", x=1000, w=2000, d=200, h=1500)
    b = _box(kind="wall", ref="w1", x=3000, w=2000, d=200, h=1500)
    pair = axo(_scene(a, b), "se")
    assert len([f for f in alone if f.ref == "w0"]) == 3
    assert len([f for f in pair if f.ref == "w0"]) == 2


def _kitchen_scene():
    """Комната 4000×3000, по северной стене (грань y = 100) отделка, фартук и гарнитур:
    нижние модули спинкой к грани, верхние шкафы над фартуком."""
    from app.scene.build import build_scene
    from tests.scene.test_build import ROOM, SQUARE, _apt, _design, _kitchen_module, _wf

    mods = [_kitchen_module(100 + 600 * i, 100) for i in range(3)]  # position: задний левый угол
    wf = [
        _wf("main", 0, 3800, 0, 2700, "#f5f4f0"),
        _wf("backsplash", 0, 1800, 850, 1450),
        _wf("accent", 0, 2800, 0, 2700, "#7a8b6c", wall="w1"),
    ]
    from app.generator.design import Kitchen

    design = _design(
        furniture=mods,
        walls_finish=wf,
        kitchen=Kitchen(layout="linear", counter_h=850, upper_h=700),
    )
    return build_scene(_apt(SQUARE, rooms=[ROOM]), design)


def test_finish_panels_with_kitchen_match_ray_trace():
    """Панели отделки перед стенами и у гарнитура не проваливаются за стену и не перекрывают
    мебель: порядок совпадает с трассировкой со всех углов (план, п. 3). Пока панель заходила
    в модули на 10 мм, порядок пары ломался: 75-80 точек из 9 тыс. на видах из комнаты."""
    scene = _kitchen_scene()
    assert any(b.kind == "finish" for b in scene.boxes)
    for corner in ("ne", "nw", "se", "sw"):
        ok, total = _traced(scene, corner, 1500)
        assert total > 1000 and ok == total, (corner, total - ok)


def test_finish_cut_and_colored():
    """Панели срезаются вместе со стенами, грань несёт цвет из ведомости."""
    from app.scene import axo as A

    scene = _kitchen_scene()
    prisms = A._cut(scene.boxes, 1500)
    assert all(p.y1 <= 1500 for p in prisms if p.box.kind in A.CUT_KINDS)
    assert any(p.box.kind == "finish" for p in prisms)
    faces = axo(scene, "se", 1500)
    assert {f.color for f in faces if f.kind == "finish"} >= {"#f5f4f0", "#7a8b6c"}


def test_finish_end_face_hidden_only_where_neighbour_pressed():
    """Торец панели отделки рисуется только по высоте, где к нему не прижата соседняя
    полоса той же стены. Иначе закрытый торец просвечивал швом между полосами. Полоса 0-1500
    рядом с полосой 850-1500 (вырез под мебель) из se: торец x = 1000 только 0-850."""
    from app.scene.axo import view

    full = _box(kind="finish", ref="main", x=500, z=105, w=1000, d=10, h=1500)
    upper = _box(kind="finish", ref="accent", x=1500, z=105, y0=850, w=1000, d=10, h=650)
    _, _, u = view("se")

    def sides(*boxes):
        return [f for f in axo(_scene(*boxes), "se") if f.ref == "main" and f.shade < 1]

    def tall(f):
        ys = [q[1] for q in f.points]
        return max(ys) - min(ys)

    alone, pair = sides(full), sides(full, upper)
    assert len(alone) == len(pair) == 2  # фасад и торец
    end_alone, end_pair = min(alone, key=tall), min(pair, key=tall)
    assert abs(tall(end_alone) - 1500 * u[1]) < 10
    assert abs(tall(end_pair) - 850 * u[1]) < 10
