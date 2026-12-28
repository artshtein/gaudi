"""Подписи на планах не закрыты знаками, стенами и друг другом: все пять планировок (D-085)."""

import pytest
from shapely.geometry import LineString, box

from app.generator.drawing.primitives import Line
from app.generator.drawing.sheet import SheetMeta, new_document, new_sheet
from app.generator.drawing.text import table
from app.generator.geom import local_to_world
from app.generator.plan.draw import measure_plate
from app.generator.sheets import electric, engineering, furniture_dims, walls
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


def test_table_row_grows_so_no_cell_is_left_blank() -> None:
    page, _ = new_sheet(
        new_document(),
        SheetMeta(
            1,
            1,
            "т",
            None,
            "0",
            "",
            "",
        ),
    )
    long = "Спальня старшего поколения, Спальня родителей, Гостиная, Прихожая-коридор, Кухня"
    bottom, fits = table(
        page, 10, 10, [("А", 40), ("Б", 110)], [["1", long], ["2", "Кухня"]], 14, 6.5
    )
    text = " ".join(page.get_text().split())
    assert fits and "Прихожая-коридор, Кухня" in text
    assert bottom > 10 + 3 * 14


@pytest.mark.parametrize("case", CASES)
def test_wall_finish_plan(case) -> None:
    """Лист 21: код у каждой зоны (и у фартука), линия отделки не идёт через дверь."""
    ctx, plans = built(*case)
    d, board = walls.walls_plate(ctx, 50)
    assert board.problems() == []
    shown = {t.text for t in board.texts}
    assert {w.code for w in ctx.design.walls_finish} <= shown
    lines = [i for i in d.items if isinstance(i, Line) and i.style.startswith("fin_line")]
    for plan in plans.values():
        for g in plan.gaps:
            if g.kind not in ("door", "arch") or not plan.is_rect:
                continue
            r = local_to_world(plan.rect, g.side, g.t0 + 50, g.t1 - 50, 0, 100)
            zone = box(r.x0, r.y0, r.x1, r.y1)
            assert not any(LineString([i.a, i.b]).intersects(zone) for i in lines)


@pytest.mark.parametrize("case", CASES)
def test_halo_does_not_bite_symbols(case) -> None:
    """Белая подложка подписи не стирает край вентшахты, стояка или стены."""
    ctx, _ = built(*case)
    for make in (*PLATES.values(), lambda c, k: measure_plate(c.model, k)):
        _, board = make(ctx, 50)
        assert board.bitten() == []
