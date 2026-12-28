"""Распознавание R1, задача 4: проёмы."""

import pytest

from app.generator.plan.measure import along
from app.recognition.extract import extract
from app.recognition.openings import detect_openings
from app.recognition.scale import MM_PER_PT_1, Scale, find_scale
from app.recognition.types import Prims, Seg
from app.recognition.walls import WallCand, detect_walls
from tests.recognition.synth import SLUGS, synth_pdf
from tests.recognition.test_walls import _offset


def _found(slug: str, rotation: int = 0):
    data, model, _ = synth_pdf(slug, rotation)
    prims = extract(data, 0)
    scale = find_scale(prims)
    walls = detect_walls(prims, scale)
    return model, detect_openings(prims, walls, scale), _offset(walls, model)


@pytest.mark.parametrize("rotation", [0, 270])
@pytest.mark.parametrize("slug", SLUGS)
def test_doors_and_windows(slug, rotation):
    model, ops, (ox, oy) = _found(slug, rotation)
    walls = {w.id: w for w in model.walls}
    used: set[int] = set()
    for o in model.openings:
        c = along(walls[o.wall_id], o.offset + o.width / 2)
        hit = [
            i
            for i, q in enumerate(ops)
            if q.type == o.type
            and abs(q.center[0] - ox - c[0]) <= 50
            and abs(q.center[1] - oy - c[1]) <= 50
            and abs(q.width - o.width) <= 30
        ]
        assert hit, f"{o.id} ({o.type}) не найден"
        used.add(hit[0])
    assert len(used) == len(ops), "лишние проёмы"


def test_door_has_swing_hint():
    _, ops, _ = _found("demo-2k-54")
    doors = [q for q in ops if q.type == "door"]
    assert doors and all(q.swing_hint[:-1] in ("start", "end") for q in doors)
    assert all(q.swing_hint[-1] in "+-" for q in doors)


def test_gap_without_symbol():
    walls = [
        WallCand((0, 1000), (2000, 1000), 200, "fill", 1.0),
        WallCand((2900, 1000), (5000, 1000), 200, "fill", 1.0),
    ]
    prims = Prims([], [], [], [], 842, 595)
    ops = detect_openings(prims, walls, Scale(MM_PER_PT_1 * 50, "dims", 1.0, 50))
    assert len(ops) == 1
    arch = ops[0]
    assert arch.type == "arch" and arch.width == 900 and arch.center == (2450, 1000)
    assert arch.confidence <= 0.5


def _frame(k: float, *spans: tuple[int, int, int]) -> Prims:
    """Отрезки вдоль стены: (начало, конец, поперёк), мм."""
    segs = [Seg((lo / k, y / k), (hi / k, y / k), 0.2, None) for lo, hi, y in spans]
    return Prims(segs, [], [], [], 842, 595)


def test_wall_face_over_piers_does_not_merge_windows():
    """Грань стены нарисована одной линией через весь фасад (raster-03, raster-11):
    она не рама, окна между простенками остаются разными."""
    k = MM_PER_PT_1 * 50
    gaps = [(1000, 2200), (2800, 4000), (4600, 5800)]
    walls = [
        WallCand((lo, 1000), (hi, 1000), 300, "fill", 1.0)
        for lo, hi in ((0, 1000), (2200, 2800), (4000, 4600), (5800, 6800))
    ]
    rails = [(lo, hi, y) for lo, hi in gaps for y in (900, 950)]
    ops = detect_openings(_frame(k, (1000, 5800, 1150), *rails), walls, Scale(k, "dims", 1.0, 50))
    assert sorted((o.type, o.center[0], o.width) for o in ops) == [
        ("window", 1600, 1200),
        ("window", 3400, 1200),
        ("window", 5200, 1200),
    ]


def test_face_line_over_mullion_keeps_one_window():
    """Импост уже простенка: линия по грани над ним всё ещё принадлежит окну."""
    k = MM_PER_PT_1 * 50
    walls = [
        WallCand((lo, 1000), (hi, 1000), 300, "fill", 1.0)
        for lo, hi in ((0, 1000), (2000, 2120), (3400, 5000))
    ]
    prims = _frame(k, (1000, 3400, 1150), (1000, 3400, 850))
    ops = detect_openings(prims, walls, Scale(k, "dims", 1.0, 50))
    assert [(o.type, o.width) for o in ops] == [("window", 2400)]
