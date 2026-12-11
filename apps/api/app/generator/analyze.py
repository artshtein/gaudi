"""Шаг 1 пайплайна: разбор помещений для расстановки (docs/GENERATOR.md 3, шаг 1).

Помещение сводится к прямоугольнику внутренних граней. Для каждой стороны известны стена и проёмы,
для помещения: зоны дверей (распашка или подход), полосы перед окнами, препятствия (оборудование)
и ближайший стояк канализации.
"""

from dataclasses import dataclass, field

from shapely.geometry import Point as SPoint
from shapely.geometry import Polygon

from app.domain.apartment.model import ApartmentModel, Opening, Room, Wall
from app.generator.geom import SIDES, Rect, Side, fixed_rect, local_to_world, side_length, to_side
from app.generator.plan.measure import along, room_inner, wall_dir, wall_normal
from app.generator.rules import rule

DOOR_KINDS = ("door", "balcony_door", "arch")
LOW_OBSTACLES = ("radiator", "convector")  # мебель на них нельзя, проходить мимо можно
SEWER_REACH_MM = 300  # стояк в нише за стеной помещения тоже его


@dataclass(frozen=True)
class Gap:
    """Проём на стороне помещения: участок [t0, t1] вдоль стороны."""

    side: Side
    t0: int
    t1: int
    kind: str
    opening_id: str
    swing_in: bool | None  # полотно открывается в это помещение; None у раздвижных и арок
    sill: int = 0  # высота подоконника у окна, мм


@dataclass
class RoomPlan:
    room: Room
    rect: Rect
    is_rect: bool
    wall_ids: dict[Side, str] = field(default_factory=dict)
    gaps: list[Gap] = field(default_factory=list)
    door_zones: list[Rect] = field(default_factory=list)
    window_zones: list[Rect] = field(default_factory=list)
    obstacles: list[Rect] = field(default_factory=list)
    obstacle_kinds: list[str] = field(
        default_factory=list
    )  # тип оборудования, параллельно obstacles
    sewer: tuple[int, int] | None = None
    entry: bool = False


def _is_rect(poly: Polygon) -> bool:
    s = poly.simplify(1)
    return len(s.exterior.coords) == 5 and s.area >= 0.999 * s.envelope.area


def _side_of(rect: Rect, w: Wall, tol: int = 30) -> Side | None:
    """Сторона помещения, к которой стена прилегает своей гранью."""
    ux, uy = wall_dir(w)
    h = w.thickness / 2
    if abs(uy) < 1e-6:
        y = w.start.y
        if abs(y + h - rect.y0) <= tol:
            return "N"
        if abs(y - h - rect.y1) <= tol:
            return "S"
    elif abs(ux) < 1e-6:
        x = w.start.x
        if abs(x - h - rect.x1) <= tol:
            return "E"
        if abs(x + h - rect.x0) <= tol:
            return "W"
    return None


def _span(
    rect: Rect, side: Side, a: tuple[float, float], b: tuple[float, float]
) -> tuple[int, int]:
    t0, t1 = sorted((to_side(rect, side, a), to_side(rect, side, b)))
    L = side_length(rect, side)
    return max(t0, 0), min(t1, L)


def _swing_in(o: Opening, w: Wall, rect: Rect) -> bool | None:
    if o.swing in ("sliding", "none") or o.type == "arch":
        return None
    nx, ny = wall_normal(w)
    cx, cy = rect.center
    room_on_plus = (cx - w.start.x) * nx + (cy - w.start.y) * ny > 0
    return o.swing.endswith("_in") == room_on_plus


def _entry_doors(m: ApartmentModel) -> set[str]:
    polys = [Polygon([(p.x, p.y) for p in r.polygon]) for r in m.rooms]
    walls = {w.id: w for w in m.walls}
    out = set()
    for o in m.openings:
        if o.type != "door" or o.wall_id not in walls:
            continue
        w = walls[o.wall_id]
        mx, my = along(w, o.offset + o.width / 2)
        nx, ny = wall_normal(w)
        k = w.thickness / 2 + 300
        sides = [SPoint(mx + nx * k * s, my + ny * k * s) for s in (1, -1)]
        if sum(any(p.contains(pt) for p in polys) for pt in sides) == 1:
            out.add(o.id)
    return out


def analyze(m: ApartmentModel) -> dict[str, RoomPlan]:
    passage = int(rule("placement", "passage.min"))
    margin = int(rule("placement", "passage.door_margin"))
    window_depth = int(rule("placement", "window.front_clear"))
    entry = _entry_doors(m)
    walls = {w.id: w for w in m.walls}
    fixed = [(f, fixed_rect(f)) for f in m.fixed]
    plans: dict[str, RoomPlan] = {}
    for room in m.rooms:
        inner = Polygon(room_inner(m, room))
        rect = Rect.bounds(list(inner.exterior.coords))
        p = RoomPlan(room=room, rect=rect, is_rect=_is_rect(inner))

        best: dict[Side, tuple[int, str]] = {}
        for w in m.walls:
            side = _side_of(rect, w)
            if side is None:
                continue
            t0, t1 = _span(rect, side, (w.start.x, w.start.y), (w.end.x, w.end.y))
            if t1 - t0 > best.get(side, (0, ""))[0]:
                best[side] = (t1 - t0, w.id)
        p.wall_ids = {s: best[s][1] for s in SIDES if s in best}

        for o in m.openings:
            ow = walls.get(o.wall_id)
            side = _side_of(rect, ow) if ow else None
            if ow is None or side is None:
                continue
            w = ow
            t0, t1 = _span(rect, side, along(w, o.offset), along(w, o.offset + o.width))
            if t1 - t0 <= 0:
                continue
            kind = "door" if o.type in DOOR_KINDS else "window"
            swing_in = _swing_in(o, w, rect) if kind == "door" else None
            p.gaps.append(Gap(side, t0, t1, o.type, o.id, swing_in, o.sill_height))
            L = side_length(rect, side)
            if kind == "door":
                depth = max(o.width, passage) if swing_in else passage
                z = local_to_world(rect, side, max(t0 - margin, 0), min(t1 + margin, L), 0, depth)
                p.door_zones.append(z.intersect(rect) or z)
                if o.id in entry:
                    p.entry = True
            else:
                p.window_zones.append(local_to_world(rect, side, t0, t1, 0, window_depth))

        best_sewer: tuple[float, tuple[int, int]] | None = None
        for f, fr in fixed:
            part = fr.intersect(rect)
            if part is not None:
                p.obstacles.append(part)
                p.obstacle_kinds.append(f.type)
            if f.type == "riser_sewer":
                dist = fr.distance(rect)
                if dist <= SEWER_REACH_MM and (best_sewer is None or dist < best_sewer[0]):
                    best_sewer = (dist, fr.center)
        p.sewer = best_sewer[1] if best_sewer else None
        plans[room.id] = p
    return plans
