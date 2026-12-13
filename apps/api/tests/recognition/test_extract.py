"""Распознавание R1, задача 1: примитивы векторного PDF."""

import pymupdf
import pytest

from app.recognition.extract import extract, is_vector
from tests.recognition.synth import synth_pdf

PT_PER_MM = 72 / 25.4


def _key(points):
    return tuple(sorted((round(x), round(y)) for x, y in points))


def test_extract_counts():
    data, _, _ = synth_pdf("demo-2k-54")
    prims = extract(data, 0)
    assert prims.polys and prims.texts and prims.segs
    for s in prims.segs:
        for x, y in (s.a, s.b):
            assert -1 <= x <= prims.page_w + 1 and -1 <= y <= prims.page_h + 1


@pytest.mark.parametrize("rotation", [90, 180, 270])
def test_rotated_page(rotation):
    """Повёрнутый лист (ArchiCAD отдаёт /Rotate 270) даёт те же примитивы видимого листа."""
    flat = extract(synth_pdf("demo-2k-54")[0], 0)
    rot = extract(synth_pdf("demo-2k-54", rotation)[0], 0)
    assert (rot.page_w, rot.page_h) == pytest.approx((flat.page_w, flat.page_h), abs=0.5)
    assert sorted(_key(p.points) for p in rot.polys) == sorted(_key(p.points) for p in flat.polys)
    label = next(t for t in flat.texts if t.text == "Масштаб 1:50")
    label_rot = next(t for t in rot.texts if t.text == "Масштаб 1:50")
    assert label_rot.bbox == pytest.approx(label.bbox, abs=0.5)
    assert label_rot.angle == label.angle == 0


def test_arc_from_bezier():
    """Дуга открывания каждой двери находится с радиусом, равным ширине двери на листе."""
    data, model, scale = synth_pdf("demo-2k-54")
    prims = extract(data, 0)
    radii = [a.radius for a in prims.arcs]
    for o in model.openings:
        if o.type != "door":
            continue
        r = o.width * PT_PER_MM / scale
        assert any(abs(x - r) / r < 0.02 for x in radii), (o.id, o.width, sorted(radii))


def test_is_vector():
    data, _, _ = synth_pdf("demo-2k-54")
    assert is_vector(data, 0)
    doc = pymupdf.open()
    page = doc.new_page(width=1190, height=842)
    pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 50, 50), False)
    pix.clear_with(255)
    page.insert_image(page.rect, pixmap=pix)
    assert not is_vector(doc.tobytes(), 0)
