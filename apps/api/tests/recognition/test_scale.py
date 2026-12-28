"""Распознавание R1, задача 2: масштаб листа."""

import dataclasses

import pytest

from app.recognition.extract import extract
from app.recognition.scale import MM_PER_PT_1, area_scale, find_scale
from app.recognition.types import Poly, Prims, Text
from tests.recognition.synth import SLUGS, synth_pdf


@pytest.mark.parametrize("slug", SLUGS)
def test_scale_from_dims(slug):
    data, _, scale = synth_pdf(slug)
    s = find_scale(extract(data, 0))
    assert s.source == "dims" and s.denominator == scale
    assert abs(s.mm_per_pt - MM_PER_PT_1 * scale) / (MM_PER_PT_1 * scale) < 0.01
    assert s.confidence >= 0.8


def test_scale_rotated_sheet():
    data, _, scale = synth_pdf("demo-2k-54", 270)
    assert find_scale(extract(data, 0)).denominator == scale


def test_scale_from_ratio():
    prims = extract(synth_pdf("demo-2k-54")[0], 0)
    prims = dataclasses.replace(prims, texts=[t for t in prims.texts if not t.text.isdigit()])
    s = find_scale(prims)
    assert s.source == "ratio" and s.denominator == 50 and s.confidence == 0.7


def test_scale_none():
    prims = extract(synth_pdf("demo-2k-54")[0], 0)
    prims = dataclasses.replace(prims, texts=[Text("Кухня", (10, 10, 40, 20), 0)])
    s = find_scale(prims)
    assert s.source == "none" and s.confidence == 0


def test_superscript_digit_ignored():
    """«¹» и «²» для str.isdigit цифры, а int() на них падает: такой текст не размер."""
    data, _, scale = synth_pdf("demo-2k-54")
    prims = extract(data, 0)
    t = prims.texts[0]
    prims = dataclasses.replace(prims, texts=[*prims.texts, dataclasses.replace(t, text="¹")])
    assert find_scale(prims).denominator == scale


def _few_dims(keep: int):
    data, _, scale = synth_pdf("demo-2k-54")
    prims = extract(data, 0)
    dims = [t for t in prims.texts if t.text.isdecimal() and 300 <= int(t.text) <= 15000]
    rest = [t for t in prims.texts if t not in dims and "1:" not in t.text]
    return dataclasses.replace(prims, texts=rest + dims[:keep]), scale


def test_scale_from_single_dim():
    """Лист демонтажа: один размер у двери, подписи масштаба нет (штамп закрыт)."""
    prims, scale = _few_dims(1)
    s = find_scale(prims)
    assert s.source == "dims" and s.denominator == scale and s.confidence < 0.8


def test_single_dim_off_standard_is_none():
    prims, _ = _few_dims(1)
    t = prims.texts[-1]
    odd = dataclasses.replace(t, text=str(round(int(t.text) * 1.1)))
    assert find_scale(dataclasses.replace(prims, texts=[*prims.texts[:-1], odd])).source == "none"


def _with_label(prims, scale: int, factor: float):
    """Один размер, умноженный на factor, и подпись «М 1:scale»."""
    t = prims.texts[-1]
    dim = dataclasses.replace(t, text=str(round(int(t.text) * factor)))
    label = dataclasses.replace(t, text=f"М 1:{scale}", bbox=(0, 0, 40, 10))
    return dataclasses.replace(prims, texts=[*prims.texts[:-1], dim, label])


@pytest.mark.parametrize("factor", [0.8, 1.2, 1.4, 1.5, 2.0])
def test_single_dim_does_not_beat_label(factor):
    """Размер узла 1:10 или чужая линия: одиночный размер подпись не перебивает."""
    prims, scale = _few_dims(1)
    s = find_scale(_with_label(prims, scale, factor))
    assert s.source == "ratio" and s.denominator == scale and s.disagree


def test_single_dim_confirms_label():
    prims, scale = _few_dims(1)
    s = find_scale(_with_label(prims, scale, 1.0))
    assert s.denominator == scale and not s.disagree and s.confidence == 0.8


def _box_prims(window: float = 0):
    """Комната 60×40 px внутри стен 2 px, в верхней стене окно шириной window px."""

    def r(x0, y0, x1, y1):
        return Poly([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], (0, 0, 0))

    top = [r(0, 0, 32 - window / 2, 2), r(32 + window / 2, 0, 64, 2)]
    rest = [r(0, 42, 64, 44), r(0, 0, 2, 44), r(62, 0, 64, 44)]
    return Prims(polys=[*top, *rest], page_w=100, page_h=100)


@pytest.mark.parametrize("window", [0, 15])
def test_area_scale_from_outline(window):
    """24 м² внутри контура 60×40 px это 100 мм на пиксель, окно 1500 мм контур не рвёт."""
    s = area_scale(_box_prims(window), 24.0)
    assert s.source == "area"
    assert s.mm_per_pt == pytest.approx(100, rel=0.02)


def test_area_scale_falls_back_when_absurd():
    """Площадь не похожа на план: остаёмся на масштабе по толщине стен."""
    assert area_scale(_box_prims(), 400.0).source == "guess"
