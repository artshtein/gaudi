"""Лист A3: рамка по ГОСТ 21.101 (поля 20/5/5/5 мм), заголовок, колонка справа, штамп."""

from dataclasses import dataclass

import pymupdf

from app.generator.drawing.pdf import ensure_fonts, text_width_pt
from app.generator.drawing.style import PT_PER_MM, config, rgb, style

# штамп: колонки и строки в мм (сумма колонок = stamp_w, строки = stamp_h)
STAMP_COLS = (30, 70, 30, 55)
STAMP_ROWS = (10, 10, 10, 10)
MIN_FONT_PT = 4.5


@dataclass(frozen=True)
class SheetMeta:
    number: int
    total: int
    title: str
    scale: int | None
    project_code: str
    concept: str
    date: str


@dataclass
class SheetLayout:
    frame: pymupdf.Rect
    field: pymupdf.Rect  # поле чертежа
    side: pymupdf.Rect  # условные обозначения, примечание
    stamp: pymupdf.Rect
    stamp_fits: bool


def mm_rect(x0: float, y0: float, x1: float, y1: float) -> pymupdf.Rect:
    return pymupdf.Rect(x0 * PT_PER_MM, y0 * PT_PER_MM, x1 * PT_PER_MM, y1 * PT_PER_MM)


def new_document() -> pymupdf.Document:
    doc = pymupdf.open()
    doc.set_metadata({"producer": "gAudI", "creator": "gAudI generator"})
    return doc


def _fit_text(page: pymupdf.Page, rect: pymupdf.Rect, text: str, size: float, bold: bool) -> bool:
    """Пишет текст в ячейку, уменьшая шрифт, пока не влезет. False, если не влез и на минимуме."""
    pad_x, pad_top, pad_bottom = 1.2 * PT_PER_MM, 0.8 * PT_PER_MM, 0.5 * PT_PER_MM
    box = pymupdf.Rect(rect.x0 + pad_x, rect.y0 + pad_top, rect.x1 - pad_x, rect.y1 - pad_bottom)
    font = "gnb" if bold else "gn"
    while True:
        shape = page.new_shape()
        rest = shape.insert_textbox(box, text, fontsize=size, fontname=font)
        if rest >= 0 or size <= MIN_FONT_PT:
            shape.commit()
            return rest >= 0
        size -= 0.5


def _stamp(page: pymupdf.Page, r: pymupdf.Rect, m: SheetMeta) -> bool:
    xs = [r.x0]
    for w in STAMP_COLS:
        xs.append(xs[-1] + w * PT_PER_MM)
    ys = [r.y0]
    for h in STAMP_ROWS:
        ys.append(ys[-1] + h * PT_PER_MM)

    def cell(c0: int, r0: int, c1: int | None = None, r1: int | None = None) -> pymupdf.Rect:
        return pymupdf.Rect(
            xs[c0],
            ys[r0],
            xs[(c1 if c1 is not None else c0) + 1],
            ys[(r1 if r1 is not None else r0) + 1],
        )

    scale = f"1:{m.scale}" if m.scale else "без масштаба"
    cells = [
        (cell(0, 0, 0, 1), "gAudI", 12.0, True),
        (cell(1, 0, 3, 0), m.title, 10.0, True),
        (cell(1, 1), f"Масштаб {scale}", 8.0, False),
        (cell(2, 1, 3, 1), f"Лист {m.number} из {m.total}", 8.0, False),
        (cell(0, 2), "Проект", 8.0, False),
        (cell(1, 2), f"№ {m.project_code}", 8.0, False),
        (cell(2, 2), "Дата", 8.0, False),
        (cell(3, 2), m.date, 8.0, False),
        (cell(0, 3), "Концепция", 8.0, False),
        (cell(1, 3, 3, 3), m.concept, 8.0, False),
    ]
    thin = style("frame_thin")
    fits = True
    for rect, text, size, bold in cells:
        page.draw_rect(rect, color=rgb(thin.stroke or "#000000"), width=thin.width * PT_PER_MM)
        fits = _fit_text(page, rect, text, size, bold) and fits
    fr = style("frame")
    page.draw_rect(r, color=rgb(fr.stroke or "#000000"), width=fr.width * PT_PER_MM)
    return fits


def new_sheet(doc: pymupdf.Document, m: SheetMeta) -> tuple[pymupdf.Page, SheetLayout]:
    s = config()["sheet"]
    W, H, L, M = s["w"], s["h"], s["margin_left"], s["margin"]
    page = doc.new_page(width=W * PT_PER_MM, height=H * PT_PER_MM)
    ensure_fonts(page)

    frame = mm_rect(L, M, W - M, H - M)
    stamp = mm_rect(W - M - s["stamp_w"], H - M - s["stamp_h"], W - M, H - M)
    side_x = W - M - s["side_column_w"]
    side = mm_rect(side_x, M, W - M, H - M - s["stamp_h"])
    field = mm_rect(L, M + s["title_h"], side_x, H - M - s["stamp_h"])

    fr = style("frame")
    page.draw_rect(frame, color=rgb(fr.stroke or "#000000"), width=fr.width * PT_PER_MM)
    thin = style("frame_thin")
    page.draw_rect(side, color=rgb(thin.stroke or "#000000"), width=thin.width * PT_PER_MM)

    # заголовок листа по центру поля
    size = config()["text"]["title"] * PT_PER_MM
    tw = text_width_pt(m.title, size, bold=True)
    title_y = (M + s["title_h"] * 0.7) * PT_PER_MM
    page.insert_text(
        pymupdf.Point(field.x0 + max(0.0, (field.width - tw) / 2), title_y),
        m.title,
        fontsize=size,
        fontname="gnb",
    )

    fits = _stamp(page, stamp, m)
    return page, SheetLayout(frame=frame, field=field, side=side, stamp=stamp, stamp_fits=fits)


def preview_png(pdf: bytes, dpi: int = 150) -> list[bytes]:
    with pymupdf.open("pdf", pdf) as d:
        return [p.get_pixmap(dpi=dpi).tobytes("png") for p in d]
