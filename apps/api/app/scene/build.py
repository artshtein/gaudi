"""ApartmentModel и DesignModel в 3D-сцену (план docs/plans/2026-12-16-viewer3d.md).

Стена режется проёмами на коробки: сплошные куски между проёмами, над проёмом перемычка до
верха, под окном подоконная часть. Проёмы внахлёст (ошибка распознавания) сливаются.
Мебель ставится по габариту `generator.checks.footprint` с поворотом предмета. Оборудование
(`apartment.fixed`) коробками с высотой по типу, над модулями кухни ниже столешницы верхние
шкафы у стены за спинкой модуля (план docs/plans/2026-12-16-viewer3d-2.md)."""

import math
from typing import Any, Literal

from shapely.geometry import LineString, Polygon
from shapely.geometry import Point as SPoint
from shapely.ops import unary_union

from app.domain.apartment.model import ApartmentModel, Fixed, Opening
from app.generator.checks import footprint, local
from app.generator.design import DesignModel, Furniture
from app.generator.finish import COUNTER_MAX_H
from app.generator.geom import Rect
from app.generator.rules import rule
from app.scene.model import Bounds, Box, Camera, FloorPoly, Point3, Scene

EYE_MM = 1600  # высота глаз для камеры от входа
LOOK_MM = 1200  # высота точки, куда смотрит камера от входа
STEP_IN_MM = 600  # камера от входа отступает внутрь прихожей
PROBE_MM = 300  # за гранью стены ищем помещение по обе стороны двери
TOP_K = 1.2  # высота камеры сверху от большего размера квартиры
TOP_MIN_MM = 3000  # не ниже: пустая сцена не даёт камеру в точке цели
HALLS = ("hallway", "corridor")
NODE_COS = math.sin(math.radians(1))  # узел только у стен под 90° ± 1°
UPPER_D_MM = 350  # глубина верхних шкафов кухни
BACKSPLASH_MM = int(rule("finish", "walls.backsplash_h"))
# высота оборудования по типу: (низ, высота); None: от пола до потолка
FULL_HEIGHT = ("riser_sewer", "riser_water", "vent_shaft", "column", "gas_pipe")
FIXED_SPAN: dict[str, tuple[int, int]] = {
    "electric_panel": (1500, 400),
    "lowvoltage_panel": (1500, 400),
    "radiator": (150, 500),
    "convector": (150, 500),
}
OTHER_SPAN = (1200, 300)  # прочее (счётчик, вентотверстие, вывод кондиционера): верх на 1500


def _yaw(dx: float, dy: float) -> int:
    return round(math.degrees(math.atan2(dy, dx)) * 100) % 36000


def _along(
    a: tuple[int, int], u: tuple[float, float], t0: float, t1: float
) -> tuple[int, int, int]:
    """Центр и длина куска [t0, t1] оси стены."""
    m = (t0 + t1) / 2
    return round(a[0] + u[0] * m), round(a[1] + u[1] * m), round(t1 - t0)


def _merge(spans: list[tuple[float, float, int, int]]) -> list[tuple[float, float, int, int]]:
    """Проёмы внахлёст сливаются: (t0, t1, низ, верх) с самым низким низом и высоким верхом."""
    out: list[tuple[float, float, int, int]] = []
    for s in sorted(spans):
        if out and s[0] < out[-1][1]:
            p = out[-1]
            out[-1] = (p[0], max(p[1], s[1]), min(p[2], s[2]), max(p[3], s[3]))
        else:
            out.append(s)
    return out


def _wall_boxes(
    ref: str,
    a: tuple[int, int],
    b: tuple[int, int],
    t: int,
    h: int,
    openings: list[Opening],
    kind: Literal["wall", "partition"] = "wall",
) -> list[Box]:
    length = math.dist(a, b)
    if length < 1:
        return []
    u = ((b[0] - a[0]) / length, (b[1] - a[1]) / length)
    yaw = _yaw(b[0] - a[0], b[1] - a[1])
    spans = _merge(
        [
            (
                max(0.0, float(o.offset)),
                min(length, float(o.offset + o.width)),
                min(h, o.sill_height) if o.type == "window" else 0,
                min(h, o.sill_height + o.height if o.type == "window" else o.height),
            )
            for o in openings
        ]
    )
    spans = [s for s in spans if s[1] - s[0] >= 1]
    out: list[Box] = []

    def add(t0: float, t1: float, y0: int, y1: int) -> None:
        x, z, w = _along(a, u, t0, t1)
        if w >= 1 and y1 - y0 >= 1:
            out.append(Box(kind=kind, ref=ref, x=x, z=z, y0=y0, w=w, d=t, h=y1 - y0, yaw=yaw))

    cur = 0.0
    for t0, t1, lo, hi in spans:
        add(cur, t0, 0, h)
        add(t0, t1, 0, lo)
        add(t0, t1, hi, h)
        cur = max(cur, t1)
    add(cur, length, 0, h)
    return out


def _corner_nodes(apt: ApartmentModel, ceiling: int) -> list[Box]:
    """Коробки стен идут от оси до оси, и снаружи угла двух перпендикулярных стен остаётся
    пустой квадрат t_B/2 вдоль A на t_A/2 вдоль B. В узле, где сходятся концы таких стен,
    ставим коробку ровно на этот квадрат, на высоту большей стены: грани узла продолжают
    грани стен встык, без нахлёста, и на листе 32 нет шва посреди грани (ревью). Свободные
    торцы, продолжение по прямой, Т-узел и перекрёсток (в точке больше двух концов или
    торец на середине стены) узла не дают: там пустоты нет, а лишний узел внутри сквозной
    стены лёг бы швом посреди её грани. Косые
    углы не закрываем (граница D-072)."""
    ends: dict[tuple[int, int], list[int]] = {}
    for i, w in enumerate(apt.walls):
        if (w.start.x, w.start.y) != (w.end.x, w.end.y):
            ends.setdefault((w.start.x, w.start.y), []).append(i)
            ends.setdefault((w.end.x, w.end.y), []).append(i)

    def away(i: int, at: tuple[int, int]) -> tuple[float, float]:
        """Единичное направление стены от узла."""
        w = apt.walls[i]
        far = (w.end.x, w.end.y) if (w.start.x, w.start.y) == at else (w.start.x, w.start.y)
        dx, dy = far[0] - at[0], far[1] - at[1]
        n = math.hypot(dx, dy)
        return dx / n, dy / n

    out: list[Box] = []
    seen: set[tuple[int, int]] = set()
    for (x, y), ids in ends.items():
        if len(ids) != 2:
            continue  # Т-узел или перекрёсток из концов: пустоты нет, узел лёг бы швом
        for k, i in enumerate(ids):
            for j in ids[k + 1 :]:
                ua, ub = away(i, (x, y)), away(j, (x, y))
                if abs(ua[0] * ub[0] + ua[1] * ub[1]) > NODE_COS:
                    continue
                a, b = apt.walls[i], apt.walls[j]
                cx = x - ua[0] * b.thickness / 4 - ub[0] * a.thickness / 4
                cy = y - ua[1] * b.thickness / 4 - ub[1] * a.thickness / 4
                key = (round(cx), round(cy))
                if key in seen:
                    continue
                seen.add(key)
                out.append(
                    Box(
                        kind="wall",
                        ref=f"node-{a.id}-{b.id}",
                        x=round(cx),
                        z=round(cy),
                        w=max(1, round(b.thickness / 2)),
                        d=max(1, round(a.thickness / 2)),
                        h=max(a.height or ceiling, b.height or ceiling),
                        yaw=_yaw(*ua),
                    )
                )
    return out


def _fixed_box(f: Fixed, ceiling: int) -> Box | None:
    y0, h = (0, ceiling) if f.type in FULL_HEIGHT else FIXED_SPAN.get(f.type, OTHER_SPAN)
    h = min(h, ceiling - y0)
    if h < 1:
        return None
    return Box(
        kind="fixed",
        ref=f.type,
        x=f.position.x,
        z=f.position.y,
        y0=y0,
        w=f.size.w,
        d=f.size.d,
        h=h,
        yaw=f.rotation % 360 * 100,
    )


def _corner_end(f: Furniture, room: Polygon | None) -> int:
    """Отступ вдоль модуля, с которого начинается полоса второй стены углового модуля: тот
    конец, которым габарит касается стены помещения (без помещения дальний конец). Мерим от
    угла торца у фасада: у стены до контура по осям полтолщины стены, у открытого конца
    глубина модуля плюс полтолщины стены за спинкой, ничьих нет при любых толщинах (ревью)."""
    far = f.size.w - UPPER_D_MM
    if room is None:
        return far
    ring = room.exterior

    def gap(t: int) -> float:
        r = local(f, t, f.size.d - 1, 1, 1)
        return float(ring.distance(SPoint((r.x0 + r.x1) / 2, (r.y0 + r.y1) / 2)))

    return 0 if gap(0) < gap(f.size.w - 1) else far


def _upper_boxes(apt: ApartmentModel, design: DesignModel, ceiling: int) -> list[Box]:
    """Верхние шкафы над модулями кухни ниже столешницы, как на развёртке: той же длины,
    у стены за спинкой модуля, низ на столешнице плюс фартук, верх не выше потолка. Над
    угловым модулем ещё шкаф вдоль второй стены (развёртка даёт углу участок на обеих)."""
    k = design.kitchen
    if k is None:
        return []
    y0 = k.counter_h + BACKSPLASH_MM
    h = min(k.upper_h, ceiling - y0)
    if h < 1:
        return []
    rooms = {r.id: Polygon([(p.x, p.y) for p in r.polygon]) for r in apt.rooms}
    out = []

    def add(r: Rect, w: int, rotation: int, ref: str) -> None:
        out.append(
            Box(
                kind="kitchen_upper",
                ref=ref,
                x=(r.x0 + r.x1) // 2,
                z=(r.y0 + r.y1) // 2,
                y0=y0,
                w=w,
                d=UPPER_D_MM,
                h=h,
                yaw=rotation % 360 * 100,
            )
        )

    for f in design.furniture:
        if not f.type.startswith("kitchen_") or f.size.h > COUNTER_MAX_H:
            continue
        add(local(f, 0, 0, f.size.w, UPPER_D_MM), f.size.w, f.rotation, f.type)
        side = f.size.d - UPPER_D_MM
        if f.type == "kitchen_corner" and side >= 1:
            t = _corner_end(f, rooms.get(f.room_id))
            add(local(f, t, UPPER_D_MM, UPPER_D_MM, side), side, f.rotation + 90, f.type)
    return out


def _bounds(apt: ApartmentModel) -> Bounds:
    rects = [
        LineString([(w.start.x, w.start.y), (w.end.x, w.end.y)]).buffer(
            w.thickness / 2, cap_style="flat"
        )
        for w in apt.walls
        if (w.start.x, w.start.y) != (w.end.x, w.end.y)
    ] + [Polygon([(p.x, p.y) for p in r.polygon]) for r in apt.rooms]
    if not rects:
        return Bounds(x0=0, z0=0, x1=0, z1=0)
    x0, z0, x1, z1 = unary_union(rects).bounds
    return Bounds(x0=round(x0), z0=round(z0), x1=round(x1), z1=round(z1))


def entrance(apt: ApartmentModel) -> tuple[tuple[float, float], tuple[float, float], int] | None:
    """Входная дверь: `door`, по одну сторону помещение, по другую точка вне контура квартиры
    (помещения и стены). Балконную дверь не берём: балкона часто нет в модели (D-063).
    Сначала дверь из прихожей или коридора, иначе единственная такая дверь в любом помещении
    (прихожая слита с кухней-гостиной). Возвращает середину на оси, нормаль внутрь, толщину."""
    polys = [(r.type, Polygon([(p.x, p.y) for p in r.polygon])) for r in apt.rooms]
    walls = {w.id: w for w in apt.walls}
    shape = unary_union(
        [p for _, p in polys]
        + [
            LineString([(w.start.x, w.start.y), (w.end.x, w.end.y)]).buffer(
                w.thickness / 2, cap_style="flat"
            )
            for w in apt.walls
            if (w.start.x, w.start.y) != (w.end.x, w.end.y)
        ]
    )
    found: list[tuple[bool, tuple[float, float], tuple[float, float], int]] = []
    for o in apt.openings:
        w = walls.get(o.wall_id)
        if o.type != "door" or w is None:
            continue
        length = math.dist((w.start.x, w.start.y), (w.end.x, w.end.y))
        if length < 1:
            continue
        ux, uy = (w.end.x - w.start.x) / length, (w.end.y - w.start.y) / length
        m = o.offset + o.width / 2
        c = (w.start.x + ux * m, w.start.y + uy * m)
        reach = w.thickness / 2 + PROBE_MM
        for nx, ny in ((-uy, ux), (uy, -ux)):
            inner = SPoint(c[0] + nx * reach, c[1] + ny * reach)
            outer = SPoint(c[0] - nx * reach, c[1] - ny * reach)
            kinds = [t for t, p in polys if p.contains(inner)]
            if kinds and not shape.contains(outer):
                found.append((any(t in HALLS for t in kinds), c, (nx, ny), w.thickness))
    hall = [f for f in found if f[0]]
    pick = hall[0] if hall else found[0] if len(found) == 1 else None
    return None if pick is None else (pick[1], pick[2], pick[3])


def _cameras(apt: ApartmentModel, bounds: Bounds) -> list[Camera]:
    cx, cz = (bounds.x0 + bounds.x1) // 2, (bounds.z0 + bounds.z1) // 2
    size = max(bounds.x1 - bounds.x0, bounds.z1 - bounds.z0)
    top = Camera(
        name="top",
        pos=Point3(x=cx, y=max(TOP_MIN_MM, round(TOP_K * size)), z=cz),
        target=Point3(x=cx, y=0, z=cz),
    )
    door = entrance(apt)
    if door is not None:
        (x, z), (nx, nz), t = door
        reach = STEP_IN_MM + t / 2
        pos = Point3(x=round(x + nx * reach), y=EYE_MM, z=round(z + nz * reach))
        target = Point3(x=cx, y=LOOK_MM, z=cz)
    else:
        rooms = sorted(
            (Polygon([(p.x, p.y) for p in r.polygon]) for r in apt.rooms),
            key=lambda p: -p.area,
        )
        if rooms:
            c = rooms[0].representative_point()
            cx, cz = round(c.x), round(c.y)
        pos = Point3(x=cx, y=EYE_MM, z=cz)
        target = Point3(x=cx + 1000, y=LOOK_MM, z=cz)
    return [top, Camera(name="entrance", pos=pos, target=target)]


def build_scene(
    apartment: ApartmentModel, design: DesignModel | None, design_version: int | None = None
) -> Scene:
    ceiling = apartment.meta.ceiling_height
    by_wall: dict[str, list[Opening]] = {}
    for o in apartment.openings:
        by_wall.setdefault(o.wall_id, []).append(o)
    boxes: list[Box] = []
    for w in apartment.walls:
        boxes += _wall_boxes(
            w.id,
            (w.start.x, w.start.y),
            (w.end.x, w.end.y),
            w.thickness,
            w.height or ceiling,
            by_wall.get(w.id, []),
        )
    boxes += _corner_nodes(apartment, ceiling)
    if design is not None:
        for p in design.partitions:
            boxes += _wall_boxes(
                p.id,
                (p.start.x, p.start.y),
                (p.end.x, p.end.y),
                p.thickness,
                ceiling,
                [],
                kind="partition",
            )
        for f in design.furniture:
            r = footprint(f)
            boxes.append(
                Box(
                    kind="furniture",
                    ref=f.type,
                    x=(r.x0 + r.x1) // 2,
                    z=(r.y0 + r.y1) // 2,
                    w=f.size.w,
                    d=f.size.d,
                    h=f.size.h,
                    yaw=f.rotation * 100,
                )
            )
        boxes += _upper_boxes(apartment, design, ceiling)
    boxes += [b for f in apartment.fixed if (b := _fixed_box(f, ceiling)) is not None]
    bounds = _bounds(apartment)
    return Scene(
        boxes=boxes,
        floors=[FloorPoly(room_id=r.id, type=r.type, points=r.polygon) for r in apartment.rooms],
        cameras=_cameras(apartment, bounds),
        bounds=bounds,
        ceiling_height=ceiling,
        design_version=design_version if design is not None else None,
    )


def stored_scene(
    model: dict[str, Any], design: dict[str, Any] | None, version: int | None
) -> Scene | None:
    """Сцена из сохранённых JSON модели квартиры и проекта; None, если стен нет."""
    apt = ApartmentModel.model_validate(model)
    if not any((w.start.x, w.start.y) != (w.end.x, w.end.y) for w in apt.walls):
        return None
    d = DesignModel.model_validate(design) if design is not None else None
    return build_scene(apt, d, version)
