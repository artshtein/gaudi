"""Типы помещений из таблицы экспликации, если на самом плане подписей нет (D-103).

Строка таблицы: название и площадь в столбце «Площадь». Помещение сопоставляется со строкой по
площади. Уверенность остаётся низкой: клиенту показываем, что названия взяты из таблицы.
"""

import re
from dataclasses import dataclass

from app.domain.apartment.model import ApartmentModel, Room, RoomType
from app.recognition.rooms import UNLABELED_CONF, room_type, set_wall_kinds
from app.recognition.types import Prims, Text

FROM_TABLE = {
    "code": "rooms_from_table",
    "text": "Названия комнат взяты из таблицы на плане по площади. Проверьте, что они на месте.",
    "element_id": None,
}

_HEAD = re.compile(r"^\s*площадь", re.I)
_TOTAL = re.compile(r"общая|итого|всего", re.I)
_VALUE = re.compile(r"^\s*(\d{1,3}(?:[.,]\d{1,2})?)\s*(?:м²|м2|кв\.?\s*м)?\s*$")
MIN_ROWS = 2
REL_TOL = 0.06  # обмер и таблица расходятся на отделку и округление
ABS_TOL_M2 = 0.35  # у маленьких помещений важнее абсолютная разница
LOOSE_TOL = 0.3  # единственный подходящий друг другу остаток
# внутри группы ошибка безобидна: клиент переставит названия; между группами не гадаем
SWAPPABLE: frozenset[RoomType] = frozenset(("bedroom", "kids", "living", "office"))


@dataclass(frozen=True)
class Row:
    name: str
    type: RoomType
    area: float


def table_rows(prims: Prims) -> list[Row]:
    """Строки экспликации сверху вниз; пусто, если таблицы нет."""
    flat = [t for t in prims.texts if t.angle == 0]
    for head in (t for t in flat if _HEAD.search(t.text)):
        x0, _, x1, bottom = head.bbox
        rows = []
        for v in sorted(flat, key=lambda t: t.bbox[1]):
            m = _VALUE.match(v.text)
            cx = (v.bbox[0] + v.bbox[2]) / 2
            if m is None or v.bbox[1] < bottom - 1 or not x0 <= cx <= x1:
                continue
            name = _name_for(v, flat)
            kind = room_type(name.text) if name and not _TOTAL.search(name.text) else None
            if name and kind:
                rows.append(Row(name.text.strip(), kind, float(m[1].replace(",", "."))))
        if len(rows) >= MIN_ROWS:
            return rows
    return []


def _name_for(v: Text, texts: list[Text]) -> Text | None:
    """Ближайшая слева подпись с буквами в той же строке."""
    cy, h = (v.bbox[1] + v.bbox[3]) / 2, v.bbox[3] - v.bbox[1]
    left = [
        t
        for t in texts
        if t.bbox[2] <= v.bbox[0]
        and abs((t.bbox[1] + t.bbox[3]) / 2 - cy) <= h / 2
        and any(c.isalpha() for c in t.text)
    ]
    return max(left, key=lambda t: t.bbox[2], default=None)


def _fits(room: Room, row: Row) -> bool:
    return abs((room.area_m2 or 0) - row.area) <= max(ABS_TOL_M2, REL_TOL * row.area)


def _loose(room: Room, row: Row) -> bool:
    return abs((room.area_m2 or 0) - row.area) <= LOOSE_TOL * row.area


def name_rooms(model: ApartmentModel, rows: list[Row]) -> bool:
    """Даёт тип и название помещениям без подписи. True, если хоть одно названо."""
    rest = list(rows)
    todo: list[Room] = []
    for r in model.rooms:
        if r.type == "other":
            todo.append(r)
            continue
        same = [x for x in rest if x.type == r.type]
        if same:  # помещение уже подписано на плане: его строка занята
            rest.remove(min(same, key=lambda x: abs(x.area - (r.area_m2 or 0))))
    named = False

    def give(room: Room, row: Row) -> None:
        nonlocal named
        room.type, room.name, room.confidence = row.type, row.name, UNLABELED_CONF
        todo.remove(room)
        rest.remove(row)
        named = True

    pairs = [(abs((r.area_m2 or 0) - x.area), i, k) for i, r in enumerate(todo)
             for k, x in enumerate(rest) if _fits(r, x)]  # fmt: skip
    rooms, table = list(todo), list(rest)
    unsure = {i for i in range(len(rooms)) if _mixed([table[k] for _, j, k in pairs if j == i])}
    used: set[int] = set()
    for _, i, k in sorted(pairs):
        if i in unsure or k in used or rooms[i] not in todo:
            continue
        used.add(k)
        give(rooms[i], table[k])
    for i, r in enumerate(rooms):
        if i in unsure or r not in todo:
            continue
        near = [x for x in rest if _loose(r, x)]
        if len(near) == 1 and sum(_loose(o, near[0]) for o in todo) == 1:
            give(r, near[0])
    if named:
        set_wall_kinds(model)
    return named


def _mixed(rows: list[Row]) -> bool:
    """Под площадь подходят помещения разного назначения: ванная и кладовая."""
    kinds = {r.type for r in rows}
    return len(kinds) > 1 and not kinds <= SWAPPABLE
