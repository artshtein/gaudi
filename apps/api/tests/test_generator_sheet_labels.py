"""Подписи на планах не закрыты знаками, стенами и друг другом: все пять планировок (D-085)."""

import pytest

from app.generator.plan.draw import measure_plate
from app.generator.sheets import electric, engineering, furniture_dims
from tests.test_generator_sheet_facts import CASES, built


@pytest.mark.parametrize("scale", [50, 75])
@pytest.mark.parametrize("case", CASES)
def test_measure_plan(case, scale: int) -> None:
    ctx, _ = built(*case)
    _, board = measure_plate(ctx.model, scale)
    assert board.problems() == []


PLATES = {
    "7": furniture_dims.plate,
    "12": engineering.plumbing_plate,
    "13": engineering.warm_plate,
    "18": electric.switches_plate,
    "19": electric.sockets_plate,
}


@pytest.mark.parametrize("sheet", PLATES)
@pytest.mark.parametrize("case", CASES)
def test_plan_sheets(case, sheet: str) -> None:
    ctx, _ = built(*case)
    _, board = PLATES[sheet](ctx, 50)
    assert board.problems() == []
