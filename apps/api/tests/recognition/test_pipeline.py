"""Распознавание R1, задача 5: сборка модели, комнаты, уверенность, пайплайн."""

import pytest

from app.domain.apartment.geometry import total_area_m2
from app.recognition.confidence import score
from app.recognition.metrics import area_error, match_openings, wall_iou
from app.recognition.pipeline import recognize_pdf
from app.recognition.rooms import room_type
from app.recognition.scale import MM_PER_PT_1, Scale
from tests.recognition.synth import SLUGS, synth_pdf
from tests.recognition.test_walls import _hatched_room


@pytest.mark.parametrize("rotation", [0, 270])
@pytest.mark.parametrize("slug", SLUGS)
def test_roundtrip(slug, rotation):
    data, model, _ = synth_pdf(slug, rotation)
    r = recognize_pdf(data, 0)
    assert r.model is not None
    assert wall_iou(model, r.model) >= 0.95
    for kinds in (("door",), ("window",)):
        precision, recall = match_openings(model, r.model, kinds)
        assert precision == 1 and recall == 1, kinds
    assert area_error(model, r.model) <= 0.01
    assert r.confidence >= 0.85
    assert {(x.number, x.type) for x in r.model.rooms} == {(x.number, x.type) for x in model.rooms}
    assert r.model.meta.source == "upload"
    assert set(r.timings) >= {"extract", "scale", "walls", "openings", "assemble", "rooms"}


def test_door_swing_survives():
    data, model, _ = synth_pdf("demo-2k-54")
    r = recognize_pdf(data, 0)
    assert r.model is not None
    assert sorted(o.swing for o in r.model.openings if o.type == "door") == sorted(
        o.swing for o in model.openings if o.type == "door"
    )


@pytest.mark.parametrize(
    ("label", "kind"),
    [
        ("Кухня", "kitchen"),
        ("Кухня-гостиная", "kitchen_living"),
        ("Комната-кухня", "kitchen_living"),
        ("Санузел", "bathroom_combined"),
        ("С/у", "bathroom_combined"),
        ("Спальня", "bedroom"),
        ("Гостиная", "living"),
        ("Прихожая/коридор", "hallway"),
        ("Балкон", "balcony"),
        ("Лоджия", "loggia"),
        ("Ванная", "bathroom"),
        ("2700", None),
    ],
)
def test_room_labels(label, kind):
    assert room_type(label) == kind


def test_explication_area():
    data, _, _ = synth_pdf("demo-2k-54")
    r = recognize_pdf(data, 0)
    assert r.model is not None
    scale = Scale(MM_PER_PT_1 * 50, "dims", 1.0, 50)
    area = total_area_m2(r.model)
    conf, issues = score(r.model, scale, round(area * 1.05, 2))
    assert "area_mismatch" in {i["code"] for i in issues}
    assert conf <= 0.96
    _, ok = score(r.model, scale, round(area * 1.01, 2))
    assert "area_mismatch" not in {i["code"] for i in ok}


def test_no_scale_goes_to_operator():
    r = recognize_pdf(_hatched_room(), 0)
    assert r.model is None and r.confidence == 0
    assert [i["code"] for i in r.issues] == ["scale_unknown"]


def test_never_raises():
    r = recognize_pdf(b"not a pdf", 0)
    assert r.model is None and r.confidence == 0
    assert r.issues[0]["code"] == "error"
    r = recognize_pdf(synth_pdf("demo-studio-27")[0], 5)
    assert r.issues[0]["code"] == "error"
