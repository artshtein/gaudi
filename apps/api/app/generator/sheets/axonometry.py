"""Лист 32: аксонометрия квартиры (план docs/plans/2026-12-16-viewer3d-2.md, задача 3).

Два вида изометрией той же 3D-сцены, что в браузере (`app/scene`): со стороны входа и с
противоположной. Стены, перегородки и оборудование срезаны на 1,5 м, мебель в полную высоту.
Масштаб общий для обоих видов, подобран под поле, на листе «без масштаба». Цвета как в
3D-просмотре (`apps/web/components/viewer3d/palette.ts`), тон грани по её направлению."""

import re

import pymupdf

from app.generator.context import Context
from app.generator.drawing.sheet import SheetMeta, new_sheet
from app.generator.drawing.style import PT_PER_MM
from app.generator.drawing.text import fit_text
from app.scene.axo import Corner, Face, axo
from app.scene.build import build_scene
from app.scene.model import Scene

TITLE = "Аксонометрия квартиры"
MM = PT_PER_MM
WALL_CUT_MM = 1500
GAP_MM = 12  # между видами по высоте
VIEW_W = 0.6  # доля ширины поля под вид
CAPTION_MM = 10  # подпись под видом
PAD_MM = 6  # отступ видов от рамки поля
NOTE = (
    "Стены, перегородки и оборудование показаны срезанными на высоте 1,5 м, мебель "
    "в полную высоту. Изображение без масштаба, размеры по планам листов 3-7."
)
CAPTIONS = ("Вид со стороны входа", "Вид с противоположной стороны")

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
LEGEND = [
    (WALL, "Стены и перегородки"),
    ("#b8a48a", "Мебель"),
    (KITCHEN_UPPER, "Верхние шкафы кухни"),
    (FIXED, "Стояки, щиты, радиаторы"),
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
    """Цвет грани до тона, как `boxColor` веб-просмотра."""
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


def entrance_corner(scene: Scene) -> Corner:
    """Угол зрителя со стороны входа: по направлению от центра габарита к камере «от входа».
    Без входа камера стоит в центре, тогда юго-восток."""
    cam = next((c for c in scene.cameras if c.name == "entrance"), None)
    b = scene.bounds
    if cam is None:
        return "se"
    dx = cam.pos.x - (b.x0 + b.x1) / 2
    dz = cam.pos.z - (b.z0 + b.z1) / 2
    if abs(dx) < 1 and abs(dz) < 1:
        return "se"
    ns = "n" if dz < 0 else "s"
    ew = "w" if dx < 0 else "e"
    return f"{ns}{ew}"  # type: ignore[return-value]


def opposite(c: Corner) -> Corner:
    flip = {"n": "s", "s": "n", "e": "w", "w": "e"}
    return f"{flip[c[0]]}{flip[c[1]]}"  # type: ignore[return-value]


def _extent(faces: list[Face]) -> tuple[float, float, float, float]:
    xs = [x for f in faces for x, _ in f.points]
    ys = [y for f in faces for _, y in f.points]
    return min(xs), min(ys), max(xs), max(ys)


def _draw(page: pymupdf.Page, faces: list[Face], box: pymupdf.Rect, k: float) -> None:
    """Грани в порядке axo по центру прямоугольника box, y бумаги вверх. Верх стен без
    обводки: в узлах стены стыкуются, и линия торца легла бы поверх верха соседки."""
    x0, y0, x1, y1 = _extent(faces)
    ox = box.x0 + (box.width - (x1 - x0) * k) / 2
    oy = box.y1 - (box.height - (y1 - y0) * k) / 2
    shape = page.new_shape()
    for f in faces:
        pts = [pymupdf.Point(ox + (x - x0) * k, oy - (y - y0) * k) for x, y in f.points]
        fill = _rgb(face_color(f), f.shade)
        seamless = f.kind in ("wall", "partition", "floor") and f.shade == 1.0
        shape.draw_polyline([*pts, pts[0]])
        shape.finish(
            color=fill if seamless else _rgb(face_color(f), f.shade * 0.72),
            fill=fill,
            width=0.12 * MM,
            closePath=True,
            lineJoin=1,
        )
    shape.commit()


def render(doc: pymupdf.Document, ctx: Context, meta: SheetMeta) -> list[str]:
    page, lay = new_sheet(doc, meta)
    f = lay.field
    scene = build_scene(ctx.model, ctx.design)
    soft: list[str] = []
    first = entrance_corner(scene)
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
        for v, caption, box in zip(views, CAPTIONS, regions, strict=True):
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
