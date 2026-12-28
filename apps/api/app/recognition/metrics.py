"""Метрики распознавания (SPEC 6.6): IoU стен, проёмы, помещения, ошибка площади.

Модели сравниваются после сдвига: начало у каждой в левом верхнем углу контура стен,
так что разное начало координат у эталона и распознанного не мешает.
"""

from shapely.affinity import translate
from shapely.geometry import LineString, Point, Polygon
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union

from app.domain.apartment.geometry import total_area_m2
from app.domain.apartment.model import ApartmentModel, Opening, Wall

CENTER_TOL = 150  # мм между центрами проёмов
WIDTH_TOL = 50
ROOM_IOU = 0.8  # помещение найдено, если контуры совпадают хотя бы так


def _walls_shape(m: ApartmentModel) -> BaseGeometry:
    return unary_union(
        [
            LineString([(w.start.x, w.start.y), (w.end.x, w.end.y)]).buffer(
                w.thickness / 2, cap_style="flat"
            )
            for w in m.walls
        ]
    )


def _origin(m: ApartmentModel) -> tuple[float, float]:
    if not m.walls:
        return 0.0, 0.0
    b = _walls_shape(m).bounds
    return b[0], b[1]


def wall_iou(expected: ApartmentModel, got: ApartmentModel) -> float:
    if not expected.walls or not got.walls:
        return 0.0

    ex, ey = _origin(expected)
    gx, gy = _origin(got)
    a = translate(_walls_shape(expected), -ex, -ey)
    b = translate(_walls_shape(got), -gx, -gy)
    union = a.union(b).area
    return a.intersection(b).area / union if union else 0.0


SHIFT_MM = 300  # поиск лучшего сдвига у диагностики wall_iou_shift
SHIFT_STEP = (100, 25)


def wall_iou_shift(expected: ApartmentModel, got: ApartmentModel) -> float:
    """Диагностика (R3, D-076): IoU стен при лучшем сдвиге в пределах ±SHIFT_MM после
    совмещения по минимальному углу. Одна лишняя стена с краю сдвигает угол, и `wall_iou`
    падает, хотя остальное совпало (D-075 п. 2). Цели и базовая линия на `wall_iou`."""
    if not expected.walls or not got.walls:
        return 0.0
    ex, ey = _origin(expected)
    gx, gy = _origin(got)
    a = translate(_walls_shape(expected), -ex, -ey)
    b = translate(_walls_shape(got), -gx, -gy)

    def iou(dx: float, dy: float) -> float:
        bb = translate(b, dx, dy)
        union = a.union(bb).area
        return a.intersection(bb).area / union if union else 0.0

    best, bx, by = iou(0, 0), 0.0, 0.0
    coarse, fine = SHIFT_STEP
    # грубо по всей области, потом мелко вокруг лучшего
    for step, reach in ((coarse, SHIFT_MM), (fine, coarse)):
        cx, cy = bx, by
        k = int(reach // step)
        for i in range(-k, k + 1):
            for j in range(-k, k + 1):
                dx, dy = cx + i * step, cy + j * step
                if max(abs(dx), abs(dy)) > SHIFT_MM:
                    continue
                v = iou(dx, dy)
                if v > best:
                    best, bx, by = v, dx, dy
    return best


def _center(o: Opening, walls: dict[str, Wall], origin: tuple[float, float]) -> Point:
    w = walls[o.wall_id]
    line = LineString([(w.start.x, w.start.y), (w.end.x, w.end.y)])
    p = line.interpolate(o.offset + o.width / 2)
    return Point(p.x - origin[0], p.y - origin[1])


def match_openings(
    expected: ApartmentModel, got: ApartmentModel, kinds: tuple[str, ...]
) -> tuple[float, float]:
    """(точность, полнота) по проёмам указанных типов: центр ±150 мм, ширина ±50 мм."""
    eo, go = _origin(expected), _origin(got)
    ew, gw = {w.id: w for w in expected.walls}, {w.id: w for w in got.walls}
    exp = [(o, _center(o, ew, eo)) for o in expected.openings if o.type in kinds]
    found = [(o, _center(o, gw, go)) for o in got.openings if o.type in kinds]
    used: set[int] = set()
    hits = 0
    for o, c in exp:
        for i, (g, gc) in enumerate(found):
            if i in used or g.type != o.type:
                continue
            if c.distance(gc) <= CENTER_TOL and abs(g.width - o.width) <= WIDTH_TOL:
                used.add(i)
                hits += 1
                break
    precision = hits / len(found) if found else (1.0 if not exp else 0.0)
    recall = hits / len(exp) if exp else 1.0
    return precision, recall


def match_rooms(expected: ApartmentModel, got: ApartmentModel) -> tuple[float, float]:
    """(точность, полнота) по помещениям: пара с IoU контуров не меньше ROOM_IOU.
    Слитые помещения (нет стены между ними) дают промах по обоим."""
    eo, go = _origin(expected), _origin(got)
    exp = [
        translate(Polygon([(p.x, p.y) for p in r.polygon]), -eo[0], -eo[1]) for r in expected.rooms
    ]
    found = [translate(Polygon([(p.x, p.y) for p in r.polygon]), -go[0], -go[1]) for r in got.rooms]
    used: set[int] = set()
    hits = 0
    for e in exp:
        for i, g in enumerate(found):
            union = e.union(g).area
            if i not in used and union and e.intersection(g).area / union >= ROOM_IOU:
                used.add(i)
                hits += 1
                break
    precision = hits / len(found) if found else (1.0 if not exp else 0.0)
    recall = hits / len(exp) if exp else 1.0
    return precision, recall


def area_error(expected: ApartmentModel, got: ApartmentModel) -> float:
    a = total_area_m2(expected)
    return abs(total_area_m2(got) - a) / a if a else 1.0


def scale_error(found: float, true: float) -> float:
    """Относительная ошибка масштаба (знаменателя 1:N или мм на пункт)."""
    return abs(found - true) / true if true else 1.0
