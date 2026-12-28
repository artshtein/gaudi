"""Свет и выключатели (план G3, задача 3; docs/GENERATOR.md 3.2).

Свет: общий по анкете (люстра, точечные, трек; «только лампы» дают торшеры у розеток) и локальный
от мебели (бра у кровати, подсветка столешницы, подвес над столом, свет у рабочего стола и у
зеркала). Выключатели: у двери со стороны ручки, санузел снаружи, проходные в спальне и в длинном
коридоре, мастер-выключатель у входа.
"""

from dataclasses import dataclass
from math import ceil
from typing import Any, Literal

from app.domain.apartment.model import ApartmentModel
from app.generator.analyze import Gap, RoomPlan, entry_doors
from app.generator.checks import DOUBLE_BEDS, ROT_SIDE, SINGLE_BEDS, footprint
from app.generator.design import DesignModel, Furniture, Light, Point, Socket, Switch
from app.generator.geom import (
    SIDES,
    Rect,
    Side,
    local_to_world,
    side_length,
    to_side,
    world_to_local,
)
from app.generator.plan.measure import along
from app.generator.rules import rule
from app.generator.sockets import BATH_ROOMS, HALL_ROOMS, SOFAS, WET_ITEMS, block_w
from app.generator.walls import NEAR_WALL, Spot, cut, fit, free_spans, from_wall, to_wall
from app.generator.zoning import HABITABLE

LightKind = Literal["ceiling", "spot", "pendant", "track", "wall", "led_strip", "floor"]
LIT_ROOMS = (*HABITABLE, "kitchen", "kitchen_living", *HALL_ROOMS, *BATH_ROOMS, "storage",
             "wardrobe")  # fmt: skip
SCENE_ROOMS = (*HABITABLE, "kitchen", "kitchen_living")  # здесь ≥ 2 сценариев
BEDS = (*DOUBLE_BEDS, *(b for b in SINGLE_BEDS if b != "cot"))
DINING = ("dining_2", "dining_4", "dining_6", "dining_8")
SWITCH_W = 80
BRA_GAP = 200  # между соседними бра, чтобы плафоны не касались


def _r(path: str) -> int:
    return int(rule("electric", path))


def _inward(rect: Rect, side: Side, t: int, d: int) -> Point:
    r = local_to_world(rect, side, t, t + 1, d, d + 1)
    return Point(x=r.x0, y=r.y0)


def _at_wall(rect: Rect, f: Furniture) -> tuple[Side, int, int] | None:
    side = ROT_SIDE[f.rotation]
    t0, t1, d0, _ = world_to_local(rect, side, footprint(f))
    return (side, t0, t1) if d0 <= NEAR_WALL else None


def _cct(room_type: str, scenario: str, profile: dict[str, Any]) -> int:
    temp = profile.get("light", {}).get("temp") or {}
    rest = int(temp.get("rest") or _r("light.cct_rest_k"))
    work = int(temp.get("work") or _r("light.cct_work_k"))
    if scenario == "work":
        return work
    if room_type in (*BATH_ROOMS, "kitchen", *HALL_ROOMS):
        return max(rest, _r("light.cct_kitchen_bath_k"))
    return rest


@dataclass
class _Lights:
    plan: RoomPlan
    profile: dict[str, Any]
    out: list[Light]

    def add(self, kind: LightKind, p: Point, scenario: str, h: int | None = None) -> Light:
        room = self.plan.room
        light = Light(
            id=f"l{len(self.out) + 1}",
            room_id=room.id,
            kind=kind,
            position=p,
            h=h,
            scenario=scenario,  # type: ignore[arg-type]
            cct_k=_cct(room.type, scenario, self.profile),
        )
        self.out.append(light)
        return light

    def bra(
        self, own: list[Furniture], side: Side, t: int, scenario: str, limit: int
    ) -> Light | None:
        """Настенный светильник у точки t: только на глухой стене, не в проёме и не вплотную
        к другому. None, если в пределах limit места нет."""
        h = _r("light.bra_h")
        spans = free_spans(self.plan, own, h).get(side, [])
        for x in self.out:
            if x.room_id == self.plan.room.id and x.kind == "wall":
                q = Rect(x.position.x, x.position.y, x.position.x + 1, x.position.y + 1)
                t0, _, d0, _ = world_to_local(self.plan.rect, side, q)
                if d0 <= NEAR_WALL:
                    spans = cut(spans, t0 - BRA_GAP, t0 + BRA_GAP)
        c = fit(spans, t, 0)
        if c is None or abs(c - t) > limit:
            return None
        return self.add("wall", _inward(self.plan.rect, side, c, 50), scenario, h)


def _general(L: _Lights, style: list[str], floor_at: list[Point]) -> None:
    rect, t = L.plan.rect, L.plan.room.type
    lamps_only = "lamps_only" in style and t in HABITABLE
    if lamps_only:
        for p in floor_at[:2]:
            L.add("floor", p, "general")
        if floor_at:
            return
    if t in (*BATH_ROOMS, *HALL_ROOMS) or "spots" in style:
        edge = _r("light.spot_from_wall")
        step = _r("light.spot_step")

        def axis(a: int, b: int) -> list[int]:
            span = b - a - 2 * edge
            if b - a < step:
                return [(a + b) // 2]
            n = max(1, ceil(span / step)) + 1
            return [a + edge + span * i // (n - 1) for i in range(n)]

        for x in axis(rect.x0, rect.x1):
            for y in axis(rect.y0, rect.y1):
                L.add("spot", Point(x=x, y=y), "general")
        return
    cx, cy = rect.center
    kind: LightKind = "track" if "tracks" in style and "chandeliers" not in style else "ceiling"
    L.add(kind, Point(x=cx, y=cy), "general")


def _bed_ends(rect: Rect, bed: Furniture) -> list[tuple[Side, int, int]]:
    """Стороны кровати, к которым подходят: (сторона, край, направление наружу)."""
    at = _at_wall(rect, bed)
    if at is None:
        return []
    side, t0, t1 = at
    ends = [(side, t0, -1), (side, t1, 1)]
    if bed.type in DOUBLE_BEDS:
        return ends
    length = side_length(rect, side)
    return [max(ends, key=lambda e: e[1] if e[2] < 0 else length - e[1])]


def lights(
    m: ApartmentModel,
    plans: dict[str, RoomPlan],
    design: DesignModel,
    sockets: list[Socket],
    profile: dict[str, Any],
) -> list[Light]:
    out: list[Light] = []
    light = profile.get("light", {})
    style = list(light.get("ceiling") or [])
    reading = profile.get("bedroom", {}).get("reading_light", "sometimes")
    for rid, plan in plans.items():
        if not plan.has_zone or plan.room.type not in LIT_ROOMS:
            continue
        rect = plan.rect
        L = _Lights(plan, profile, out)
        own = [f for f in design.furniture if f.room_id == rid]
        # торшеры у розеток общего назначения (свет «только лампы» и вечерний сценарий)
        floor_at = []
        for s in sockets:
            if s.room_id == rid and s.purpose in ("general", "window") and s.h <= 300:
                got = from_wall(m, plan, s.wall_id, s.offset)
                if got:
                    floor_at.append(_inward(rect, got[0], got[1], 300))
        _general(L, style, floor_at)
        for f in own:
            at = _at_wall(rect, f)
            if f.type in BEDS and (reading != "no" or f.type not in DOUBLE_BEDS):
                for side, t, sign in _bed_ends(rect, f):
                    if not L.bra(own, side, t + sign * 250, "local", 250) and at:
                        # сбоку дверь или шкаф: над самой кроватью, у того же края
                        L.bra(own, side, t - sign * 100, "local", (at[2] - at[1]) // 2)
            elif f.type in ("desk", "kids_desk") and at:
                L.bra(own, at[0], (at[1] + at[2]) // 2, "work", (at[2] - at[1]) // 2)
            elif f.type in DINING:
                cx, cy = footprint(f).center
                L.add("pendant", Point(x=cx, y=cy), "local")
            elif f.type == "bath_sink" and at:
                L.add("wall", _inward(rect, at[0], (at[1] + at[2]) // 2, 50), "local",
                      _r("socket.mirror_out_h"))  # fmt: skip
        runs: dict[Side, list[tuple[int, int]]] = {}
        for f in own:
            if f.type.startswith("kitchen_") and f.type != "kitchen_fridge":
                at = _at_wall(rect, f)
                if at:
                    runs.setdefault(at[0], []).append((at[1], at[2]))
        for side, parts in runs.items():
            t0, t1 = min(a for a, _ in parts), max(b for _, b in parts)
            L.add("led_strip", _inward(rect, side, (t0 + t1) // 2, 300), "work",
                  _r("light.counter_strip_h"))  # fmt: skip
        if plan.room.type in SCENE_ROOMS:
            scenes = {x.scenario for x in out if x.room_id == rid}
            if len(scenes) < int(rule("electric", "light.min_scenarios_per_room")):
                spots = [p for p in floor_at if not any(x.position == p for x in out)]
                if spots:
                    L.add("floor", spots[0], "evening")
                else:
                    sofa = next((f for f in own if f.type in SOFAS), None)
                    side_t = _at_wall(rect, sofa) if sofa else None
                    if side_t and L.bra(own, side_t[0], side_t[1], "evening", 600):
                        continue
                    for side in SIDES:
                        length = side_length(rect, side)
                        if L.bra(own, side, length // 2, "evening", length):
                            break
    return out


# ── выключатели ──────────────────────────────────────────────────────────────


def _handle_end(m: ApartmentModel, plan: RoomPlan, g: Gap) -> int | None:
    """Край проёма со стороны ручки (t0 или t1); None у раздвижных и проёмов без полотна."""
    o = next(x for x in m.openings if x.id == g.opening_id)
    if o.swing in ("sliding", "none") or o.type == "arch":
        return None
    w = next(x for x in m.walls if x.id == o.wall_id)
    hinge = along(w, o.offset if o.swing.startswith("left") else o.offset + o.width)
    th = to_side(plan.rect, g.side, hinge)
    return g.t1 if abs(th - g.t0) <= abs(th - g.t1) else g.t0


@dataclass
class _Switches:
    m: ApartmentModel
    plans: dict[str, RoomPlan]
    design: DesignModel
    sockets: list[Socket]
    out: list[Switch]
    notes: list[str]

    def _spans(self, plan: RoomPlan, side: Side, h: int) -> list[tuple[int, int]]:
        spans = free_spans(plan, self.design.furniture, h).get(side, [])
        water = _r("switch.from_water_min")
        for f in self.design.furniture:
            if f.room_id == plan.room.id and f.type in WET_ITEMS:
                t0, t1, d0, _ = world_to_local(plan.rect, side, footprint(f).inflate(water))
                if d0 <= 0:
                    spans = cut(spans, t0, t1)
        for s in self.sockets:
            if s.room_id == plan.room.id and abs(s.h - h) < 150:
                got = from_wall(self.m, plan, s.wall_id, s.offset)
                if got and got[0] == side:
                    w = block_w(s.count)
                    spans = cut(spans, got[1] - w // 2 - 50, got[1] + w // 2 + 50)
        for x in self.out:
            if x.room_id == plan.room.id:
                got = from_wall(self.m, plan, x.wall_id, x.offset)
                if got and got[0] == side:
                    spans = cut(spans, got[1] - SWITCH_W, got[1] + SWITCH_W)
        return spans

    def at_door(
        self, plan: RoomPlan, g: Gap, kind: str, keys: int, controls: list[str]
    ) -> Switch | None:
        h = _r("switch.h")
        off = _r("switch.from_casing_min") + _r("switch.casing_w") + SWITCH_W // 2
        spans = self._spans(plan, g.side, h)
        handle = _handle_end(self.m, plan, g)
        if handle is None:
            # раздвижная дверь или проём: со стороны большего свободного участка
            def room_at(t: int) -> int:
                return max((b - a for a, b in spans if a <= t <= b), default=0)

            left, right = g.t0 - off, g.t1 + off
            order = [left, right] if room_at(left) >= room_at(right) else [right, left]
        else:
            order = [g.t1 + off, g.t0 - off] if handle == g.t1 else [g.t0 - off, g.t1 + off]

        def try_at(t: int, limit: int, clear: int = 0) -> Switch | None:
            # только по ту же сторону проёма, что и t, и не ближе clear к его краю
            lo, hi = (-(10**9), g.t0 - clear) if t < g.t0 else (g.t1 + clear, 10**9)
            own = [(max(a, lo), min(b, hi)) for a, b in spans if min(b, hi) > max(a, lo)]
            c = fit(own, t, SWITCH_W)
            if c is None or abs(c - t) > limit:
                return None
            return self._add(plan, g.side, c, h, kind, keys, controls)

        first, second = order
        sign = 1 if second > first else -1  # от ручки к петлям
        attempts = [lambda: try_at(first, 300)]
        if handle is not None:
            attempts.append(lambda: self._around_corner(plan, g, handle, h, kind, keys, controls))
        if handle is None or not g.swing_in:
            attempts.append(lambda: try_at(second, 300))
        attempts.append(lambda: try_at(first, 800))
        if handle is not None and g.swing_in:
            # за открытым полотном: дальше его ширины от петель (H8 это допускает)
            leaf = g.t1 - g.t0
            hinge = g.t1 if sign > 0 else g.t0
            beyond = hinge + sign * (leaf + _r("switch.from_casing_min") + SWITCH_W)
            attempts.append(lambda: try_at(beyond, 400, leaf + 50 + SWITCH_W // 2))
        for attempt in attempts:
            got = attempt()
            if got:
                return got
        return None

    def outside(
        self, plan: RoomPlan, g: Gap, kind: str, keys: int, controls: list[str]
    ) -> Switch | None:
        """Выключатель снаружи помещения, у той же двери в соседнем."""
        for other in self.plans.values():
            if other is plan or not other.has_zone:
                continue
            og = next((x for x in other.gaps if x.opening_id == g.opening_id), None)
            if og:
                got = self.at_door(other, og, kind, keys, controls)
                if got:
                    return got
        return None

    def _around_corner(
        self, plan: RoomPlan, g: Gap, handle: int, h: int, kind: str, keys: int, controls: list[str]
    ) -> Switch | None:
        """Ручка у самого угла: выключатель на соседней стене рядом с этим углом."""
        L = side_length(plan.rect, g.side)
        i = SIDES.index(g.side)
        if handle == g.t1 and L - g.t1 <= 500:
            nxt = SIDES[(i + 1) % 4]
            t = _r("switch.from_casing_min") + SWITCH_W
        elif handle == g.t0 and g.t0 <= 500:
            nxt = SIDES[(i - 1) % 4]
            t = side_length(plan.rect, nxt) - _r("switch.from_casing_min") - SWITCH_W
        else:
            return None
        if nxt not in plan.wall_ids:
            return None
        c = fit(self._spans(plan, nxt, h), t, SWITCH_W)
        if c is None or abs(c - t) > 300:
            return None
        return self._add(plan, nxt, c, h, kind, keys, controls)

    def at(
        self, plan: RoomPlan, side: Side, t: int, h: int, kind: str, keys: int, controls: list[str]
    ) -> Switch | None:
        c = fit(self._spans(plan, side, h), t, SWITCH_W)
        if c is None or abs(c - t) > 600:
            return None
        return self._add(plan, side, c, h, kind, keys, controls)

    def _add(
        self, plan: RoomPlan, side: Side, t: int, h: int, kind: str, keys: int, controls: list[str]
    ) -> Switch:
        wall_id, offset = to_wall(self.m, plan, Spot(side, t))
        s = Switch(
            id=f"k{len(self.out) + 1}",
            room_id=plan.room.id,
            wall_id=wall_id,
            offset=offset,
            h=h,
            keys=min(keys, _r("switch.max_keys")),
            kind=kind,  # type: ignore[arg-type]
            controls=controls,
        )
        self.out.append(s)
        return s


def _doors(plan: RoomPlan) -> list[Gap]:
    return [g for g in plan.gaps if g.kind in ("door", "arch")]


def _keys(room_lights: list[Light]) -> tuple[int, list[str]]:
    general = [x.id for x in room_lights if x.scenario == "general"]
    rest = [x.id for x in room_lights if x.scenario != "general" and x.kind != "floor"]
    return (2 if rest else 1), general + rest


def switches(
    m: ApartmentModel,
    plans: dict[str, RoomPlan],
    design: DesignModel,
    sockets: list[Socket],
    all_lights: list[Light],
    profile: dict[str, Any],
) -> tuple[list[Switch], list[str]]:
    out: list[Switch] = []
    notes: list[str] = []
    S = _Switches(m, plans, design, sockets, out, notes)
    switching = profile.get("light", {}).get("switching") or []
    pass_len = _r("switch.pass_corridor_min_len")
    for rid, plan in plans.items():
        room_lights = [x for x in all_lights if x.room_id == rid and x.kind != "floor"]
        if not room_lights:
            continue
        keys, controls = _keys(room_lights)
        doors = _doors(plan)
        name = plan.room.name
        if plan.room.type in BATH_ROOMS:
            # выключатель санузла снаружи, в соседнем помещении у той же двери
            # снаружи у двери; если там места нет, внутри у двери вне 600 мм от воды (IP44)
            if not (
                any(S.outside(plan, g, "single", keys, controls) for g in doors)
                or any(S.at_door(plan, g, "single", keys, controls) for g in doors)
            ):
                notes.append(f"«{name}»: нет места под выключатель снаружи у двери")
            continue
        if not doors:
            notes.append(f"«{name}»: нет двери, выключатель поставит дизайнер")
            continue
        long_side = max(plan.rect.w, plan.rect.h)
        if plan.room.type in HALL_ROOMS and len(doors) > 1 and long_side > pass_len:
            axis = 0 if plan.rect.w >= plan.rect.h else 1

            def pos(g: Gap, axis: int = axis, rect: Rect = plan.rect) -> int:
                r = local_to_world(rect, g.side, g.t0, g.t1, 0, 1)
                return (r.x0 + r.x1) // 2 if axis == 0 else (r.y0 + r.y1) // 2

            front = entry_doors(m)
            start = next((g for g in doors if g.opening_id in front), min(doors, key=pos))
            far = sorted(
                (g for g in doors if g is not start), key=lambda g: -abs(pos(g) - pos(start))
            )
            got = [
                S.at_door(plan, start, "pass", keys, controls),
                any(S.at_door(plan, g, "pass", keys, controls) for g in far),
            ]
            if not all(got):
                notes.append(f"«{name}»: проходной выключатель поставлен не у всех концов")
            continue
        entry = [g for g in doors if g.swing_in is not None] or doors
        main = entry[0]
        beds = {f.type for f in design.furniture if f.room_id == rid and f.type in BEDS}
        # спальня по мебели: после зонирования тип комнаты может не совпадать с функцией
        bedroom = bool(beds & set(DOUBLE_BEDS)) or (plan.room.type == "bedroom" and bool(beds))
        kind = "pass" if bedroom else "single"
        if not (
            S.at_door(plan, main, kind, keys, controls)
            or any(S.at_door(plan, g, kind, keys, controls) for g in doors if g is not main)
            or any(S.outside(plan, g, kind, keys, controls) for g in doors)
        ):
            notes.append(f"«{name}»: нет места под выключатель у двери")
        if bedroom:
            _bed_switch(S, plan, room_lights, design)
    if "master_off" in switching:
        hall = next(
            (p for p in plans.values() if p.entry and p.room.type in HALL_ROOMS and p.has_zone),
            None,
        )
        front = entry_doors(m)
        door = next((g for g in hall.gaps if g.opening_id in front), None) if hall else None
        ids = [x.id for x in all_lights if x.kind != "floor"]
        if hall is None or door is None or not S.at_door(hall, door, "master", 1, ids):
            notes.append("мастер-выключатель: нет места у входной двери, место выберет дизайнер")
    return out, notes


def _bed_switch(
    S: _Switches, plan: RoomPlan, room_lights: list[Light], design: DesignModel
) -> None:
    """Проходной у кровати: общий свет и бра (H8)."""
    h = _r("switch.bed_h")
    general = [x.id for x in room_lights if x.scenario == "general"]
    bra = [x.id for x in room_lights if x.kind == "wall" and x.scenario == "local"]
    beds = [f for f in design.furniture if f.room_id == plan.room.id and f.type in BEDS]
    beds.sort(key=lambda f: f.type not in DOUBLE_BEDS)
    for bed in beds[:1]:
        for side, t, sign in _bed_ends(plan.rect, bed):
            if S.at(plan, side, t + sign * 250, h, "pass", 2 if bra else 1, general + bra):
                return
    S.notes.append(f"«{plan.room.name}»: нет места под выключатель у кровати")
