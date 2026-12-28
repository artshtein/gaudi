"""Шаг 5 пайплайна: расстановка мебели в помещении на CP-SAT (docs/GENERATOR.md 3.1, D-018).

Пристенный предмет: для каждой стороны свой булев «стоит у этой стены» и целый сдвиг t вдоль неё.
Части и зоны обслуживания превращаются в опциональные интервалы, начало которых линейно по t.
Ограничения:
- корпуса не пересекаются между собой, с оборудованием и с зонами дверей;
- зона обслуживания предмета свободна от чужих корпусов и оборудования (с чужими зонами и
  зонами дверей пересекаться может: это общий проход);
- высокие корпуса не заходят в полосу перед окном;
- мойка, унитаз, стиральная машина не дальше допустимого от стояка (квадрат R/√2 вокруг стояка).
Цель: сумма весов `placement.weights` (обязательный предмет весит больше любого удобства, поэтому
выпадает только тот, что не помещается). K вариантов: после каждого решения запрет повтора.
Проход от двери до зон обслуживания (H2) проверяется после решения; не прошёл: отсечение.
"""

import time
from dataclasses import dataclass, field
from math import sqrt
from typing import Any

from ortools.sat.python import cp_model

from app.generator.analyze import LOW_OBSTACLES, RoomPlan
from app.generator.checks import unreachable
from app.generator.geom import OPPOSITE, SIDES, Rect, Side, local_to_world, side_length
from app.generator.needs import SLEEP_CAPACITY, FixedOption, ItemSpec, Part
from app.generator.rules import rule

CORE = ("kitchen", "toilet", "bath_sink", "bath", "shower")  # плюс спальные места
SCALE = 100  # баллы × 100: коэффициенты цели целые
ROTATION: dict[Side, int] = {"N": 0, "E": 90, "S": 180, "W": 270}
LEFT: dict[Side, Side] = {"N": "W", "E": "N", "S": "E", "W": "S"}  # слева от сидящего лицом к стене
DIVERSE_MM = 300
H2_RETRIES = 10
# доли условного времени комнаты: первое полное решение самое трудное, остальные ищутся от него
FIRST_SHARE = 0.26
TOTAL_SHARE = 0.4


@dataclass
class Placement:
    item_id: str
    type: str
    side: Side | None
    x: int
    y: int
    rotation: int
    parts: list[tuple[str, Rect]]
    clears: list[Rect]
    ref: Any = None  # вариант кухни


@dataclass
class Variant:
    placements: list[Placement]
    score: float
    terms: dict[str, float] = field(default_factory=dict)
    dropped: list[str] = field(default_factory=list)
    unreachable: list[str] = field(default_factory=list)


@dataclass
class _Alt:
    item: ItemSpec
    lit: cp_model.IntVar
    side: Side | None = None
    t: cp_model.IntVar | None = None
    xy: tuple[cp_model.IntVar, cp_model.IntVar, bool] | None = None  # free: x, y, повёрнут
    fixed: FixedOption | None = None
    bodies: list[tuple[Any, Any]] = field(default_factory=list)
    clears: list[tuple[Any, Any]] = field(default_factory=list)


def W(name: str) -> int:
    return round(float(rule("placement", f"weights.{name}")) * SCALE)


def _weight_name(it: ItemSpec) -> str:
    if not it.required:
        return "optional"
    if it.type in SLEEP_CAPACITY or it.type in CORE:
        return "required_core"
    return "required_work" if it.zone_kind == "work" else "required"


def _affine(room: Rect, side: Side, p: Part) -> tuple[int, int, int, int, int, int]:
    """Начало прямоугольника части как ax·t + bx, ay·t + by и его размеры на плане."""
    if side == "N":
        return 1, room.x0 + p.x, 0, room.y0 + p.y, p.w, p.d
    if side == "E":
        return 0, room.x1 - p.y - p.d, 1, room.y0 + p.x, p.d, p.w
    if side == "S":
        return -1, room.x1 - p.x - p.w, 0, room.y1 - p.y - p.d, p.w, p.d
    return 0, room.x0 + p.y, -1, room.y1 - p.x - p.w, p.d, p.w


def _bounds(item: ItemSpec) -> tuple[int, int, int]:
    rects = [*item.parts, *item.clears]
    lo = min(r.x for r in rects)
    hi = max(r.x + r.w for r in rects)
    depth = max(r.y + r.d for r in rects)
    return lo, hi, depth


def _world(room: Rect, side: Side, t: int, p: Part) -> Rect:
    return local_to_world(room, side, t + p.x, t + p.x + p.w, p.y, p.y + p.d)


class _Model:
    def __init__(self, plan: RoomPlan, items: list[ItemSpec]) -> None:
        self.plan, self.items = plan, items
        self.m = cp_model.CpModel()
        self.alts: dict[str, list[_Alt]] = {}
        self.terms: dict[str, list[tuple[int, Any]]] = {}
        self.window_sides = {g.side for g in plan.gaps if g.kind == "window"}
        self.door_sides = {g.side for g in plan.gaps if g.kind != "window"}
        for it in items:
            self.alts[it.id] = self._alternatives(it)
        self._presence()
        self._no_overlap()
        self._sewer()
        self._soft()
        self.m.maximize(sum(w * e for ts in self.terms.values() for w, e in ts))

    # ---------------------------------------------------------------- переменные
    def _iv(self, start: Any, size: int, lit: Any, name: str) -> Any:
        return self.m.new_optional_fixed_size_interval_var(start, size, lit, name)

    def _alternatives(self, it: ItemSpec) -> list[_Alt]:
        room = self.plan.rect
        out: list[_Alt] = []
        if it.anchor == "fixed":
            for k, fo in enumerate(it.fixed):
                lit = self.m.new_bool_var(f"{it.id}:k{k}")
                a = _Alt(it, lit, fixed=fo)
                for j, (_, r) in enumerate(fo.parts):
                    a.bodies.append(
                        (
                            self._iv(r.x0, r.w, lit, f"{it.id}k{k}bx{j}"),
                            self._iv(r.y0, r.h, lit, f"{it.id}k{k}by{j}"),
                        )
                    )
                for j, r in enumerate(fo.clears):
                    r2 = r.intersect(room)
                    if r2 is None:
                        continue
                    a.clears.append(
                        (
                            self._iv(r2.x0, r2.w, lit, f"{it.id}k{k}cx{j}"),
                            self._iv(r2.y0, r2.h, lit, f"{it.id}k{k}cy{j}"),
                        )
                    )
                out.append(a)
            return out
        if it.anchor == "free":
            c = it.clears[0]
            for rot, (w, d) in enumerate(((c.w, c.d), (c.d, c.w))):
                if w > room.w or d > room.h or (rot and c.w == c.d):
                    continue
                lit = self.m.new_bool_var(f"{it.id}:r{rot}")
                x = self.m.new_int_var(room.x0, room.x1 - w, f"{it.id}x{rot}")
                y = self.m.new_int_var(room.y0, room.y1 - d, f"{it.id}y{rot}")
                a = _Alt(it, lit, xy=(x, y, bool(rot)))
                a.clears.append(
                    (self._iv(x, w, lit, f"{it.id}fx{rot}"), self._iv(y, d, lit, f"{it.id}fy{rot}"))
                )
                out.append(a)
            return out
        lo, hi, depth = _bounds(it)
        for side in SIDES:
            L = side_length(room, side)
            across = room.h if side in ("N", "S") else room.w
            if depth > across or hi - lo > L:
                continue
            lit = self.m.new_bool_var(f"{it.id}:{side}")
            t = self.m.new_int_var(-lo, L - hi, f"{it.id}t{side}")
            a = _Alt(it, lit, side=side, t=t)
            for kind, rects in (("b", it.parts), ("c", it.clears)):
                for j, p in enumerate(rects):
                    ax, bx, ay, by, sx, sy = _affine(room, side, p)
                    ix = self._iv(ax * t + bx, sx, lit, f"{it.id}{side}{kind}x{j}")
                    iy = self._iv(ay * t + by, sy, lit, f"{it.id}{side}{kind}y{j}")
                    (a.bodies if kind == "b" else a.clears).append((ix, iy))
            out.append(a)
        return out

    def _presence(self) -> None:
        groups: dict[str, list[ItemSpec]] = {}
        for it in self.items:
            if it.alt_group:
                groups.setdefault(it.alt_group, []).append(it)
            else:
                lits = [a.lit for a in self.alts[it.id]]
                self.m.add_at_most_one(lits)
                self._term(_weight_name(it), sum(lits))
        for g, its in groups.items():
            lits = [a.lit for it in its for a in self.alts[it.id]]
            self.m.add_at_most_one(lits)
            self._term(_weight_name(its[0]), sum(lits))
            for it in its:
                if step := it.prefer.get("step"):  # меньше обычного: только если иначе не встаёт
                    lits_ = sum(a.lit for a in self.alts[it.id])
                    name = "compact_step" if it.required else "compact_step_optional"
                    self._term(name, step * lits_)
                if it.prefer.get("rank") == 0:
                    self._term("alt_rank", sum(a.lit for a in self.alts[it.id]))
            del g

    def _const(self, r: Rect, name: str) -> tuple[Any, Any]:
        return (
            self.m.new_fixed_size_interval_var(r.x0, r.w, f"{name}x"),
            self.m.new_fixed_size_interval_var(r.y0, r.h, f"{name}y"),
        )

    def _consts(self, rects: list[Rect], name: str) -> list[list[tuple[Any, Any]]]:
        """Неподвижные прямоугольники группами, внутри группы без пересечений."""
        groups: list[list[Rect]] = []
        for r in rects:
            if not r.area:
                continue
            g = next((g for g in groups if not any(r.overlap(o) for o in g)), None)
            if g is None:
                groups.append([r])
            else:
                g.append(r)
        return [
            [self._const(r, f"{name}{k}_{i}") for i, r in enumerate(g)]
            for k, g in enumerate(groups)
        ]

    def _no_overlap(self) -> None:
        plan = self.plan
        hard = [
            r
            for r, k in zip(plan.obstacles, plan.obstacle_kinds, strict=True)
            if k not in LOW_OBSTACLES
        ]
        bodies = [b for alts in self.alts.values() for a in alts for b in a.bodies]
        self._no2d(bodies)
        for g in self._consts(plan.obstacles + plan.door_zones, "fixed"):
            self._no2d(bodies + g)
        for side, spans in plan.open_spans.items():
            # спиной к пустоте не ставим; боком к ней предмет стоять может
            backs = [b for al in self.alts.values() for a in al if a.side == side for b in a.bodies]
            strips = [local_to_world(plan.rect, side, a, b, 0, 1) for a, b in spans]
            for g in self._consts(strips, f"open{side}"):
                self._no2d(backs + g)
        tall = [b for alts in self.alts.values() for a in alts if a.item.tall for b in a.bodies]
        if tall:
            for g in self._consts(plan.window_zones, "win"):
                self._no2d(tall + g)
        hard_groups = self._consts(hard, "hard")
        for item_id, alts in self.alts.items():
            others = [
                b for j, al in self.alts.items() if j != item_id for a in al for b in a.bodies
            ]
            n = max((len(a.clears) for a in alts), default=0)
            for k in range(n):
                clears = [a.clears[k] for a in alts if len(a.clears) > k]
                self._no2d(clears + others)
                for g in hard_groups:
                    self._no2d(clears + g)

    def _no2d(self, ivs: list[tuple[Any, Any]]) -> None:
        if len(ivs) > 1:
            self.m.add_no_overlap_2d([x for x, _ in ivs], [y for _, y in ivs])

    # ---------------------------------------------------------------- стояк
    def _center2(self, a: _Alt) -> tuple[Any, Any] | None:
        """Удвоенный центр главной части (чтобы остаться в целых)."""
        if a.side is None or a.t is None or not a.item.parts:
            return None
        ax, bx, ay, by, sx, sy = _affine(self.plan.rect, a.side, a.item.parts[0])
        return 2 * (ax * a.t + bx) + sx, 2 * (ay * a.t + by) + sy

    def _sewer(self) -> None:
        s = self.plan.sewer
        for alts in self.alts.values():
            for a in alts:
                limit = a.item.prefer.get("sewer_max")
                if not limit or s is None:
                    continue
                c = self._center2(a)
                if c is None:
                    continue
                r2 = int(2 * limit / sqrt(2))
                for k, v in enumerate(c):
                    self.m.add(v - 2 * s[k] <= r2).only_enforce_if(a.lit)
                    self.m.add(2 * s[k] - v <= r2).only_enforce_if(a.lit)
                    dev = self.m.new_int_var(
                        0, 4 * max(self.plan.rect.w, self.plan.rect.h) + 4 * 10**4, ""
                    )
                    self.m.add(dev >= v - 2 * s[k]).only_enforce_if(a.lit)
                    self.m.add(dev >= 2 * s[k] - v).only_enforce_if(a.lit)
                    self.m.add(dev == 0).only_enforce_if(~a.lit)
                    self._term("sewer_per_100mm", dev, per_mm=2 * 100)

    # ---------------------------------------------------------------- мягкие правила
    def _term(self, name: str, expr: Any, per_mm: int = 0) -> None:
        w = W(name)
        if per_mm:
            # вес на 100 мм: коэффициент на мм дробный, поэтому делим через отдельную переменную
            q = self.m.new_int_var(-(10**7), 10**7, f"q:{name}")
            self.m.add_division_equality(q, expr, per_mm)
            self.terms.setdefault(name, []).append((w, q))
        else:
            self.terms.setdefault(name, []).append((w, expr))

    def _soft(self) -> None:
        sofa_alts: dict[str, list[_Alt]] = {}
        for it in self.items:
            if it.type.startswith("sofa"):
                sofa_alts.setdefault(it.alt_group or it.id, []).extend(self.alts[it.id])
        for it in self.items:
            alts = self.alts[it.id]
            pref = it.prefer
            for a in alts:
                if a.fixed is not None:
                    self._term("kitchen_score", a.lit * round(a.fixed.score))
                if a.side is None or a.t is None:
                    continue
                s, lit, t = a.side, a.lit, a.t
                L = side_length(self.plan.rect, s)
                if pref.get("not_window_wall") and s in self.window_sides:
                    self._term("bed_window_wall" if "bed" in it.type else "sofa_window_wall", lit)
                if pref.get("see_door") and s in self.door_sides:
                    self._term("bed_door_wall", lit)
                if pref.get("center_on_wall"):
                    lo, hi, _ = _bounds(it)
                    body_lo = min(p.x for p in it.parts)
                    body_hi = max(p.x + p.w for p in it.parts)
                    mid2 = L  # удвоенная середина стены
                    c2 = 2 * t + body_lo + body_hi
                    dev = self.m.new_int_var(0, 2 * L, "")
                    self.m.add(dev >= c2 - mid2).only_enforce_if(lit)
                    self.m.add(dev >= mid2 - c2).only_enforce_if(lit)
                    self.m.add(dev == 0).only_enforce_if(~lit)
                    self._term("bed_center_per_100mm", dev, per_mm=2 * 100)
                    del lo, hi
                if pref.get("facing"):
                    for sa in sofa_alts.get(pref["facing"], []):
                        if sa.side == OPPOSITE[s]:
                            both = self.m.new_bool_var("")
                            self.m.add_implication(both, lit)
                            self.m.add_implication(both, sa.lit)
                            self._term("tv_facing_sofa", both)
                if pref.get("not_facing_window") and OPPOSITE[s] in self.window_sides:
                    self._term("tv_facing_window", lit)
                if pref.get("light_left"):
                    if LEFT[s] in self.window_sides:
                        self._term("desk_light_left", lit)
                        # ближе к окну: к началу стороны (левый угол для сидящего)
                        tt = self.m.new_int_var(0, L, "")
                        self.m.add(tt == t).only_enforce_if(lit)
                        self.m.add(tt == 0).only_enforce_if(~lit)
                        self._term("desk_from_window_per_100mm", tt, per_mm=100)
                    elif s in self.window_sides:
                        self._term("desk_facing_window", lit)
                if pref.get("near_window") and it.zone_kind == "dining" and s in self.window_sides:
                    self._term("dining_window_wall", lit)
                if pref.get("corner"):
                    lo, hi, _ = _bounds(it)
                    at = self.m.new_bool_var("")
                    self.m.add_implication(at, lit)
                    end = self.m.new_bool_var("")
                    self.m.add(t == -lo).only_enforce_if([at, end.Not()])
                    self.m.add(t == L - hi).only_enforce_if([at, end])
                    self._term("wardrobe_corner", at)


def _extract(mod: _Model, solver: cp_model.CpSolver) -> Variant:
    room = mod.plan.rect
    placements: list[Placement] = []
    dropped: list[str] = []
    seen_groups: set[str] = set()
    for it in mod.items:
        chosen = next((a for a in mod.alts[it.id] if solver.boolean_value(a.lit)), None)
        if chosen is None:
            if it.alt_group:
                continue
            dropped.append(it.id)
            continue
        if it.alt_group:
            seen_groups.add(it.alt_group)
        if chosen.fixed is not None:
            parts = list(chosen.fixed.parts)
            clears = list(chosen.fixed.clears)
            side, rot = None, 0
            ref = chosen.fixed.ref
        elif chosen.xy is not None:
            x, y, turned = solver.value(chosen.xy[0]), solver.value(chosen.xy[1]), chosen.xy[2]
            c = it.clears[0]
            w, d = (c.d, c.w) if turned else (c.w, c.d)
            parts, clears, side, rot, ref = (
                [],
                [Rect(x, y, x + w, y + d)],
                None,
                90 if turned else 0,
                None,
            )
        else:
            assert chosen.side is not None and chosen.t is not None
            t = solver.value(chosen.t)
            side = chosen.side
            parts = [(p.type, _world(room, side, t, p)) for p in it.parts]
            clears = [
                _world(room, side, t, p).intersect(room) or _world(room, side, t, p)
                for p in it.clears
            ]
            rot, ref = ROTATION[side], None
        box_ = parts or [("clear", c) for c in clears]
        x0 = min(r.x0 for _, r in box_)
        y0 = min(r.y0 for _, r in box_)
        placements.append(Placement(it.id, it.type, side, x0, y0, rot, parts, clears, ref))
    # альтернативы без выбранной: обязательная группа выпала
    for it in mod.items:
        if it.alt_group and it.alt_group not in seen_groups:
            seen_groups.add(it.alt_group)
            dropped.append(it.alt_group)
    terms = {
        name: sum(w * solver.value(e) for w, e in ts) / SCALE for name, ts in mod.terms.items()
    }
    return Variant(placements, round(solver.objective_value / SCALE, 1), terms, dropped)


def reachable(plan: RoomPlan, v: Variant, passage: int) -> list[str]:
    """H2 в помещении: зоны дверей и обслуживания связаны проходом шириной passage.

    Возвращает id предметов, к которым не пройти (пусто, если всё в порядке).
    """
    bodies = [r for p in v.placements for _, r in p.parts]
    targets = {p.item_id: p.clears for p in v.placements}
    bad = unreachable(plan, bodies, targets, passage)
    if bad and bad[0] == "doors" and len(bad) == len(targets) + 1 and plan.door_zones:
        # проход не дошёл ни до одной двери: виноваты все
        return bad[1:] or ["door"]
    return bad


def _cut(mod: _Model, solver: cp_model.CpSolver) -> None:
    """Запрет повтора: хотя бы один предмет на другой стене или сдвинут на DIVERSE_MM."""
    lits: list[Any] = []
    for alts in mod.alts.values():
        for a in alts:
            if solver.boolean_value(a.lit):
                lits.append(a.lit.Not())
                if a.t is not None:
                    v = solver.value(a.t)
                    up, down = mod.m.new_bool_var(""), mod.m.new_bool_var("")
                    mod.m.add(a.t >= v + DIVERSE_MM).only_enforce_if(up)
                    mod.m.add(a.t <= v - DIVERSE_MM).only_enforce_if(down)
                    lits += [up, down]
            else:
                lits.append(a.lit)
    mod.m.add_bool_or(lits)


def _solver(budget: float, seed: int, wall_s: float) -> cp_model.CpSolver:
    """Один поток и условное время решателя: результат не зависит от загрузки машины.
    Срок по часам wall_s это страховка. Брать его впритык нельзя: CP-SAT прикидывает по прошлым
    шагам, успеет ли сделать следующий, и сдаётся задолго до срока (D-110)."""
    solver = cp_model.CpSolver()
    solver.parameters.max_deterministic_time = budget
    solver.parameters.max_time_in_seconds = max(wall_s, 0.05)
    solver.parameters.num_workers = 1
    solver.parameters.random_seed = seed
    return solver


def clear_passage(
    plan: RoomPlan, items: list[ItemSpec], v: Variant, passage: int
) -> Variant | None:
    """Убрать из расстановки то, из-за чего нет прохода (H2), начиная с самого неважного.

    Главное (кровати, гарнитур, сантехника) не трогаем: не вышло без него, вернём None.
    """
    spec = {it.id: it for it in items}

    def cost(p: Placement) -> int:
        return W(_weight_name(spec[p.item_id]))

    def without(ps: list[Placement]) -> int:
        return len(reachable(plan, Variant(ps, 0), passage))

    kept, removed = list(v.placements), []
    while without(kept):
        tries = [
            (without([q for q in kept if q is not p]), cost(p), k, p)
            for k, p in enumerate(kept)
            if _weight_name(spec[p.item_id]) != "required_core"
        ]
        if not tries:
            return None
        worst = min(tries, key=lambda t: t[:3])[3]
        kept.remove(worst)
        removed.append(worst)
    # проход мог открыть последний убранный предмет: остальные возвращаем, важные первыми
    for p in sorted(removed, key=cost, reverse=True):
        if not without([*kept, p]):
            kept.append(p)
    out = [p for p in v.placements if p in kept]
    terms = {k: w for k, w in v.terms.items() if k != "h2_unreachable"}
    gone = [p for p in v.placements if p not in kept]
    for p in gone:
        name = _weight_name(spec[p.item_id])
        terms[name] = terms.get(name, 0) - cost(p) / SCALE
    return Variant(
        out,
        round(v.score - sum(cost(p) for p in gone) / SCALE, 1),
        terms,
        v.dropped + [spec[p.item_id].alt_group or p.item_id for p in gone],
    )


def _hint_core(
    mod: _Model, plan: RoomPlan, items: list[ItemSpec], budget: float, seed: int, wall_s: float
) -> Variant | None:
    """Сначала расставляем только главное (кровати, гарнитур, сантехнику) и подсказываем это
    полной задаче: у неё сразу есть допустимое решение, дальше она только улучшает.
    Возвращает эту расстановку как запасной вариант (остальное в dropped)."""
    core = [it for it in items if _weight_name(it) == "required_core"]
    if not core or len(core) == len(items):
        return None
    small = _Model(plan, core)
    solver = _solver(budget, seed, wall_s)
    if solver.solve(small.m) not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return None
    fallback = _extract(small, solver)
    rest = {it.alt_group or it.id for it in items if it not in core}
    fallback.dropped += sorted(rest - set(fallback.dropped))
    for item_id, alts in mod.alts.items():
        src = small.alts.get(item_id) or []
        for k, a in enumerate(alts):
            b = src[k] if k < len(src) else None
            on = b is not None and solver.boolean_value(b.lit)
            mod.m.add_hint(a.lit, on)
            if not on or b is None:
                continue
            if a.t is not None and b.t is not None:
                mod.m.add_hint(a.t, solver.value(b.t))
            if a.xy is not None and b.xy is not None:
                mod.m.add_hint(a.xy[0], solver.value(b.xy[0]))
                mod.m.add_hint(a.xy[1], solver.value(b.xy[1]))
    return fallback


def place_room(
    plan: RoomPlan, items: list[ItemSpec], passage: int, k: int, time_limit_s: float, seed: int
) -> list[Variant]:
    """До k различных вариантов расстановки, лучшие первыми. Пусто, только если ставить нечего:
    иначе хотя бы один вариант, пусть с выпавшими предметами. time_limit_s в условных секундах
    решателя: одинаковая задача даёт одинаковый ответ на любой машине."""
    if not items:
        return []
    # часы только на случай зависшей машины, работу ограничивает условное время решателя
    deadline = time.monotonic() + float(rule("placement", "solver.room_wall_guard_s"))
    mod = _Model(plan, items)
    fallback = _hint_core(mod, plan, items, time_limit_s * 0.15, seed, deadline - time.monotonic())
    out: list[Variant] = []
    failed: list[Variant] = []
    first = time_limit_s * FIRST_SHARE
    per_solve = max(time_limit_s * 0.2 / (k + 1), 0.05)
    spent = 0.0
    tries = 0
    while len(out) < k and tries < k + H2_RETRIES:
        tries += 1
        left = deadline - time.monotonic()
        if tries > 1 and (left <= 0 or spent >= time_limit_s * TOTAL_SHARE):
            break
        solver = _solver(first if tries == 1 else per_solve, seed, max(left, 0.5))
        status = solver.solve(mod.m)
        spent += solver.response_proto.deterministic_time
        if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            break
        v = _extract(mod, solver)
        bad = reachable(plan, v, passage)
        if bad:
            v.terms["h2_unreachable"] = len(bad)
            v.unreachable = bad
            failed.append(v)
        else:
            out.append(v)
        _cut(mod, solver)
    out.sort(key=lambda v: -v.score)
    if out:
        return out
    # прохода нет ни в одной полной расстановке: убираем из них то, что его перекрывает
    eased = [e for v in failed if (e := clear_passage(plan, items, v, passage)) is not None]
    # или полная задача не решилась в срок (медленная машина): есть расстановка главного
    if fallback is not None and not reachable(plan, fallback, passage):
        eased.append(fallback)
    if eased:
        return sorted(eased, key=lambda v: -v.score)[:1]
    if failed:
        # без прохода ни одного: отдаём лучший, нарушение H2 покажет проверка
        return sorted(failed, key=lambda v: -v.score)[:1]
    # не нашлось ничего: пустая комната, всё в dropped, проверка покажет нехватку
    return [Variant([], 0.0, {}, sorted({it.alt_group or it.id for it in items}))]
