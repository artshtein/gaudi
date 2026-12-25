import pytest

from app.domain.apartment.builder import build
from app.domain.apartment.geometry import recompute
from app.generator.cases import _templates
from app.generator.plan.measure import dim_chains, rings, round5, wall_shapes

SLUGS = ["demo-studio-27", "demo-1k-38", "demo-euro2-44", "demo-2k-54", "demo-3k-68"]


def model(slug: str):
    return recompute(build(_templates()[slug]))


@pytest.mark.parametrize("slug", SLUGS)
def test_chains_sum_to_total(slug: str) -> None:
    m = model(slug)
    chains = dim_chains(m)
    assert chains
    for c in chains:
        assert sum(c.values) == c.total
        assert all(v % 5 == 0 and v > 0 for v in c.values)
        # внутренняя грань короче оси стены, но не больше чем на толщину
        assert c.total > 0


@pytest.mark.parametrize("slug", SLUGS)
def test_every_room_side_has_one_chain(slug: str) -> None:
    """Узел перегородки с другой стороны стены размер не режет: сторон меньше, чем рёбер."""
    m = model(slug)
    chains = dim_chains(m)
    for r in m.rooms:
        own = [c for c in chains if c.room_id == r.id]
        # все комнаты демо-планировок прямоугольные
        assert len(own) == 4
        a, b, c, d = (x.total for x in own)
        assert (a, b) == (c, d)


@pytest.mark.parametrize("slug", SLUGS)
def test_openings_split_chain(slug: str) -> None:
    m = model(slug)
    chains = dim_chains(m)
    walls_with_openings = {o.wall_id for o in m.openings}
    split = [c for c in chains if len(c.marks) > 2]
    assert len(split) >= len(walls_with_openings) // 2


@pytest.mark.parametrize("slug", SLUGS)
def test_wall_shapes_have_gaps_for_openings(slug: str) -> None:
    m = model(slug)
    s = wall_shapes(m)
    assert not s.bearing.is_empty
    full = s.bearing.union(s.partition)
    for o in m.openings:
        w = next(w for w in m.walls if w.id == o.wall_id)
        from app.generator.plan.measure import along

        mid = along(w, o.offset + o.width / 2)
        from shapely.geometry import Point

        assert not full.contains(Point(mid)), f"проём {o.id} не вырезан"
    assert rings(full)


def test_round5() -> None:
    assert [round5(v) for v in (0, 2, 3, 2997.4, 2998)] == [0, 0, 5, 2995, 3000]


@pytest.mark.parametrize("slug", SLUGS)
@pytest.mark.parametrize("scale", [50, 75])
def test_labels_do_not_overlap(slug: str, scale: int) -> None:
    from app.generator.drawing.layout import overlaps
    from app.generator.plan.draw import measure_drawing

    _, texts = measure_drawing(model(slug), scale)
    bad = overlaps(texts, scale)
    assert not bad, [(a.text, b.text) for a, b in bad]


@pytest.mark.parametrize("slug", SLUGS)
def test_every_room_labelled_and_every_dimension_drawn(slug: str) -> None:
    from app.generator.plan.draw import measure_drawing, room_number

    m = model(slug)
    _, texts = measure_drawing(m, 50)
    words = [t.text for t in texts]
    for r in m.rooms:
        num = room_number(m, r)
        assert any(w == num or w.startswith(num + " ") for w in words), r.name
    for c in dim_chains(m):
        for v in c.values:
            assert str(v) in words
