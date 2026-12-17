"""ApartmentModel и DesignModel в 3D-сцену (план docs/plans/2026-12-16-viewer3d.md).

Стена режется проёмами на коробки: сплошные куски между проёмами, над проёмом перемычка до
верха, под окном подоконная часть. Проёмы внахлёст (ошибка распознавания) сливаются.
Мебель ставится по габариту `generator.checks.footprint` с поворотом предмета. Оборудование
(`apartment.fixed`) коробками с высотой по типу, над модулями кухни ниже столешницы верхние
шкафы у стены за спинкой модуля (план docs/plans/2026-12-16-viewer3d-2.md). Отделка стен по
ведомости `design.walls_finish` тонкими панелями перед гранью стены, пол с тоном по материалу
покрытия (план docs/plans/2026-12-17-viewer3d-3.md)."""

import itertools
import math
from typing import Any, Literal

from shapely.geometry import LineString, Polygon, box
from shapely.geometry import Point as SPoint
from shapely.ops import unary_union

from app.domain.apartment.model import ApartmentModel, Fixed, Opening
from app.generator.analyze import RoomPlan, analyze
from app.generator.checks import footprint, local
from app.generator.design import DesignModel, Furniture
from app.generator.finish import COUNTER_MAX_H, WALL_ZONE_ORDER, openings_on, wall_height
from app.generator.geom import Rect, local_to_world, side_length, to_side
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
FINISH_MM = 10  # панель отделки перед гранью стены
# цвет зоны отделки, если в ведомости его нет (плитка, фартук): видно, где плитка
ZONE_GREY = {"tile": "#d9dcdf", "backsplash": "#cfd3d6", "accent": "#e7e3dd", "main": "#e7e3dd"}
# тон пола по словам в названии покрытия; цвета у покрытия в проекте нет. Сначала дерево
# (тёмное, светлое, обычное), потом бетон и плитка; порядок важен: «паркет орех» тёмный
WOODY = ("дуб", "ясен", "бук", "орех", "венге", "паркет", "ламинат", "доска", "кварцвинил")
DARK = ("тёмн", "темн", "орех", "копчён", "копчен", "венге")
LIGHT = ("светл", "белен", "белён", "беж")
WOOD_TONES = {"dark": "#8a6a4f", "light": "#d8c3a0", "wood": "#c4a27a"}
OTHER_TONES: list[tuple[tuple[str, ...], str]] = [
    (("бетон", "микроцемент", "серый"), "#b9b8b4"),
    (("плитк", "керамогранит", "камень", "мрамор"), "#cfd8dc"),
]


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


def floor_tone(material: str) -> str | None:
    """Тон пола по названию покрытия: дерево тёмное, светлое или обычное, иначе OTHER_TONES."""
    m = material.lower()
    if any(w in m for w in WOODY):
        if any(w in m for w in DARK):
            return WOOD_TONES["dark"]
        return WOOD_TONES["light" if any(w in m for w in LIGHT) else "wood"]
    for words, color in OTHER_TONES:
        if any(w in m for w in words):
            return color
    return None


def _floor_colors(design: DesignModel | None) -> dict[str, str]:
    """Тон пола помещения по основному покрытию (без своего контура), иначе по первому."""
    out: dict[str, str] = {}
    if design is None:
        return out
    for f in sorted(design.floors, key=lambda f: bool(f.polygon)):
        if f.room_id not in out and (tone := floor_tone(f.material)) is not None:
            out[f.room_id] = tone
    return out


def _rects(shape: Any) -> list[tuple[int, int, int, int]]:
    """Прямоугольная (из отрезков по осям) фигура на полосы (t0, t1, h0, h1)."""
    polys = [g for g in getattr(shape, "geoms", [shape]) if isinstance(g, Polygon)]
    rings = [r for g in polys for r in (g.exterior, *g.interiors)]
    xs = sorted({round(x) for r in rings for x, _ in r.coords})
    out = []
    for x0, x1 in itertools.pairwise(xs):
        cut = shape.intersection(box(x0, -1e9, x1, 1e9))
        for g in getattr(cut, "geoms", [cut]):
            if isinstance(g, Polygon) and g.area >= 1:
                _, y0, _, y1 = g.bounds
                if round(y1) > round(y0):
                    out.append((x0, x1, round(y0), round(y1)))
    merged: list[tuple[int, int, int, int]] = []
    for t0, t1, h0, h1 in sorted(out, key=lambda q: (q[2], q[3], q[0])):
        if merged and merged[-1][2:] == (h0, h1) and merged[-1][1] == t0:
            merged[-1] = (merged[-1][0], t1, h0, h1)  # соседние полосы одной высоты: без шва
        else:
            merged.append((t0, t1, h0, h1))
    return merged


def _footprint(b: Box) -> Polygon:
    a = math.radians(b.yaw / 100)
    ux, uz, vx, vz = math.cos(a), math.sin(a), -math.sin(a), math.cos(a)
    return Polygon(
        [
            (
                b.x + sx * b.w / 2 * ux + sd * b.d / 2 * vx,
                b.z + sx * b.w / 2 * uz + sd * b.d / 2 * vz,
            )
            for sx, sd in ((-1, -1), (1, -1), (1, 1), (-1, 1))
        ]
    )


def _behind(plan: RoomPlan, side: Any, items: list[Box]) -> Any:
    """Места стороны (t, h), закрытые мебелью, верхними шкафами и оборудованием вплотную
    к грани, и углы помещения у сторон E и W: панель туда не заходит. Иначе панель 10 мм проникала в коробку, и порядок граней аксонометрии
    у такой пары ошибался (ревью задачи 1); за мебелью отделку и так не видно."""
    L = side_length(plan.rect, side)
    r = local_to_world(plan.rect, side, 0, L, 0, FINISH_MM)
    strip = box(r.x0, r.y0, r.x1, r.y1)
    out = []
    if side in ("E", "W"):  # угол помещения у панелей N и S, иначе квадрат 10×10 общий
        out += [box(0, -1e9, FINISH_MM, 1e9), box(L - FINISH_MM, -1e9, L, 1e9)]
    for b in items:
        cut = strip.intersection(_footprint(b))
        if cut.area < 1:
            continue
        ts = [to_side(plan.rect, side, (x, z)) for x, z in cut.exterior.coords]
        out.append(box(min(ts), b.y0, max(ts), b.y0 + b.h))
    return unary_union(out)


def _finish_boxes(
    apt: ApartmentModel, design: DesignModel, ceiling: int, items: list[Box]
) -> list[Box]:
    """Панели отделки по ведомости: участок минус проёмы стороны и минус зоны, которые его
    перекрывают (WALL_ZONE_ORDER), как площадь в `finish.walls`. Панель FINISH_MM перед
    гранью стены внутрь помещения, кроме мест за мебелью у стены (`_behind`); помещения
    не прямоугольные ведомость пропускает."""
    if not design.walls_finish:
        return []
    plans: dict[str, RoomPlan] = analyze(apt)
    taken: dict[tuple[str, str], Any] = {}
    tops: dict[str, int] = {}
    hidden: dict[tuple[str, str], Any] = {}
    out: list[Box] = []
    order = {z: i for i, z in enumerate(WALL_ZONE_ORDER)}
    for wf in sorted(design.walls_finish, key=lambda w: order.get(w.zone, len(order))):
        plan = plans.get(wf.room_id)
        if plan is None or not plan.is_rect:
            continue
        side = next((s for s, wid in plan.wall_ids.items() if wid == wf.wall_id), None)
        if side is None:
            continue
        key = (wf.room_id, side)
        if key not in taken:
            taken[key] = unary_union(openings_on(apt, plan, side))
        # отделка до потолка помещения (отметка от чистого пола) идёт до верха стены сцены,
        # иначе под потолком оставалась полоса голой стены (ревью задачи 1)
        h1 = (
            ceiling
            if wf.h1 >= tops.setdefault(wf.room_id, wall_height(apt, design, wf.room_id))
            else min(wf.h1, ceiling)
        )
        if wf.b <= wf.a or h1 <= wf.h0:
            continue
        zone = box(wf.a, wf.h0, wf.b, h1)
        shape = zone.difference(taken[key])
        taken[key] = taken[key].union(zone)
        if key not in hidden:
            hidden[key] = _behind(plan, side, items)
        shape = shape.difference(hidden[key])
        color = wf.color.hex.lower() if wf.color is not None else ZONE_GREY[wf.zone]
        for t0, t1, v0, v1 in _rects(shape):
            t1 -= (t1 - t0) % 2  # чётная длина: центр коробки целый, без сдвига на 0,5 мм
            if t1 <= t0:
                continue
            r = local_to_world(plan.rect, side, t0, t1, 0, FINISH_MM)
            out.append(
                Box(
                    kind="finish",
                    ref=wf.zone,
                    x=(r.x0 + r.x1) // 2,
                    z=(r.y0 + r.y1) // 2,
                    y0=v0,
                    w=r.x1 - r.x0,
                    d=r.y1 - r.y0,
                    h=v1 - v0,
                    color=color,
                )
            )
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
    fixed = [b for f in apartment.fixed if (b := _fixed_box(f, ceiling)) is not None]
    if design is not None:
        items = [b for b in boxes if b.kind in ("furniture", "kitchen_upper")] + fixed
        boxes += _finish_boxes(apartment, design, ceiling, items)
    boxes += fixed
    bounds = _bounds(apartment)
    tones = _floor_colors(design)
    return Scene(
        boxes=boxes,
        floors=[
            FloorPoly(room_id=r.id, type=r.type, points=r.polygon, color=tones.get(r.id))
            for r in apartment.rooms
        ],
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
