"""Распознавание R1, задача 4: проёмы."""

import pytest

from app.generator.plan.measure import along
from app.recognition.extract import extract
from app.recognition.openings import detect_openings
from app.recognition.scale import MM_PER_PT_1, Scale, find_scale
from app.recognition.types import Prims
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
