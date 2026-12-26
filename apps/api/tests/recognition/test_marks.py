"""Проёмы по пятнам модели сегментации: знака на листе не нашли, а модель проём видит."""

from app.recognition.openings import detect_openings
from app.recognition.scale import Scale
from app.recognition.types import Mark, Prims
from app.recognition.walls import WallCand

SCALE = Scale(10.0, "given", 1.0)  # 10 мм на пиксель


def _wall(x0: int, x1: int) -> WallCand:
    return WallCand((x0, 0), (x1, 0), 400, "fill", 0.9)


def _found(marks: list[Mark], walls: list[WallCand]) -> list[tuple[str, int, int]]:
    cands = detect_openings(Prims(marks=marks, page_w=2000, page_h=2000), walls, SCALE)
    return sorted((o.type, o.center[0], o.width) for o in cands)


def _mark(kind: str, x0: int, x1: int, y: tuple[int, int] = (-200, 200)) -> Mark:
    return Mark(kind, (x0 / 10, y[0] / 10, x1 / 10, y[1] / 10))


WALLS = [_wall(0, 2000), _wall(3500, 6000)]  # разрыв 1500 мм


def test_no_marks_as_before():
    assert _found([], WALLS) == [("arch", 2750, 1500)]


def test_balcony_block():
    """Дверь и окно в одном разрыве: края у торцов стены и друг у друга."""
    for kind in ("hole", "door"):
        got = _found([_mark(kind, 2050, 2700), _mark("window", 2720, 3460)], WALLS)
        assert got == [("balcony_door", 2360, 720), ("window", 3110, 780)], kind


def test_window_mark_fills_gap():
    assert _found([_mark("window", 2060, 3450)], WALLS) == [("window", 2750, 1500)]


def test_lone_door_mark_keeps_gap_kind():
    """Дверь от проёма без полотна модель путает: тип решает дуга, без неё это арка."""
    for kind in ("door", "hole", "arch"):
        assert _found([_mark(kind, 2060, 3450)], WALLS) == [("arch", 2750, 1500)], kind


def test_stray_marks_ignored():
    """Пятно на стене, вдали от торцов, сбоку от полосы стены и слишком узкое."""
    stray = [
        _mark("window", 500, 1500),
        _mark("window", 7000, 8000),
        _mark("window", 2060, 3450, (600, 1000)),
        _mark("door", 2050, 2300),
        _mark("window", 2050, 2700),  # до второго торца 800 мм, двери рядом нет
    ]
    assert _found(stray, WALLS) == [("arch", 2750, 1500)]


def test_no_window_in_thin_partition():
    thin = [WallCand((a, 0), (b, 0), 90, "fill", 0.9) for a, b in ((0, 2000), (3500, 6000))]
    got = _found([_mark("window", 2060, 3450, (-45, 45))], thin)
    assert got == [("arch", 2750, 1500)]


def test_marks_past_the_corner_ignored():
    """Пятна за концом стены не удлиняют дом, даже если рядом лежат «дверь» и «арка»."""
    past = [_mark("door", 6050, 6800), _mark("arch", 6820, 7400), _mark("window", 6050, 6800)]
    for marks in (past[:1], past[:2], past[2:]):
        assert _found(marks, WALLS) == [("arch", 2750, 1500)]


def test_window_up_to_cross_wall():
    cross = WallCand((7000, -2000), (7000, 2000), 200, "fill", 0.9)
    assert ("window", 6450, 900) in _found([_mark("window", 6050, 6800)], [*WALLS, cross])
