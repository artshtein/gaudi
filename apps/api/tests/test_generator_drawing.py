import pymupdf

from app.generator.drawing.pdf import pick_scale, place
from app.generator.drawing.primitives import Circle, Drawing, Line, Poly, Text
from app.generator.drawing.sheet import SheetMeta, new_document, new_sheet, preview_png
from app.generator.drawing.svg import to_svg

A3 = (420 * 72 / 25.4, 297 * 72 / 25.4)


def meta(**kw) -> SheetMeta:
    base = {
        "number": 1,
        "total": 1,
        "title": "Обмерный план",
        "scale": 50,
        "project_code": "0042",
        "concept": "Тёплый сканди",
        "date": "11.12.2026",
    }
    return SheetMeta(**{**base, **kw})


def sample() -> Drawing:
    return Drawing(
        [
            Poly([(0, 0), (6000, 0), (6000, 200), (0, 200)], "wall_bearing"),
            Line((3000, 200), (3000, 4000), "thin"),
            Circle((500, 500), 150, "riser_sewer"),
            Text((3000, 2000), "Кухня-гостиная", 3.0, anchor="middle"),
        ]
    )


def test_sheet_is_a3_landscape_with_pt_sans_and_stamp() -> None:
    doc = new_document()
    page, layout = new_sheet(doc, meta(number=3, total=31))
    place(page, sample(), layout.field, 50)
    data = doc.tobytes()
    d = pymupdf.open("pdf", data)
    p = d[0]
    assert abs(p.rect.width - A3[0]) < 1 and abs(p.rect.height - A3[1]) < 1
    fonts = {f[3] for f in p.get_fonts()}
    assert any("PT Sans" in f for f in fonts), fonts
    assert not any("Times" in f for f in fonts), fonts
    text = p.get_text()
    assert "Лист 3 из 31" in text and "Обмерный план" in text and "1:50" in text
    assert "Кухня-гостиная" in text and "gAudI" in text


def test_layout_areas_do_not_overlap() -> None:
    doc = new_document()
    _, layout = new_sheet(doc, meta())
    assert layout.field.intersects(layout.side) is False
    assert layout.field.intersects(layout.stamp) is False
    assert layout.frame.contains(layout.field) and layout.frame.contains(layout.stamp)


def test_long_title_fits_stamp() -> None:
    doc = new_document()
    _, layout = new_sheet(doc, meta(title="План расстановки мебели и оборудования " * 4))
    assert layout.stamp_fits


def test_pick_scale() -> None:
    field_mm = (285, 240)
    assert pick_scale((12000, 9000), field_mm) == 50
    assert pick_scale((16000, 11000), field_mm) == 75
    assert pick_scale((24000, 18000), field_mm) == 100


def test_drawing_bbox() -> None:
    assert sample().bbox() == (0, 0, 6000, 4000)


def test_svg_output() -> None:
    svg = to_svg(sample(), 50)
    assert svg.startswith("<svg") and "<polygon" in svg and "<line" in svg and "<circle" in svg
    assert "Кухня-гостиная" in svg and 'width="120.0mm"' in svg


def test_empty_drawing_places_nothing() -> None:
    doc = new_document()
    page, layout = new_sheet(doc, meta())
    place(page, Drawing([]), layout.field, 50)  # не падает


def test_preview_png() -> None:
    doc = new_document()
    new_sheet(doc, meta())
    pngs = preview_png(doc.tobytes(), dpi=40)
    assert len(pngs) == 1 and pngs[0][:4] == b"\x89PNG"
