"""Генератор случайных планировок для обучения (R3, задача 1, D-076)."""

from app.domain.apartment.model import ApartmentModel
from app.domain.apartment.validate import validate
from app.recognition.dataset import DATASET
from app.recognition.ml.synthplan import GLAZED_MIN, random_plan

SEEDS = range(200)


def _bbox(m: ApartmentModel) -> tuple[int, int, int, int]:
    xs = [p for w in m.walls for p in (w.start.x, w.end.x)]
    ys = [p for w in m.walls for p in (w.start.y, w.end.y)]
    return min(xs), min(ys), max(xs), max(ys)


def test_plan_valid():
    for s in SEEDS:
        m = random_plan(s)
        errors = [i for i in validate(m) if i.level == "error"]
        assert not errors, (s, errors)
        for w in m.walls:
            assert all(v % 5 == 0 for v in (w.start.x, w.start.y, w.end.x, w.end.y, w.thickness))
        assert all(o.offset % 5 == 0 and o.width % 5 == 0 for o in m.openings)


def test_plan_deterministic():
    assert random_plan(7) == random_plan(7)
    assert random_plan(7) != random_plan(8)


def test_plan_variety():
    plans = [random_plan(s) for s in SEEDS]
    inner = [sum(r.type not in ("balcony", "loggia") for r in m.rooms) for m in plans]
    assert min(inner) >= 2 and max(inner) <= 7 and len(set(inner)) >= 5
    balcony = sum(any(r.type == "balcony" for r in m.rooms) for m in plans)
    assert balcony >= 0.2 * len(plans)
    # Г-образная: площадь помещений заметно меньше габарита контура без балкона
    shaped = 0
    for m in plans:
        rooms = [r for r in m.rooms if r.type != "balcony"]
        xs = [p.x for r in rooms for p in r.polygon]
        ys = [p.y for r in rooms for p in r.polygon]
        box = (max(xs) - min(xs)) * (max(ys) - min(ys))
        area = sum(
            (max(p.x for p in r.polygon) - min(p.x for p in r.polygon))
            * (max(p.y for p in r.polygon) - min(p.y for p in r.polygon))
            for r in rooms
        )
        shaped += area < 0.97 * box
    assert shaped >= 0.1 * len(plans)
    assert any(o.type == "window" for m in plans for o in m.openings)
    assert all(any(o.type == "door" for o in m.openings) for m in plans)


def test_plan_not_dataset():
    """Утечки нет: габарит ни одной планировки не совпадает с эталоном набора (стороны
    ±50 мм), иначе eval мерил бы запоминание."""
    refs = []
    for case in sorted(DATASET.iterdir()):
        exp = case / "expected.json"
        if exp.exists():
            x0, y0, x1, y1 = _bbox(ApartmentModel.model_validate_json(exp.read_text()))
            refs.append((x1 - x0, y1 - y0))
    assert refs
    for s in SEEDS:
        x0, y0, x1, y1 = _bbox(random_plan(s))
        w, h = x1 - x0, y1 - y0
        for rw, rh in refs:
            assert not (abs(w - rw) <= 50 and abs(h - rh) <= 50), (s, (w, h), (rw, rh))


def _clear_of_cross_walls(m: ApartmentModel) -> list[tuple[str, str]]:
    """Проёмы, которые заходят на тело примыкающей стены (пара: проём, стена)."""
    from shapely.geometry import LineString

    walls = {w.id: w for w in m.walls}
    bad = []
    for o in m.openings:
        w = walls[o.wall_id]
        line = LineString([(w.start.x, w.start.y), (w.end.x, w.end.y)])
        a, b = line.interpolate(o.offset), line.interpolate(o.offset + o.width)
        span = LineString([a, b])
        for c in m.walls:
            if c.id == w.id:
                continue
            body = LineString([(c.start.x, c.start.y), (c.end.x, c.end.y)]).buffer(
                c.thickness / 2, cap_style="flat"
            )
            if span.intersection(body).length > 1:
                bad.append((o.id, c.id))
    return bad


def test_openings_clear_of_cross_walls():
    """Проём не врезается в поперечную стену (ревью: 213 из 1776 проёмов заходили на угловые
    стены, толщины назначались после проёмов)."""
    for s in SEEDS:
        m = random_plan(s)
        assert not _clear_of_cross_walls(m), (s, _clear_of_cross_walls(m))


def test_thickness_variety():
    """Перегородки от 50 мм, у планировки бывает 4 толщины и больше, есть косые стены,
    шахты и колонны."""
    plans = [random_plan(s) for s in SEEDS]
    thin = sum(any(w.kind == "partition" and w.thickness < 70 for w in m.walls) for m in plans)
    assert thin >= 0.1 * len(plans)
    many = sum(len({w.thickness for w in m.walls}) >= 4 for m in plans)
    assert many >= 0.3 * len(plans)
    oblique = sum(
        any(w.start.x != w.end.x and w.start.y != w.end.y for w in m.walls) for m in plans
    )
    assert 0.05 * len(plans) <= oblique <= 0.2 * len(plans)
    fixed = sum(
        any(f.type in ("vent_shaft", "column", "riser_sewer") for f in m.fixed) for m in plans
    )
    assert fixed >= 0.3 * len(plans)
    assert not any(f.type == "radiator" for m in plans for f in m.fixed)


def test_fixed_apart_from_oblique_and_each_other():
    """Шахта не лежит под косой перегородкой, два объекта не в одном углу (ревью)."""
    from shapely.geometry import LineString, box

    for s in SEEDS:
        m = random_plan(s)
        boxes = [
            box(
                f.position.x - f.size.w / 2,
                f.position.y - f.size.d / 2,
                f.position.x + f.size.w / 2,
                f.position.y + f.size.d / 2,
            )
            for f in m.fixed
        ]
        for i, a in enumerate(boxes):
            assert not any(a.intersection(b).area > 0 for b in boxes[i + 1 :]), s
            for w in m.walls:
                if w.start.x != w.end.x and w.start.y != w.end.y:
                    body = LineString([(w.start.x, w.start.y), (w.end.x, w.end.y)]).buffer(
                        w.thickness / 2
                    )
                    assert a.intersection(body).area == 0, s


def test_balcony_block_and_arches():
    """Круг 3: балконная дверь стоит вплотную к окну блока, бывает сплошное остекление
    лоджии, часть внутренних проёмов арки. Раньше блока в синтетике не было, и модель не
    видела его окно (raster-01)."""
    plans = [random_plan(s) for s in SEEDS]
    blocks = wide = arches = balcony = 0
    for m in plans:
        for d in m.openings:
            arches += d.type == "arch"
            if d.type != "balcony_door":
                continue
            balcony += 1
            wide += d.width > GLAZED_MIN
            blocks += any(
                w.type == "window"
                and w.wall_id == d.wall_id
                and (w.offset == d.offset + d.width or w.offset + w.width == d.offset)
                for w in m.openings
            )
    assert balcony >= 30
    assert blocks >= 0.3 * balcony
    assert 0.05 * balcony <= wide <= 0.5 * balcony
    assert arches >= 50
