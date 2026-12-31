"""Площадь от клиента проверяет сборку растра (D-116): без сети и модели, `_recognize` подменён."""

from types import SimpleNamespace
from typing import Any

import pytest

from app.recognition import pipeline
from app.recognition.budget import Overtime
from app.recognition.pipeline import Result, _by_area
from app.recognition.scale import Scale
from app.recognition.types import Prims
from app.recognition.walls import WallCand, _as_block


def _result(*areas: float) -> Result:
    """Помещения прямоугольные, заданной площади, м²."""
    P = SimpleNamespace
    rooms = [
        P(polygon=[P(x=0, y=0), P(x=1000, y=0), P(x=1000, y=a * 1000), P(x=0, y=a * 1000)])
        for a in areas
    ]
    model: Any = P(rooms=rooms)
    return Result(model, 0.5, [])


def _run(monkeypatch, first: Result, by_scale: dict[float, Result | None]):
    seen: list[float] = []

    def fake(prims, scale, clock, px_mm):
        seen.append(round(scale.mm_per_pt, 2))
        r = by_scale.get(seen[-1], _result(1))
        if r is None:
            raise Overtime
        return r

    monkeypatch.setattr(pipeline, "_recognize", fake)
    clock: Any = None
    prims: Any = SimpleNamespace(spec=Prims)
    return _by_area(prims, Scale(10.0, "area", 0.5), clock, 50.0, first), seen


def test_missing_room_is_found_at_near_scale(monkeypatch):
    good = _result(30, 15, 5)
    got, seen = _run(monkeypatch, _result(30), {9.9: _result(30), 10.1: good})
    assert got is good and seen == [9.9, 10.1]


def test_nothing_better_keeps_first(monkeypatch):
    first = _result(30)
    got, seen = _run(monkeypatch, first, {})
    assert got is first and len(seen) == 2


@pytest.mark.parametrize(("again", "taken"), [((31, 14, 5), True), ((45, 5), False), ((9,), False)])
def test_correction_must_not_lose_rooms(monkeypatch, again, taken):
    first, better = _result(29, 14, 5), _result(*again)
    got, seen = _run(monkeypatch, first, {10.21: better})
    assert got is (better if taken else first) and seen == [10.21]


def test_overtime_on_retry_returns_what_is_found(monkeypatch):
    """Срок вышел на повторной попытке: клиент получает первый результат, а не ошибку."""
    first = _result(30)
    assert _run(monkeypatch, first, {9.9: None, 10.1: None})[0] is first
    whole = _result(29, 14, 5)
    assert _run(monkeypatch, whole, {10.21: None})[0] is whole


@pytest.mark.parametrize(("depth", "is_wall"), [(318, True), (290, True), (200, False)])
def test_corner_block_of_half_thickness(depth, is_wall):
    """raster-10: блок занимает ровно половину толщины стены, и миллиметр округления решал,
    стена ли это. Край на растре гуляет на пиксель-другой."""
    wall = WallCand((0, 3518), (4000, 3518), 637, "fill", 1.0)
    cross = WallCand((6000, 3836), (6000, 9000), 198, "fill", 1.0)
    block = _as_block((5600, 3836 - depth, 6100, 3836), [wall, cross])
    assert (block is not None) == is_wall
