"""Сборка ApartmentModel из прямоугольников помещений (по осям стен).

Нужна для демо-шаблонов и тестовых фикстур: описываем планировку коротко в YAML, получаем
полноценную модель со стенами, проёмами, стояками и радиаторами.
"""

import itertools
from collections import defaultdict
from typing import Any

from app.domain.apartment.geometry import attach_nodes, recompute, total_area_m2
from app.domain.apartment.model import (
    OUTDOOR_ROOMS,
    ROOM_LABELS,
    ApartmentModel,
    Fixed,
    Meta,
    Opening,
    Point,
    Room,
    Size,
    Wall,
)

EXTERIOR_T = 300
SPINE_T = 200
PARTITION_T = 100
OUTDOOR_T = 150

Seg = tuple[tuple[int, int], tuple[int, int]]


def _norm(a: tuple[int, int], b: tuple[int, int]) -> Seg:
    return (a, b) if a <= b else (b, a)


def _rect_edges(r: dict) -> dict[str, Seg]:
    x0, y0, x1, y1 = r["x0"], r["y0"], r["x1"], r["y1"]
    return {
        "N": ((x0, y0), (x1, y0)),
        "S": ((x0, y1), (x1, y1)),
        "W": ((x0, y0), (x0, y1)),
        "E": ((x1, y0), (x1, y1)),
    }


SANITARY = ("bathroom", "toilet", "bathroom_combined")


def _default_swing(o: dict[str, Any], w: Wall, rects: dict[str, dict[str, Any]]) -> str:
    """Дверь между помещениями открывается в комнату, а дверь санузла наружу (в коридор).
    Входная дверь открывается наружу из квартиры."""
    if "between" in o:
        a, b = (rects[x] for x in o["between"])
        target = a if b.get("type") in SANITARY else b
        inside = True
    else:
        target, inside = rects[o["room"]], False
    ux, uy = w.end.x - w.start.x, w.end.y - w.start.y
    nx, ny = -uy, ux
    cx = (target["x0"] + target["x1"]) / 2 - w.start.x
    cy = (target["y0"] + target["y1"]) / 2 - w.start.y
    toward = cx * nx + cy * ny > 0
    return "left_in" if toward == inside else "left_out"


def build(spec: dict[str, Any]) -> ApartmentModel:
    rooms_spec: list[dict] = spec["rooms"]
    xs = sorted({v for r in rooms_spec for v in (r["x0"], r["x1"])})
    ys = sorted({v for r in rooms_spec for v in (r["y0"], r["y1"])})

    # элементарные отрезки по сетке и какие помещения их касаются
    owners: dict[Seg, list[str]] = defaultdict(list)
    for r in rooms_spec:
        for side, ((ax, ay), (bx, by)) in _rect_edges(r).items():
            del side
            if ay == by:
                cuts = [x for x in xs if min(ax, bx) <= x <= max(ax, bx)]
                for c0, c1 in itertools.pairwise(cuts):
                    owners[_norm((c0, ay), (c1, ay))].append(r["id"])
            else:
                cuts = [y for y in ys if min(ay, by) <= y <= max(ay, by)]
                for c0, c1 in itertools.pairwise(cuts):
                    owners[_norm((ax, c0), (ax, c1))].append(r["id"])
    rtype = {r["id"]: r["type"] for r in rooms_spec}
    spine_y = spec.get("spine_y")

    def classify(seg: Seg, own: list[str]) -> tuple[str, int, str]:
        outdoor = [o for o in own if rtype[o] in OUTDOOR_ROOMS]
        if len(own) == 1:
            if outdoor:
                return "exterior", OUTDOOR_T, "unknown"
            return "exterior", EXTERIOR_T, "yes"
        if outdoor:
            return "exterior", EXTERIOR_T, "yes"
        if spine_y is not None and seg[0][1] == seg[1][1] == spine_y:
            return "interior", SPINE_T, "yes"
        return "partition", PARTITION_T, "no"

    segs = {s: (classify(s, o), tuple(sorted(o))) for s, o in owners.items()}

    # склейка соседних отрезков на одной прямой, если в точке стыка нет других стен
    degree: dict[tuple[int, int], int] = defaultdict(int)
    for a, b in segs:
        degree[a] += 1
        degree[b] += 1
    merged: list[tuple[Seg, tuple]] = []
    used: set[Seg] = set()
    for s in sorted(segs):
        if s in used:
            continue
        used.add(s)
        (a, b), cls = s, segs[s][0]
        horizontal = a[1] == b[1]
        while True:
            nxt = next(
                (
                    t
                    for t in segs
                    if t not in used
                    and t[0] == b
                    and segs[t][0] == cls
                    and (t[0][1] == t[1][1]) == horizontal
                    and degree[b] == 2
                ),
                None,
            )
            if nxt is None:
                break
            used.add(nxt)
            b = nxt[1]
        merged.append(((a, b), cls))

    walls: list[Wall] = []
    for i, ((a, b), (kind, t, lb)) in enumerate(merged, 1):
        walls.append(
            Wall(
                id=f"w{i}",
                start=Point(x=a[0], y=a[1]),
                end=Point(x=b[0], y=b[1]),
                thickness=t,
                kind=kind,
                load_bearing=lb,  # type: ignore[arg-type]
                material="concrete" if lb == "yes" else "gypsum",
            )
        )

    def wall_for(p: tuple[int, int], q: tuple[int, int]) -> tuple[Wall, int, int]:
        """Стена, на которой лежит отрезок p-q, и смещения его концов от начала стены."""
        for w in walls:
            if w.start.x == w.end.x == p[0] == q[0] or w.start.y == w.end.y == p[1] == q[1]:
                horizontal = w.start.y == w.end.y
                lo, hi = (w.start.x, w.end.x) if horizontal else (w.start.y, w.end.y)
                a, b = (p[0], q[0]) if horizontal else (p[1], q[1])
                if lo <= min(a, b) and max(a, b) <= hi:
                    return w, min(a, b) - lo, max(a, b) - lo
        raise ValueError(f"нет стены для {p}-{q}")

    rects = {r["id"]: r for r in rooms_spec}
    openings: list[Opening] = []
    fixed: list[Fixed] = []
    for i, o in enumerate(spec.get("openings", []), 1):
        if "between" in o:
            ra, rb = (rects[x] for x in o["between"])
            ea, eb = _rect_edges(ra), _rect_edges(rb)
            shared = None
            for sa in ea.values():
                for sb in eb.values():
                    (a0, a1), (b0, b1) = sa, sb
                    if a0[1] == a1[1] == b0[1] == b1[1]:
                        lo, hi = (
                            max(min(a0[0], a1[0]), min(b0[0], b1[0])),
                            min(max(a0[0], a1[0]), max(b0[0], b1[0])),
                        )
                        if hi - lo > 0:
                            shared = ((lo, a0[1]), (hi, a0[1]))
                    elif a0[0] == a1[0] == b0[0] == b1[0]:
                        lo, hi = (
                            max(min(a0[1], a1[1]), min(b0[1], b1[1])),
                            min(max(a0[1], a1[1]), max(b0[1], b1[1])),
                        )
                        if hi - lo > 0:
                            shared = ((a0[0], lo), (a0[0], hi))
            if shared is None:
                raise ValueError(f"помещения {o['between']} не соседние")
            p, q = shared
        else:
            p, q = _rect_edges(rects[o["room"]])[o["side"]]
        w, s0, s1 = wall_for(p, q)
        width = o["width"]
        offset = s0 + (s1 - s0 - width) // 2 + o.get("shift", 0)
        typ = o["type"]
        is_window = typ in ("window", "balcony_door")
        op = Opening(
            id=f"{'o' if is_window else 'd'}{i}",
            type=typ,
            wall_id=w.id,
            offset=offset,
            width=width,
            height=o.get("height", 1500 if typ == "window" else 2100),
            sill_height=o.get("sill", 850 if typ == "window" else 0),
            swing=o.get("swing", "none" if is_window else _default_swing(o, w, rects)),
            radiator_below=typ == "window",
        )
        openings.append(op)
        if typ == "window":
            horizontal = w.start.y == w.end.y
            side_room = rects[o["room"]]
            cx = (side_room["x0"] + side_room["x1"]) / 2
            cy = (side_room["y0"] + side_room["y1"]) / 2
            inset = w.thickness // 2 + 100
            if horizontal:
                px = w.start.x + offset + width // 2
                py = w.start.y + (inset if cy > w.start.y else -inset)
                size = Size(w=max(width - 200, 400), d=100)
            else:
                py = w.start.y + offset + width // 2
                px = w.start.x + (inset if cx > w.start.x else -inset)
                size = Size(w=100, d=max(width - 200, 400))
            fixed.append(
                Fixed(
                    id=f"rad{i}",
                    type="radiator",
                    position=Point(x=round(px), y=round(py)),
                    size=size,
                    wall_id=w.id,
                    room_id=o["room"],
                )
            )

    for j, f in enumerate(spec.get("fixed", []), 1):
        r = rects[f["room"]]
        w_, d_ = f.get("w", 250), f.get("d", 250)
        corner = f.get("corner", "NE")
        m = 150 + w_ // 2
        x = r["x1"] - m if "E" in corner else r["x0"] + m
        y = r["y0"] + m if "N" in corner else r["y1"] - m
        fixed.append(
            Fixed(
                id=f"f{j}",
                type=f["type"],
                position=Point(x=x, y=y),
                size=Size(w=w_, d=d_),
                room_id=f["room"],
            )
        )

    rooms = []
    for n, r in enumerate(rooms_spec, 1):
        x0, y0, x1, y1 = r["x0"], r["y0"], r["x1"], r["y1"]
        rooms.append(
            Room(
                id=r["id"],
                number=f"{n:02d}",
                name=r.get("name") or ROOM_LABELS[r["type"]],
                type=r["type"],
                polygon=[
                    Point(x=x0, y=y0),
                    Point(x=x1, y=y0),
                    Point(x=x1, y=y1),
                    Point(x=x0, y=y1),
                ],
            )
        )
    model = ApartmentModel(
        meta=Meta(source="template", ceiling_height=spec.get("ceiling", 2700)),
        walls=walls,
        openings=openings,
        rooms=rooms,
        fixed=fixed,
    )
    attach_nodes(model)
    recompute(model)
    model.meta.declared_area_m2 = total_area_m2(model)
    return model
