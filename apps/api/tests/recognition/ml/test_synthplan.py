"""Генератор случайных планировок для обучения (R3, задача 1, D-076)."""

from app.domain.apartment.model import ApartmentModel
from app.domain.apartment.validate import validate
from app.recognition.dataset import DATASET
from app.recognition.ml.synthplan import random_plan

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
