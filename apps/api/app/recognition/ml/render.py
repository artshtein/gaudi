"""Картинка плана и метка каждого пикселя для обучения модели (R3, задача 2, D-076).

Планировка из `synthplan.random_plan` рисуется в случайном стиле: стены заливкой, серой
заливкой, штриховкой под 30-60°, крестовой штриховкой или контуром. Окна тонкими линиями,
двери полотном и дугой. Шахты и колонны как стены, радиаторы под окнами, иногда линия
отделки внутри стены. Помехи: размерные цепочки снаружи и внутри помещений (вертикальный
текст повёрнут), подписи, круги с номерами, выноски с отметками, мебель, рамка листа,
таблица и примечания. Потом порча под
скан и фото: поворот, серая бумага, неровный свет, размытие, шум, JPEG.

Метка рисуется по геометрии модели, а не по картинке: стена это тело стены без проёмов,
окно и дверь это прямоугольник проёма на всю толщину стены, шахты и колонны это фон (так
в эталонах набора), ограждение балкона это стена (так в эталонах vector-02, 04). Метка
и картинка рисуются в SS и уменьшаются BOX, класс пикселя по большинству площади. Обводка
стены лежит по центру грани, так что тёмная стена на картинке шире метки на половину
обводки с каждой стороны: на PDF так же, а эталон считает по грани.

Стили по сверке с листами набора: окно замкнутой рамкой (vector-01), четверти у откосов,
тёмная мебель и сантехника (в метке фон), ограждение балкона тонкой серой линией, плотные
размерные цепочки с засечками на откосах.
"""

import io
import itertools
import math
from dataclasses import dataclass, replace
from functools import cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont
from shapely.geometry import LineString, Polygon, box
from shapely.ops import unary_union

from app.domain.apartment.model import ApartmentModel, Opening, Wall
from app.recognition.ml.synthplan import random_plan, wall_body

CLASSES = ("bg", "wall", "window", "door")
BG, WALL, WINDOW, DOOR = range(4)
WALL_STYLES = ("fill", "grey", "hatch", "cross", "outline")
FONTS = Path(__file__).resolve().parents[5] / "packages" / "drawing" / "fonts"
SS = 2  # рисуем вдвое крупнее и уменьшаем: сглаживание как у рендера PDF
MM_PER_PX = (4.0, 15.0)  # от 300 dpi после уменьшения до скриншота 100 dpi
MAX_SIDE_PX = 2600  # как `raster.MAX_PX` с запасом
MARGIN_MM = (900, 2200)  # поле вокруг плана под размеры
DEGRADE_SHARE = 0.5


@dataclass(frozen=True)
class Style:
    mm_per_px: float
    walls: str  # один из WALL_STYLES
    wall_ink: int  # яркость заливки или штрихов
    outline_px: float  # толщина контура стены
    hatch_deg: float
    hatch_step_mm: float
    hatch_px: float
    window_lines: int  # 2 или 3
    line_ink: int  # яркость тонких линий (рамы, размеры, мебель)
    door_dashed: bool
    fixed_style: str  # как рисовать шахты и колонны: тоже из WALL_STYLES
    finish_mm: float  # 0 или отступ линии отделки от грани стены
    window_frame: bool  # окно замкнутой рамкой с толстой обводкой, как блок в CAD
    quarter_mm: float  # 0 или длина четверти у откосов окна (уступ контура стены)
    fence_thin: bool  # ограждение балкона тонкой серой линией, а не стилем стен
    dark_furniture: float  # доля мебели и сантехники с тёмной заливкой
    clutter: float  # 0..1: доля помех
    sheet: bool  # рамка листа и таблица
    degrade: bool
    rotate_deg: float
    paper: int
    vignette: float
    blur: float
    noise: float
    jpeg: int  # 0 без JPEG


def random_style(rng: np.random.Generator) -> Style:
    walls = str(rng.choice(WALL_STYLES, p=(0.25, 0.15, 0.3, 0.1, 0.2)))
    degrade = bool(rng.random() < DEGRADE_SHARE)
    return Style(
        mm_per_px=float(math.exp(rng.uniform(*np.log(MM_PER_PX)))),
        walls=walls,
        wall_ink=int(rng.integers(0, 41) if walls == "fill" else rng.integers(60, 170)),
        outline_px=float(rng.uniform(1.0, 3.5)),
        hatch_deg=float(rng.uniform(30, 60) * (1 if rng.random() < 0.8 else -1)),
        hatch_step_mm=float(rng.uniform(40, 150)),
        hatch_px=float(rng.uniform(1.0, 2.2)),
        window_lines=int(rng.integers(2, 4)),
        line_ink=int(rng.integers(0, 236)),
        door_dashed=bool(rng.random() < 0.3),
        fixed_style=str(rng.choice(WALL_STYLES)),
        finish_mm=float(rng.uniform(15, 40)) if rng.random() < 0.3 else 0.0,
        window_frame=bool(rng.random() < 0.35),
        quarter_mm=float(rng.uniform(60, 150)) if rng.random() < 0.3 else 0.0,
        fence_thin=bool(rng.random() < 0.4),
        dark_furniture=float(rng.uniform(0, 0.5)) if rng.random() < 0.5 else 0.0,
        clutter=float(rng.uniform(0.2, 1.0)),
        sheet=bool(rng.random() < 0.4),
        degrade=degrade,
        rotate_deg=float(rng.uniform(-3, 3)) if degrade and rng.random() < 0.7 else 0.0,
        paper=int(rng.integers(200, 256)) if degrade else 255,
        vignette=float(rng.uniform(0, 0.15)) if degrade else 0.0,
        blur=float(rng.uniform(0, 1.2)) if degrade else 0.0,
        noise=float(rng.uniform(0, 8)) if degrade else 0.0,
        jpeg=int(rng.integers(60, 96)) if degrade and rng.random() < 0.8 else 0,
    )


@cache
def _font(px: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    name = "PT_Sans-Narrow-Web-Bold.ttf" if bold else "PT_Sans-Narrow-Web-Regular.ttf"
    return ImageFont.truetype(str(FONTS / name), max(px, 6))


def _unit(w: Wall) -> tuple[float, float, float]:
    dx, dy = w.end.x - w.start.x, w.end.y - w.start.y
    n = math.hypot(dx, dy)
    return dx / n, dy / n, n


def _opening_poly(w: Wall, o: Opening) -> Polygon:
    ux, uy, _ = _unit(w)
    nx, ny = -uy, ux
    h = w.thickness / 2
    a = (w.start.x + ux * o.offset, w.start.y + uy * o.offset)
    b = (w.start.x + ux * (o.offset + o.width), w.start.y + uy * (o.offset + o.width))
    return Polygon(
        [
            (a[0] + nx * h, a[1] + ny * h),
            (b[0] + nx * h, b[1] + ny * h),
            (b[0] - nx * h, b[1] - ny * h),
            (a[0] - nx * h, a[1] - ny * h),
        ]
    )


def _fixed_poly(f) -> Polygon:
    return box(
        f.position.x - f.size.w / 2,
        f.position.y - f.size.d / 2,
        f.position.x + f.size.w / 2,
        f.position.y + f.size.d / 2,
    )


def wall_shapes(m: ApartmentModel) -> tuple[Polygon, list[Polygon], list[Polygon]]:
    """Тело стен без проёмов, окна, двери (мм)."""
    walls = {w.id: w for w in m.walls}
    body = wall_body(m)
    windows = [_opening_poly(walls[o.wall_id], o) for o in m.openings if o.type == "window"]
    doors = [_opening_poly(walls[o.wall_id], o) for o in m.openings if o.type != "window"]
    return body.difference(unary_union(windows + doors)), windows, doors


class _Canvas:
    """Перевод мм в пиксели картинки (с SS) и метки."""

    def __init__(self, m: ApartmentModel, style: Style, rng: np.random.Generator) -> None:
        xs = [p for w in m.walls for p in (w.start.x, w.end.x)]
        ys = [p for w in m.walls for p in (w.start.y, w.end.y)]
        margin = float(rng.uniform(*MARGIN_MM))
        extra_w = float(rng.uniform(3000, 9000)) if style.sheet else 0.0
        self.x0, self.y0 = min(xs) - margin, min(ys) - margin
        w_mm = max(xs) - min(xs) + 2 * margin + extra_w
        h_mm = max(ys) - min(ys) + 2 * margin
        self.mmpp = max(style.mm_per_px, max(w_mm, h_mm) / MAX_SIDE_PX)
        self.w = math.ceil(w_mm / self.mmpp)
        self.h = math.ceil(h_mm / self.mmpp)
        self.extra_mm = extra_w

    def px(self, x: float, y: float, ss: int = SS) -> tuple[float, float]:
        return (x - self.x0) / self.mmpp * ss, (y - self.y0) / self.mmpp * ss

    def poly(self, p: Polygon, ss: int = SS) -> list[list[tuple[float, float]]]:
        rings = [p.exterior, *p.interiors]
        return [[self.px(x, y, ss) for x, y in r.coords] for r in rings]

    def fill_rings(
        self, p: Polygon
    ) -> tuple[list[list[tuple[float, float]]], list[list[tuple[float, float]]]]:
        """Контуры для заливки PIL в SS: наружные и дыры. PIL заливает строки от floor(y0)
        до floor(y1) включительно, и фигура раздувается в среднем на полпикселя с каждой
        стороны. Поэтому и наружный контур, и дыры сжимаются на полпикселя SS."""
        d = 0.5 * self.mmpp / SS
        outer = _polys(Polygon(p.exterior).buffer(-d, join_style="mitre"))
        holes = [h for r in p.interiors for h in _polys(Polygon(r).buffer(-d, join_style="mitre"))]
        conv = lambda g: [self.px(x, y) for x, y in g.exterior.coords]  # noqa: E731
        return [conv(g) for g in outer], [conv(g) for g in holes]

    def mm(self, v: float, ss: int = SS) -> float:
        return v / self.mmpp * ss


def _polys(g) -> list[Polygon]:
    if g.is_empty:
        return []
    return list(g.geoms) if hasattr(g, "geoms") else [g]


def _fill(img: Image.Image, cv: _Canvas, shapes: list[Polygon], ink: int) -> None:
    d = ImageDraw.Draw(img)
    for p in shapes:
        outer, holes = cv.fill_rings(p)
        for ring in outer:
            d.polygon(ring, fill=ink)
        for ring in holes:
            d.polygon(ring, fill=255)


def _outline(img: Image.Image, cv: _Canvas, shapes: list[Polygon], ink: int, px: float) -> None:
    d = ImageDraw.Draw(img)
    for p in shapes:
        for ring in cv.poly(p):
            d.line(ring, fill=ink, width=max(1, round(px * SS)), joint="curve")


def _hatch(img: Image.Image, cv: _Canvas, shapes: list[Polygon], style: Style, cross: bool) -> None:
    mask = Image.new("L", img.size, 0)
    md = ImageDraw.Draw(mask)
    for p in shapes:
        outer, holes = cv.fill_rings(p)
        for ring in outer:
            md.polygon(ring, fill=255)
        for ring in holes:
            md.polygon(ring, fill=0)
    layer = Image.new("L", img.size, 255)
    ld = ImageDraw.Draw(layer)
    step = max(cv.mm(style.hatch_step_mm), 3 * SS)
    width = max(1, round(style.hatch_px * SS))
    diag = math.hypot(*img.size)
    for deg in (style.hatch_deg, style.hatch_deg + 90) if cross else (style.hatch_deg,):
        a = math.radians(deg)
        dx, dy = math.cos(a), math.sin(a)
        nx, ny = -dy, dx
        k = -diag
        while k < diag:
            cx, cy = img.size[0] / 2 + nx * k, img.size[1] / 2 + ny * k
            ld.line(
                (cx - dx * diag, cy - dy * diag, cx + dx * diag, cy + dy * diag),
                fill=style.wall_ink,
                width=width,
            )
            k += step
    img.paste(Image.composite(layer, img, mask), (0, 0))


def _walls(img: Image.Image, cv: _Canvas, shapes: list[Polygon], kind: str, st: Style) -> None:
    if kind in ("fill", "grey"):
        _fill(img, cv, shapes, st.wall_ink if kind == "fill" else max(st.wall_ink, 90))
    elif kind in ("hatch", "cross"):
        _hatch(img, cv, shapes, st, cross=kind == "cross")
    _outline(img, cv, shapes, 0 if kind != "grey" else st.wall_ink // 2, st.outline_px)


def _seg(d: ImageDraw.ImageDraw, cv: _Canvas, a, b, ink: int, px: float = 1.0) -> None:
    d.line((*cv.px(*a), *cv.px(*b)), fill=ink, width=max(1, round(px * SS)))


def _openings(img: Image.Image, cv: _Canvas, m: ApartmentModel, st: Style, rng) -> None:
    d = ImageDraw.Draw(img)
    walls = {w.id: w for w in m.walls}
    for o in m.openings:
        w = walls[o.wall_id]
        ux, uy, _ = _unit(w)
        nx, ny = -uy, ux
        h = w.thickness / 2

        def at(t: float, n: float) -> tuple[float, float]:
            return (w.start.x + ux * t + nx * n, w.start.y + uy * t + ny * n)  # noqa: B023

        t0, t1 = o.offset, o.offset + o.width
        for t in (t0, t1):  # откосы: контур стены поперёк
            _seg(d, cv, at(t, -h), at(t, h), 0, st.outline_px)
        if o.type in ("window", "balcony_door") and st.window_frame:
            # блок окна: замкнутая рамка с толстой обводкой и стеклом посередине
            frame = [at(t0, -h / 2), at(t1, -h / 2), at(t1, h / 2), at(t0, h / 2)]
            d.polygon(
                [cv.px(*q) for q in frame], outline=0, width=max(1, round(st.outline_px * SS))
            )
            _seg(d, cv, at(t0, 0), at(t1, 0), 0)
        elif o.type in ("window", "balcony_door"):
            ns = (-h / 3, h / 3) if st.window_lines == 2 else (-h / 2.5, 0.0, h / 2.5)
            for n in ns:
                _seg(d, cv, at(t0, n), at(t1, n), st.line_ink)
            if rng.random() < 0.5:  # подоконник внутрь
                side = 1 if rng.random() < 0.5 else -1
                _seg(d, cv, at(t0 - 50, side * (h + 80)), at(t1 + 50, side * (h + 80)), st.line_ink)
                # радиатор под окном
                r0, r1 = t0 + 100, t1 - 100
                if r1 - r0 > 300 and rng.random() < 0.5:  # штрихованный радиатор
                    rad = Polygon(
                        [
                            at(r0, side * (h + 100)),
                            at(r1, side * (h + 100)),
                            at(r1, side * (h + 200)),
                            at(r0, side * (h + 200)),
                        ]
                    )
                    _hatch(
                        img,
                        cv,
                        [rad],
                        replace(st, wall_ink=st.line_ink // 2, hatch_step_mm=40),
                        False,
                    )
                    _outline(img, cv, [rad], st.line_ink // 2, 1.0)
                elif r1 - r0 > 300:
                    for n in (h + 120, h + 220):
                        _seg(d, cv, at(r0, side * n), at(r1, side * n), st.line_ink)
        if o.type in ("door", "balcony_door"):
            side = 1 if rng.random() < 0.5 else -1
            hinge_t, free_t = (t0, t1) if rng.random() < 0.5 else (t1, t0)
            r = o.width
            hinge = at(hinge_t, side * h)
            leaf = at(hinge_t, side * (h + r))
            _seg(d, cv, hinge, leaf, 0, max(1.0, st.outline_px * 0.7))
            cx, cy = cv.px(*hinge)
            rp = cv.mm(r)
            a_leaf = math.degrees(math.atan2(cv.px(*leaf)[1] - cy, cv.px(*leaf)[0] - cx))
            fx, fy = cv.px(*at(free_t, side * h))
            a_free = math.degrees(math.atan2(fy - cy, fx - cx))
            start, end = sorted((a_leaf, a_free))
            if end - start > 180:
                start, end = end, start + 360
            bbox = (cx - rp, cy - rp, cx + rp, cy + rp)
            if st.door_dashed:
                a = start
                while a < end:
                    d.arc(bbox, a, min(a + 6, end), fill=st.line_ink, width=SS)
                    a += 10
            else:
                d.arc(bbox, start, end, fill=st.line_ink, width=SS)


def _dims(img: Image.Image, cv: _Canvas, m: ApartmentModel, st: Style, rng) -> None:
    """Размерные линии снаружи плана: засечки по углам стен и проёмам, числа в мм."""
    d = ImageDraw.Draw(img)
    xs = sorted({p for w in m.walls for p in (w.start.x, w.end.x)})
    ys = sorted({p for w in m.walls for p in (w.start.y, w.end.y)})
    font = _font(round(cv.mm(float(rng.uniform(150, 320)))))
    tick = 120.0
    for side in ("N", "S", "W", "E"):
        if rng.random() > st.clutter:
            continue
        for row in range(int(rng.integers(1, 3))):
            gap = 500 + row * 450 + float(rng.uniform(0, 200))
            stops = xs if side in ("N", "S") else ys
            stops = (
                stops
                if row == 1
                else [stops[0], *[s for s in stops[1:-1] if rng.random() < 0.6], stops[-1]]
            )
            for a, b in itertools.pairwise(stops):
                p: tuple[float, float]
                q: tuple[float, float]
                if side in ("N", "S"):
                    y = (ys[0] - gap) if side == "N" else (ys[-1] + gap)
                    p, q = (a, y), (b, y)
                else:
                    x = (xs[0] - gap) if side == "W" else (xs[-1] + gap)
                    p, q = (x, a), (x, b)
                _seg(d, cv, p, q, st.line_ink)
                for s in (p, q):
                    _seg(
                        d,
                        cv,
                        (s[0] - tick / 2, s[1] + tick / 2),
                        (s[0] + tick / 2, s[1] - tick / 2),
                        st.line_ink,
                        1.5,
                    )
                mx, my = cv.px((p[0] + q[0]) / 2, (p[1] + q[1]) / 2)
                _text(img, (mx, my), str(int(b - a)), font, st.line_ink, side in ("W", "E"))


def _text(img: Image.Image, at, text: str, font, ink: int, vertical: bool) -> None:
    """Текст над точкой; вертикальный повёрнут на 90°, как у размеров по высоте листа."""
    if not vertical:
        ImageDraw.Draw(img).text(at, text, fill=ink, font=font, anchor="mb")
        return
    x0, y0, x1, y1 = font.getbbox(text)
    tile = Image.new("L", (x1 - x0 + 2, y1 - y0 + 2), 0)
    ImageDraw.Draw(tile).text((1 - x0, 1 - y0), text, fill=255, font=font)
    tile = tile.rotate(90, expand=True)
    pos = (int(at[0] - tile.size[0]), int(at[1] - tile.size[1] / 2))
    img.paste(Image.new("L", tile.size, ink), pos, tile)


def _inner_dims(img: Image.Image, cv: _Canvas, m: ApartmentModel, st: Style, rng) -> None:
    """Размеры внутри помещений вдоль стены, как на обмерных планах."""
    d = ImageDraw.Draw(img)
    font = _font(round(cv.mm(float(rng.uniform(130, 260)))))
    for room in m.rooms:
        if rng.random() > st.clutter * 0.6:
            continue
        xs = [p.x for p in room.polygon]
        ys = [p.y for p in room.polygon]
        x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
        off = float(rng.uniform(250, 500))
        p: tuple[float, float]
        q: tuple[float, float]
        if rng.random() < 0.5:
            y = y0 + off if rng.random() < 0.5 else y1 - off
            p, q = (x0 + 100, y), (x1 - 100, y)
        else:
            x = x0 + off if rng.random() < 0.5 else x1 - off
            p, q = (x, y0 + 100), (x, y1 - 100)
        vertical = p[0] == q[0]
        lo, hi = (p[1], q[1]) if vertical else (p[0], q[0])
        # засечки на каждом откосе проёмов той стороны помещения, к которой прижата цепочка
        face = (
            (x0 if abs(p[0] - x0) < abs(p[0] - x1) else x1)
            if vertical
            else (y0 if abs(p[1] - y0) < abs(p[1] - y1) else y1)
        )
        stops = {lo, hi}
        walls = {w.id: w for w in m.walls}
        for o in m.openings:
            w = walls[o.wall_id]
            if (vertical and w.start.x == w.end.x == face) or (
                not vertical and w.start.y == w.end.y == face
            ):
                ux, uy, _ = _unit(w)
                for t in (o.offset, o.offset + o.width):
                    v = (w.start.y + uy * t) if vertical else (w.start.x + ux * t)
                    if lo < v < hi:
                        stops.add(v)
        line = sorted(stops)
        _seg(d, cv, p, q, st.line_ink)
        for v in line:
            e = (p[0], v) if vertical else (v, p[1])
            _seg(d, cv, (e[0] - 60, e[1] + 60), (e[0] + 60, e[1] - 60), st.line_ink, 1.5)
        for a, b in itertools.pairwise(line):
            mid = (p[0], (a + b) / 2) if vertical else ((a + b) / 2, p[1])
            _text(img, cv.px(*mid), str(round(b - a)), font, st.line_ink, vertical)


NOTES = (
    "Примечание:",
    "1. Все размеры даны в миллиметрах",
    "2. Привязки даны к чистовым поверхностям",
    "3. Высота потолка H= 2700 мм",
    "4. Отметки уточнить по месту",
    "5. Проект не является проектом перепланировки",
)


def _notes(img: Image.Image, cv: _Canvas, m: ApartmentModel, st: Style, rng) -> None:
    """Выноски с отметками в помещениях и блок примечаний на свободном поле."""
    d = ImageDraw.Draw(img)
    font = _font(round(cv.mm(float(rng.uniform(130, 240)))))
    for room in m.rooms:
        if rng.random() > st.clutter * 0.5:
            continue
        xs = [p.x for p in room.polygon]
        ys = [p.y for p in room.polygon]
        x = float(rng.uniform(min(xs) + 300, max(xs) - 300))
        y = float(rng.uniform(min(ys) + 300, max(ys) - 300))
        a, b = cv.px(x, y)
        dx = cv.mm(float(rng.uniform(300, 700)))
        d.line((a, b, a + dx, b), fill=st.line_ink, width=SS)
        d.ellipse((a - SS * 2, b - SS * 2, a + SS * 2, b + SS * 2), fill=st.line_ink)
        label = f"H= {int(rng.integers(20, 300)) * 10}мм"
        d.text((a + dx + SS * 3, b), label, fill=st.line_ink, font=font, anchor="lm")
    if st.sheet and rng.random() < 0.7:
        x0 = img.size[0] - cv.mm(cv.extra_mm) + cv.mm(400)
        y = img.size[1] * float(rng.uniform(0.55, 0.75))
        for line in NOTES[: int(rng.integers(3, len(NOTES) + 1))]:
            d.text((x0, y), line, fill=0, font=font, anchor="lm")
            y += cv.mm(320)


def _finish_line(img: Image.Image, cv: _Canvas, body, st: Style) -> None:
    """Линия отделки внутри стены у грани: двойной контур, как на обмерных планах."""
    inner = body.buffer(-st.finish_mm, join_style="mitre")
    _outline(img, cv, _polys(inner), st.line_ink // 2, 1.0)


def _labels(img: Image.Image, cv: _Canvas, m: ApartmentModel, st: Style, rng) -> None:
    """Подписи помещений, круги с номерами, мебель тонкими линиями."""
    d = ImageDraw.Draw(img)
    font = _font(round(cv.mm(float(rng.uniform(150, 300)))))
    for room in m.rooms:
        xs = [p.x for p in room.polygon]
        ys = [p.y for p in room.polygon]
        cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
        if rng.random() < st.clutter:
            r = float(rng.uniform(220, 400))
            px, py = cv.px(cx, cy - 500)
            rp = cv.mm(r)
            d.ellipse((px - rp, py - rp, px + rp, py + rp), outline=st.line_ink, width=SS)
            d.text((px, py), room.number or "", fill=st.line_ink, font=font, anchor="mm")
        if rng.random() < st.clutter:
            px, py = cv.px(cx, cy)
            d.text((px, py), room.name, fill=st.line_ink, font=font, anchor="mm")
            d.text(
                (px, py + cv.mm(350)),
                f"S={room.area_m2 or 0:.1f}".replace(".", ","),
                fill=st.line_ink,
                font=font,
                anchor="mm",
            )
        if rng.random() < st.clutter * 0.7:  # мебель
            w_, h_ = float(rng.uniform(600, 2000)), float(rng.uniform(500, 1800))
            fx = float(rng.uniform(min(xs) + 400, max(max(xs) - 400 - w_, min(xs) + 400)))
            fy = float(rng.uniform(min(ys) + 400, max(max(ys) - 400 - h_, min(ys) + 400)))
            if fx + w_ < max(xs) and fy + h_ < max(ys):
                if rng.random() < st.dark_furniture:
                    # тёмная мебель и сантехника: в метке фон, хотя похожа на стену
                    ink = int(rng.integers(0, 90))
                    corners = [(fx, fy), (fx + w_, fy), (fx + w_, fy + h_), (fx, fy + h_)]
                    if rng.random() < 0.3:  # угловая ванна треугольником
                        corners = corners[:3]
                    d.polygon([cv.px(*c) for c in corners], fill=ink)
                else:
                    d.rectangle(
                        (*cv.px(fx, fy), *cv.px(fx + w_, fy + h_)), outline=st.line_ink, width=SS
                    )


def _sheet(img: Image.Image, cv: _Canvas, st: Style, rng) -> None:
    """Рамка листа и таблица экспликации справа от плана."""
    d = ImageDraw.Draw(img)
    w, h = img.size
    pad = cv.mm(200)
    d.rectangle((pad, pad, w - pad, h - pad), outline=0, width=SS * 2)
    font = _font(round(cv.mm(float(rng.uniform(130, 220)))))
    x0 = w - cv.mm(cv.extra_mm) + cv.mm(400)
    y0 = cv.mm(800)
    rows, cols = int(rng.integers(4, 9)), int(rng.integers(2, 4))
    rh, cw = cv.mm(450), (w - pad - x0 - cv.mm(300)) / cols
    for i in range(rows + 1):
        d.line((x0, y0 + i * rh, x0 + cols * cw, y0 + i * rh), fill=0, width=SS)
    for j in range(cols + 1):
        d.line((x0 + j * cw, y0, x0 + j * cw, y0 + rows * rh), fill=0, width=SS)
    for i in range(rows):
        d.text(
            (x0 + cv.mm(80), y0 + i * rh + rh / 2),
            f"0{i + 1}  Помещение",
            fill=0,
            font=font,
            anchor="lm",
        )


def _degrade(
    img: Image.Image, label: Image.Image, st: Style, rng
) -> tuple[Image.Image, Image.Image]:
    if st.rotate_deg:
        img = img.rotate(st.rotate_deg, Image.Resampling.BICUBIC, expand=True, fillcolor=255)
        label = label.rotate(st.rotate_deg, Image.Resampling.NEAREST, expand=True, fillcolor=BG)
    a = np.asarray(img, dtype=np.float64)
    h, w = a.shape
    yy, xx = np.mgrid[0:h, 0:w]
    cx, cy = rng.uniform(0.2, 0.8) * w, rng.uniform(0.2, 0.8) * h
    r2 = ((xx - cx) / w) ** 2 + ((yy - cy) / h) ** 2
    a = a * (st.paper / 255) * (1 - st.vignette * r2 / max(r2.max(), 1e-9))
    out = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))
    if st.blur > 0.2:
        out = out.filter(ImageFilter.GaussianBlur(st.blur))
    if st.noise > 0.5:
        n = rng.normal(0, st.noise, (h, w))
        out = Image.fromarray(
            np.clip(np.asarray(out, dtype=np.float64) + n, 0, 255).astype(np.uint8)
        )
    if st.jpeg:
        buf = io.BytesIO()
        out.save(buf, "JPEG", quality=st.jpeg)
        out = Image.open(io.BytesIO(buf.getvalue())).convert("L")
    return out, label


def _polys_union(shapes: list[Polygon]):
    return unary_union(shapes) if shapes else Polygon()


def _label(cv: _Canvas, body, windows: list[Polygon], doors: list[Polygon]) -> Image.Image:
    """Метка в SS и уменьшение BOX, как у картинки: класс пикселя по большинству площади.
    Сразу в целевом размере PIL заливает пиксель по целой координате, и метка уезжает на
    полпикселя вправо и вниз (ревью задачи 2)."""
    big = Image.new("L", (cv.w * SS, cv.h * SS), BG)
    ld = ImageDraw.Draw(big)
    for cls, shapes in ((WALL, _polys(body)), (WINDOW, windows), (DOOR, doors)):
        for p in shapes:
            outer, holes = cv.fill_rings(p)
            for ring in outer:
                ld.polygon(ring, fill=cls)
            for ring in holes:
                ld.polygon(ring, fill=BG)
    a = np.asarray(big)
    share = np.stack(
        [
            np.asarray(
                Image.fromarray(((a == c) * 255).astype(np.uint8)).resize(
                    (cv.w, cv.h), Image.Resampling.BOX
                )
            )
            for c in range(len(CLASSES))
        ]
    )
    return Image.fromarray(share.argmax(0).astype(np.uint8))


def _quarters(m: ApartmentModel, st: Style) -> Polygon:
    """Четверти у откосов окон: вырез у внутренней грани наружной стены рядом с проёмом.
    На картинке уступ контура, в метке это тело стены."""
    walls = {w.id: w for w in m.walls}
    xs = [p for w in m.walls for p in (w.start.x, w.end.x)]
    ys = [p for w in m.walls for p in (w.start.y, w.end.y)]
    cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
    cuts = []
    for o in m.openings:
        w = walls[o.wall_id]
        if o.type != "window" or w.kind != "exterior":
            continue
        ux, uy, _ = _unit(w)
        nx, ny = -uy, ux
        if (cx - w.start.x) * nx + (cy - w.start.y) * ny < 0:
            nx, ny = -nx, -ny  # нормаль внутрь квартиры
        h = w.thickness / 2
        depth = w.thickness / 3
        for t_a, t_b in (
            (o.offset - st.quarter_mm, o.offset),
            (o.offset + o.width, o.offset + o.width + st.quarter_mm),
        ):
            pts = []
            for t, n in ((t_a, h - depth), (t_b, h - depth), (t_b, h + 1), (t_a, h + 1)):
                pts.append((w.start.x + ux * t + nx * n, w.start.y + uy * t + ny * n))
            cuts.append(Polygon(pts))
    return _polys_union(cuts)


def _fence(m: ApartmentModel):
    """Тело ограждения балкона: стены по контуру балкона, которых нет у других помещений."""

    def edges(room) -> list[LineString]:
        pts = [(p.x, p.y) for p in room.polygon]
        return [LineString([a, b]) for a, b in zip(pts, pts[1:] + pts[:1], strict=True)]

    balcony = [e for r in m.rooms if r.type in ("balcony", "loggia") for e in edges(r)]
    other = unary_union(
        [e for r in m.rooms if r.type not in ("balcony", "loggia") for e in edges(r)]
    )
    out = []
    for w in m.walls:
        axis = LineString([(w.start.x, w.start.y), (w.end.x, w.end.y)])
        if any(axis.within(e.buffer(1)) for e in balcony) and not axis.within(other.buffer(1)):
            out.append(axis.buffer(w.thickness / 2, cap_style="square"))
    return _polys_union(out)


def render(
    m: ApartmentModel, st: Style, rng: np.random.Generator
) -> tuple[Image.Image, np.ndarray]:
    """Картинка L и метка uint8 той же формы для планировки в заданном стиле."""
    cv = _Canvas(m, st, rng)
    body, windows, doors = wall_shapes(m)
    fixed = [_fixed_poly(f) for f in m.fixed if f.type in ("vent_shaft", "column", "riser_sewer")]
    big = Image.new("L", (cv.w * SS, cv.h * SS), 255)
    drawn = body.difference(_quarters(m, st)) if st.quarter_mm else body
    _walls(big, cv, _polys(drawn), st.walls, st)
    if st.fence_thin:
        fence = _fence(m).difference(_polys_union(windows + doors))
        _fill(big, cv, _polys(fence), 255)
        _outline(big, cv, _polys(fence), min(st.line_ink, 150), 1.0)
    if fixed:
        _walls(big, cv, fixed, st.fixed_style, replace(st, hatch_deg=-st.hatch_deg))
    if st.finish_mm and st.walls != "fill":  # на чёрной заливке линии отделки не видно
        _finish_line(big, cv, body, st)
    _openings(big, cv, m, st, rng)
    _dims(big, cv, m, st, rng)
    _inner_dims(big, cv, m, st, rng)
    _labels(big, cv, m, st, rng)
    _notes(big, cv, m, st, rng)
    if st.sheet:
        _sheet(big, cv, st, rng)
    img = big.resize((cv.w, cv.h), Image.Resampling.BOX)
    label = _label(cv, body, windows, doors)
    if st.degrade:
        img, label = _degrade(img, label, st, rng)
    return img, np.asarray(label, dtype=np.uint8).copy()


def render_sample(seed: int) -> tuple[Image.Image, np.ndarray]:
    """Образец для обучения по зерну: планировка, стиль и помехи от него же."""
    rng = np.random.default_rng((seed, 1))
    return render(random_plan(seed), random_style(rng), rng)
