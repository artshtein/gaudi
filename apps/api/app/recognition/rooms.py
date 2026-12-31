"""Шаг rooms: помещения по осям стен и их подписи на листе (план R1, задача 5).

Контуры даёт `detect_rooms`. Тип помещения берём из подписи внутри контура по словарю,
номер из короткого числа в начале строки («03», «03   24,80 м²») или отдельного кружка.
Площадь экспликации ищем в строке «Общая площадь» / «Итого» / «Всего».
"""

import math
import re
from collections.abc import Sequence

from shapely.geometry import Point as SPoint
from shapely.geometry import Polygon

from app.domain.apartment.geometry import attach_nodes, detect_rooms, recompute
from app.domain.apartment.model import OUTDOOR_ROOMS, ROOM_LABELS, ApartmentModel, Room, RoomType
from app.recognition.scale import Scale
from app.recognition.types import Prims, Text

# порядок важен: «кухня-гостиная» раньше «кухни» и «гостиной»
LABELS: list[tuple[str, RoomType]] = [
    (r"кухня[\s\-‐‑–—]*(гостин|столов)|(комната|гостиная)[\s\-‐‑–—]*кухн", "kitchen_living"),
    (r"кухн", "kitchen"),
    (r"гостин|\bзал\b|общая комната", "living"),
    (r"спальн", "bedroom"),
    (r"детск", "kids"),
    (r"кабинет", "office"),
    (r"гардероб", "wardrobe"),
    (r"кладов", "storage"),
    (r"сан\.?\s*узел|санузел|\bс/у\b|\bс\.у\.?", "bathroom_combined"),
    (r"ванн", "bathroom"),
    (r"туалет|уборн|\bwc\b", "toilet"),
    (r"постироч|прачеч", "laundry"),
    (r"прихож|холл", "hallway"),
    (r"коридор", "corridor"),
    (r"балкон", "balcony"),
    (r"лоджи", "loggia"),
    (r"комнат", "living"),
]
_NUMBER = re.compile(r"^\s*(\d{1,3})(?:\s{2,}|\s*$)")
_WITH_AREA = re.compile(r"^\s*\d{1,3}\s{2,}\d{1,3}[.,]\d{1,2}\s*м")
_AREA = re.compile(r"^\s*(\d{1,3})[.,](\d{1,2})\s*(?:м²|м2|кв\.?\s*м)?\s*$")
_TOTAL = re.compile(r"общая площадь|итого|всего", re.I)
UNLABELED_CONF = 0.5
GLAZING_NEAR = 60  # мм: откос остекления на контуре помещения
COLUMN_TOL = 0.005  # итог столбца экспликации равен сумме строк с точностью округления
SIDE_MM = 100  # точка проверки стороны стены за гранью
PARTITION_MAX = 150  # тоньше или равно: перегородка
FRAME_PT = 4  # рамка или кружок вокруг номера помещения не дальше от подписи


def _framed(t: Text, prims: Prims) -> bool:
    """Номер в рамке или кружке: дуга с центром у подписи или отрезки со всех сторон."""
    x0, y0, x1, y1 = t.bbox
    h = y1 - y0
    for a in prims.arcs:
        if (
            x0 - FRAME_PT <= a.center[0] <= x1 + FRAME_PT
            and y0 - FRAME_PT <= a.center[1] <= y1 + FRAME_PT
            and a.radius <= 3 * h
        ):
            return True
    near = [False] * 4
    for s in prims.segs:
        if abs(s.a[1] - s.b[1]) < 0.3 and min(s.a[0], s.b[0]) <= x0 and max(s.a[0], s.b[0]) >= x1:
            if 0 <= y0 - s.a[1] <= FRAME_PT:
                near[0] = True
            if 0 <= s.a[1] - y1 <= FRAME_PT:
                near[1] = True
        if abs(s.a[0] - s.b[0]) < 0.3 and min(s.a[1], s.b[1]) <= y0 and max(s.a[1], s.b[1]) >= y1:
            if 0 <= x0 - s.a[0] <= FRAME_PT:
                near[2] = True
            if 0 <= s.a[0] - x1 <= FRAME_PT:
                near[3] = True
    return all(near)


def room_type(text: str) -> RoomType | None:
    low = text.lower()
    for pattern, kind in LABELS:
        if re.search(pattern, low):
            return kind
    return None


def _center(t: Text, k: float, shift: tuple[int, int]) -> tuple[float, float]:
    return ((t.bbox[0] + t.bbox[2]) / 2 * k - shift[0], (t.bbox[1] + t.bbox[3]) / 2 * k - shift[1])


def declared_area(prims: Prims) -> float | None:
    """Общая площадь из экспликации: число в той же строке правее подписи «Общая площадь»."""
    for t in prims.texts:
        if not _TOTAL.search(t.text):
            continue
        cy = (t.bbox[1] + t.bbox[3]) / 2
        h = t.bbox[3] - t.bbox[1]
        cands = [
            u
            for u in prims.texts
            if u is not t
            and abs((u.bbox[1] + u.bbox[3]) / 2 - cy) <= max(h / 2, 2)
            and u.bbox[0] >= t.bbox[2] - 1
            and _AREA.match(u.text)
        ]
        if cands:
            u = min(cands, key=lambda u: u.bbox[0])
            m = _AREA.match(u.text)
            assert m is not None
            return float(f"{m.group(1)}.{m.group(2)}")
    return _column_total(prims)


def _area_value(text: str) -> float | None:
    m = _AREA.match(text)
    return float(f"{m.group(1)}.{m.group(2)}") if m else None


def _column_total(prims: Prims) -> float | None:
    """Итог экспликации без подписи: число с «м²», равное сумме площадей над ним в том же
    столбце (строка «Итого» бывает пустой). Кандидаты снизу вверх: итог стоит последним,
    а частичная сумма выше него («5,37» = 3,30 + 2,07) не итог. Площади складываются от
    ближней строки вверх: подписи площадей на плане над таблицей сумму не ломают."""
    for t in sorted(prims.texts, key=lambda u: -u.bbox[1]):
        if "м" not in t.text or (total := _area_value(t.text)) is None:
            continue
        above = sorted(
            (
                (u.bbox[1], v)
                for u in prims.texts
                if u is not t
                and u.bbox[3] <= t.bbox[1] + 1
                and min(u.bbox[2], t.bbox[2]) - max(u.bbox[0], t.bbox[0]) > 0
                and (v := _area_value(u.text)) is not None
            ),
            reverse=True,
        )
        run = 0.0
        for k, (_, v) in enumerate(above, 1):
            run += v
            if k >= 2 and abs(run - total) <= COLUMN_TOL * total:
                return total
            if run > total * (1 + COLUMN_TOL):
                break
    return None


def label_rooms(
    model: ApartmentModel,
    prims: Prims,
    scale: Scale,
    shift: tuple[int, int],
    glazing: Sequence[tuple[float, float]] = (),
) -> ApartmentModel:
    """Добавляет помещения с типом, названием и номером, пересчитывает площади.
    `glazing`: середины откосов остекления, мм листа (walls.glazing_points). Помещение
    без подписи у остекления считается балконом (R1.2, D-071)."""
    k = scale.mm_per_pt
    texts = [(t, SPoint(_center(t, k, shift))) for t in prims.texts]
    glass = [SPoint(x - shift[0], y - shift[1]) for x, y in glazing]
    rooms: list[Room] = []
    for n, poly_pts in enumerate(detect_rooms(model), 1):
        poly = Polygon([(p.x, p.y) for p in poly_pts])
        inside = [t for t, p in texts if poly.contains(p)]
        kind: RoomType | None = None
        name = ""
        number: str | None = None
        inside.sort(key=lambda t: (round(t.bbox[1]), t.bbox[0]))
        # подпись бывает в две строки («Кухня-» / «гостиная»): тип по всему тексту
        kind = room_type(" ".join(t.text for t in inside))
        guessed = kind is None and any(poly.exterior.distance(g) <= GLAZING_NEAR for g in glass)
        if guessed:
            kind = "balcony"
            name = ROOM_LABELS[kind]
        elif kind is not None:
            line = next((t.text.strip() for t in inside if room_type(t.text) == kind), None)
            name = line or ROOM_LABELS[kind]
        # номер: «03   24,80 м²» надёжнее всего, иначе число в рамке; размер в тесной
        # комнате тоже бывает «в рамке» из линий, поэтому из рамочных берём самое короткое
        nums = [
            (0 if _WITH_AREA.match(t.text) else 1, len(m.group(1)), m.group(1))
            for t in inside
            if (m := _NUMBER.match(t.text)) and (_WITH_AREA.match(t.text) or _framed(t, prims))
        ]
        if nums:
            number = min(nums)[2].zfill(2)
        rooms.append(
            Room(
                id=f"r{n}",
                number=number or f"{n:02d}",
                name=name or ROOM_LABELS[kind or "other"],
                type=kind or "other",
                polygon=poly_pts,
                confidence=1.0 if kind and not guessed else UNLABELED_CONF,
            )
        )
    model.rooms = rooms
    _balconies_by_doors(model)
    set_wall_kinds(model)
    attach_nodes(model)
    recompute(model)
    return model


def _balconies_by_doors(model: ApartmentModel) -> None:
    """Помещение без типа, в которое ведут только балконные двери, это балкон (D-114). На
    растре подписей нет, и найденный балкон попадал в площадь квартиры. У комнаты по другую
    сторону такой двери есть ещё обычный вход; если его не нашли, стороны не различить, и
    тип остаётся прежним."""
    walls = {w.id: w for w in model.walls}
    around: list[set[str]] = [set() for _ in model.rooms]
    pairs: list[list[int]] = []
    for o in model.openings:
        w = walls[o.wall_id]
        length = math.dist((w.start.x, w.start.y), (w.end.x, w.end.y)) or 1
        t = (o.offset + o.width / 2) / length
        mid = SPoint(w.start.x + (w.end.x - w.start.x) * t, w.start.y + (w.end.y - w.start.y) * t)
        sides = [
            i
            for i, r in enumerate(model.rooms)
            if Polygon([(p.x, p.y) for p in r.polygon]).exterior.distance(mid) <= SIDE_MM
        ]
        for i in sides:
            around[i].add(o.type)
        if o.type == "balcony_door":
            pairs.append(sides)
    only = [kinds - {"window"} == {"balcony_door"} for kinds in around]
    for sides in pairs:
        for i in sides:
            room = model.rooms[i]
            others = [j for j in sides if j != i]
            if room.type == "other" and only[i] and others and not any(only[j] for j in others):
                room.type, room.name = "balcony", ROOM_LABELS["balcony"]


def set_wall_kinds(model: ApartmentModel) -> None:
    """Наружная стена: с одной стороны нет жилого помещения (снаружи дом или балкон).
    Остальные толще PARTITION_MAX внутренние, тоньше перегородки."""
    indoor = [
        Polygon([(p.x, p.y) for p in r.polygon]) for r in model.rooms if r.type not in OUTDOOR_ROOMS
    ]
    for w in model.walls:
        mx, my = (w.start.x + w.end.x) / 2, (w.start.y + w.end.y) / 2
        d = w.thickness / 2 + SIDE_MM
        length = math.dist((w.start.x, w.start.y), (w.end.x, w.end.y)) or 1
        # нормаль к стене: у косых тоже (D-069)
        nx, ny = -(w.end.y - w.start.y) / length, (w.end.x - w.start.x) / length
        sides = [(mx - nx * d, my - ny * d), (mx + nx * d, my + ny * d)]
        if any(not any(p.contains(SPoint(sx, sy)) for p in indoor) for sx, sy in sides):
            w.kind = "exterior"
        elif w.thickness > PARTITION_MAX:
            w.kind = "interior"
        else:
            w.kind = "partition"
