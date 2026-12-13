"""Синтетика для распознавания: наш обмерный лист (лист 3 генератора) по демо-планировке.
Эталон известен точно, ПДн нет (план R1, задача 1)."""

import pymupdf

from app.domain.apartment.model import ApartmentModel
from app.generator.cases import build_case
from app.generator.context import make_context
from app.generator.design import empty_design
from app.generator.drawing.sheet import SheetMeta
from app.generator.pipeline import field_rect
from app.generator.sheets import measure

SLUGS = ("demo-studio-27", "demo-1k-38", "demo-euro2-44", "demo-2k-54", "demo-3k-68")


def synth_pdf(slug: str, rotation: int = 0) -> tuple[bytes, ApartmentModel, int]:
    """PDF обмерного листа, модель-эталон и масштаб листа (1:N)."""
    ctx = make_context(build_case(slug, "couple_euro2"), empty_design("case", 1, 1, ""))
    scale = measure.scale_for(ctx, field_rect())
    doc = pymupdf.open()
    measure.render(doc, ctx, SheetMeta(3, 30, measure.TITLE, scale, "SYN-1", "", "12.12.2026"))
    if rotation:
        # повёрнутый лист как у ArchiCAD: видимое изображение то же, меняется /Rotate
        src, doc = doc, pymupdf.open()
        w, h = src[0].rect.width, src[0].rect.height
        swap = rotation in (90, 270)
        page = doc.new_page(width=h if swap else w, height=w if swap else h)
        page.set_rotation(rotation)
        page.show_pdf_page(page.mediabox, src, 0, rotate=rotation)
    return doc.tobytes(), ctx.model, scale
