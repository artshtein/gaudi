"""Шаг 8 пайплайна: выводы воды и канализации (план G4, задача 2; docs/GENERATOR.md 3).

Вывод ставится на стене за прибором: стена + offset + высоты отдельных выводов (холодная, горячая,
канализация). Посудомойка и стиральная на кухне рядом с мойкой подключаются под мойкой.
Стояк: ближайший стояк канализации в помещении или в нише за его стеной.
"""

from typing import Any

from app.domain.apartment.model import ApartmentModel
from app.generator.analyze import SEWER_REACH_MM, RoomPlan
from app.generator.checks import ROT_SIDE, footprint
from app.generator.design import DesignModel, Furniture, Outlet, Plumbing, Point
from app.generator.geom import SIDES, Side, fixed_rect, side_length, side_point, world_to_local
from app.generator.rules import rule
from app.generator.walls import NEAR_WALL, Spot, fit, free_spans, to_wall

FIXTURE = {
    "bath": "bath",
    "shower": "shower",
    "bath_sink": "sink",
    "toilet_wall_hung": "toilet",
    "toilet_floor": "toilet",
    "bidet": "bidet",
    "washer": "washer",
    "kitchen_sink": "kitchen_sink",
    "kitchen_dishwasher": "dishwasher",
    "kitchen_washer": "washer",
}
RULE_KEY = {"kitchen_washer": "washer"}  # стиральная на кухне с теми же высотами
FROM_SINK = ("kitchen_dishwasher", "kitchen_washer")
NAMES = {
    "bath": "ванна",
    "shower": "душ",
    "sink": "раковина",
    "toilet": "унитаз",
    "bidet": "биде",
    "washer": "стиральная машина",
    "kitchen_sink": "мойка",
    "dishwasher": "посудомоечная машина",
    "towel_rail": "полотенцесушитель",
}


def _r(path: str) -> int:
    return int(rule("plumbing", path))


def _wall_of(plan: RoomPlan, f: Furniture) -> tuple[Side, int, int]:
    """Сторона, к которой прибор стоит спинкой (или ближайшая), и его участок вдоль неё."""
    r = footprint(f)
    side = ROT_SIDE[f.rotation]
    t0, t1, d0, _ = world_to_local(plan.rect, side, r)
    if d0 <= NEAR_WALL:
        return side, t0, t1
    best = min(
        ((*world_to_local(plan.rect, s, r), s) for s in SIDES if s in plan.wall_ids),
        key=lambda x: x[2],
    )
    return best[4], best[0], best[1]  # type: ignore[return-value]


def _outlets(key: str) -> list[Outlet]:
    rk = RULE_KEY.get(key, key)
    big = key.startswith("toilet") or key == "bidet"
    out: list[Outlet] = []
    water_h = _r(f"outlet.{rk}.water_h")
    out.append(Outlet(kind="cold", h=water_h, d_mm=20))
    if key not in ("toilet_wall_hung", "toilet_floor", "washer", "kitchen_washer"):
        out.append(Outlet(kind="hot", h=water_h, d_mm=20))
    d = _r("diameter.toilet") if big else _r("diameter.other")
    out.append(Outlet(kind="sewer", h=_r(f"outlet.{rk}.sewer_h"), d_mm=d))
    return out


def _riser(m: ApartmentModel, plan: RoomPlan, p: tuple[int, int]) -> str | None:
    best: tuple[float, str] | None = None
    for fx in m.fixed:
        if fx.type != "riser_sewer":
            continue
        fr = fixed_rect(fx)
        if fr.distance(plan.rect) > SEWER_REACH_MM:
            continue
        cx, cy = fr.center
        d = abs(cx - p[0]) + abs(cy - p[1])
        if best is None or d < best[0]:
            best = (d, fx.id)
    return best[1] if best else None


def place(
    m: ApartmentModel, plans: dict[str, RoomPlan], design: DesignModel, profile: dict[str, Any]
) -> tuple[list[Plumbing], list[str]]:
    out: list[Plumbing] = []
    todo: list[str] = []
    no_riser: set[str] = set()
    sinks = [f for f in design.furniture if f.type == "kitchen_sink"]

    def add(
        plan: RoomPlan, fixture: str, side: Side, t: int, outlets: list[Outlet], why: str
    ) -> None:
        wall_id, offset = to_wall(m, plan, Spot(side, t))
        x, y = side_point(plan.rect, side, t)
        riser = _riser(m, plan, (x, y)) if any(o.kind == "sewer" for o in outlets) else None
        if riser is None and any(o.kind == "sewer" for o in outlets):
            no_riser.add(plan.room.name)
        sewer = [o.h for o in outlets if o.kind == "sewer"]
        out.append(
            Plumbing(
                id=f"pl{len(out) + 1}",
                fixture=fixture,  # type: ignore[arg-type]
                position=Point(x=x, y=y),
                riser_id=riser,
                outlet_h=sewer[0] if sewer else (outlets[0].h if outlets else 0),
                room_id=plan.room.id,
                wall_id=wall_id,
                offset=offset,
                outlets=outlets,
                why=why,
            )
        )

    for f in design.furniture:
        fixture = FIXTURE.get(f.type)
        plan = plans.get(f.room_id)
        if fixture is None or plan is None or not plan.is_rect:
            continue
        side, t0, t1 = _wall_of(plan, f)
        c = (t0 + t1) // 2
        if f.type in FROM_SINK and sinks:
            fx, fy = footprint(f).center
            near = min(
                abs(footprint(s).center[0] - fx) + abs(footprint(s).center[1] - fy) for s in sinks
            )
            if near <= _r("from_sink_max"):
                add(plan, fixture, side, c, [], "подключить под мойкой")
                continue
        if f.type == "bath":
            # смеситель у торца ванны, ближнего к стояку
            ends = (t0 + 150, t1 - 150)
            pts = [side_point(plan.rect, side, t) for t in ends]
            sewer = plan.sewer
            c = min(ends, key=lambda t: _dist(pts[ends.index(t)], sewer)) if sewer else ends[0]
        add(plan, fixture, side, c, _outlets(f.type), NAMES.get(fixture, fixture))
    _towel_rails(m, plans, design, add)
    for name in sorted(no_riser):
        todo.append(f"«{name}»: стояк канализации не найден в обмере, уточнить подключение")
    return out, todo


def _dist(a: tuple[int, int], b: tuple[int, int]) -> int:
    return abs(a[0] - b[0]) + abs(a[1] - b[1])


def _towel_rails(
    m: ApartmentModel, plans: dict[str, RoomPlan], design: DesignModel, add: Any
) -> None:
    """Водяной полотенцесушитель на свободной стене у ванны или душа."""
    h = _r("outlet.towel_rail.water_h")
    for rid, plan in plans.items():
        if not plan.is_rect:
            continue
        wet = [f for f in design.furniture if f.room_id == rid and f.type in ("bath", "shower")]
        if not wet:
            continue
        spans = free_spans(plan, design.furniture, 0)  # стена без мебели до пола
        target = footprint(wet[0]).center
        best: tuple[int, Side, int] | None = None
        for side, sp in spans.items():
            L = side_length(plan.rect, side)
            for t in range(300, L - 300 + 1, 100):
                c = fit(sp, t, 600)
                if c is None:
                    continue
                d = _dist(side_point(plan.rect, side, c), target)
                if best is None or d < best[0]:
                    best = (d, side, c)
        if best:
            outlets = [Outlet(kind="hot", h=h, d_mm=20), Outlet(kind="hot", h=h + 500, d_mm=20)]
            add(plan, "towel_rail", best[1], best[2], outlets, "полотенцесушитель")
