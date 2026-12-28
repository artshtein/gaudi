"""Шаг 4 пайплайна: варианты кухонного гарнитура (docs/GENERATOR.md 3, шаг 4; H6, H9).

Ряд гарнитура: последовательность модулей вдоль стены. Холодильник с края, мойка рядом с
посудомойкой, между мойкой и плитой рабочая поверхность, плита не у торца ряда. Свободные участки
заполняются модулями 150-900 с шагом 50. Угловой гарнитур: ряд A доходит до угла глухим угловым
модулем, ряд B начинается от него. Варианты перебираются, плохие отсекаются правилами, остальные
сортируются по оценке; какой взять, решает расстановка вместе с остальной мебелью.
"""

from dataclasses import dataclass, field
from math import hypot
from typing import TYPE_CHECKING, Any

from app.generator.analyze import RoomPlan
from app.generator.design import KitchenModule
from app.generator.geom import SIDES, Rect, Side, local_to_world, side_length, to_side
from app.generator.rules import rule

if TYPE_CHECKING:
    from app.generator.needs import ItemSpec

TOP = 6
STEP = 100  # шаг перебора свободных отрезков, мм (кратно 50)
FIXED = ("fridge", "sink", "dishwasher", "hob", "washer", "corner")


@dataclass
class KitchenOption:
    layout: str  # linear | corner
    sides: list[Side]
    modules: list[KitchenModule]  # offset: от начала стороны помещения, мм
    body: list[Rect]
    clear: list[Rect]
    sink_at: tuple[int, int]
    score: float
    notes: list[str] = field(default_factory=list)
    placed: list[tuple[str, Side, int, int]] = field(
        default_factory=list
    )  # модуль, сторона, t0, t1

    def module_rect(self, i: int, plan: RoomPlan) -> Rect:
        name, side, t0, t1 = self.placed[i]
        return local_to_world(plan.rect, side, t0, t1, 0, _depth(name))


def _r(name: str) -> int:
    return int(rule("needs", f"kitchen_modules.{name}"))


def _depth(name: str) -> int:
    if name == "fridge":
        return int(rule("needs", "furniture.fridge")[1])
    return int(rule("placement", "kitchen.counter_d"))


def appliances(profile: dict[str, Any]) -> dict[str, int]:
    """Ширины встроенных и отдельных приборов в ряду."""
    k = profile.get("kitchen", {})
    have = set(k.get("appliances") or [])
    out = {
        "fridge": _r("fridge_sbs")
        if "fridge_sbs" in have
        else int(rule("needs", "furniture.fridge")[0])
    }
    out["sink"] = _r("sink")
    if "dw60" in have:
        out["dishwasher"] = _r("dw60")
    elif "dw45" in have:
        out["dishwasher"] = _r("dw45")
    out["hob"] = _r("hob_small") if k.get("hob") == "induction2" else _r("hob")
    washer_place = profile.get("laundry", {}).get("washer_place")
    if "washer_kitchen" in have or washer_place == "kitchen":
        out["washer"] = _r("washer")
    return out


def split_fill(x: int) -> list[int] | None:
    """Свободный отрезок → модули 150-900 с шагом 50; None, если так не разбить."""
    lo, hi, step = _r("min"), _r("max"), int(rule("placement", "kitchen.module_step"))
    if x == 0:
        return []
    if x < lo or x % step:
        return None
    n = -(-x // hi)
    base = (x // n) // step * step
    out = [base] * n
    rest = x - base * n
    i = 0
    while rest > 0:
        out[i] += step
        rest -= step
        i += 1
    return out


# ------------------------------------------------------------------ свободные отрезки
def _project(plan: RoomPlan, side: Side, r: Rect) -> tuple[int, int]:
    a = to_side(plan.rect, side, (r.x0, r.y0))
    b = to_side(plan.rect, side, (r.x1, r.y1))
    return min(a, b), max(a, b)


def free_segments(plan: RoomPlan, side: Side) -> list[tuple[int, int]]:
    """Участки стороны, где можно поставить нижние модули."""
    L = side_length(plan.rect, side)
    depth = int(rule("placement", "kitchen.counter_d"))
    counter_h = 900
    margin = int(rule("placement", "passage.door_margin"))
    band = local_to_world(plan.rect, side, 0, L, 0, depth + 50)
    blocked: list[tuple[int, int]] = []
    for z in plan.door_zones + plan.obstacles:
        if z.overlap(band):
            blocked.append(_project(plan, side, z.intersect(band) or z))
    blocked += plan.open_spans.get(side, [])
    for g in plan.gaps:
        if g.side != side:
            continue
        if g.kind != "window":
            blocked.append((g.t0 - margin, g.t1 + margin))
        elif g.sill < counter_h:
            blocked.append((g.t0, g.t1))
    blocked.sort()
    out, cur = [], 0
    for a, b in blocked:
        if a > cur:
            out.append((cur, a))
        cur = max(cur, b)
    if cur < L:
        out.append((cur, L))
    step = int(rule("placement", "kitchen.module_step"))
    # кратность 50: начало вверх, конец вниз
    out = [(-(-a // step) * step, b // step * step) for a, b in out]
    return [(a, b) for a, b in out if b - a > 0]


# ------------------------------------------------------------------ последовательности
def _orders(app: dict[str, int]) -> list[list[str]]:
    """Порядки модулей без заполнителей: 'f' обозначает свободный участок."""
    wash = ["sink", "dishwasher"] if "dishwasher" in app else ["sink"]
    if "washer" in app:
        wash = [*wash, "washer"]
    variants = [wash, wash[::-1]]
    out = []
    for w in variants:
        out.append(["fridge", "f", *w, "g", "hob", "h"])
        out.append(["fridge", "f", "hob", "g", *w, "h"])
    return out


FILLS = ("f", "g", "h", "ca", "cb")
MAX_SEQS = 300  # раскладок на один порядок модулей


def _mins(order: list[str]) -> dict[str, int]:
    """Минимумы заполнителей: между мойкой и плитой рабочая поверхность, у плиты отступ."""
    edge = int(rule("placement", "kitchen.hob_edge_min"))
    out = {t: 0 for t in order if t in FILLS}
    if "g" in out:
        out["g"] = int(rule("placement", "kitchen.sink_hob_min"))
    for k, t in enumerate(order):
        if t == "hob":
            for n in (k - 1, k + 1):
                if 0 <= n < len(order) and order[n] in out:
                    out[order[n]] = max(out[order[n]], edge)
    return out


def _fills(order: list[str], widths: dict[str, int], L: int) -> list[list[tuple[str, int]]]:
    """Все раскладки порядка ровно на длину L: запас по заполнителям с шагом STEP."""
    mins = _mins(order)
    names = [t for t in order if t in mins]
    free = L - sum(widths[t] for t in order if t not in mins) - sum(mins.values())
    if free < 0 or (not names and free):
        return []
    out: list[list[tuple[str, int]]] = []

    def emit(extra: list[int]) -> None:
        sizes = {t: mins[t] + e for t, e in zip(names, extra, strict=True)}
        seq: list[tuple[str, int]] = []
        for t in order:
            if t not in mins:
                seq.append((t, widths[t]))
                continue
            parts = split_fill(sizes[t])
            if parts is None:
                return
            seq += [("base", x) for x in parts]
        out.append(seq)

    def rec(acc: list[int], left: int) -> None:
        if len(out) >= MAX_SEQS:
            return
        if len(acc) == len(names) - 1:
            emit([*acc, left])
            return
        for e in range(0, left + 1, STEP):
            rec([*acc, e], left - e)

    if not names:
        emit([])
        return out
    rec([], free)
    rest = free % STEP
    if not out and rest:
        # остаток меньше шага достался последнему участку и не разбился на модули:
        # отдаём его другому, иначе из-за 50 мм выпадает посудомойка
        for t in names[:-1]:
            mins[t] += rest
            rec([], free - rest)
            mins[t] -= rest
    return out


def _build(
    plan: RoomPlan,
    legs: list[tuple[Side, int, list[tuple[str, int]]]],
    layout: str,
    off_window: bool,
) -> KitchenOption | None:
    placed: list[tuple[str, Side, int, int]] = []
    for side, start, seq in legs:
        t = start
        for name, w in seq:
            placed.append((name, side, t, t + w))
            t += w
    opt = KitchenOption(
        layout=layout,
        sides=[s for s, _, _ in legs],
        modules=[],
        body=[],
        clear=[],
        sink_at=(0, 0),
        score=0.0,
        placed=placed,
    )
    aisle = int(rule("placement", "kitchen.aisle_one_cook"))
    depth = int(rule("placement", "kitchen.counter_d"))
    edge = int(rule("placement", "kitchen.hob_edge_min"))
    for i, (name, side, t0, t1) in enumerate(placed):
        r = opt.module_rect(i, plan)
        if any(r.overlap(z) for z in plan.door_zones + plan.obstacles):
            return None
        if name == "fridge" and any(r.overlap(z) for z in plan.window_zones):
            return None
        # окно бывает и на соседней стене: смотрим на плане, а не вдоль ряда (H9)
        near = r.inflate(edge)
        if off_window and name == "hob" and any(near.overlap(z) for z in plan.window_zones):
            return None
        if r.overlap(plan.rect) != r.area:
            return None
        opt.body.append(r)
        opt.modules.append(
            KitchenModule(module=name, w=t1 - t0, wall=plan.wall_ids.get(side, ""), offset=t0)
        )
    for side, start, seq in legs:
        length = sum(w for _, w in seq)
        opt.clear.append(
            local_to_world(plan.rect, side, start, start + length, depth, depth + aisle)
        )
    return opt


def _center(opt: KitchenOption, plan: RoomPlan, name: str) -> tuple[int, int] | None:
    i = next((i for i, p in enumerate(opt.placed) if p[0] == name), None)
    return None if i is None else opt.module_rect(i, plan).center


def _score(opt: KitchenOption, plan: RoomPlan) -> bool:
    """Оценка варианта; False, если стояк слишком далеко (H6)."""
    sink = _center(opt, plan, "sink")
    hob = _center(opt, plan, "hob")
    fridge = _center(opt, plan, "fridge")
    assert sink and hob and fridge
    opt.sink_at = sink
    score = 100.0
    if plan.sewer is None:
        opt.notes.append("стояк канализации не найден: привязку мойки проверить по месту")
    else:
        for name, key in (
            ("sink", "sink_max"),
            ("dishwasher", "dishwasher_max"),
            ("washer", "washer_max"),
        ):
            c = _center(opt, plan, name)
            if c is None:
                continue
            d = hypot(c[0] - plan.sewer[0], c[1] - plan.sewer[1])
            if d > float(rule("placement", f"riser.{key}")):
                return False
            if name == "sink":
                score -= d / 100
    lo = float(rule("placement", "kitchen.triangle_side_min"))
    hi = float(rule("placement", "kitchen.triangle_side_max"))
    for a, b in ((sink, hob), (hob, fridge), (fridge, sink)):
        d = hypot(a[0] - b[0], a[1] - b[1])
        score -= max(lo - d, d - hi, 0) / 100
    work = _worktop(opt)
    if work < int(rule("placement", "kitchen.sink_hob_min")):
        return False
    score += min(work, 1200) / 100
    if opt.layout == "corner":
        score += 3  # угловой даёт больше столешницы при той же длине стены
    opt.score = round(score, 1)
    return True


def _worktop(opt: KitchenOption) -> int:
    """Рабочая поверхность между мойкой и плитой, мм (H9)."""
    names = [p[0] for p in opt.placed]
    i, j = sorted((names.index("sink"), names.index("hob")))
    return sum(p[3] - p[2] for p in opt.placed[i + 1 : j])


DROP_ORDER = (
    ("dishwasher", "посудомойка не поместилась в гарнитур"),
    ("washer", "стиральная машина не поместилась на кухне"),
)


def options(plan: RoomPlan, profile: dict[str, Any]) -> list[KitchenOption]:
    """Варианты с полным набором техники; если их нет, без посудомойки, затем без стиральной.
    Плита у окна (H9) остаётся, только когда иначе гарнитур не встаёт ни с каким набором."""
    return _with_drops(plan, profile, off_window=True) or _with_drops(
        plan, profile, off_window=False
    )


def _with_drops(plan: RoomPlan, profile: dict[str, Any], off_window: bool) -> list[KitchenOption]:
    app = appliances(profile)
    notes = [] if off_window else ["плиту не удалось отодвинуть от окна"]
    while True:
        out = _options(plan, app, off_window)
        if out:
            for o in out:
                o.notes = notes + o.notes
            return out
        drop = next(((k, why) for k, why in DROP_ORDER if k in app), None)
        if drop is None:
            return []
        app = {k: v for k, v in app.items() if k != drop[0]}
        notes.append(drop[1])


def _options(plan: RoomPlan, app: dict[str, int], off_window: bool) -> list[KitchenOption]:
    cap = int(rule("placement", "kitchen.run_max"))
    depth = int(rule("placement", "kitchen.counter_d"))
    found: list[KitchenOption] = []

    # линейный: на каждом свободном отрезке, у одного или другого края
    for side in SIDES:
        for a, b in free_segments(plan, side):
            L = min(b - a, cap)
            for start in {a, b - L}:
                for order in _orders(app):
                    for ordr in (order, order[::-1]):
                        for seq in _fills(ordr, app, L):
                            opt = _build(plan, [(side, start, seq)], "linear", off_window)
                            if opt and _score(opt, plan):
                                found.append(opt)

    # угловой: ряд A до угла (по часовой), ряд B от угла; порядок модулей режется в любом месте
    widths = {**app, "corner": depth}
    for i, sa in enumerate(SIDES):
        sb = SIDES[(i + 1) % 4]
        la = side_length(plan.rect, sa)
        seg_a = next(((a, b) for a, b in free_segments(plan, sa) if b == la), None)
        seg_b = next(((a, b) for a, b in free_segments(plan, sb) if a == 0), None)
        if not seg_a or not seg_b:
            continue
        len_a = min(seg_a[1] - seg_a[0], cap)
        len_b = min(seg_b[1] - depth, cap)
        if len_a < depth or len_b <= 0:
            continue
        for order in _orders(app):
            for ordr in (order, order[::-1]):
                for cut in range(len(ordr) + 1):
                    a_order = [*ordr[:cut], "ca", "corner"]
                    b_order = ["cb", *ordr[cut:]]
                    seqs_a = _fills(a_order, widths, len_a)[:20]
                    seqs_b = _fills(b_order, widths, len_b)[:20] if seqs_a else []
                    for seq_a in seqs_a:
                        for seq_b in seqs_b:
                            opt = _build(
                                plan,
                                [(sa, la - len_a, seq_a), (sb, depth, seq_b)],
                                "corner",
                                off_window,
                            )
                            if opt and _score(opt, plan):
                                found.append(opt)

    found.sort(key=lambda o: -o.score)
    out: list[KitchenOption] = []
    keys: set[tuple[Any, ...]] = set()
    for o in found:
        key = (
            o.layout,
            tuple(o.sides),
            o.sink_at[0] // 300,
            o.sink_at[1] // 300,
            _center(o, plan, "hob"),
        )
        if key in keys:
            continue
        keys.add(key)
        out.append(o)
        if len(out) == TOP:
            break
    return out


def kitchen_item(plan: RoomPlan, opts: list[KitchenOption]) -> "ItemSpec":
    """Гарнитур как предмет расстановки: решатель выбирает один из готовых вариантов."""
    from app.generator.needs import FixedOption, ItemSpec

    fixed = [
        FixedOption(
            parts=[(p[0], o.module_rect(i, plan)) for i, p in enumerate(o.placed)],
            clears=list(o.clear),
            score=o.score,
            ref=o,
        )
        for o in opts
    ]
    return ItemSpec(
        f"{plan.room.id}-kitchen-1",
        "kitchen",
        plan.room.id,
        "kitchen_work",
        [],
        [],
        anchor="fixed",
        required=True,
        fixed=fixed,
    )
