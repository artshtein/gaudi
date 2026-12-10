"""Геометрия модели квартиры. Те же функции портированы в apps/web/features/editor/geometry."""

from math import floor, hypot

from shapely.geometry import LineString, Polygon
from shapely.geometry import Point as _SP
from shapely.ops import polygonize, unary_union

from app.domain.apartment.model import (
    OUTDOOR_ROOMS,
    WET_ROOMS,
    ApartmentModel,
    Point,
    Room,
    Wall,
)

SNAP_MM = 5


def wall_length(w: Wall) -> int:
    return round(hypot(w.end.x - w.start.x, w.end.y - w.start.y))


def polygon_area_mm2(pts: list[tuple[float, float]]) -> float:
    s = 0.0
    n = len(pts)
    for i in range(n):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % n]
        s += x1 * y2 - x2 * y1
    return s / 2


def _line_intersection(p1, p2, p3, p4):
    x1, y1 = p1
    x2, y2 = p2
    x3, y3 = p3
    x4, y4 = p4
    den = (x1 - x2) * (y3 - y4) - (y1 - y2) * (x3 - x4)
    if abs(den) < 1e-9:
        return p2  # параллельные рёбра: берём общую вершину
    t = ((x1 - x3) * (y3 - y4) - (y1 - y3) * (x3 - x4)) / den
    return (x1 + t * (x2 - x1), y1 + t * (y2 - y1))


def inset_polygon(pts: list[tuple[float, float]], insets: list[float]) -> list[tuple[float, float]]:
    """Сдвигает каждое ребро внутрь на свою величину (полтолщины стены) и пересекает соседние.

    Работает для простых многоугольников комнат (без самопересечений).
    """
    n = len(pts)
    sign = 1 if polygon_area_mm2(pts) > 0 else -1
    lines = []
    for i in range(n):
        (x1, y1), (x2, y2) = pts[i], pts[(i + 1) % n]
        dx, dy = x2 - x1, y2 - y1
        length = hypot(dx, dy) or 1
        # нормаль внутрь: для обхода против часовой (в координатах с Y вниз area>0) это (-dy, dx)
        nx, ny = -dy / length * sign, dx / length * sign
        d = insets[i]
        lines.append(((x1 + nx * d, y1 + ny * d), (x2 + nx * d, y2 + ny * d)))
    out = []
    for i in range(n):
        a = lines[i - 1]
        b = lines[i]
        out.append(_line_intersection(a[0], a[1], b[0], b[1]))
    return out


def _on_segment(p: Point, q: Point, w: Wall, tol: float = 20) -> bool:
    """Ребро комнаты (p, q) лежит на оси стены w."""
    line = LineString([(w.start.x, w.start.y), (w.end.x, w.end.y)])
    return line.distance(_SP(p.x, p.y)) <= tol and line.distance(_SP(q.x, q.y)) <= tol


def room_edge_insets(room: Room, walls: list[Wall]) -> list[float]:
    insets = []
    n = len(room.polygon)
    for i in range(n):
        p, q = room.polygon[i], room.polygon[(i + 1) % n]
        t = max((w.thickness for w in walls if _on_segment(p, q, w)), default=0)
        insets.append(t / 2)
    return insets


def room_area_m2(room: Room, walls: list[Wall]) -> float:
    pts: list[tuple[float, float]] = [(p.x, p.y) for p in room.polygon]
    inner = inset_polygon(pts, room_edge_insets(room, walls))
    return round_area(abs(polygon_area_mm2(inner)))


def round_area(mm2: float) -> float:
    """м² до сотых, половина вверх. Так же считает фронт (Math.round), банковское round() расходится."""
    return floor(mm2 / 10_000 + 0.5) / 100


def recompute(model: ApartmentModel) -> ApartmentModel:
    """Пересчитывает вычисляемые поля: площади и признак мокрой комнаты."""
    for r in model.rooms:
        r.area_m2 = room_area_m2(r, model.walls)
        r.wet = r.type in WET_ROOMS
    return model


def total_area_m2(model: ApartmentModel, include_outdoor: bool = False) -> float:
    return round(
        sum(r.area_m2 or 0 for r in model.rooms if include_outdoor or r.type not in OUTDOOR_ROOMS),
        2,
    )


def detect_rooms(model: ApartmentModel) -> list[list[Point]]:
    """Замкнутые контуры по осям стен (для ручного рисования)."""
    lines = [LineString([(w.start.x, w.start.y), (w.end.x, w.end.y)]) for w in model.walls]
    if not lines:
        return []
    merged = unary_union(lines)
    result = []
    for poly in polygonize(merged):
        assert isinstance(poly, Polygon)
        if poly.area < 1_000_000:  # меньше 1 м² по осям: шахты и артефакты
            continue
        coords = list(poly.exterior.coords)[:-1]
        simplified = Polygon(coords).simplify(1)
        result.append(
            [Point(x=round(x), y=round(y)) for x, y in list(simplified.exterior.coords)[:-1]]
        )
    return result


def attach_nodes(model: ApartmentModel) -> ApartmentModel:
    """Добавляет в контуры помещений узлы стен, лежащие на рёбрах (Т-образные стыки).

    Тогда сдвиг узла в редакторе двигает и стены, и контуры помещений.
    """
    nodes = {(w.start.x, w.start.y) for w in model.walls} | {
        (w.end.x, w.end.y) for w in model.walls
    }
    for r in model.rooms:
        pts = [(p.x, p.y) for p in r.polygon]
        out: list[tuple[int, int]] = []
        for i, a in enumerate(pts):
            b = pts[(i + 1) % len(pts)]
            out.append(a)
            seg = LineString([a, b])
            inner = [n for n in nodes if n not in (a, b) and seg.distance(_SP(n)) < 1]
            inner.sort(key=lambda n: hypot(n[0] - a[0], n[1] - a[1]))
            out.extend(inner)
        r.polygon = [Point(x=x, y=y) for x, y in out]
    return model
