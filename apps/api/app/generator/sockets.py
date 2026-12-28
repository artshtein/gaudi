"""Розетки и электровыводы от мебели и помещения (план G3, задача 2; docs/GENERATOR.md 3.2).

Сначала точки у мебели (кровать, стол, ТВ, гарнитур, санузел), обязательные точки из анкеты
(роутер, робот-пылесос, кондиционер), розетки у окон, потом добор общих розеток до нормы.
Каждая точка ставится в ближайшее к своей мебели свободное место стены (walls.free_spans);
если места нет, вместо розетки за шкафом или у ванны получается замечание.
"""

from dataclasses import dataclass, field
from math import ceil
from typing import Any

from app.domain.apartment.model import ApartmentModel
from app.generator.analyze import RoomPlan
from app.generator.checks import DOUBLE_BEDS, ROT_SIDE, SINGLE_BEDS, footprint
from app.generator.design import DesignModel, Furniture, Socket, SocketPurpose
from app.generator.geom import SIDES, Side, side_length, world_to_local
from app.generator.rules import rule
from app.generator.walls import NEAR_WALL, Span, Spot, cut, fit, free_spans, to_wall
from app.generator.zoning import HABITABLE

BATH_ROOMS = ("bathroom", "toilet", "bathroom_combined", "laundry")
HALL_ROOMS = ("hallway", "corridor")
LIVING_ROOMS = (*HABITABLE, "kitchen", "kitchen_living")
STORE_ROOMS = ("storage", "wardrobe")
WET_ITEMS = ("bath", "shower", "shower_small", "bath_sink")
SOFAS = ("sofa_2", "sofa_3", "sofa_bed")
BEDS = (*DOUBLE_BEDS, *(b for b in SINGLE_BEDS if b != "cot"))
# точки, которые не считаются в норму розеток помещения
OUTPUTS: tuple[SocketPurpose, ...] = (
    "ac", "hood", "mirror", "lan", "tv_antenna", "router", "thermostat",
)  # fmt: skip
KITCHEN_APPLIANCES = {
    "kitchen_dishwasher": "под посудомойку",
    "kitchen_hob": "под варочную панель",
    "kitchen_fridge": "под холодильник",
    "kitchen_washer": "под стиральную машину",
}
KITCHEN_NEIGHBOURS = ("kitchen_base", "kitchen_corner")
GAP = 50  # между соседними блоками


def block_w(n: int) -> int:
    """Ширина рамки на n гнёзд, мм."""
    return 80 + 70 * (n - 1)


def _r(path: str) -> int:
    return int(rule("electric", path))


@dataclass
class _Room:
    m: ApartmentModel
    plan: RoomPlan
    furniture: list[Furniture]
    out: list[Socket]
    notes: list[str]
    taken: list[tuple[Side, int, int, int]] = field(default_factory=list)

    @property
    def name(self) -> str:
        return self.plan.room.name

    def own(self, *types: str) -> list[Furniture]:
        return [f for f in self.furniture if f.room_id == self.plan.room.id and f.type in types]

    def at_wall(self, f: Furniture) -> tuple[Side, int, int] | None:
        """Сторона, к которой предмет стоит спинкой, и его участок вдоль неё."""
        side = ROT_SIDE[f.rotation]
        t0, t1, d0, _ = world_to_local(self.plan.rect, side, footprint(f))
        return (side, t0, t1) if d0 <= NEAR_WALL else None

    def spans(
        self, h: int, ignore: tuple[str, ...] = (), wet: bool = True
    ) -> dict[Side, list[Span]]:
        room = self.plan.rect
        out = free_spans(self.plan, self.furniture, h, ignore)
        cuts: list[tuple[Furniture, int]] = []
        if wet:
            cuts += [(f, _r("socket.from_water_min")) for f in self.own(*WET_ITEMS)]
        cuts += [(f, _r("socket.from_sink_kitchen_min")) for f in self.own("kitchen_sink")]
        for side in out:
            for f, d in cuts:
                t0, t1, d0, _ = world_to_local(room, side, footprint(f).inflate(d))
                if d0 <= 0:
                    out[side] = cut(out[side], t0, t1)
            for s, a, b, hh in self.taken:
                if s == side and abs(hh - h) < 150:
                    out[side] = cut(out[side], a - GAP, b + GAP)
        return out

    def put(
        self,
        side: Side,
        t: int,
        h: int,
        count: int,
        purpose: SocketPurpose,
        why: str,
        *,
        limit: int | None = None,
        ignore: tuple[str, ...] = (),
        wet: bool = True,
        spans: list[Span] | None = None,
    ) -> Socket | None:
        w = block_w(count)
        free = spans if spans is not None else self.spans(h, ignore, wet).get(side, [])
        c = fit(free, t, w)
        if c is None or (limit is not None and abs(c - t) > limit):
            return None
        wall_id, offset = to_wall(self.m, self.plan, Spot(side, c))
        bath = self.plan.room.type in BATH_ROOMS
        s = Socket(
            id=f"s{len(self.out) + 1}",
            room_id=self.plan.room.id,
            wall_id=wall_id,
            offset=offset,
            h=h,
            count=count,
            ip="IP44" if bath else "IP20",
            purpose=purpose,
            why=why,
        )
        self.out.append(s)
        self.taken.append((side, c - w // 2, c + w - w // 2, h))
        return s

    def longest(self, h: int) -> tuple[Side, int, list[Span]] | None:
        best: tuple[int, Side, int, list[Span]] | None = None
        for side, spans in self.spans(h).items():
            for a, b in spans:
                if best is None or b - a > best[0]:
                    best = (b - a, side, (a + b) // 2, spans)
        return (best[1], best[2], best[3]) if best else None

    def anywhere(self, h: int, count: int, purpose: SocketPurpose, why: str) -> Socket | None:
        got = self.longest(h)
        if got is None:
            return None
        side, t, spans = got
        return self.put(side, t, h, count, purpose, why, spans=spans)

    def miss(self, what: str) -> None:
        self.notes.append(f"«{self.name}»: нет места на стене: {what}")


def _beds(r: _Room) -> None:
    h = _r("socket.bedside_h")
    n = int(rule("electric", "count.bedside_each_side"))
    tables = [(t, r.at_wall(t)) for t in r.own("bedside")]
    for bed in r.own(*BEDS):
        at = r.at_wall(bed)
        if at is None:
            r.miss("розетки у кровати (кровать не у стены)")
            continue
        side, t0, t1 = at
        L = side_length(r.plan.rect, side)
        ends = [(t0, -1), (t1, 1)]
        if bed.type not in DOUBLE_BEDS:
            ends = [max(ends, key=lambda e: e[0] if e[1] < 0 else L - e[0])]
        for t, sign in ends:
            target = t + sign * 250
            for _, ta in tables:
                if ta and ta[0] == side and min(abs(ta[1] - t), abs(ta[2] - t)) < 100:
                    target = (ta[1] + ta[2]) // 2
            why = "у кровати"
            if not (
                r.put(side, target, h, n, "bedside", why, limit=500)
                or r.put(side, target, _r("socket.default_h"), n, "bedside", why, limit=600)
            ):
                r.miss("розетки у кровати")


def _desks(r: _Room) -> None:
    h = _r("socket.desk_h")
    n = int(rule("electric", "count.desk_power"))
    for desk in r.own("desk", "kids_desk"):
        at = r.at_wall(desk)
        if at is None:
            r.miss("розетки у рабочего стола")
            continue
        side, t0, t1 = at
        c, lim = (t0 + t1) // 2, (t1 - t0) // 2
        if not r.put(side, c, h, n, "desk", "над рабочим столом", limit=lim):
            r.miss("розетки у рабочего стола")
            continue
        r.put(side, c, h, 1, "lan", "интернет у рабочего стола", limit=lim + 200)


def _tv(r: _Room) -> None:
    # ТВ по умолчанию на стене над тумбой (D-038)
    h = _r("socket.tv_wall_h")
    for unit in r.own("tv_unit"):
        at = r.at_wall(unit)
        if at is None:
            continue
        side, t0, t1 = at
        c = (t0 + t1) // 2
        n = int(rule("electric", "count.tv_power"))
        if not r.put(side, c, h, n, "tv", "за телевизором", limit=600):
            r.miss("розетки за телевизором")
            continue
        r.put(side, c, h, 1, "tv_antenna", "антенна за телевизором", limit=800)
        r.put(side, c, h, 1, "lan", "интернет за телевизором", limit=900)


def _kitchen(r: _Room, design: DesignModel, profile: dict[str, Any]) -> None:
    mods = r.own(*(f.type for f in r.furniture if f.type.startswith("kitchen_")))
    if not mods:
        return
    counter_h = design.kitchen.counter_h if design.kitchen else 900
    h = counter_h + _r("socket.kitchen_counter_h") - 900
    # столешница: модули у стены, кроме холодильника
    counter: dict[Side, list[Span]] = {}
    hobs: list[tuple[Side, int, int]] = []
    for f in mods:
        at = r.at_wall(f)
        if at is None:
            continue
        side, t0, t1 = at
        if f.type == "kitchen_hob":
            hobs.append(at)
        if f.type != "kitchen_fridge":
            counter.setdefault(side, []).append((t0, t1))
    free = r.spans(h)
    subs: list[tuple[int, Side, int, int]] = []
    for side, parts in counter.items():
        for a, b in parts:
            for s0, s1 in free.get(side, []):
                lo, hi = max(a, s0), min(b, s1)
                for hs, h0, h1 in hobs:
                    if hs == side and h0 < hi and h1 > lo:
                        lo, hi = (lo, h0) if h0 - lo > hi - h1 else (h1, hi)
                if hi - lo >= block_w(2):
                    subs.append((hi - lo, side, lo, hi))
    need = int(rule("electric", "count.kitchen_counter_min"))
    got = 0
    for _ in range(2):
        for _, side, lo, hi in sorted(subs, reverse=True):
            if got >= need:
                break
            if r.put(side, (lo + hi) // 2, h, 2, "kitchen_counter", "над столешницей",
                     spans=_cut_taken(r, side, h, [(lo, hi)])):  # fmt: skip
                got += 2
    if got < need:
        r.miss(f"розетки над столешницей ({got} из {need})")
    # встроенные приборы: в соседнем модуле, 100-300 от пола (socket.builtin_appliance_h)
    low = _r("socket.builtin_appliance_h")
    near = tuple(f.id for f in r.own(*KITCHEN_NEIGHBOURS))
    have = set(profile.get("kitchen", {}).get("appliances") or [])
    for f in mods:
        what = KITCHEN_APPLIANCES.get(f.type)
        at = r.at_wall(f)
        if what is None or at is None:
            continue
        side, t0, t1 = at
        ok = r.put(side, (t0 + t1) // 2, low, 1, "appliance", what, limit=900, ignore=near)
        if not ok:
            r.miss(f"розетка {what}")
        if f.type == "kitchen_hob":
            if "oven" in have:
                r.put(side, (t0 + t1) // 2, low, 1, "appliance", "под духовой шкаф",
                      limit=1200, ignore=near)  # fmt: skip
            if not r.put(side, (t0 + t1) // 2, _r("socket.hood_h"), 1, "hood",
                         "под вытяжку", limit=300):  # fmt: skip
                r.miss("вывод под вытяжку")


def _cut_taken(r: _Room, side: Side, h: int, spans: list[Span]) -> list[Span]:
    for s, a, b, hh in r.taken:
        if s == side and abs(hh - h) < 150:
            spans = cut(spans, a - GAP, b + GAP)
    return spans


def _bath(r: _Room, profile: dict[str, Any]) -> None:
    bath = r.plan.room.type in BATH_ROOMS
    for f in r.own("washer"):
        at = r.at_wall(f)
        if at is None:
            continue
        side, t0, t1 = at
        h = _r("socket.washer_h") if bath else _r("socket.builtin_appliance_h")
        if not r.put(side, (t0 + t1) // 2, h, 1, "washer", "под стиральную машину", limit=1500):
            r.miss("розетка под стиральную машину")
    if not bath:
        return
    sinks = r.own("bath_sink")
    lit = "lit_mirror" in (profile.get("bath", {}).get("extra") or [])
    for f in sinks[:1]:
        at = r.at_wall(f)
        if at is None:
            continue
        side, t0, t1 = at
        c = (t0 + t1) // 2
        if lit:
            r.put(side, c, _r("socket.mirror_out_h"), 1, "mirror", "вывод под зеркало с подсветкой",
                  limit=200, wet=False)  # fmt: skip
        dryer = _r("socket.hair_dryer_h")
        if not (
            r.put(side, c, dryer, 1, "hair_dryer", "для фена у зеркала", limit=1500)
            or r.anywhere(dryer, 1, "hair_dryer", "для фена")
        ):
            r.miss("розетка для фена (всё ближе 600 мм к воде)")


def _sofas(r: _Room, profile: dict[str, Any]) -> None:
    if "sofa" not in (profile.get("power", {}).get("charging") or []):
        return
    for f in r.own(*SOFAS):
        at = r.at_wall(f)
        if at is None:
            continue
        side, t0, t1 = at
        h = _r("socket.default_h")
        spots = [(side, t0 - 200), (side, t1 + 200)]
        # диван в углу: розетка на соседней стене у подлокотника
        i, off = SIDES.index(side), f.size.d + 200
        before, after = SIDES[i - 1], SIDES[(i + 1) % 4]
        if t0 < 500:
            spots.append((before, side_length(r.plan.rect, before) - off))
        if t1 > side_length(r.plan.rect, side) - 500:
            spots.append((after, off))
        if not any(r.put(s, t, h, 1, "general", "зарядка у дивана", limit=500) for s, t in spots):
            r.miss("розетка у дивана")


def _windows(r: _Room) -> None:
    h = _r("socket.default_h")
    corner = _r("socket.from_corner_min")
    for g in r.plan.gaps:
        if g.kind not in ("window", "balcony_door"):
            continue
        for t in (g.t0 - corner - 50, g.t1 + corner + 50):
            r.put(g.side, t, h, 1, "window", "у окна", limit=400)


def norm(plan: RoomPlan) -> int:
    """Сколько точек (блоков розеток) нужно помещению; 0, если нормы нет (H10)."""
    rect = plan.rect
    if plan.room.type in HALL_ROOMS:
        per = int(rule("electric", "count.corridor_per_area_m2")) * 1_000_000
        return max(1, ceil(rect.area / per))
    if plan.room.type not in LIVING_ROOMS:
        return 0
    per_m = int(rule("electric", "count.room_per_perimeter_m")) * 1000
    return ceil(2 * (rect.w + rect.h) / per_m)


def counted(sockets: list[Socket], room_id: str) -> int:
    return sum(1 for s in sockets if s.room_id == room_id and s.purpose not in OUTPUTS)


def _top_up(r: _Room) -> None:
    need = norm(r.plan)
    h = _r("socket.default_h")
    while counted(r.out, r.plan.room.id) < need:
        if r.anywhere(h, 1, "general", "общая") is None:
            have = counted(r.out, r.plan.room.id)
            r.notes.append(f"«{r.name}»: розеток по норме {need}, поместилось {have}")
            return


def _point(
    rooms: dict[str, _Room], types: tuple[str, ...], h: int, purpose: SocketPurpose, why: str
) -> bool:
    return any(r.plan.room.type in types and r.anywhere(h, 1, purpose, why) for r in rooms.values())


def _mandatory(rooms: dict[str, _Room], profile: dict[str, Any], notes: list[str]) -> None:
    ordered = {r.plan.room.id: r for r in sorted(rooms.values(), key=lambda r: not r.plan.entry)}
    living = ("living", "kitchen_living")
    first = living if profile.get("power", {}).get("router") == "living" else HALL_ROOMS
    h = _r("socket.router_h")
    if not (
        _point(ordered, first, h, "router", "Wi-Fi роутер")
        or _point(ordered, (*HALL_ROOMS, *living), h, "router", "Wi-Fi роутер")
    ):
        notes.append("роутер: нет места на стене, место выберет дизайнер")
    if profile.get("storage", {}).get("robot_vacuum") and not _point(
        ordered, (*STORE_ROOMS, *HALL_ROOMS), _r("socket.vacuum_h"), "vacuum",
        "база робота-пылесоса",
    ):  # fmt: skip
        notes.append("база робота-пылесоса: нет места на стене, место выберет дизайнер")
    ac = profile.get("climate", {}).get("ac")
    ac_rooms = {"bedroom": ("bedroom",), "all_living": (*HABITABLE, "kitchen_living")}.get(ac, ())
    for r in rooms.values():
        if r.plan.room.type not in ac_rooms:
            continue
        h = _r("socket.ac_h")
        wins = [g for g in r.plan.gaps if g.kind in ("window", "balcony_door")]
        placed = any(
            r.put(g.side, g.t1 + 400, h, 1, "ac", "кондиционер", limit=1500)
            or r.put(g.side, g.t0 - 400, h, 1, "ac", "кондиционер", limit=1500)
            for g in wins
        ) or r.anywhere(h, 1, "ac", "кондиционер")
        if not placed:
            r.miss("вывод под кондиционер")


def place(
    m: ApartmentModel, plans: dict[str, RoomPlan], design: DesignModel, profile: dict[str, Any]
) -> tuple[list[Socket], list[str]]:
    out: list[Socket] = []
    notes: list[str] = []
    rooms: dict[str, _Room] = {}
    for rid, plan in plans.items():
        if not plan.has_zone or plan.room.type in ("balcony", "loggia"):
            continue
        if not any(s in plan.wall_ids for s in SIDES):
            continue
        rooms[rid] = _Room(m, plan, design.furniture, out, notes)
    for r in rooms.values():
        _kitchen(r, design, profile)
        _bath(r, profile)
        _beds(r)
        _desks(r)
        _tv(r)
        _sofas(r, profile)
    _mandatory(rooms, profile, notes)
    for r in rooms.values():
        if r.plan.room.type in LIVING_ROOMS:
            _windows(r)
    for r in rooms.values():
        _top_up(r)
    return out, notes
