"""Метрики распознавания (план R1, задача 7)."""

from app.domain.apartment.model import ApartmentModel
from app.recognition.metrics import area_error, match_openings, scale_error, wall_iou
from tests.recognition.synth import synth_pdf


def _model() -> ApartmentModel:
    return synth_pdf("demo-2k-54")[1]


def test_iou_self_is_one():
    m = _model()
    assert wall_iou(m, m) == 1.0


def test_iou_ignores_origin():
    m = _model()
    moved = m.model_copy(deep=True)
    for w in moved.walls:
        w.start.x += 1000
        w.end.x += 1000
    assert wall_iou(m, moved) > 0.999


def test_iou_drops_when_wall_moves():
    m = _model()
    moved = m.model_copy(deep=True)
    w = next(w for w in moved.walls if w.kind == "partition")
    if w.start.x == w.end.x:
        w.start.x += 500
        w.end.x += 500
    else:
        w.start.y += 500
        w.end.y += 500
    assert wall_iou(m, moved) < 0.98


def test_openings_precision_recall():
    m = _model()
    assert match_openings(m, m, ("door",)) == (1.0, 1.0)
    got = m.model_copy(deep=True)
    doors = [o for o in got.openings if o.type == "door"]
    doors[0].width += 200  # ширина вне допуска: и промах, и лишний
    got.openings = [o for o in got.openings if o is not doors[1]]  # одну дверь не нашли
    p, r = match_openings(m, got, ("door",))
    n = len(doors)
    assert r == (n - 2) / n
    assert p == (n - 2) / (n - 1)
    assert match_openings(m, got, ("window",)) == (1.0, 1.0)


def test_area_and_scale_error():
    m = _model()
    assert area_error(m, m) == 0
    assert scale_error(50, 50) == 0
    assert abs(scale_error(51, 50) - 0.02) < 1e-9


def test_iou_shift_finds_offset():
    """Лишняя стена с краю сдвигает начало: wall_iou падает, wall_iou_shift нет."""
    from app.domain.apartment.model import Point
    from app.recognition.metrics import wall_iou_shift

    m = _model()
    got = m.model_copy(deep=True)
    x0 = min(min(w.start.x, w.end.x) for w in got.walls)
    y0 = min(min(w.start.y, w.end.y) for w in got.walls)
    w = got.walls[0]
    got.walls.append(
        w.model_copy(
            update={
                "id": "extra",
                "start": Point(x=x0 - 200, y=y0 + 500),
                "end": Point(x=x0 - 200, y=y0 + 900),
                "thickness": 50,
            }
        )
    )
    assert wall_iou(m, got) < 0.95
    assert wall_iou_shift(m, got) > 0.97
    assert wall_iou_shift(m, m) == 1.0
