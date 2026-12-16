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
    """Сцена, отражённая по x, из отражённого угла даёт зеркальную картинку: x бумаги со
    знаком минус, y тот же."""
    a = _scene(_box(x=1000, z=500, yaw=3000), _box(ref="bed", x=-800, z=-300, w=1600, d=2000))
    b = _scene(_box(x=-1000, z=500, yaw=15000), _box(ref="bed", x=800, z=-300, w=1600, d=2000))
    for c, m in (("se", "sw"), ("ne", "nw")):
        pa = sorted((round(x, 3), round(y, 3)) for f in axo(a, c) for x, y in f.points)
        pb = sorted((round(-x, 3), round(y, 3)) for f in axo(b, m) for x, y in f.points)
        assert pa == pb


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
