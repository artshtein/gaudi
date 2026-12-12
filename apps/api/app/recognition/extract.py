"""Шаг extract: отрезки, залитые контуры, дуги и текст страницы PDF (SPEC 6.3, план R1 задача 1)."""

import math

import pymupdf

from app.recognition.types import Arc, Poly, Prims, Pt, Rgb, Seg, Text

MIN_SEGS = 200  # меньше отрезков: скан или картинка в PDF, не вектор
IMAGE_SHARE = 0.5  # картинка на полстраницы и больше: растр
ARC_TOL = 0.03  # расхождение радиусов на концах кривой, при котором это ещё дуга


def _pt(p: pymupdf.Point, m: pymupdf.Matrix) -> Pt:
    q = p * m
    return (q.x, q.y)


def _rgb(c: object) -> Rgb | None:
    if not c or not isinstance(c, (tuple, list)) or len(c) < 3:
        return None
    return (float(c[0]), float(c[1]), float(c[2]))


def _arc(p0: Pt, p1: Pt, p2: Pt, p3: Pt) -> Arc | None:
    """Кривая Безье как дуга окружности: центр на пересечении нормалей к касательным
    в начале и в конце."""
    t0 = (p1[0] - p0[0], p1[1] - p0[1])
    t1 = (p3[0] - p2[0], p3[1] - p2[1])
    # нормали: p0 + s*(-t0y, t0x), p3 + u*(-t1y, t1x)
    n0, n1 = (-t0[1], t0[0]), (-t1[1], t1[0])
    det = n0[0] * (-n1[1]) - n0[1] * (-n1[0])
    if abs(det) < 1e-9:
        return None
    dx, dy = p3[0] - p0[0], p3[1] - p0[1]
    s = (dx * (-n1[1]) - dy * (-n1[0])) / det
    c = (p0[0] + s * n0[0], p0[1] + s * n0[1])
    r0, r1 = math.dist(c, p0), math.dist(c, p3)
    if r0 < 1e-6 or abs(r0 - r1) / r0 > ARC_TOL:
        return None
    a0 = math.degrees(math.atan2(p0[1] - c[1], p0[0] - c[0])) % 360
    a1 = math.degrees(math.atan2(p3[1] - c[1], p3[0] - c[0])) % 360
    return Arc(c, (r0 + r1) / 2, a0, a1)


def _circle3(a: Pt, b: Pt, c: Pt) -> tuple[Pt, float] | None:
    d = 2 * (a[0] * (b[1] - c[1]) + b[0] * (c[1] - a[1]) + c[0] * (a[1] - b[1]))
    if abs(d) < 1e-9:
        return None
    sa, sb, sc = a[0] ** 2 + a[1] ** 2, b[0] ** 2 + b[1] ** 2, c[0] ** 2 + c[1] ** 2
    ux = (sa * (b[1] - c[1]) + sb * (c[1] - a[1]) + sc * (a[1] - b[1])) / d
    uy = (sa * (c[0] - b[0]) + sb * (a[0] - c[0]) + sc * (b[0] - a[0])) / d
    return (ux, uy), math.dist((ux, uy), a)


def _polyline_arc(pts: list[Pt]) -> Arc | None:
    """Ломаная из 6 и больше точек на одной окружности (так рисует дуги наш лист и часть CAD)."""
    if len(pts) < 6:
        return None
    fit = _circle3(pts[0], pts[len(pts) // 2], pts[-1])
    if fit is None:
        return None
    c, r = fit
    if r < 1e-6 or any(abs(math.dist(c, p) - r) / r > ARC_TOL for p in pts):
        return None
    a0 = math.degrees(math.atan2(pts[0][1] - c[1], pts[0][0] - c[0])) % 360
    a1 = math.degrees(math.atan2(pts[-1][1] - c[1], pts[-1][0] - c[0])) % 360
    return Arc(c, r, a0, a1)


def _rings(items: list[tuple], m: pymupdf.Matrix, closed_only: bool = True) -> list[list[Pt]]:
    """Контуры пути: подряд идущие отрезки, прямоугольники, четырёхугольники. Без closed_only
    отдаёт и открытые цепочки точек (дуги ломаной)."""
    rings: list[list[Pt]] = []
    cur: list[Pt] = []
    for it in items:
        kind = it[0]
        if kind == "re":
            r = it[1]
            rings.append([_pt(p, m) for p in (r.tl, r.tr, r.br, r.bl)])
        elif kind == "qu":
            q = it[1]
            rings.append([_pt(p, m) for p in (q.ul, q.ur, q.lr, q.ll)])
        elif kind in ("l", "c"):
            a, b = _pt(it[1], m), _pt(it[-1], m)
            if cur and math.dist(cur[-1], a) > 1e-3:
                rings.append(cur)
                cur = []
            if not cur:
                cur.append(a)
            cur.append(b)
    if cur:
        rings.append(cur)
    if not closed_only:
        return rings
    out = []
    for ring in rings:
        if len(ring) > 1 and math.dist(ring[0], ring[-1]) < 1e-3:
            ring = ring[:-1]
        if len(ring) >= 3:
            out.append(ring)
    return out


def _segs(items: list[tuple], m: pymupdf.Matrix, width: float, color: Rgb | None) -> list[Seg]:
    out = []
    for it in items:
        if it[0] == "l":
            out.append(Seg(_pt(it[1], m), _pt(it[2], m), width, color))
        elif it[0] in ("re", "qu"):
            ring = _rings([it], m)[0]
            out += [Seg(ring[i], ring[(i + 1) % 4], width, color) for i in range(4)]
    return out


def extract(pdf: bytes, page: int) -> Prims:
    doc = pymupdf.open("pdf", pdf)
    p = doc[page]
    m = p.rotation_matrix  # координаты без поворота → видимый лист
    prims = Prims(page_w=p.rect.width, page_h=p.rect.height)
    for d in p.get_drawings():
        items = d["items"]
        if d.get("fill") is not None and (fill := _rgb(d["fill"])):
            prims.polys += [Poly(r, fill) for r in _rings(items, m)]
        if d["type"] in ("s", "fs"):
            width = d.get("width")
            # без толщины в PDF действует толщина по умолчанию, 1 pt
            prims.segs += _segs(
                items, m, 1.0 if width is None else float(width), _rgb(d.get("color"))
            )
        for it in items:
            if it[0] == "c" and (arc := _arc(*(_pt(q, m) for q in it[1:5]))):
                prims.arcs.append(arc)
        if d.get("fill") is None:
            for chain in _rings([it for it in items if it[0] == "l"], m, closed_only=False):
                if arc := _polyline_arc(chain):
                    prims.arcs.append(arc)
    for b in p.get_text("dict")["blocks"]:
        for line in b.get("lines", []):
            text = "".join(s["text"] for s in line["spans"]).strip()
            if not text:
                continue
            r = pymupdf.Rect(line["bbox"]) * m
            dx, dy = line["dir"]
            v = pymupdf.Point(dx, dy) * pymupdf.Matrix(m.a, m.b, m.c, m.d, 0, 0)
            angle = round(math.degrees(math.atan2(v.y, v.x)) / 90) * 90 % 360
            prims.texts.append(Text(text, (r.x0, r.y0, r.x1, r.y1), angle))
    return prims


def is_vector(pdf: bytes, page: int) -> bool:
    """В PDF есть чертёж линиями, а не картинка плана."""
    doc = pymupdf.open("pdf", pdf)
    p = doc[page]
    area = p.rect.width * p.rect.height
    for info in p.get_image_info():
        r = pymupdf.Rect(info["bbox"]) & p.rect
        if r.width * r.height >= IMAGE_SHARE * area:
            return False
    n = sum(
        sum(1 for it in d["items"] if it[0] == "l")
        + 4 * sum(1 for it in d["items"] if it[0] == "re")
        for d in p.get_drawings()
    )
    return n >= MIN_SEGS
