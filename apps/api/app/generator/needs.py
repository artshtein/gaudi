"""Шаг 2 пайплайна: что поставить в каждое помещение (docs/GENERATOR.md 3, шаг 2).

Предмет описан в системе «спиной к стене»: x вдоль стены слева направо, y от стены в комнату.
Части (`parts`) занимают место, зоны обслуживания (`clears`) должны быть свободны от чужих корпусов,
но могут пересекаться друг с другом: это общий проход. Кухонный гарнитур строит `kitchen.py`.
"""

from dataclasses import dataclass, field
from typing import Any, Literal

from app.generator.analyze import RoomPlan
from app.generator.context import Context
from app.generator.geom import Rect
from app.generator.rules import rule
from app.generator.zoning import Option

Anchor = Literal["wall", "free", "fixed"]
SLEEP_CAPACITY = {"bed_double": 2, "bed_single": 1, "kids_bed": 1, "cot": 1, "bunk_bed": 2}


@dataclass(frozen=True)
class Part:
    type: str
    x: int
    y: int
    w: int
    d: int
    h: int


@dataclass
class FixedOption:
    """Готовое положение предмета в координатах плана (вариант кухни)."""

    parts: list[tuple[str, Rect]]
    clears: list[Rect]
    score: float = 0.0
    ref: Any = None


@dataclass
class ItemSpec:
    id: str
    type: str
    room_id: str
    zone_kind: str
    parts: list[Part]
    clears: list[Part]
    anchor: Anchor = "wall"
    required: bool = True
    prefer: dict[str, Any] = field(default_factory=dict)
    alt_group: str | None = None  # из предметов одной группы ставится ровно один
    fixed: list[FixedOption] = field(default_factory=list)  # для anchor = "fixed"

    @property
    def w(self) -> int:
        return max((p.x + p.w for p in self.parts), default=0) - min(
            (p.x for p in self.parts), default=0
        )

    @property
    def d(self) -> int:
        return max((p.y + p.d for p in self.parts), default=0)

    @property
    def tall(self) -> bool:
        return any(p.h > int(rule("placement", "window.furniture_max_h")) for p in self.parts)


def size(name: str) -> tuple[int, int, int]:
    w, d, h = rule("needs", f"furniture.{name}")
    return int(w), int(d), int(h)


def passage(profile: dict[str, Any]) -> int:
    elderly = int(profile.get("household", {}).get("elderly_count") or 0)
    return int(rule("placement", "passage.elderly" if elderly else "passage.min"))


NARROW_ROOMS = ("bathroom", "toilet", "bathroom_combined", "laundry", "storage")


def room_passage(plan: RoomPlan, profile: dict[str, Any]) -> int:
    """Ширина прохода для H2 в помещении: в санузлах и кладовых не больше passage.wet_max."""
    p = passage(profile)
    if plan.room.type in NARROW_ROOMS:
        return min(p, int(rule("placement", "passage.wet_max")))
    return p


def clear(x: int, y: int, w: int, d: int) -> Part:
    return Part("clear", x, y, w, d, 0)


class _Ids:
    def __init__(self, room_id: str) -> None:
        self.room_id, self.n = room_id, 0

    def __call__(self, t: str) -> str:
        self.n += 1
        return f"{self.room_id}-{t}-{self.n}"


# ------------------------------------------------------------------ предметы
def double_bed(ids: _Ids, room_id: str, width: int, zone: str = "sleep") -> ItemSpec:
    _, length, h = size("bed_double")
    bw, bd, bh = size("bedside")
    side = int(rule("placement", "bed.side_clear"))
    foot = int(rule("placement", "bed.foot_clear"))
    parts = [
        Part("bedside", 0, 0, bw, bd, bh),
        Part("bed_double", bw, 0, width, length, h),
        Part("bedside", bw + width, 0, bw, bd, bh),
    ]
    total = width + 2 * bw
    clears = [
        clear(bw - side, bd, side, length - bd),
        clear(bw + width, bd, side, length - bd),
        clear(bw, length, width, foot),
    ]
    del total
    return ItemSpec(
        ids("bed"),
        "bed_double",
        room_id,
        zone,
        parts,
        clears,
        prefer={"center_on_wall": True, "not_window_wall": True, "see_door": True},
    )


def single_beds(ids: _Ids, room_id: str, kind: str, zone: str = "sleep") -> list[ItemSpec]:
    """Односпальная кровать: обслуживание с одной стороны, CP-SAT выбирает какой."""
    w, d, h = size(kind)
    side = int(rule("placement", "bed.side_clear"))
    foot = int(rule("placement", "bed.foot_clear")) if kind != "cot" else side
    group = ids(kind)
    out = []
    for name, cx in (("l", -side), ("r", w)):
        out.append(
            ItemSpec(
                f"{group}{name}",
                kind,
                room_id,
                zone,
                [Part(kind, 0, 0, w, d, h)],
                [clear(cx, 0, side, d), clear(0, d, w, foot)],
                prefer={"not_window_wall": True},
                alt_group=group,
            )
        )
    return out


def wardrobe(
    ids: _Ids,
    room_id: str,
    width: int,
    zone: str = "storage",
    depth_key: str = "depth",
    clear_key: str = "wardrobe.front_clear_hinged",
    required: bool = True,
) -> ItemSpec:
    d = int(rule("placement", f"wardrobe.{depth_key}"))
    h = size("wardrobe")[2]
    front = int(rule("placement", clear_key))
    return ItemSpec(
        ids("wardrobe"),
        "wardrobe",
        room_id,
        zone,
        [Part("wardrobe", 0, 0, width, d, h)],
        [clear(0, d, width, front)],
        required=required,
        prefer={"corner": True, "near_door": True},
    )


def _group(items: list[ItemSpec], group: str, step: int, rank: int) -> list[ItemSpec]:
    """Записать предметы в группу альтернатив: step размером меньше обычного (0: обычный)."""
    for it in items:
        it.alt_group = group
        it.prefer = {**it.prefer, "rank": it.prefer.get("rank", 0) + rank, "step": step}
    return items


def _smaller(name: str) -> list[Any]:
    return list(rule("needs", f"compact.{name}"))


def wardrobe_sizes(width: int) -> list[int]:
    """Ширины шкафа от нужной вниз, если в комнату она не помещается."""
    return [width, *(w for w in _smaller("wardrobe") if w < width)]


def wardrobes(ids: _Ids, room_id: str, width: int) -> list[ItemSpec]:
    """Шкаф распашной или купе, при нехватке места уже: решатель ставит один."""
    out: list[ItemSpec] = []
    for step, w in enumerate(wardrobe_sizes(width)):
        pair = _wardrobe_pair(ids, room_id, w)
        out += _group(pair, (out or pair)[0].id, step, step)
    return out


def _sliding(it: ItemSpec) -> ItemSpec:
    it.type = "wardrobe_sliding"
    it.parts = [Part("wardrobe_sliding", p.x, p.y, p.w, p.d, p.h) for p in it.parts]
    return it


def _wardrobe_pair(ids: _Ids, room_id: str, width: int) -> list[ItemSpec]:
    """Распашной и купе одной ширины (проход перед купе меньше), распашной первым."""
    hinged = wardrobe(ids, room_id, width)
    sliding = _sliding(wardrobe(ids, room_id, width, clear_key="wardrobe.front_clear_sliding"))
    hinged.alt_group = sliding.alt_group = hinged.id
    hinged.prefer = {**hinged.prefer, "rank": 0}
    sliding.prefer = {**sliding.prefer, "rank": 1}
    return [hinged, sliding]


def desks(ids: _Ids, room_id: str, kind: str = "desk") -> list[ItemSpec]:
    """Рабочий стол, при нехватке места меньше."""
    full = size(kind)
    chair = int(rule("placement", "desk.chair_clear"))
    group = ids(kind)
    out: list[ItemSpec] = []
    for step, (w, d) in enumerate([full[:2], *(c for c in _smaller("desk") if c[0] < full[0])]):
        it = ItemSpec(
            group if step == 0 else f"{group}c{step}",
            kind,
            room_id,
            "work",
            [Part(kind, 0, 0, int(w), int(d), full[2])],
            [clear(0, int(d), int(w), chair)],
            prefer={"near_window": True, "light_left": True},
        )
        out += _group([it], group, step, step)
    return out


def sofas(ids: _Ids, room_id: str, seats: int, bed: bool) -> list[ItemSpec]:
    """Диван или диван-кровать, при нехватке места короче."""
    full = size("sofa_3" if seats >= 3 or bed else "sofa_2")
    front = int(rule("placement", "sofa.bed_front_clear" if bed else "sofa.front_clear"))
    group = ids("sofa")
    out: list[ItemSpec] = []
    for step, (w, d) in enumerate([full[:2], *(c for c in _smaller("sofa") if c[0] < full[0])]):
        kind = "sofa_bed" if bed else "sofa_3" if w >= size("sofa_3")[0] else "sofa_2"
        it = ItemSpec(
            group if step == 0 else f"{group}c{step}",
            kind,
            room_id,
            "living",
            [Part(kind, 0, 0, int(w), int(d), full[2])],
            [clear(0, int(d), int(w), front)],
            prefer={"not_window_wall": True},
        )
        out += _group([it], group, step, step)
    return out


def tv(ids: _Ids, room_id: str, sofa_id: str) -> ItemSpec:
    w, d, h = size("tv_unit")
    return ItemSpec(
        ids("tv"),
        "tv_unit",
        room_id,
        "living",
        [Part("tv_unit", 0, 0, w, d, h)],
        [],
        required=False,
        prefer={"facing": sofa_id, "not_facing_window": True},
    )


def dining(ids: _Ids, room_id: str, seats: int, required: bool = True) -> list[ItemSpec]:
    """Стол у стены: стулья с трёх сторон, а если тесно, в углу со стульями с двух сторон."""
    kinds = ["dining_2", "dining_4", "dining_6"]
    top = (
        0
        if seats <= int(rule("needs", "dining.seats_2"))
        else 1
        if seats <= int(rule("needs", "dining.seats_4"))
        else 2
    )
    c = int(rule("placement", "dining.chair_clear"))
    group = ids("dining")
    out: list[ItemSpec] = []
    for step, kind in enumerate(reversed(kinds[: top + 1])):  # не помещается: стол поменьше
        w, d, h = size(kind)
        variants = {
            "a": [clear(-c, 0, c, d), clear(w, 0, c, d), clear(-c, d, w + 2 * c, c)],
            "l": [clear(w, 0, c, d), clear(0, d, w + c, c)],
            "r": [clear(-c, 0, c, d), clear(-c, d, w + c, c)],
        }
        for name, clears in variants.items():
            it = ItemSpec(
                f"{group}{name}{step or ''}",
                kind,
                room_id,
                "dining",
                [Part(kind, 0, 0, w, d, h)],
                clears,
                required=required,
                prefer={"near_window": True, "rank": 0 if name == "a" else 1},
            )
            out += _group([it], group, step, step)
    return out


def free_zone(ids: _Ids, room_id: str, kind: str, zone: str, w: int, d: int) -> ItemSpec:
    """Свободная площадка без мебели (игры, спорт): только зона обслуживания."""
    return ItemSpec(
        ids(kind), kind, room_id, zone, [], [clear(0, 0, w, d)], anchor="free", required=False
    )


# ------------------------------------------------------------------ по функциям
def _bath(ids: _Ids, room_id: str, plan: RoomPlan, profile: dict[str, Any]) -> list[ItemSpec]:
    out: list[ItemSpec] = []
    kind = profile.get("bath", {}).get("type", "auto")
    sink_w, sink_d, sink_h = size("bath_sink")
    front_sink = int(rule("placement", "bathroom.front_of_sink"))
    front_bath = int(rule("placement", "bathroom.front_of_bath"))
    front_toilet = int(rule("placement", "bathroom.front_of_toilet"))
    axis = int(rule("placement", "bathroom.toilet_axis_from_wall"))
    long_side = max(plan.rect.w, plan.rect.h)
    group = ids("wash")
    bw, bd, bh = size("bath")
    sw, sd, sh = size("shower")
    want_bath = kind == "bath" or (kind == "auto" and long_side >= bw)
    if kind != "shower":
        out.append(
            ItemSpec(
                f"{group}b",
                "bath",
                room_id,
                "bath",
                [Part("bath", 0, 0, bw, bd, bh)],
                [clear(0, bd, bw, front_bath)],
                alt_group=group,
                prefer={"corner": True, "rank": 0 if want_bath else 1},
            )
        )
    if kind != "bath":
        out.append(
            ItemSpec(
                f"{group}s",
                "shower",
                room_id,
                "bath",
                [Part("shower", 0, 0, sw, sd, sh)],
                [clear(0, sd, sw, front_bath)],
                alt_group=group,
                prefer={"corner": True, "rank": 1 if want_bath else 0},
            )
        )
        qw, qd, qh = size("shower_small")
        out.append(
            ItemSpec(
                f"{group}q",
                "shower",
                room_id,
                "bath",
                [Part("shower_small", 0, 0, qw, qd, qh)],
                [clear(0, qd, qw, front_bath)],
                alt_group=group,
                prefer={"corner": True, "rank": 2},
            )
        )
    t_kind = (
        "toilet_floor" if profile.get("bath", {}).get("toilet") == "floor" else "toilet_wall_hung"
    )
    tw, td, th = size(t_kind)
    pad = max(axis - tw // 2, 0)
    out.append(
        ItemSpec(
            ids("toilet"),
            "toilet",
            room_id,
            "bath",
            [Part(t_kind, pad, 0, tw, td, th)],
            [
                clear(0, 0, pad, td),
                clear(pad + tw, 0, pad, td),
                clear(0, td, tw + 2 * pad, front_toilet),
            ],
            prefer={"sewer_max": int(rule("placement", "riser.toilet_max"))},
        )
    )
    small_w, small_d, small_h = size("bath_sink_small")
    for _ in range(int(profile.get("bath", {}).get("sinks") or 1)):
        group = ids("sink")
        for suffix, (w, d, h), rank in (
            ("", (sink_w, sink_d, sink_h), 0),
            ("m", (small_w, small_d, small_h), 1),
        ):
            out.append(
                ItemSpec(
                    f"{group}{suffix}",
                    "bath_sink",
                    room_id,
                    "bath",
                    [Part("bath_sink", 0, 0, w, d, h)],
                    [clear(0, d, w, front_sink)],
                    prefer={"sewer_max": int(rule("placement", "riser.sink_max")), "rank": rank},
                    alt_group=group,
                )
            )
    place = profile.get("laundry", {}).get("washer_place", "auto")
    if place in ("bathroom", "auto"):
        ww, wd, wh = size("washer")
        out.append(
            ItemSpec(
                ids("washer"),
                "washer",
                room_id,
                "bath",
                [Part("washer", 0, 0, ww, wd, wh)],
                [clear(0, wd, ww, front_sink)],
                required=place == "bathroom",
                prefer={"sewer_max": int(rule("placement", "riser.washer_max"))},
            )
        )
    return out


def _sleepers(profile: dict[str, Any]) -> tuple[int, list[int], int]:
    hh = profile.get("household", {})
    kids = [int(p.get("age") or 0) for p in hh.get("people", []) if p.get("role") == "child"]
    kids += [8] * max(0, int(hh.get("kids_count") or 0) - len(kids))
    return int(hh.get("adults_count") or 0), kids, int(hh.get("elderly_count") or 0)


def _kids_beds(ids: _Ids, room_id: str, ages: list[int], profile: dict[str, Any]) -> list[ItemSpec]:
    out: list[ItemSpec] = []
    cot_until = int(rule("needs", "kids.cot_until_age"))
    bed_kind = profile.get("kids", {}).get("bed", "auto")
    older = [a for a in ages if a >= cot_until]
    if bed_kind == "bunk" and len(older) >= 2:
        w, d, h = size("bunk_bed")
        side = int(rule("placement", "bed.side_clear"))
        out.append(
            ItemSpec(
                ids("bunk"),
                "bunk_bed",
                room_id,
                "sleep",
                [Part("bunk_bed", 0, 0, w, d, h)],
                [clear(w, 0, side, d)],
                prefer={"not_window_wall": True},
            )
        )
        older = older[2:]
    for a in ages:
        if a < cot_until:
            out += single_beds(ids, room_id, "cot")
    for _ in older:
        out += single_beds(ids, room_id, "kids_bed")
    return out


def items_for(
    ctx: Context, plans: dict[str, RoomPlan], option: Option
) -> dict[str, list[ItemSpec]]:
    profile = ctx.profile
    adults, kid_ages, elderly = _sleepers(profile)
    kids_rooms = [rid for rid, fs in option.rooms.items() if "kids" in fs]
    clothes = profile.get("storage", {}).get("clothes") or "medium"
    hall = profile.get("storage", {}).get("hall") or "medium"
    bed_w = int(profile.get("bedroom", {}).get("bed_width") or size("bed_double")[0])
    seats = int(profile.get("living", {}).get("seats_derived") or 3)
    dining_seats = int(profile.get("kitchen", {}).get("dining_daily_derived") or 2)
    guest_overnight = profile.get("lifestyle", {}).get("guests_overnight") in ("often", "sometimes")
    has_wardrobe_room = any(r.type == "wardrobe" for r in ctx.model.rooms)
    out: dict[str, list[ItemSpec]] = {}

    # дети делятся по детским поровну, старшие первыми
    kids_by_room: dict[str, list[int]] = {rid: [] for rid in kids_rooms}
    for i, age in enumerate(sorted(kid_ages, reverse=True)):
        if kids_rooms:
            kids_by_room[kids_rooms[i % len(kids_rooms)]].append(age)

    for rid, fns in option.rooms.items():
        plan = plans[rid]
        ids = _Ids(rid)
        items: list[ItemSpec] = []
        for fn in fns:
            if fn == "sleep_parents":
                if adults >= 2 or bed_w >= 1400:
                    items.append(double_bed(ids, rid, bed_w))
                else:
                    items += single_beds(ids, rid, "bed_single")
                if (
                    not has_wardrobe_room
                    and profile.get("bedroom", {}).get("wardrobe") != "wardrobe_room"
                ):
                    items += wardrobes(ids, rid, int(rule("needs", f"wardrobe_width.{clothes}")))
            elif fn == "sleep_elderly":
                for _ in range(max(elderly, 1)):
                    items += single_beds(ids, rid, "bed_single")
                items += wardrobes(ids, rid, int(rule("needs", "wardrobe_width.few")))
            elif fn == "kids":
                ages = kids_by_room.get(rid, [])
                items += _kids_beds(ids, rid, ages, profile)
                desk_from = int(rule("needs", "kids.desk_from_age"))
                for a in ages:
                    if a >= desk_from:
                        items += desks(ids, rid, "kids_desk")
                items += wardrobes(ids, rid, int(rule("needs", "wardrobe_width.few")))
                if "play" in profile.get("kids", {}).get("zones", []) and ages and min(ages) < 10:
                    z = int(rule("needs", "kids.play_zone"))
                    items.append(free_zone(ids, rid, "play", "kids_play", z, z))
            elif fn == "living":
                bed = bool(profile.get("living", {}).get("sofa_bed")) or (
                    "guest" in fns and guest_overnight
                )
                s = sofas(ids, rid, seats, bed)
                items += s
                if profile.get("living", {}).get("screen", "tv55") not in ("none", "projector"):
                    items.append(tv(ids, rid, s[0].id))
            elif fn == "dining":
                items += dining(ids, rid, dining_seats, required="living" not in fns)
            elif fn == "work":
                items += desks(ids, rid)
            elif fn == "guest" and "living" not in fns:
                items += single_beds(ids, rid, "bed_single")
                items[-1].required = items[-2].required = False
            elif fn == "sport":
                mw, md = rule("needs", "sport.mat")
                items.append(free_zone(ids, rid, "sport", "living", int(mw), int(md)))
            elif fn == "entry":
                w = int(rule("needs", f"hallway_width.{hall}"))
                # в прихожей купе: проход перед ним hallway.front_clear, распашному нужно больше (H4)
                hall_group = ""
                for step, hw in enumerate(wardrobe_sizes(w)):
                    hall_w = _sliding(
                        wardrobe(ids, rid, hw, "entry", "depth_narrow", "hallway.front_clear")
                    )
                    hall_group = hall_group or hall_w.id
                    items += _group([hall_w], hall_group, step, step)
                if "seat" in profile.get("spaces", {}).get("hall_extra", []):
                    bw, bd, bh = size("hallway_bench")
                    items.append(
                        ItemSpec(
                            ids("bench"),
                            "hallway_bench",
                            rid,
                            "entry",
                            [Part("hallway_bench", 0, 0, bw, bd, bh)],
                            [clear(0, bd, bw, int(rule("placement", "hallway.front_clear")))],
                            required=False,
                        )
                    )
            elif fn == "bath":
                items += _bath(ids, rid, plan, profile)
            elif fn == "storage":
                rw, rd, rh = size("rack")
                items.append(
                    ItemSpec(
                        ids("rack"),
                        "rack",
                        rid,
                        "storage",
                        [Part("rack", 0, 0, rw, rd, rh)],
                        [clear(0, rd, rw, int(rule("placement", "passage.min")))],
                        required=False,
                    )
                )
        out[rid] = items
    return out


def sleep_capacity(items: dict[str, list[ItemSpec]]) -> int:
    """Спальных мест (из группы альтернатив считается одна)."""
    seen: set[str] = set()
    n = 0
    for its in items.values():
        for it in its:
            if not it.required or it.type not in SLEEP_CAPACITY:
                continue
            if it.alt_group:
                if it.alt_group in seen:
                    continue
                seen.add(it.alt_group)
            n += SLEEP_CAPACITY[it.type]
    return n
