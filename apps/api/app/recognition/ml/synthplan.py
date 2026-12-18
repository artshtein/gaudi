"""Случайные планировки для обучения модели (R3, задача 1, D-076).

Контур режется на прямоугольники помещений, иногда без угла (Г-образная квартира) и с
балконом. Двери по дереву смежности помещений, окна на наружных сторонах, толщины стен
случайные. Сборка через `builder.build`, как у демо-шаблонов. Все размеры кратны 5 мм.
"""

from typing import Any

import numpy as np

from app.domain.apartment.builder import build
from app.domain.apartment.model import ApartmentModel

STEP = 50  # шаг сетки контура и разрезов, мм
SIDE = (4500, 12000)  # стороны контура, мм
AREA = (25.0, 110.0)  # площадь контура, м²
ROOMS = (2, 7)
MIN_SIDE = 1500  # сторона помещения не меньше
GRID_SNAP = 300  # разрез ближе к линии соседнего помещения встаёт на неё
L_SHARE = 0.3  # доля Г-образных
BALCONY_SHARE = 0.35
BALCONY_D = (1100, 1600)
DOOR_W = (700, 900)
ENTRY_W = (860, 1100)
WINDOW_W = (600, 2100)
JAMB = 150  # от проёма до угла помещения не меньше
EXT_T = (200, 640)
SPINE_T = (160, 250)
PART_T = (80, 160)
FENCE_T = (80, 200)
SMALL_M2 = 4.5  # помещение меньше: санузел или кладовая


def _snap(v: float, step: int = STEP) -> int:
    return int(round(v / step) * step)


def _split(rects: list[list[int]], n: int, rng: np.random.Generator) -> list[list[int]]:
    """Режем самое большое помещение поперёк длинной стороны, пока не наберётся n."""
    for _ in range(n * 6):
        if len(rects) >= n:
            break
        rects.sort(key=lambda r: (r[2] - r[0]) * (r[3] - r[1]), reverse=True)
        for i, (x0, y0, x1, y1) in enumerate(rects):
            w, h = x1 - x0, y1 - y0
            along_x = w >= h if rng.random() < 0.8 else w < h
            size = w if along_x else h
            if size < 2 * MIN_SIDE:
                continue
            cut = _snap((x0 if along_x else y0) + size * rng.uniform(0.3, 0.7))
            lo = (x0 if along_x else y0) + MIN_SIDE
            hi = (x1 if along_x else y1) - MIN_SIDE
            cut = min(max(cut, lo), hi)
            # разрез рядом с линией соседнего помещения встаёт на неё: иначе между ними
            # стена в пару сантиметров (зерно 33)
            grid = {v for r in rects for v in ((r[0], r[2]) if along_x else (r[1], r[3]))}
            near = [g for g in grid if abs(g - cut) < GRID_SNAP and lo <= g <= hi]
            if near:
                cut = min(near, key=lambda g: abs(g - cut))
            if along_x:
                rects[i : i + 1] = [[x0, y0, cut, y1], [cut, y0, x1, y1]]
            else:
                rects[i : i + 1] = [[x0, y0, x1, cut], [x0, cut, x1, y1]]
            break
        else:
            break
    return rects


def _shared(a: list[int], b: list[int]) -> tuple[str, int] | None:
    """Общая сторона двух помещений: ориентация и длина."""
    if a[2] == b[0] or b[2] == a[0]:
        n = min(a[3], b[3]) - max(a[1], b[1])
        return ("v", n) if n > 0 else None
    if a[3] == b[1] or b[3] == a[1]:
        n = min(a[2], b[2]) - max(a[0], b[0])
        return ("h", n) if n > 0 else None
    return None


def _outer_sides(r: list[int], rects: list[list[int]]) -> dict[str, int]:
    """Стороны помещения на наружном контуре (не касаются другого помещения): длина."""
    x0, y0, x1, y1 = r
    out = {}
    for side, (a, b, fixed, horiz) in {
        "N": (x0, x1, y0, True),
        "S": (x0, x1, y1, True),
        "W": (y0, y1, x0, False),
        "E": (y0, y1, x1, False),
    }.items():
        touch = 0
        for o in rects:
            if o is r:
                continue
            # сосед по другую сторону: его противоположная сторона на той же линии
            other = {"N": o[3], "S": o[1], "W": o[2], "E": o[0]}[side]
            if other != fixed:
                continue
            if horiz:
                touch += max(0, min(b, o[2]) - max(a, o[0]))
            else:
                touch += max(0, min(b, o[3]) - max(a, o[1]))
        if touch == 0:
            out[side] = b - a
    return out


def _types(rects: list[list[int]], rng: np.random.Generator) -> list[str]:
    area = [(r[2] - r[0]) * (r[3] - r[1]) / 1e6 for r in rects]
    order = sorted(range(len(rects)), key=lambda i: -area[i])
    types = ["bedroom"] * len(rects)
    types[order[0]] = "kitchen_living" if rng.random() < 0.5 else "living"
    if len(rects) >= 3:
        types[order[1]] = "kitchen" if types[order[0]] == "living" else "bedroom"
    small = [i for i in order if area[i] < SMALL_M2]
    for k, i in enumerate(small):
        types[i] = ("bathroom_combined", "toilet", "storage")[min(k, 2)]
    return types


def _hall(rects: list[list[int]], types: list[str]) -> int:
    """Прихожая: помещение с наибольшим числом соседей среди не санузлов."""
    deg = [
        sum(1 for j, o in enumerate(rects) if j != i and _shared(r, o)) for i, r in enumerate(rects)
    ]
    cand = [i for i, t in enumerate(types) if t not in ("bathroom_combined", "toilet")]
    return max(cand or range(len(rects)), key=lambda i: deg[i])


def _width(rng: np.random.Generator, lo_hi: tuple[int, int], room: int) -> int | None:
    hi = min(lo_hi[1], room - 2 * JAMB)
    if hi < lo_hi[0]:
        return None
    return _snap(rng.uniform(lo_hi[0], hi), 10)


def _shift(rng: np.random.Generator, side: int, width: int) -> int:
    free = (side - width) // 2 - JAMB
    return _snap(rng.uniform(-free, free), 10) if free > 0 else 0


def _spec(seed: int) -> dict[str, Any]:
    rng = np.random.default_rng(seed)
    while True:
        w, h = _snap(rng.uniform(*SIDE)), _snap(rng.uniform(SIDE[0], 10000))
        if AREA[0] <= w * h / 1e6 <= AREA[1]:
            break
    n = int(rng.integers(ROOMS[0], ROOMS[1] + 1))
    rects = _split([[0, 0, w, h]], n, rng)
    if len(rects) >= 4 and rng.random() < L_SHARE:
        corners = [
            i for i, r in enumerate(rects) if (r[0] == 0 or r[2] == w) and (r[1] == 0 or r[3] == h)
        ]
        rects.pop(int(rng.choice(corners)))
    types = _types(rects, rng)
    hall = _hall(rects, types)
    if types[hall] not in ("kitchen_living", "living"):
        types[hall] = "hallway"
    rooms = [
        {"id": f"r{i + 1}", "type": t, "x0": r[0], "y0": r[1], "x1": r[2], "y1": r[3]}
        for i, (r, t) in enumerate(zip(rects, types, strict=True))
    ]
    openings: list[dict[str, Any]] = []
    # двери: дерево от прихожей по общим сторонам, где дверь помещается
    seen, queue = {hall}, [hall]
    while queue:
        i = queue.pop(0)
        for j in rng.permutation(len(rects)):
            j = int(j)
            if j in seen:
                continue
            sh = _shared(rects[i], rects[j])
            if not sh:
                continue
            dw = _width(rng, DOOR_W, sh[1])
            if dw is None:
                continue
            seen.add(j)
            queue.append(j)
            openings.append(
                {
                    "type": "door",
                    "between": [f"r{i + 1}", f"r{j + 1}"],
                    "width": dw,
                    "shift": _shift(rng, sh[1], dw),
                }
            )
    outer = [_outer_sides(r, rects) for r in rects]
    used: set[tuple[int, str]] = set()
    sides = sorted(outer[hall].items(), key=lambda kv: -kv[1])
    for side, length in sides:
        ew = _width(rng, ENTRY_W, length)
        if ew:
            openings.append(
                {
                    "type": "door",
                    "room": f"r{hall + 1}",
                    "side": side,
                    "width": ew,
                    "shift": _shift(rng, length, ew),
                }
            )
            used.add((hall, side))
            break
    # балкон у стороны N жилой комнаты: дверь балконного блока и окно рядом
    balcony = None
    if rng.random() < BALCONY_SHARE:
        cand = [
            i
            for i, t in enumerate(types)
            if t in ("living", "kitchen_living", "bedroom", "kitchen")
            and "N" in outer[i]
            and (i, "N") not in used
            and outer[i]["N"] >= 2400
        ]
        if cand:
            i = int(rng.choice(cand))
            r = rects[i]
            d = _snap(rng.uniform(*BALCONY_D))
            balcony = len(rooms)
            rooms.append(
                {
                    "id": f"r{balcony + 1}",
                    "type": "balcony",
                    "x0": r[0],
                    "y0": r[1] - d,
                    "x1": r[2],
                    "y1": r[1],
                }
            )
            span = r[2] - r[0]
            bw = _snap(rng.uniform(700, 900), 10)
            openings.append(
                {
                    "type": "balcony_door",
                    "between": [f"r{i + 1}", f"r{balcony + 1}"],
                    "width": bw,
                    "shift": _shift(rng, span, bw),
                }
            )
            used.add((i, "N"))
    for i, t in enumerate(types):
        if t in ("bathroom_combined", "toilet", "storage", "hallway"):
            continue
        for side, length in outer[i].items():
            if (i, side) in used or rng.random() < 0.35:
                continue
            ww = _width(rng, WINDOW_W, length)
            if ww is None:
                continue
            openings.append(
                {
                    "type": "window",
                    "room": f"r{i + 1}",
                    "side": side,
                    "width": ww,
                    "shift": _shift(rng, length, ww),
                }
            )
    return {"rooms": rooms, "openings": openings, "seed_rng": rng}


def random_plan(seed: int) -> ApartmentModel:
    """Случайная планировка по зерну: одно зерно даёт одну и ту же модель."""
    spec = _spec(seed)
    rng: np.random.Generator = spec.pop("seed_rng")
    model = build(spec)
    ext = _snap(rng.uniform(*EXT_T), 10)
    spine = _snap(rng.uniform(*SPINE_T), 10)
    part = _snap(rng.uniform(*PART_T), 10)
    fence = _snap(rng.uniform(*FENCE_T), 10)
    for k, wall in enumerate(model.walls):
        if wall.thickness == 150:  # ограждение балкона у builder
            t = fence
        elif wall.kind == "exterior":
            t = ext
        elif wall.kind == "interior":
            t = spine
        else:
            t = part if rng.random() < 0.8 else spine
        model.walls[k] = wall.model_copy(update={"thickness": t})
    return model
