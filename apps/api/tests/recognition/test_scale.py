"""Распознавание R1, задача 2: масштаб листа."""

import dataclasses

import pytest

from app.recognition.extract import extract
from app.recognition.scale import MM_PER_PT_1, find_scale
from app.recognition.types import Text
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
