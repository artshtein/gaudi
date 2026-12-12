"""Распознавание R1, задача 3: куски стен."""

import pymupdf
import pytest

from app.recognition.extract import extract
from app.recognition.scale import MM_PER_PT_1, Scale, find_scale
from app.recognition.walls import WallCand, detect_walls
from tests.recognition.synth import SLUGS, synth_pdf

AXIS_TOL, T_TOL = 30, 20


def _horizontal(c: WallCand) -> bool:
    return c.a[1] == c.b[1]


def _offset(cands: list[WallCand], model) -> tuple[int, int]:
    """Сдвиг листа относительно модели: по внешнему краю стен."""

    def lo(items, ax):
        return min(min(a[ax], b[ax]) - (t // 2 if a[ax] == b[ax] else 0) for a, b, t in items)

    got = [(c.a, c.b, c.thickness) for c in cands]
    ref = [((w.start.x, w.start.y), (w.end.x, w.end.y), w.thickness) for w in model.walls]
    return lo(got, 0) - lo(ref, 0), lo(got, 1) - lo(ref, 1)


@pytest.mark.parametrize("rotation", [0, 270])
@pytest.mark.parametrize("slug", SLUGS)
def test_walls_on_synthetic_sheet(slug, rotation):
    data, model, _ = synth_pdf(slug, rotation)
    prims = extract(data, 0)
    cands = detect_walls(prims, find_scale(prims))
    ox, oy = _offset(cands, model)

    def axis(c: WallCand) -> int:
        return c.a[1] - oy if _horizontal(c) else c.a[0] - ox

    for w in model.walls:
        hor = w.start.y == w.end.y
        w_axis = w.start.y if hor else w.start.x
        assert any(
            _horizontal(c) == hor
            and abs(axis(c) - w_axis) <= AXIS_TOL
            and abs(c.thickness - w.thickness) <= T_TOL
            for c in cands
        ), f"{w.id} не найдена"
    for c in cands:
        assert any(
            _horizontal(c) == (w.start.y == w.end.y)
            and abs(axis(c) - (w.start.y if w.start.y == w.end.y else w.start.x)) <= AXIS_TOL
            for w in model.walls
        ), f"лишний кусок {c}"


def test_furniture_ignored():
    """Мебель тонкой линией (600×600, 1800×900) не становится стенами."""
    data, _, scale = synth_pdf("demo-2k-54")
    doc = pymupdf.open("pdf", data)
    page = doc[0]
    k = 1 / (MM_PER_PT_1 * scale)
    for x, y, w, h in ((300, 300, 600 * k, 600 * k), (300, 400, 1800 * k, 900 * k)):
        page.draw_rect(pymupdf.Rect(x, y, x + w, y + h), color=(0, 0, 0), width=0.3)
    prims = extract(doc.tobytes(), 0)
    with_furniture = detect_walls(prims, find_scale(prims))
    plain = detect_walls(extract(data, 0), find_scale(extract(data, 0)))
    assert with_furniture == plain


def _hatched_room() -> bytes:
    """Комната 4000×3000 мм в осях, стены 200 мм, 1:50, стены заштрихованы под 45°."""
    k = 1 / (MM_PER_PT_1 * 50)
    x0, y0 = 100, 100
    rects = [
        (-100, -100, 4100, 100),
        (-100, 2900, 4100, 3100),
        (-100, 100, 100, 2900),
        (3900, 100, 4100, 2900),
    ]
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    for r in rects:
        a, b, c, d = (x0 + r[0] * k, y0 + r[1] * k, x0 + r[2] * k, y0 + r[3] * k)
        page.draw_rect(pymupdf.Rect(a, b, c, d), color=(0, 0, 0), width=0.5)
        off = a - d
        while off < c - b:
            # прямая x - y = off внутри прямоугольника
            p = [(x, x - off) for x in (a, c) if b <= x - off <= d]
            p += [(y + off, y) for y in (b, d) if a <= y + off <= c]
            if len(p) >= 2:
                page.draw_line(p[0], p[1], color=(0.4, 0.4, 0.4), width=0.2)
            off += 1.5
    return doc.tobytes()


def test_walls_from_hatch():
    prims = extract(_hatched_room(), 0)
    cands = detect_walls(prims, Scale(MM_PER_PT_1 * 50, "dims", 1.0, 50))
    assert {c.source for c in cands} == {"hatch"}
    hor = sorted(c.a[1] for c in cands if _horizontal(c))
    ver = sorted(c.a[0] for c in cands if not _horizontal(c))
    assert len(hor) == 2 and len(ver) == 2
    assert abs((hor[1] - hor[0]) - 3000) <= AXIS_TOL
    assert abs((ver[1] - ver[0]) - 4000) <= AXIS_TOL
    assert all(abs(c.thickness - 200) <= T_TOL for c in cands)


def test_no_scale_no_walls():
    prims = extract(synth_pdf("demo-studio-27")[0], 0)
    assert detect_walls(prims, Scale(0, "none", 0)) == []
