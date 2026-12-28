"""Страница PDF с планом: предложение по умолчанию (SPEC 5.3)."""

import io

import pymupdf
from PIL import Image

from app.recognition import pages
from app.recognition.pages import suggest_page
from tests.recognition.synth import synth_pdf


def _text(doc, n: int = 1) -> None:
    for _ in range(n):
        p = doc.new_page()
        for i in range(40):
            p.insert_text((60, 60 + i * 18), "Uchastnik dolevogo stroitelstva obyazuetsya " * 2)


def _plan(doc) -> None:
    doc.insert_pdf(pymupdf.open("pdf", synth_pdf("demo-2k-54")[0]))


def _scan(doc, src: bytes) -> None:
    pix = pymupdf.open("pdf", src)[0].get_pixmap(dpi=150)
    p = doc.new_page(width=842, height=595)
    p.insert_image(p.rect, stream=pix.tobytes("png"))


def test_plan_inside_contract():
    doc = pymupdf.open()
    _text(doc, 3)
    _plan(doc)
    _text(doc, 2)
    assert suggest_page(doc.tobytes(), 6) == 3


def test_vector_plan_beats_dark_picture():
    doc = pymupdf.open()
    buf = io.BytesIO()
    Image.new("RGB", (900, 600), (60, 50, 40)).save(buf, "PNG")
    p = doc.new_page(width=900, height=600)
    p.insert_image(p.rect, stream=buf.getvalue())
    _plan(doc)
    assert suggest_page(doc.tobytes(), 2) == 1


def test_scanned_contract():
    text = pymupdf.open()
    _text(text)
    doc = pymupdf.open()
    _scan(doc, text.tobytes())
    _scan(doc, synth_pdf("demo-2k-54")[0])
    _scan(doc, text.tobytes())
    assert suggest_page(doc.tobytes(), 3) == 1


def test_nothing_like_a_plan():
    doc = pymupdf.open()
    _text(doc, 2)
    assert suggest_page(doc.tobytes(), 2) is None


def test_broken_page_and_budget(monkeypatch):
    doc = pymupdf.open()
    _text(doc)
    _plan(doc)
    pdf = doc.tobytes()
    real = pages.is_vector

    def broken(data: bytes, i: int) -> bool:
        if i == 0:
            raise RuntimeError("страница битая")
        return real(data, i)

    monkeypatch.setattr(pages, "is_vector", broken)
    assert suggest_page(pdf, 2) == 1
    assert suggest_page(pdf, 2, budget_s=-1) is None
