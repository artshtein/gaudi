"""Знаки сантехники и тёплого пола (листы 12-13; скилл gaudi-drawing, docs/EXAMPLES.md).

Выводы стоят у грани стены: холодная вода синим кружком, горячая красным, канализация серым
кружком побольше и чуть дальше от стены. Размеры в мм на бумаге, умножаются на масштаб.
"""

from app.generator.design import Plumbing
from app.generator.drawing.primitives import Circle, Item
from app.generator.plan.electric import Mount, _p

KIND_STYLE = {"cold": "pl_cold", "hot": "pl_hot", "sewer": "pl_sewer"}


def plumbing_items(p: Plumbing, mt: Mount, scale: int) -> list[Item]:
    k = scale
    if not p.outlets:  # подключение под мойкой: пустой кружок
        return [Circle(_p(mt.at, (mt.n, 1.2 * k)), round(0.9 * k), "pl_link")]
    out: list[Item] = []
    water = [o for o in p.outlets if o.kind != "sewer"]
    for i, o in enumerate(water):
        shift = (i - (len(water) - 1) / 2) * 2.2 * k
        out.append(
            Circle(_p(mt.at, (mt.n, 1.0 * k), (mt.u, shift)), round(0.8 * k), KIND_STYLE[o.kind])
        )
    for o in p.outlets:
        if o.kind == "sewer":
            r = 1.3 if o.d_mm >= 100 else 1.0
            out.append(Circle(_p(mt.at, (mt.n, 3.0 * k)), round(r * k), "pl_sewer"))
    return out


def plumbing_label(p: Plumbing) -> str:
    """«ХГ h600 · К50 h550»: какие трубы, на какой высоте от чистого пола."""
    if not p.outlets:
        return "от мойки"
    water = [o for o in p.outlets if o.kind != "sewer"]
    parts = []
    if water:
        hs = sorted({o.h for o in water})
        kinds = "".join(dict.fromkeys("Х" if o.kind == "cold" else "Г" for o in water))
        parts.append(f"{kinds} h{'/'.join(map(str, hs))}")
    for o in p.outlets:
        if o.kind == "sewer":
            parts.append(f"К{o.d_mm} h{o.h}")
    return " · ".join(parts)
