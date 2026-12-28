"""Ориентировочная смета по позициям листа 29 (D-090).

Цены лежат в packages/catalog/prices.yaml списками, увиденными в магазинах, со ссылкой на источник.
Уровни считаются по списку, а не назначаются. Позиция без источника остаётся без цены и попадает
в `missing`: сумма тогда нижняя граница, и вывод о бюджете это учитывает.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from app.core.config import get_settings
from app.domain.brief.realism import T
from app.generator import catalog
from app.generator.checks import KITCHEN_TALL
from app.generator.design import DesignModel

TIERS = ("budget", "mid", "premium")
TIER_NAME = {"budget": "эконом", "mid": "стандарт", "premium": "премиум"}
# в анкете сантехника входит в бюджет чистовых материалов, а не мебели, света и техники
PLUMBING = (
    "bath",
    "shower",
    "shower_small",
    "toilet_wall_hung",
    "toilet_floor",
    "bath_sink",
    "bath_sink_small",
)
CUT = 0.1  # крайние 10% списка: случайный товар раздела или распродажа

Span = tuple[int, int | None]  # верх None: магазин называет только «от»


@lru_cache
def load() -> dict[str, Any]:
    path = Path(get_settings().packages_dir) / "catalog" / "prices.yaml"
    data: dict[str, Any] = yaml.safe_load(path.read_text())
    return data


def _at(xs: list[float], q: float) -> float:
    """Квантиль с линейной интерполяцией."""
    pos = q * (len(xs) - 1)
    i = int(pos)
    nxt = xs[min(i + 1, len(xs) - 1)]
    return xs[i] + (nxt - xs[i]) * (pos - i)


def _round(v: float) -> int:
    step = 1000 if v >= 10000 else 100 if v >= 1000 else 10
    return int(round(v / step) * step)


def _base(key: str) -> dict[str, tuple[float, float | None]] | None:
    """Вилки по уровням за штуку, у per_m и per_m_tiers за метр ширины."""
    e = load()["prices"].get(key)
    if e is None:
        return None
    tiers = e.get("only", TIERS)
    if "per_m_tiers" in e:
        return {t: (lo, hi) for t, (lo, hi) in e["per_m_tiers"].items()}
    if "range" in e:
        lo, hi = e["range"]
        return {t: (lo, hi) for t in tiers}
    xs = sorted(e["samples"] if "samples" in e else [p * 100 / w for p, w in e["per_m"]])
    q = [CUT + (1 - 2 * CUT) * i / 3 for i in range(4)]
    got = {t: (_at(xs, q[i]), _at(xs, q[i + 1])) for i, t in enumerate(TIERS)}
    return {t: got[t] for t in tiers}


def _sum(spans: Sequence[tuple[float, float | None]]) -> Span:
    tops = [hi for _, hi in spans if hi is not None]
    lo = _round(sum(lo for lo, _ in spans))
    return lo, _round(sum(tops)) if len(tops) == len(spans) else None


def unit_price(key: str, tier: str, width_mm: int = 0) -> Span | None:
    """Вилка за один предмет или None, если цены для этого уровня нет."""
    if key.startswith("dining_") and key != "dining_table":
        table, chair = _base("dining_table"), _base("chair")
        if not table or not chair:
            return None
        n = int(key.removeprefix("dining_"))
        return _sum([table[tier], *[chair[tier]] * n])
    e = load()["prices"].get(key, {})
    if "by_tier" in e:
        return unit_price(e["by_tier"][tier], tier, width_mm) if tier in e["by_tier"] else None
    if "parts" in e:
        parts = [unit_price(k, tier, width_mm) for k in e["parts"]]
        found = [p for p in parts if p]
        return _sum(found) if len(found) == len(parts) else None
    got = (_base(key) or {}).get(tier)
    if got is None:
        return None
    k = 1.0
    if "per_m" in e or "per_m_tiers" in e:
        if not width_mm:
            return None
        k = width_mm / 1000
    return _sum([(got[0] * k, None if got[1] is None else got[1] * k)])


@dataclass
class Line:
    key: str
    name: str
    size: str
    count: int
    prices: dict[str, Span | None]  # за все штуки

    @property
    def plumbing(self) -> bool:
        return self.key in PLUMBING


@dataclass
class Total:
    lo: int = 0
    hi: int = 0
    missing: list[str] = field(default_factory=list)
    open: bool = False  # есть позиции с ценой «от»: hi тогда не потолок

    @property
    def span(self) -> Span:
        return self.lo, None if self.open else self.hi


@dataclass
class Estimate:
    lines: list[Line]
    furniture: dict[str, Total]
    plumbing: dict[str, Total]

    def unpriced(self, profile: dict[str, Any]) -> list[str]:
        """Позиции без цены в уровне клиента: их дизайнер уточняет сам."""
        tier = profile.get("budget", {}).get("tier")
        tier = tier if tier in TIERS else "mid"
        return self.furniture[tier].missing + self.plumbing[tier].missing


def _width(row: catalog.Row, tier: str, design: DesignModel) -> int:
    """Ширина, на которую множится цена за метр. Гарнитур и лента считаются по ряду модулей."""
    if row.key not in ("kitchen", "led_strip"):
        return int(row.size.split("×")[0]) if "×" in row.size else 0
    run = design.kitchen.run if design.kitchen else []
    # в экономе холодильник отдельно стоящий, дальше он в пенале; над ним столешницы и ленты нет
    skip = row.key == "led_strip" or tier == "budget"
    return sum(m.w for m in run if not (skip and m.module in KITCHEN_TALL))


def build(design: DesignModel, room_names: dict[str, str]) -> Estimate:
    lines = []
    for r in catalog.rows(design, room_names):
        n = 1 if r.key == "led_strip" else r.count  # длина ленты уже общая на все участки
        prices: dict[str, Span | None] = {}
        for t in TIERS:
            p = unit_price(r.key, t, _width(r, t, design))
            prices[t] = (p[0] * n, None if p[1] is None else p[1] * n) if p else None
        lines.append(Line(r.key, r.name, r.size, r.count, prices))

    def total(tier: str, plumbing: bool) -> Total:
        out = Total()
        for ln in lines:
            if ln.plumbing != plumbing:
                continue
            p = ln.prices[tier]
            if p is None:
                if ln.name not in out.missing:
                    out.missing.append(ln.name)
            else:
                out.lo += p[0]
                out.hi += p[0] if p[1] is None else p[1]
                out.open = out.open or p[1] is None
        return out

    return Estimate(
        lines,
        {t: total(t, False) for t in TIERS},
        {t: total(t, True) for t in TIERS},
    )


def _num(v: float) -> str:
    return f"{v:.2f}".rstrip("0").rstrip(".").replace(".", ",")


def money(v: int) -> str:
    if v >= 1_000_000:
        return f"{_num(v / 1_000_000)} млн ₽"
    if v >= 10_000:
        return f"{round(v / 1000)} тыс. ₽"
    return f"{v:,} ₽".replace(",", " ")


def span(p: Span | None) -> str:
    if p is None:
        return "уточнить"
    if p[1] is None:
        return f"от {money(p[0])}"
    a, b = money(p[0]), money(p[1])
    unit_a, unit_b = a.split(" ", 1)[-1], b.split(" ", 1)[-1]
    if p[0] == p[1]:
        return a
    if unit_a == unit_b and p[0] >= 10_000:
        return f"{a.split(' ')[0]}-{b}"
    return f"{a} - {b}"


def verdict(est: Estimate, budget: dict[str, Any]) -> str:
    """Сравнение с бюджетом из анкеты. Пустая строка, если потолка нет («больше 4 млн», «не знаю»)."""
    top = T()["furniture_budget_max"].get(budget.get("furniture"))
    tier = budget.get("tier")
    if top is None or tier not in TIERS:
        return ""
    t = est.furniture[tier]
    head = f"Уровень «{TIER_NAME[tier]}», бюджет на мебель, свет и технику до {money(top)}."
    rest = " без позиций «уточнить»" if t.missing else ""
    if t.lo > top:
        return f"{head} Сумма уже выше бюджета{rest}: от {money(t.lo)}."
    if t.open or t.hi > top:
        return f"{head} Бюджета может не хватить: {span(t.span)}{rest}."
    if t.missing:
        return (
            f"{head} На позиции «уточнить» остаётся от {money(top - t.hi)} до {money(top - t.lo)}."
        )
    return f"{head} Сумма укладывается: {span((t.lo, t.hi))}."
