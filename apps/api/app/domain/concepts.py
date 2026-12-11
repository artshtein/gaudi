"""Концепции: коллажи с выносками, скоринг по профилю, выбор трёх разных (SPEC 5.7)."""

from typing import Any

Concept = dict[str, Any]

# коллажи как в дешёвом пакете Domeo: мудборд стиля и главная стена трёх помещений.
# Выноски в долях картинки (x, y от 0 до 1), подпись берётся из materials.
COLLAGES = [
    ("moodboard", "Мудборд", ["floor", "walls", "textile", "metal"]),
    ("kitchen_living", "Кухня-гостиная", ["kitchen_fronts", "backsplash", "floor", "walls"]),
    ("bedroom", "Спальня", ["walls", "floor", "textile"]),
    ("bathroom", "Санузел", ["bath_tile", "metal"]),
]
SPOTS = [(0.18, 0.22), (0.72, 0.3), (0.3, 0.78), (0.78, 0.74)]
TONES = ["light", "medium", "dark"]
STYLE_LABEL = {
    "minimal": "минимализм",
    "scandi": "скандинавский стиль",
    "japandi": "джапанди",
    "modern": "современный стиль",
    "neoclassic": "неоклассику",
    "classic": "классику",
    "loft": "лофт",
    "eco": "эко",
    "boho": "бохо",
    "artdeco": "ар-деко",
}
TIER_LABEL = {"budget": "доступный", "mid": "средний", "premium": "выше среднего"}
TONE_LABEL = {"light": "светлый", "medium": "средний", "dark": "тёмный", "contrast": "контрастный"}


def with_collages(c: Concept) -> Concept:
    m = c["materials"]
    images = c.get("images") or {}
    c = dict(c)
    c["collages"] = [
        {
            "room": room,
            "title": title,
            "image": images.get(room),
            "callouts": [
                {"x": SPOTS[i][0], "y": SPOTS[i][1], "label": m[k]} for i, k in enumerate(keys)
            ],
        }
        for room, title, keys in COLLAGES
    ]
    return c


def _rgb(h: str) -> tuple[int, int, int]:
    h = h.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def _close(a: str, b: str, limit: float = 40) -> bool:
    try:
        x, y = _rgb(a), _rgb(b)
    except ValueError:
        return False
    return sum((i - j) ** 2 for i, j in zip(x, y, strict=True)) ** 0.5 < limit


def score(c: Concept, p: dict[str, Any], palette_hex: dict[str, str]) -> tuple[float, list[str]]:
    """Очки и причины «почему мы это предложили». Нелюбимый стиль: -inf."""
    st = p["style"]
    why: list[str] = []
    if c["style"] in st["dislikes"]:
        return float("-inf"), []
    s = 0.0
    if c["style"] in st["likes"]:
        s += 50 - 10 * st["likes"].index(c["style"])
        why.append(f"Вам нравится {STYLE_LABEL[c['style']]}")
    picks = [x for x in st.get("pairwise", []) if x]
    if c["style"] in picks:
        s += 10 * picks.count(c["style"])
        if not why:
            why.append(f"Вы выбрали {STYLE_LABEL[c['style']]} в парах картинок")
    tone = st.get("tone")
    if tone and tone == c["tone"]:
        s += 15
        why.append(f"{TONE_LABEL[tone].capitalize()} интерьер, как вы хотели")
    elif tone in TONES and c["tone"] in TONES:
        s += 5 if abs(TONES.index(tone) - TONES.index(c["tone"])) == 1 else -5
    if isinstance(st.get("detail_level"), int):
        s -= 3 * abs(c["detail"] - st["detail_level"])
    if st.get("accents") == c["accents"]:
        s += 8
    mats = [m for m in st.get("materials", []) if m in c["material_tags"]]
    s += 5 * len(mats)
    colors = [h for h in st.get("palette", []) if any(_close(h, x["hex"]) for x in c["palette"])]
    s += 4 * len(colors)
    if colors:
        names = [
            x["name"].lower() for x in c["palette"] if any(_close(h, x["hex"]) for h in colors)
        ]
        why.append("Есть ваши цвета: " + ", ".join(dict.fromkeys(names)))
    for cid in st.get("colors_excluded", []):
        hx = palette_hex.get(cid)
        if hx and any(_close(hx, x["hex"]) for x in c["palette"]):
            s -= 15
    tier = p["budget"].get("tier")
    if tier in c["tiers"]:
        s += 10
        why.append(f"Подходит под уровень мебели «{TIER_LABEL[tier]}»")
    elif tier:
        s -= 10
    return s, why[:3]


def rank(concepts: list[Concept], p: dict[str, Any], palette_hex: dict[str, str]) -> list[dict]:
    rows = []
    for i, c in enumerate(concepts):
        sc, why = score(c, p, palette_hex)
        if sc != float("-inf"):
            rows.append({"slug": c["slug"], "style": c["style"], "score": sc, "why": why, "i": i})
    rows.sort(key=lambda r: (-r["score"], r["i"]))
    return rows


def pick(ranked: list[dict], exclude: set[str], n: int = 3, per_style: int = 2) -> list[dict]:
    """Лучшие n с разнообразием: не больше двух концепций одного стиля в одной тройке."""
    out: list[dict] = []
    count: dict[str, int] = {}
    for r in ranked:
        if r["slug"] in exclude or count.get(r["style"], 0) >= per_style:
            continue
        out.append(r)
        count[r["style"]] = count.get(r["style"], 0) + 1
        if len(out) == n:
            return out
    for r in ranked:  # не набрали из-за ограничения по стилю: добираем
        if len(out) == n:
            break
        if r["slug"] not in exclude and r not in out:
            out.append(r)
    return out
