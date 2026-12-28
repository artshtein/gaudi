"""Лист 32: аксонометрия квартиры (план docs/plans/2026-12-16-viewer3d-2.md, задача 3).

Два вида изометрией той же 3D-сцены, что в браузере (`app/scene`): со стороны входа и с
противоположной. Стены, перегородки и оборудование срезаны на 1,5 м, мебель в полную высоту.
Масштаб общий для обоих видов, подобран под поле, на листе «без масштаба». Цвета как в
3D-просмотре (`apps/web/components/viewer3d/palette.ts`), тон грани по её направлению."""

import math
import re

import pymupdf
from shapely import STRtree
from shapely.geometry import LineString

from app.domain.apartment.model import ApartmentModel
from app.generator.context import Context
from app.generator.drawing.sheet import SheetMeta, new_sheet
from app.generator.drawing.style import PT_PER_MM
from app.generator.drawing.text import fit_text
from app.scene.axo import Corner, Face, axo
from app.scene.build import build_scene, entrance
from app.scene.model import Scene

TITLE = "Аксонометрия квартиры"
MM = PT_PER_MM
WALL_CUT_MM = 1500
GAP_MM = 12  # между видами по высоте
VIEW_W = 0.68  # доля ширины поля под вид
CAPTION_MM = 10  # подпись под видом
PAD_MM = 6  # отступ видов от рамки поля
SEAM_MM = 1.0  # общее ребро граней стен, мм модели
WALL_KINDS = ("wall", "partition")
NOTE = (
    "Стены, перегородки и оборудование показаны срезанными на высоте 1,5 м, мебель "
    "в полную высоту. Изображение без масштаба, размеры по планам листов 3-7."
)
CAPTIONS = ("Вид со стороны входа", "Вид с противоположной стороны")
NEUTRAL = ("Вид с юго-востока", "Вид с северо-запада")

WALL = "#e7e3dd"
PARTITION = "#d9d3ca"
FIXED = "#7d8a96"
RISER = "#5f6b78"
KITCHEN_UPPER = "#b9bfb9"
WET = ("bathroom", "toilet", "bathroom_combined", "laundry")
OUTDOOR = ("balcony", "loggia")
GROUPS: list[tuple[str, str]] = [
    (r"bed|sofa|armchair|pouf", "#9aa7b8"),
    (r"wardrobe|shelf|rack|cabinet|dresser|chest|closet|storage", "#b8a48a"),
    (r"kitchen|fridge|stove|oven|dishwasher|sink|hood", "#a3aaa4"),
    (r"bath|shower|toilet|wc|washer|basin|boiler", "#e9edf0"),
    (r"table|desk|chair|stool", "#a88f74"),
]
FINISH_SWATCH = "#c9b7a6"  # образец в легенде: цвета отделки свои у каждой стены
LEGEND = [
    (WALL, "Стены и перегородки"),
    ("#b8a48a", "Мебель"),
    (KITCHEN_UPPER, "Верхние шкафы кухни"),
    (FIXED, "Стояки, щиты, радиаторы"),
    (FINISH_SWATCH, "Отделка стен по ведомости листа 21"),
]


def floor_color(room_type: str) -> str:
    if room_type in WET:
        return "#cfd8dc"
    if room_type in OUTDOOR:
        return "#d7d2c8"
    if room_type in ("kitchen", "kitchen_living"):
        return "#d8c9b4"
    if room_type in ("hallway", "corridor"):
        return "#cbbfae"
    return "#c9ab88"


def face_color(f: Face) -> str:
    """Цвет грани до тона, как `boxColor` веб-просмотра: цвет из проекта главнее."""
    if f.color:
        return f.color
    if f.kind == "finish":
        return WALL
    if f.kind == "floor":
        return floor_color(f.ref)
    if f.kind == "wall":
        return WALL
    if f.kind == "partition":
        return PARTITION
    if f.kind == "fixed":
        return RISER if re.search(r"riser|gas_pipe", f.ref) else FIXED
    if f.kind == "kitchen_upper":
        return KITCHEN_UPPER
    return next((c for pat, c in GROUPS if re.search(pat, f.ref)), "#b5aea4")


def _rgb(hex_: str, k: float = 1.0) -> tuple[float, float, float]:
    h = hex_.lstrip("#")
    r, g, b = (int(h[i : i + 2], 16) / 255 for i in (0, 2, 4))
    return min(1.0, r * k), min(1.0, g * k), min(1.0, b * k)


def views_for(model: ApartmentModel, scene: Scene) -> tuple[Corner, tuple[str, str]]:
    """Угол первого вида и подписи. Зритель снаружи у входной двери (`scene.build.entrance`):
    по нормали двери наружу, по второй оси по стороне двери от центра габарита. Без найденной
    двери юго-восток и нейтральные подписи по сторонам света (ревью: камера «от входа» без
    двери стоит в большом помещении, и подпись «со стороны входа» врала бы)."""
    door = entrance(model)
    if door is None:
        return "se", NEUTRAL
    (cx, cy), (nx, ny), _ = door
    b = scene.bounds
    ox = -nx if abs(nx) > 0.5 else cx - (b.x0 + b.x1) / 2
    oy = -ny if abs(ny) > 0.5 else cy - (b.z0 + b.z1) / 2
    corner = ("s" if oy > 0 else "n") + ("e" if ox > 0 else "w")
    return corner, CAPTIONS  # type: ignore[return-value]


def opposite(c: Corner) -> Corner:
    flip = {"n": "s", "s": "n", "e": "w", "w": "e"}
    return f"{flip[c[0]]}{flip[c[1]]}"  # type: ignore[return-value]


def _extent(faces: list[Face]) -> tuple[float, float, float, float]:
    xs = [x for f in faces for x, _ in f.points]
    ys = [y for f in faces for _, y in f.points]
    return min(xs), min(ys), max(xs), max(ys)


Seg = tuple[tuple[float, float], tuple[float, float]]


def _edges(f: Face) -> list[Seg]:
    n = len(f.points)
    return [(f.points[i], f.points[(i + 1) % n]) for i in range(n)]


def _wall_strokes(faces: list[Face]) -> list[list[Seg]]:
    """Рёбра боковых граней стен и перегородок без общих с другой такой гранью того же тона:
    соосные стены в Т-узле и узел угла продолжают грань соседки, и общее ребро на листе
    читалось бы швом (ревью). Общее значит лежит на той же прямой (оба конца ближе SEAM_MM)
    и перекрывается по длине; остаток ребра считается интервалами на его прямой. Вершины
    точно не совпадают: `axo` режет рёбра. Соседей ищет STRtree, без перебора всех пар."""
    idx = [i for i, f in enumerate(faces) if f.kind in WALL_KINDS and f.shade < 1]
    edges = [(i, e) for i in idx for e in _edges(faces[i])]
    tree = STRtree([LineString(e) for _, e in edges])
    out: list[list[Seg]] = [[] for _ in faces]
    for i, (a, b) in edges:
        length = math.dist(a, b)
        if length < SEAM_MM:
            continue
        ux, uy = (b[0] - a[0]) / length, (b[1] - a[1]) / length
        cover: list[tuple[float, float]] = []
        for k in tree.query(LineString((a, b)).buffer(SEAM_MM)):
            j, (p, q) = edges[int(k)]
            if j == i or faces[j].shade != faces[i].shade:
                continue
            off = [abs((c[0] - a[0]) * uy - (c[1] - a[1]) * ux) for c in (p, q)]
            if max(off) > SEAM_MM:
                continue
            tp = (p[0] - a[0]) * ux + (p[1] - a[1]) * uy
            tq = (q[0] - a[0]) * ux + (q[1] - a[1]) * uy
            cover.append((min(tp, tq) - SEAM_MM, max(tp, tq) + SEAM_MM))
        t = 0.0
        for c0_, c1 in [*sorted(cover), (length, length)]:
            c0 = min(c0_, length)
            if c0 - t > SEAM_MM:
                out[i].append(((a[0] + ux * t, a[1] + uy * t), (a[0] + ux * c0, a[1] + uy * c0)))
            t = max(t, c1)
            if t >= length:
                break
    return out


def _draw(page: pymupdf.Page, faces: list[Face], box: pymupdf.Rect, k: float) -> None:
    """Грани в порядке axo по центру прямоугольника box, y бумаги вверх. Верх стен и пол без
    обводки, у боковых граней стен рёбра без общих с соседкой (`_wall_strokes`): в узлах
    стены стыкуются, и линия стыка легла бы швом. Рёбра грани рисуются сразу за ней, чтобы
    ближние грани их закрывали."""
    x0, y0, x1, y1 = _extent(faces)
    ox = box.x0 + (box.width - (x1 - x0) * k) / 2
    oy = box.y1 - (box.height - (y1 - y0) * k) / 2

    def pt(p: tuple[float, float]) -> pymupdf.Point:
        return pymupdf.Point(ox + (p[0] - x0) * k, oy - (p[1] - y0) * k)

    strokes = _wall_strokes(faces)
    shape = page.new_shape()
    for f, segs in zip(faces, strokes, strict=True):
        pts = [pt(p) for p in f.points]
        fill = _rgb(face_color(f), f.shade)
        line = _rgb(face_color(f), f.shade * 0.72)
        own = f.kind in WALL_KINDS or f.kind in ("floor", "finish")  # полосы панели без швов
        shape.draw_polyline([*pts, pts[0]])
        shape.finish(
            color=fill if own else line,
            fill=fill,
            width=0.12 * MM,
            closePath=True,
            lineJoin=1,
        )
        for a, b in segs:
            shape.draw_line(pt(a), pt(b))
        if segs:
            # closePath по умолчанию True замкнул бы отдельные рёбра диагональю
            shape.finish(color=line, width=0.12 * MM, lineCap=1, closePath=False)
    shape.commit()


def render(doc: pymupdf.Document, ctx: Context, meta: SheetMeta) -> list[str]:
    page, lay = new_sheet(doc, meta)
    f = lay.field
    scene = build_scene(ctx.model, ctx.design)
    soft: list[str] = []
    first, captions = views_for(ctx.model, scene)
    views = [axo(scene, c, WALL_CUT_MM) for c in (first, opposite(first))]
    pad = PAD_MM * MM
    cap = CAPTION_MM * MM
    # виды по диагонали: первый слева сверху, второй справа снизу, каждый на VIEW_W ширины
    # поля и на половину высоты; так они крупнее, чем рядом в две колонки
    reg_w = (f.width - 2 * pad) * VIEW_W
    reg_h = (f.height - 2 * pad - 2 * cap - GAP_MM * MM) / 2
    if not scene.boxes or not all(views):
        soft.append("Лист 32: в модели нет стен, виды не построены")
    else:
        ext = [_extent(v) for v in views]
        k = min(
            min(reg_w / max(e[2] - e[0], 1), reg_h / max(e[3] - e[1], 1)) for e in ext
        )  # мм бумаги чертежа в пунктах листа
        regions = [
            pymupdf.Rect(f.x0 + pad, f.y0 + pad, f.x0 + pad + reg_w, f.y0 + pad + reg_h),
            pymupdf.Rect(
                f.x1 - pad - reg_w, f.y1 - pad - cap - reg_h, f.x1 - pad, f.y1 - pad - cap
            ),
        ]
        for v, caption, box in zip(views, captions, regions, strict=True):
            _draw(page, v, box, k)
            fit_text(
                page,
                pymupdf.Rect(box.x0, box.y1 + 2 * MM, box.x1, box.y1 + cap),
                caption,
                10,
                bold=True,
                align=pymupdf.TEXT_ALIGN_CENTER,
            )
    side = lay.side
    y = side.y0 + 2 * MM
    fit_text(
        page, pymupdf.Rect(side.x0, y, side.x1, y + 8 * MM), "Условные обозначения", 10, bold=True
    )
    y += 10 * MM
    for color, label in LEGEND:
        sw = pymupdf.Rect(side.x0 + 2 * MM, y, side.x0 + 8 * MM, y + 5 * MM)
        page.draw_rect(sw, color=_rgb(color, 0.72), fill=_rgb(color), width=0.12 * MM)
        fit_text(page, pymupdf.Rect(sw.x1 + 2 * MM, y, side.x1, y + 5 * MM), label, 8)
        y += 7 * MM
    y += 4 * MM
    fit_text(page, pymupdf.Rect(side.x0, y, side.x1, y + 8 * MM), "Примечание", 10, bold=True)
    fit_text(page, pymupdf.Rect(side.x0, y + 9 * MM, side.x1, y + 50 * MM), NOTE, 8)
    return soft
