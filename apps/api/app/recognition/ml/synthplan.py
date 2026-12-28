"""Случайные планировки для обучения модели (R3, задача 1, D-076).

Контур режется на прямоугольники помещений, иногда без угла (Г-образная квартира) и с
балконом. Двери по дереву смежности помещений, окна на наружных сторонах. Сборка через
`builder.build`, как у демо-шаблонов, потом:
- толщины по стенам: наружная по сторонам разная, перегородки каждая своя (в наборе до 13
  толщин на план, перегородки от 50 мм);
- иногда косая перегородка через угол помещения;
- проёмы сдвигаются и сужаются, чтобы не заходить на тело примыкающих стен (толщины
  назначаются после `build`, а отступ JAMB считался от осевой линии), иначе выпадают;
- шахты, стояки и колонны в `fixed` у граней стен: на картинке они похожи на стены, но
  в эталонах набора стенами не считаются.
Все размеры кратны 5 мм.
"""

import math
from typing import Any

import numpy as np
from shapely.geometry import LineString, box
from shapely.ops import unary_union

from app.domain.apartment.builder import build
from app.domain.apartment.model import ApartmentModel, Fixed, Opening, Point, Size, Wall

STEP = 50  # шаг сетки контура и разрезов, мм
SIDE = (4500, 12000)  # стороны контура, мм
AREA = (25.0, 110.0)  # площадь контура, м²
ROOMS = (2, 7)
MIN_SIDE = 1500  # сторона помещения не меньше
GRID_SNAP = 300  # разрез ближе к линии соседнего помещения встаёт на неё
L_SHARE = 0.3  # доля Г-образных
BALCONY_SHARE = 0.5
BALCONY_D = (1100, 1600)
BLOCK_SHARE = 0.6  # доля балконных дверей с окном вплотную (балконный блок)
GLAZED_SHARE = 0.4  # из остальных: остекление лоджии во всю ширину, на листе как окно
GLAZED_MIN = 1000  # балконная дверь шире: это остекление, а не полотно
BLOCK_W = (1300, 2400)
BLOCK_DOOR_W = (650, 900)
ARCH_SHARE = 0.25  # доля внутренних проёмов без полотна
DOOR_W = (700, 900)
ENTRY_W = (860, 1100)
WINDOW_W = (600, 2100)
JAMB = 150  # от проёма до угла помещения не меньше
EXT_T = (200, 640)
SPINE_T = (160, 250)
PART_T = (50, 160)
FENCE_T = (80, 200)
SMALL_M2 = 4.5  # помещение меньше: санузел или кладовая
EXT_SIDE_SHARE = 0.4  # доля наружных стен с толщиной не как у остальных
OBLIQUE_SHARE = 0.12  # доля планировок с косой перегородкой
OBLIQUE_LEG = (900, 2200)  # катеты косой перегородки от угла помещения
MIN_W = {"window": 500, "door": 600, "balcony_door": 600, "arch": 600}
FIXED_N = (0, 3)
FIXED_SIZE = {
    "vent_shaft": ((400, 900), (300, 600)),
    "column": ((300, 600), (300, 600)),
    "riser_sewer": ((150, 300), (150, 300)),
}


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
            near = [g for g in grid if abs(g - cut) < GRID_SNAP]
            if near:
                ok = [g for g in near if lo <= g <= hi]
                if not ok:
                    continue  # к линии не подтянуть: стена вышла бы в пару сантиметров
                cut = min(ok, key=lambda g: abs(g - cut))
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
        w, h = _snap(rng.uniform(*SIDE)), _snap(rng.uniform(*SIDE))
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
                    "type": "arch" if rng.random() < ARCH_SHARE else "door",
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
            wide = rng.random() < BLOCK_SHARE + (1 - BLOCK_SHARE) * GLAZED_SHARE
            bw = _width(rng, BLOCK_W, span) if wide else None
            bw = bw or _snap(rng.uniform(700, 900), 10)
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


def _axis(w: Wall) -> tuple[float, float, float, float]:
    return w.start.x, w.start.y, w.end.x, w.end.y


def _on_segment(w: Wall, x: float, y: float, tol: float = 1.0) -> float | None:
    """Расстояние вдоль `w` от её начала до точки, если точка на осевой `w`."""
    ax, ay, bx, by = _axis(w)
    length = math.hypot(bx - ax, by - ay)
    ux, uy = (bx - ax) / length, (by - ay) / length
    t = (x - ax) * ux + (y - ay) * uy
    if not -tol <= t <= length + tol:
        return None
    if abs((x - ax) * uy - (y - ay) * ux) > tol:
        return None
    return t


def _busy(model: ApartmentModel, w: Wall) -> list[tuple[float, float]]:
    """Куски осевой `w`, занятые телом примыкающих стен, с запасом JAMB."""
    ax, ay, bx, by = _axis(w)
    length = math.hypot(bx - ax, by - ay)
    ux, uy = (bx - ax) / length, (by - ay) / length
    out = []
    for c in model.walls:
        if c.id == w.id:
            continue
        cx0, cy0, cx1, cy1 = _axis(c)
        cl = math.hypot(cx1 - cx0, cy1 - cy0)
        dx, dy = (cx1 - cx0) / cl, (cy1 - cy0) / cl
        sin = abs(ux * dy - uy * dx)
        if sin < 0.05:
            continue  # на той же прямой: продолжение, не поперечная
        cos = abs(ux * dx + uy * dy)
        half = c.thickness / (2 * sin) + w.thickness / 2 * cos / sin + JAMB
        # конец поперечной стены на осевой `w` (угол, примыкание буквой Т) или конец `w`
        # на осевой поперечной
        hits = [_on_segment(w, px, py) for px, py in ((cx0, cy0), (cx1, cy1))]
        for px, py in ((ax, ay), (bx, by)):
            if _on_segment(c, px, py) is not None:
                hits.append((px - ax) * ux + (py - ay) * uy)
        out += [(t - half, t + half) for t in hits if t is not None]
    return out


def _oblique_wall(w: Wall) -> bool:
    return w.start.x != w.end.x and w.start.y != w.end.y


def wall_body(model: ApartmentModel) -> Any:
    """Тело стен (мм). Осевая продлевается за конец на полутолщину поперечной стены, в
    которую упирается: угол закрыт, а толстая стена не протыкает тонкую насквозь. Косые
    без продления."""
    pieces = []
    for w in model.walls:
        ax, ay, bx, by = _axis(w)
        length = math.hypot(bx - ax, by - ay)
        ux, uy = (bx - ax) / length, (by - ay) / length
        ext = [0.0, 0.0]
        if not _oblique_wall(w):
            for k, (px, py) in enumerate(((ax, ay), (bx, by))):
                cross = [
                    o.thickness / 2
                    for o in model.walls
                    if o.id != w.id
                    and not _oblique_wall(o)
                    and (o.start.x == o.end.x) != (w.start.x == w.end.x)
                    and _on_segment(o, px, py) is not None
                ]
                ext[k] = max(cross, default=0.0)
        line = LineString(
            [(ax - ux * ext[0], ay - uy * ext[0]), (bx + ux * ext[1], by + uy * ext[1])]
        )
        pieces.append(line.buffer(w.thickness / 2, cap_style="flat"))
    return unary_union(pieces)


def _fit_openings(model: ApartmentModel) -> None:
    """Проём сдвигается и сужается внутрь свободного куска своей стены, иначе выпадает."""
    walls = {w.id: w for w in model.walls}
    kept: list[Opening] = []
    for o in model.openings:
        w = walls[o.wall_id]
        ax, ay, bx, by = _axis(w)
        length = math.hypot(bx - ax, by - ay)
        busy = sorted(_busy(model, w) + [(t0, t1) for t0, t1 in ((-1e9, 50), (length - 50, 1e9))])
        busy += [(k.offset - JAMB, k.offset + k.width + JAMB) for k in kept if k.wall_id == w.id]
        busy.sort()
        free, pos = [], 0.0
        for b0, b1 in busy:
            if b0 > pos:
                free.append((pos, b0))
            pos = max(pos, b1)
        if pos < length:
            free.append((pos, length))
        mid = o.offset + o.width / 2
        # ближайший кусок, куда проём влезает хотя бы минимальной ширины
        free = [f for f in free if f[1] - f[0] >= MIN_W[o.type] + 10]
        best = min(
            free,
            key=lambda f: 0 if f[0] <= mid <= f[1] else min(abs(mid - f[0]), abs(mid - f[1])),
            default=None,
        )
        if best is None:
            continue
        lo = math.ceil(best[0] / 5) * 5
        hi = math.floor(best[1] / 5) * 5
        width = min(o.width, hi - lo)
        if width < MIN_W[o.type]:
            continue
        offset = min(max(int(round((mid - width / 2) / 5) * 5), lo), hi - width)
        kept.append(o.model_copy(update={"offset": offset, "width": width}))
    model.openings = kept


def _balcony_blocks(model: ApartmentModel, rng: np.random.Generator) -> None:
    """Широкий балконный проём режется на дверь и окно вплотную (балконный блок) или
    остаётся остеклением во всю ширину. Режется после подгонки: отступ JAMB между проёмами
    развёл бы дверь и окно."""
    out: list[Opening] = []
    for o in model.openings:
        if o.type != "balcony_door" or o.width <= GLAZED_MIN:
            out.append(o)
            continue
        block = BLOCK_SHARE / (BLOCK_SHARE + (1 - BLOCK_SHARE) * GLAZED_SHARE)
        room = o.width - MIN_W["window"]  # сколько можно отдать двери
        if room < BLOCK_DOOR_W[0] or rng.random() >= block:
            out.append(o)
            continue
        dw = _snap(rng.uniform(BLOCK_DOOR_W[0], min(BLOCK_DOOR_W[1], room)), 5)
        ww = o.width - dw
        first = bool(rng.random() < 0.5)  # дверь у начала стены
        door = o.model_copy(update={"width": dw, "offset": o.offset + (0 if first else ww)})
        win = Opening(
            id=f"{o.id}w",
            wall_id=o.wall_id,
            type="window",
            offset=o.offset + (dw if first else 0),
            width=ww,
            height=1500,
            sill_height=850,
        )
        out += [door, win] if first else [win, door]
    model.openings = out


def _thicknesses(model: ApartmentModel, rng: np.random.Generator) -> None:
    ext = _snap(rng.uniform(*EXT_T), 10)
    spine = _snap(rng.uniform(*SPINE_T), 10)
    part = _snap(rng.uniform(*PART_T), 10)
    fence = _snap(rng.uniform(*FENCE_T), 10)
    for k, wall in enumerate(model.walls):
        if wall.thickness == 150:  # ограждение балкона у builder
            t = fence
        elif wall.kind == "exterior":
            t = ext
            if rng.random() < EXT_SIDE_SHARE:
                t = _snap(min(max(ext * rng.uniform(0.6, 1.3), EXT_T[0]), EXT_T[1]), 10)
        elif wall.kind == "interior":
            t = _snap(spine * rng.uniform(0.85, 1.15), 10)
        else:
            t = _snap(min(max(part * rng.uniform(0.7, 1.4), PART_T[0]), PART_T[1]), 5)
        model.walls[k] = wall.model_copy(update={"thickness": t})


def _oblique(model: ApartmentModel, rng: np.random.Generator) -> None:
    """Косая перегородка через угол помещения: концы на двух его стенах."""
    rooms = [r for r in model.rooms if r.type not in ("balcony", "loggia")]
    for r in rng.permutation(len(rooms)):
        room = rooms[int(r)]
        xs = sorted({p.x for p in room.polygon})
        ys = sorted({p.y for p in room.polygon})
        x0, x1, y0, y1 = xs[0], xs[-1], ys[0], ys[-1]
        if min(x1 - x0, y1 - y0) < 2 * OBLIQUE_LEG[0]:
            continue
        cx, cy = (x0, x1)[int(rng.integers(2))], (y0, y1)[int(rng.integers(2))]
        lx = _snap(rng.uniform(OBLIQUE_LEG[0], min(OBLIQUE_LEG[1], (x1 - x0) / 2)))
        ly = _snap(rng.uniform(OBLIQUE_LEG[0], min(OBLIQUE_LEG[1], (y1 - y0) / 2)))
        a = (cx + (lx if cx == x0 else -lx), cy)
        b = (cx, cy + (ly if cy == y0 else -ly))
        hosts = [
            w
            for w in model.walls
            if _on_segment(w, *a) is not None or _on_segment(w, *b) is not None
        ]
        if len(hosts) < 2:
            continue
        t = _snap(rng.uniform(*PART_T), 5)
        model.walls.append(
            Wall(
                id=f"w{len(model.walls) + 1}",
                start=Point(x=a[0], y=a[1]),
                end=Point(x=b[0], y=b[1]),
                thickness=t,
                kind="partition",
                load_bearing="no",
                material="gypsum",
            )
        )
        return


def _face(model: ApartmentModel, x: float, y: float) -> float:
    """Полутолщина стены, на осевой которой лежит точка (0, если такой нет)."""
    return max(
        (w.thickness / 2 for w in model.walls if _on_segment(w, x, y, tol=2) is not None),
        default=0.0,
    )


def _fixed(model: ApartmentModel, rng: np.random.Generator) -> None:
    """Шахты, стояки и колонны в углах помещений, вплотную к граням стен. Радиаторы builder
    ставит по окнам до сдвига проёмов, поэтому они убираются: под окнами их рисует
    отрисовка."""
    model.fixed = [f for f in model.fixed if f.type != "radiator"]
    rooms = [r for r in model.rooms if r.type not in ("balcony", "loggia")]
    oblique = [w for w in model.walls if w.start.x != w.end.x and w.start.y != w.end.y]
    taken: set[tuple[int, int]] = set()
    body = wall_body(model)
    for k in range(int(rng.integers(FIXED_N[0], FIXED_N[1] + 1))):
        room = rooms[int(rng.integers(len(rooms)))]
        xs = sorted({p.x for p in room.polygon})
        ys = sorted({p.y for p in room.polygon})
        typ = list(FIXED_SIZE)[int(rng.integers(len(FIXED_SIZE)))]
        (w0, w1), (d0, d1) = FIXED_SIZE[typ]
        fw, fd = _snap(rng.uniform(w0, w1), 10), _snap(rng.uniform(d0, d1), 10)
        cx, cy = (xs[0], xs[-1])[int(rng.integers(2))], (ys[0], ys[-1])[int(rng.integers(2))]
        # угол занят другим объектом или срезан косой перегородкой (ревью: шахта под косой)
        if (cx, cy) in taken or any(
            max(abs(e.x - cx), abs(e.y - cy)) <= OBLIQUE_LEG[1] + 300
            for w in oblique
            for e in (w.start, w.end)
        ):
            continue
        taken.add((cx, cy))
        sx = 1 if cx == xs[0] else -1
        sy = 1 if cy == ys[0] else -1
        # грань стены: от угла по осям на полутолщину соседних стен внутрь помещения
        fx = cx + sx * (_face(model, cx, cy + sy * 300) + fw / 2)
        fy = cy + sy * (_face(model, cx + sx * 300, cy) + fd / 2)
        if fw > (xs[-1] - xs[0]) / 3 or fd > (ys[-1] - ys[0]) / 3:
            continue
        px_, py_ = int(round(fx / 5) * 5), int(round(fy / 5) * 5)
        if body.intersection(box(px_ - fw / 2, py_ - fd / 2, px_ + fw / 2, py_ + fd / 2)).area > fw:
            continue  # заходит на стену глубже 1 мм (ступень толщины у угла)
        model.fixed.append(
            Fixed(
                id=f"x{k + 1}",
                type=typ,  # type: ignore[arg-type]
                position=Point(x=px_, y=py_),
                size=Size(w=fw, d=fd),
                room_id=room.id,
            )
        )


def _placeable(rooms: list[dict[str, Any]], opening: dict[str, Any]) -> bool:
    try:
        build({"rooms": rooms, "openings": [opening]})
    except ValueError:
        return False
    return True


def random_plan(seed: int) -> ApartmentModel:
    """Случайная планировка по зерну: одно зерно даёт одну и ту же модель."""
    spec = _spec(seed)
    rng: np.random.Generator = spec.pop("seed_rng")
    # общая сторона помещений бывает разбита на две стены (в узле сходятся три), тогда
    # builder проём на неё не ставит: такие проёмы выпадают
    spec["openings"] = [o for o in spec["openings"] if _placeable(spec["rooms"], o)]
    model = build(spec)
    _thicknesses(model, rng)
    if rng.random() < OBLIQUE_SHARE:
        _oblique(model, rng)
    _fit_openings(model)
    _balcony_blocks(model, rng)
    _fixed(model, rng)
    return model
