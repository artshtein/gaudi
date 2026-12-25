"""Текст на листе: подгонка в ячейку и таблицы с сеткой."""

import pymupdf

from app.generator.drawing.style import PT_PER_MM, rgb, style

MIN_FONT_PT = 4.5


def _cell(rect: pymupdf.Rect) -> pymupdf.Rect:
    pad_x, pad_top, pad_bottom = 1.2 * PT_PER_MM, 0.8 * PT_PER_MM, 0.5 * PT_PER_MM
    return pymupdf.Rect(rect.x0 + pad_x, rect.y0 + pad_top, rect.x1 - pad_x, rect.y1 - pad_bottom)


def _fits(page: pymupdf.Page, rect: pymupdf.Rect, text: str, bold: bool) -> bool:
    """Влезет ли текст хотя бы самым мелким шрифтом (ничего не рисует)."""
    font = "gnb" if bold else "gn"
    rest: float = page.new_shape().insert_textbox(
        _cell(rect), text, fontsize=MIN_FONT_PT, fontname=font
    )
    return rest >= 0


def fit_text(
    page: pymupdf.Page,
    rect: pymupdf.Rect,
    text: str,
    size: float,
    bold: bool = False,
    align: int = pymupdf.TEXT_ALIGN_LEFT,
) -> bool:
    """Пишет текст в прямоугольник, уменьшая шрифт, пока не влезет. False, если не влез и на минимуме."""
    box = _cell(rect)
    font = "gnb" if bold else "gn"
    while True:
        shape = page.new_shape()
        rest = shape.insert_textbox(box, text, fontsize=size, fontname=font, align=align)
        if rest >= 0 or size <= MIN_FONT_PT:
            shape.commit()
            return rest >= 0
        size -= 0.5


def table(
    page: pymupdf.Page,
    x0: float,
    y0: float,
    cols: list[tuple[str, float]],
    rows: list[list[str]],
    row_h: float = 7,
    size: float = 8,
) -> tuple[float, bool]:
    """Таблица с заголовком; координаты и размеры в pt. Возвращает (низ таблицы, всё влезло)."""
    thin = style("frame_thin")
    color = rgb(thin.stroke or "#000000")
    width = thin.width * PT_PER_MM
    fits = True
    y = y0
    for i, row in enumerate([[h for h, _ in cols], *rows]):
        # длинный текст не пропадает: строка становится выше, пока он не поместится
        h = row_h
        while h < 6 * row_h and not all(
            _fits(page, pymupdf.Rect(0, 0, w, h), text, i == 0)
            for (_, w), text in zip(cols, row, strict=True)
        ):
            h += row_h / 2
        x = x0
        for (_, w), text in zip(cols, row, strict=True):
            r = pymupdf.Rect(x, y, x + w, y + h)
            page.draw_rect(r, color=color, width=width)
            fits = fit_text(page, r, text, size, bold=i == 0) and fits
            x += w
        y += h
    return y, fits
