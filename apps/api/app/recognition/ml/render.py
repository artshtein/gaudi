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

Задача 5, по ошибкам первой модели на raster-01..11: план занимает лишь часть листа, вокруг
экспликация, легенда с образцами стен, штамп, аксонометрия и пустое поле (`_sheet`);
светло-серые стены с редкой штриховкой (`pale`), перегородки своим стилем; штриховка пола
мокрой зоны; окна с импостами и у наружной грани; проёмы без полотна и с приоткрытой
дверью; выноски в рамках; шахта чёрным треугольником; выносные линии размеров.
"""

import io
import itertools
import math
from dataclasses import dataclass, replace
from functools import cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont
from shapely.geometry import LineString, Polygon, box
from shapely.ops import unary_union

from app.domain.apartment.model import ApartmentModel, Opening, Wall
from app.recognition.ml.synthplan import GLAZED_MIN, random_plan, wall_body

CLASSES = ("bg", "wall", "window", "door", "arch")  # дверь с полотном, арка без него
BG, WALL, WINDOW, DOOR, ARCH = range(5)
WALL_STYLES = ("fill", "grey", "pale", "hatch", "cross", "outline")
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
    sheet: bool  # лист с рамкой, таблицами, легендой и пустым полем вокруг плана
    part_walls: str  # "" как у наружных или свой стиль перегородок
    outline_ink: int  # яркость контура стен
    seams: bool  # диагонали и швы на стыках стен, как у слоёв CAD
    floor_hatch: float  # доля помещений со штриховкой пола
    window_side: bool  # рама у наружной грани, а не по всей толщине
    mullions: int  # импосты окна
    leaf: str  # "arc", "ajar" приоткрытое полотно, "none" пустой проём
    opening_text: float  # доля проёмов с подписью поверх
    shaft_mark: bool  # шахта белым коробом с чёрным треугольником
    callouts: float  # доля проёмов с выноской в рамке
    window_niche: bool  # окно в толще стены: рама у улицы, от неё белая ниша до комнаты
    balcony_lines: bool  # на балконной двери ещё и линии рамы
    leaf_ink: int  # яркость полотна двери
    degrade: bool
    rotate_deg: float
    paper: int
    vignette: float
    blur: float
    noise: float
    jpeg: int  # 0 без JPEG


def random_style(rng: np.random.Generator) -> Style:
    walls = str(rng.choice(WALL_STYLES, p=(0.2, 0.15, 0.15, 0.25, 0.08, 0.17)))
    degrade = bool(rng.random() < DEGRADE_SHARE)
    ink = {"fill": (0, 41), "pale": (165, 226), "hatch": (60, 200)}.get(walls, (60, 170))
    return Style(
        mm_per_px=float(math.exp(rng.uniform(*np.log(MM_PER_PX)))),
        walls=walls,
        wall_ink=int(rng.integers(*ink)),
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
        sheet=bool(rng.random() < 0.6),
        degrade=degrade,
        rotate_deg=float(rng.uniform(-3, 3)) if degrade and rng.random() < 0.7 else 0.0,
        paper=int(rng.integers(200, 256)) if degrade else 255,
        vignette=float(rng.uniform(0, 0.15)) if degrade else 0.0,
        blur=float(rng.uniform(0, 1.2)) if degrade else 0.0,
        noise=float(rng.uniform(0, 8)) if degrade else 0.0,
        jpeg=int(rng.integers(60, 96)) if degrade and rng.random() < 0.8 else 0,
        part_walls=str(rng.choice(WALL_STYLES)) if rng.random() < 0.3 else "",
        outline_ink=int(rng.integers(40, 200)) if rng.random() < 0.35 else 0,
        seams=bool(rng.random() < 0.25),
        floor_hatch=float(rng.uniform(0.15, 0.7)) if rng.random() < 0.35 else 0.0,
        window_side=bool(rng.random() < 0.3),
        mullions=int(rng.integers(0, 4)),
        leaf=str(rng.choice(("arc", "ajar", "none"), p=(0.6, 0.2, 0.2))),
        opening_text=float(rng.uniform(0.3, 1)) if rng.random() < 0.35 else 0.0,
        shaft_mark=bool(rng.random() < 0.5),
        callouts=float(rng.uniform(0.3, 1)) if rng.random() < 0.3 else 0.0,
        window_niche=bool(rng.random() < 0.3),
        balcony_lines=bool(rng.random() < 0.35),
        leaf_ink=int(rng.integers(0, 236)) if rng.random() < 0.5 else 0,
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


def _glazed(o: Opening) -> bool:
    """Окно или остекление лоджии во всю ширину: на листе нарисованы одинаково."""
    return o.type == "window" or (o.type == "balcony_door" and o.width > GLAZED_MIN)


def _framed(o: Opening, st: Style) -> bool:
    """В проёме нарисованы линии рамы."""
    return _glazed(o) or (o.type == "balcony_door" and st.balcony_lines)


def _has_leaf(o: Opening, st: Style) -> bool:
    return o.type in ("door", "balcony_door") and not _glazed(o) and st.leaf != "none"


def opening_class(o: Opening, st: Style) -> int:
    """Класс по тому, что нарисовано: полотно, рама или пустой проём."""
    if _has_leaf(o, st):
        return DOOR
    return WINDOW if _framed(o, st) else ARCH


def wall_shapes(m: ApartmentModel, st: Style) -> tuple[Polygon, dict[int, list[Polygon]]]:
    """Тело стен без проёмов и проёмы по классам (мм)."""
    walls = {w.id: w for w in m.walls}
    body = wall_body(m)
    holes: dict[int, list[Polygon]] = {WINDOW: [], DOOR: [], ARCH: []}
    for o in m.openings:
        holes[opening_class(o, st)].append(_opening_poly(walls[o.wall_id], o))
    return body.difference(unary_union([p for ps in holes.values() for p in ps])), holes


class _Canvas:
    """Перевод мм в пиксели картинки (с SS) и метки."""

    def __init__(self, m: ApartmentModel, style: Style, rng: np.random.Generator) -> None:
        xs = [p for w in m.walls for p in (w.start.x, w.end.x)]
        ys = [p for w in m.walls for p in (w.start.y, w.end.y)]
        margin = float(rng.uniform(*MARGIN_MM))
        # поля листа сверх размеров: справа колонка таблиц, остальные бывают пустыми
        extra_w = float(rng.uniform(4000, 11000)) if style.sheet else 0.0
        left, top, bottom = (
            float(rng.uniform(0, m)) if style.sheet and rng.random() < 0.6 else 0.0
            for m in (5000, 2500, 6000)
        )
        self.x0, self.y0 = min(xs) - margin - left, min(ys) - margin - top
        w_mm = max(xs) - min(xs) + 2 * margin + extra_w + left
        h_mm = max(ys) - min(ys) + 2 * margin + top + bottom
        self.w_mm, self.h_mm, self.bottom_mm = w_mm, h_mm, bottom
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
    parts = list(g.geoms) if hasattr(g, "geoms") else [g]
    return [p for p in parts if isinstance(p, Polygon)]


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
        ink = min(st.wall_ink, 40) if kind == "fill" else min(max(st.wall_ink, 90), 180)
        _fill(img, cv, shapes, ink)
    elif kind == "pale":  # светлая заливка с редкой тонкой штриховкой (raster-02, 04)
        base = max(st.wall_ink, 165)
        _fill(img, cv, shapes, base)
        if st.hatch_step_mm > 70:
            sparse = replace(
                st, wall_ink=base - 60, hatch_step_mm=st.hatch_step_mm * 2.5, hatch_px=0.7
            )
            layer = Image.new("L", img.size, 255)
            _hatch(layer, cv, shapes, sparse, cross=False)
            img.paste(ImageChops.darker(img, layer), (0, 0))
    elif kind in ("hatch", "cross"):
        _hatch(img, cv, shapes, st, cross=kind == "cross")
    line = st.outline_ink or (min(st.wall_ink, 180) // 2 if kind == "grey" else 0)
    _outline(img, cv, shapes, line, st.outline_px)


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
            _seg(d, cv, at(t, -h), at(t, h), st.outline_ink, st.outline_px)
        if _framed(o, st) and st.window_niche:
            # рама у одной грани коробкой с тёмным стеклом, дальше белая ниша до другой
            out = 1 if o.offset % 10 else -1
            for n0, n1 in ((out * h * 0.75, out * h * 0.2), (out * h * 0.2, -out * h)):
                quad = [at(t0, n0), at(t1, n0), at(t1, n1), at(t0, n1)]
                d.polygon(
                    [cv.px(*q) for q in quad],
                    outline=st.outline_ink,
                    width=max(1, round(st.outline_px * SS)),
                )
            _seg(d, cv, at(t0, out * h * 0.35), at(t1, out * h * 0.35), 0, st.outline_px * 1.5)
        elif _framed(o, st) and st.window_frame:
            # блок окна: замкнутая рамка с толстой обводкой и стеклом посередине
            frame = [at(t0, -h / 2), at(t1, -h / 2), at(t1, h / 2), at(t0, h / 2)]
            d.polygon(
                [cv.px(*q) for q in frame], outline=0, width=max(1, round(st.outline_px * SS))
            )
            _seg(d, cv, at(t0, 0), at(t1, 0), 0)
        elif _framed(o, st):
            ns = [-h / 3, h / 3] if st.window_lines == 2 else [-h / 2.5, 0.0, h / 2.5]
            if st.window_side:  # рама у одной грани, грани проёма тонкими линиями
                out = 1 if o.offset % 10 else -1
                ns = [out * h * k for k in (0.95, 0.75, 0.55)[: st.window_lines]]
                _seg(d, cv, at(t0, -out * h), at(t1, -out * h), st.line_ink)
            for n in ns:
                _seg(d, cv, at(t0, n), at(t1, n), st.line_ink)
            for k in range(st.mullions):
                mid = t0 + (t1 - t0) * (k + 1) / (st.mullions + 1)
                _seg(d, cv, at(mid, min(ns)), at(mid, max(ns)), st.line_ink, 2.0)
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
        if _has_leaf(o, st) and st.leaf == "ajar":
            side = 1 if rng.random() < 0.5 else -1
            a0 = math.radians(float(rng.uniform(20, 70)))
            ca, sa, r = math.cos(a0), math.sin(a0) * side, o.width
            quad = [
                (0, 0),
                (r * ca, r * sa),
                (r * ca - 45 * sa, r * sa + 45 * ca),
                (-45 * sa, 45 * ca),
            ]
            d.polygon(
                [cv.px(*at(t0 + u, side * h + v)) for u, v in quad],
                fill=255,
                outline=st.line_ink // 2,
                width=SS,
            )
        elif _has_leaf(o, st):
            side = 1 if rng.random() < 0.5 else -1
            hinge_t, free_t = (t0, t1) if rng.random() < 0.5 else (t1, t0)
            r = o.width
            hinge = at(hinge_t, side * h)
            leaf = at(hinge_t, side * (h + r))
            _seg(d, cv, hinge, leaf, st.leaf_ink, max(1.0, st.outline_px * 0.7))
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
    ext = rng.random() < 0.5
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
                    if ext:  # выносная линия от стены к цепочке
                        wall_end = {
                            "N": (s[0], ys[0]),
                            "S": (s[0], ys[-1]),
                            "W": (xs[0], s[1]),
                            "E": (xs[-1], s[1]),
                        }[side]
                        _seg(d, cv, s, wall_end, st.line_ink)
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


def _seams(img: Image.Image, cv: _Canvas, m: ApartmentModel, body, st: Style) -> None:
    """Диагонали в углах стен: слои CAD соединяются под 45° (raster-02, 03)."""
    d = ImageDraw.Draw(img)
    ends = {(p.x, p.y, w.thickness) for w in m.walls for p in (w.start, w.end)}
    for x, y, t in ends:
        for k in (-1, 1):
            line = LineString([(x - t / 2, y - k * t / 2), (x + t / 2, y + k * t / 2)])
            if body.contains(line.centroid):
                part = line.intersection(body)
                if part.geom_type == "LineString" and not part.is_empty:
                    a, b = part.coords[0], part.coords[-1]
                    _seg(d, cv, a, b, max(st.outline_ink, st.wall_ink // 2), 0.7)


def _floor_hatch(img: Image.Image, cv: _Canvas, m: ApartmentModel, body, st: Style, rng) -> None:
    """Штриховка пола (мокрая зона): тоньше и реже стенной, в метке фон (raster-03, 11)."""
    for room in m.rooms:
        if rng.random() > st.floor_hatch:
            continue
        zone = Polygon([(p.x, p.y) for p in room.polygon]).difference(body)
        if rng.random() < 0.3:  # только часть помещения
            x0, y0, x1, y1 = zone.bounds
            zone = zone.intersection(box(x0, y0, x0 + (x1 - x0) * 0.6, y0 + (y1 - y0) * 0.6))
        style = replace(
            st,
            wall_ink=int(rng.integers(60, 210)),
            hatch_step_mm=float(rng.uniform(60, 350)),
            hatch_px=float(rng.uniform(0.6, 1.5)),
            hatch_deg=float(rng.choice((30, 45, -45, 60, 0, 90))),
        )
        _hatch(img, cv, _polys(zone), style, cross=bool(rng.random() < 0.25))


def _shaft_marks(img: Image.Image, cv: _Canvas, fixed: list[Polygon], st: Style) -> None:
    """Вентшахта белым коробом с чёрным треугольником, в метке фон (raster-01, 02, 04)."""
    d = ImageDraw.Draw(img)
    for p in fixed:
        x0, y0, x1, y1 = p.bounds
        d.polygon([cv.px(*q) for q in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))], fill=255)
        kx, ky = x0 + (x1 - x0) * 0.8, y0 + (y1 - y0) * 0.8
        d.polygon(
            [cv.px(*q) for q in ((x0, y1), (x1, y0), (kx, ky), (x1, y1))], fill=st.outline_ink // 2
        )
        _outline(img, cv, [p], st.outline_ink, 1.0)


def _opening_notes(img: Image.Image, cv: _Canvas, m: ApartmentModel, st: Style, rng) -> None:
    """Подписи высоты поверх проёма и выноски в рамках снаружи или внутри."""
    d = ImageDraw.Draw(img)
    font = _font(round(cv.mm(float(rng.uniform(130, 230)))))
    walls = {w.id: w for w in m.walls}
    for o in m.openings:
        w = walls[o.wall_id]
        ux, uy, _ = _unit(w)
        cx = w.start.x + ux * (o.offset + o.width / 2)
        cy = w.start.y + uy * (o.offset + o.width / 2)
        text = f"H= {int(rng.integers(60, 280)) * 10} мм"
        if rng.random() < st.opening_text:
            px, py = cv.px(cx, cy)
            _text(img, (px, py + cv.mm(80)), text, font, st.line_ink // 2, abs(uy) > abs(ux))
        if rng.random() < st.callouts:
            side = 1 if rng.random() < 0.5 else -1
            ax, ay = cv.px(cx - uy * 900 * side, cy + ux * 900 * side)
            bx, by = cv.px(cx, cy)
            d.line((bx, by, ax, ay), fill=st.line_ink, width=SS)
            r = cv.mm(35)
            d.ellipse((bx - r, by - r, bx + r, by + r), fill=st.line_ink // 2)
            tw, th = d.textlength(text, font=font) + 6 * SS, font.size * 1.3
            for k in range(int(rng.integers(1, 3))):
                y = ay + k * th
                d.rectangle((ax, y, ax + tw, y + th), fill=255, outline=st.line_ink, width=SS)
                d.text((ax + 3 * SS, y + th / 2), text, fill=0, font=font, anchor="lm")


LEGEND = (
    "Монолит",
    "Существующие стены",
    "Перегородки из блоков",
    "Радиатор отопления",
    "Вентиляционная шахта",
    "Канализация, ХВС и ГВС",
    "Электрощит",
    "Демонтируемые перегородки",
    "Мокрые зоны",
)


def _grid(img: Image.Image, cv: _Canvas, x: float, y: float, cols, rows: int, rh: float, ink: int):
    """Сетка таблицы в мм от точки (x, y), ширины столбцов `cols`."""
    d = ImageDraw.Draw(img)
    w = sum(cols)
    for i in range(rows + 1):
        _seg(d, cv, (x, y + i * rh), (x + w, y + i * rh), ink)
    for c in (0, *itertools.accumulate(cols)):
        _seg(d, cv, (x + c, y), (x + c, y + rows * rh), ink)


def _legend(img: Image.Image, cv: _Canvas, x: float, y: float, w: float, st: Style, rng) -> float:
    """Легенда с образцами: те же стили стен, но в метке фон. Возвращает высоту, мм."""
    d = ImageDraw.Draw(img)
    rh, sw = float(rng.uniform(350, 650)), float(rng.uniform(700, 1500))
    rows = int(rng.integers(3, len(LEGEND) + 1))
    font = _font(round(cv.mm(float(rng.uniform(140, 240)))))
    if rng.random() < 0.6:
        _grid(img, cv, x, y, (sw, w - sw), rows, rh, st.line_ink // 2)
    pad = float(rng.uniform(0, 0.25))
    for i, name in enumerate(rng.permutation(LEGEND)[:rows]):
        y0 = y + i * rh
        cell = box(x + sw * pad, y0 + rh * pad, x + sw * (1 - pad), y0 + rh * (1 - pad))
        if i < 5:
            kind = st.walls if i == 0 else str(rng.choice(WALL_STYLES))
            _walls(
                img,
                cv,
                [cell],
                kind,
                st if i == 0 else replace(st, wall_ink=int(rng.integers(0, 226))),
            )
        elif i == 5:
            _shaft_marks(img, cv, [cell], st)
        else:
            cx, cy = cv.px(x + sw / 2, y0 + rh / 2)
            r = cv.mm(rh * 0.3)
            d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=int(rng.integers(0, 256)), outline=0)
        d.text(cv.px(x + sw + 120, y0 + rh / 2), str(name), fill=0, font=font, anchor="lm")
    return rows * rh


def _axo(
    img: Image.Image, cv: _Canvas, m: ApartmentModel, x: float, y: float, w: float, rng
) -> float:
    """Аксонометрия квартиры серыми гранями: на стены похожа, в метке фон (raster-02)."""
    d = ImageDraw.Draw(img)
    pts = [p for wl in m.walls for p in (wl.start, wl.end)]
    x0, y0 = min(p.x for p in pts), min(p.y for p in pts)
    dx, dy = max(p.x for p in pts) - x0, max(p.y for p in pts) - y0
    k = w / ((dx + dy) * 0.87)
    tones = [int(rng.integers(120, 235)) for _ in range(3)]
    high = 2700.0

    def iso(px: float, py: float, z: float) -> tuple[float, float]:
        u, v = px - x0, py - y0
        return cv.px(x + (u - v + dy) * 0.87 * k, y + ((u + v) * 0.5 + high - z) * k)

    for wl in sorted(m.walls, key=lambda q: q.start.x + q.end.x + q.start.y + q.end.y):
        ux, uy, _ = _unit(wl)
        h = wl.thickness / 2
        c = [
            (p.x + s * -uy * h, p.y + s * ux * h)
            for p, s in ((wl.start, 1), (wl.end, 1), (wl.end, -1), (wl.start, -1))
        ]
        for i in range(4):
            a, b = c[i], c[(i + 1) % 4]
            face = [iso(*a, 0), iso(*b, 0), iso(*b, high), iso(*a, high)]
            d.polygon(face, fill=tones[i % 2], outline=tones[i % 2] - 40)
        d.polygon([iso(*q, high) for q in c], fill=tones[2], outline=tones[2] - 40)
    return ((dx + dy) * 0.5 + high) * k


def _sheet(img: Image.Image, cv: _Canvas, m: ApartmentModel, st: Style, rng) -> None:
    """Рамка листа и колонка справа от плана: экспликация, легенда, аксонометрия, штамп."""
    d = ImageDraw.Draw(img)
    x0, y0, x1, y1 = cv.x0, cv.y0, cv.x0 + cv.w_mm, cv.y0 + cv.h_mm
    pad = float(rng.uniform(100, 500))
    ink = int(rng.integers(0, 150))
    px = float(rng.uniform(1.0, 3.5))
    frame = [(x0 + pad, y0 + pad), (x1 - pad, y0 + pad), (x1 - pad, y1 - pad), (x0 + pad, y1 - pad)]
    for i in range(4):
        a, b = frame[i], frame[(i + 1) % 4]
        if rng.random() < 0.15:  # рамка обрывается: штамп закрыт при обезличивании
            b = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
        _seg(d, cv, a, b, ink, px)
    cx = x1 - cv.extra_mm + 300
    cw = x1 - pad - 200 - cx
    if rng.random() < 0.4:
        _seg(d, cv, (cx - 200, y0 + pad), (cx - 200, y1 - pad), ink)
    font = _font(round(cv.mm(float(rng.uniform(140, 260)))))
    bottom = y1 - pad - 200
    y = y0 + pad + float(rng.uniform(200, 900))
    for kind in rng.permutation(("rooms", "legend", "axo", "notes")):
        if rng.random() < 0.25 or y > bottom - 1500:
            continue
        d.text(cv.px(cx, y), "Экспликация помещений", fill=ink, font=font, anchor="lm")
        y += 350
        w = cw * float(rng.uniform(0.6, 1))
        if kind == "rooms":
            rh, rows = float(rng.uniform(300, 600)), int(rng.integers(3, 9))
            rows = min(rows, max(1, int((bottom - y) / rh)))
            _grid(img, cv, cx, y, (w * 0.15, w * 0.6, w * 0.25), rows, rh, st.line_ink // 2)
            for i in range(rows):
                ty = y + (i + 0.5) * rh
                for tx, text in ((0.03, f"{i + 1}"), (0.18, "Помещение"), (0.8, f"{4.5 + i:.1f}")):
                    d.text(cv.px(cx + w * tx, ty), text, fill=ink, font=font, anchor="lm")
            y += rows * rh
        elif kind == "legend":
            y += _legend(img, cv, cx, y, w, st, rng)
        elif kind == "axo":
            y += _axo(img, cv, m, cx, y, w * 0.8, rng)
        else:
            for line in NOTES[: int(rng.integers(3, len(NOTES) + 1))]:
                d.text(cv.px(cx, y), line, fill=ink, font=font, anchor="lm")
                y += 320
        y += float(rng.uniform(300, 1200))
    if cv.bottom_mm > 2500:  # под планом: легенда или штамп
        bx, by = x0 + pad, y1 - pad - cv.bottom_mm * 0.7
        if rng.random() < 0.5:
            _legend(img, cv, bx, by, 4500, st, rng)
        else:
            rows = int(rng.integers(2, 5))
            _grid(img, cv, bx, by, (1500, 3500, 2000), rows, cv.bottom_mm * 0.7 / rows, ink)
            d.text(cv.px(bx + 1600, by + 300), "Обмерный план", fill=ink, font=font, anchor="lm")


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


def _label(cv: _Canvas, body, openings: dict[int, list[Polygon]]) -> Image.Image:
    """Метка в SS и уменьшение BOX, как у картинки: класс пикселя по большинству площади.
    Сразу в целевом размере PIL заливает пиксель по целой координате, и метка уезжает на
    полпикселя вправо и вниз (ревью задачи 2)."""
    big = Image.new("L", (cv.w * SS, cv.h * SS), BG)
    ld = ImageDraw.Draw(big)
    for cls, shapes in ((WALL, _polys(body)), *openings.items()):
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
    body, holes = wall_shapes(m, st)
    fixed = [_fixed_poly(f) for f in m.fixed if f.type in ("vent_shaft", "column", "riser_sewer")]
    big = Image.new("L", (cv.w * SS, cv.h * SS), 255)
    drawn = body.difference(_quarters(m, st)) if st.quarter_mm else body
    if st.floor_hatch:
        _floor_hatch(big, cv, m, body, st, rng)
    if st.part_walls:  # перегородки своим стилем, монолит своим
        outer = m.model_copy(update={"walls": [w for w in m.walls if w.kind == "exterior"]})
        mono = wall_body(outer)
        ink = {"fill": 20, "pale": 200, "hatch": 150}.get(st.part_walls, 130)
        _walls(big, cv, _polys(drawn.difference(mono)), st.part_walls, replace(st, wall_ink=ink))
        _walls(big, cv, _polys(drawn.intersection(mono)), st.walls, st)
    else:
        _walls(big, cv, _polys(drawn), st.walls, st)
    if st.seams:
        _seams(big, cv, m, drawn, st)
    if st.fence_thin:
        fence = _fence(m).difference(_polys_union([p for ps in holes.values() for p in ps]))
        _fill(big, cv, _polys(fence), 255)
        _outline(big, cv, _polys(fence), min(st.line_ink, 150), 1.0)
    if fixed and st.shaft_mark:
        _shaft_marks(big, cv, fixed, st)
    elif fixed:
        _walls(big, cv, fixed, st.fixed_style, replace(st, hatch_deg=-st.hatch_deg))
    if st.finish_mm and st.walls != "fill":  # на чёрной заливке линии отделки не видно
        _finish_line(big, cv, body, st)
    _openings(big, cv, m, st, rng)
    _dims(big, cv, m, st, rng)
    _inner_dims(big, cv, m, st, rng)
    _labels(big, cv, m, st, rng)
    _notes(big, cv, m, st, rng)
    _opening_notes(big, cv, m, st, rng)
    if st.sheet:
        _sheet(big, cv, m, st, rng)
    img = big.resize((cv.w, cv.h), Image.Resampling.BOX)
    label = _label(cv, body, holes)
    if st.degrade:
        img, label = _degrade(img, label, st, rng)
    return img, np.asarray(label, dtype=np.uint8).copy()


def render_sample(seed: int) -> tuple[Image.Image, np.ndarray]:
    """Образец для обучения по зерну: планировка, стиль и помехи от него же."""
    rng = np.random.default_rng((seed, 1))
    return render(random_plan(seed), random_style(rng), rng)
