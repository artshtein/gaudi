"""Текст ТЗ из профиля (SPEC 5.6). Подписи вариантов берём из конфига анкеты."""

from typing import Any

from app.domain.brief.config import load_config, questions

Section = dict[str, Any]

NOT_DOING = [
    "Не сносим и не переносим стены, несущие конструкции не трогаем.",
    "Не делаем 3D-визуализации: стиль показываем коллажами.",
    "Не проектируем вентиляцию и трассы кондиционеров, только место под блоки.",
    "Не ведём авторский надзор на объекте.",
]
KITCHEN_TYPE_EXTRA = {
    "separate_partition": "отдельная, за лёгкой перегородкой",
    "zoned": "открытая, зонирование мебелью и светом",
}
SPACE_LABEL = {
    "bedroom_parents": "Спальня",
    "kids": "Детская",
    "office": "Кабинет или рабочее место",
    "wardrobe": "Гардеробная",
    "laundry": "Постирочная",
    "storage": "Кладовая",
    "guest": "Место для гостей",
    "sport": "Спортзона",
}
MODE_LABEL = {"room": "отдельная комната", "zone": "зона в другой комнате"}
ROLE = {"adult": "взрослый", "child": "ребёнок", "elderly": "пожилой человек"}


def _plural(n: int, one: str, few: str, many: str) -> str:
    m10, m100 = n % 10, n % 100
    if m10 == 1 and m100 != 11:
        return one
    if 2 <= m10 <= 4 and not 12 <= m100 <= 14:
        return few
    return many


class Labels:
    def __init__(self) -> None:
        cfg = load_config()
        self.by_path = {q["maps_to"]: q for _, q in questions(cfg)}
        self.block_of = {q["maps_to"]: b["id"] for b, q in questions(cfg)}
        self.palette = {c["hex"]: c["label"] for c in cfg["palette"]}

    def one(self, path: str, v: Any) -> str:
        q = self.by_path.get(path)
        if v is None:
            return ""
        if v == "auto":
            return "на усмотрение дизайнера"
        for o in (q or {}).get("options", []):
            if o.get("value", o["id"]) == v or o["id"] == v:
                return str(o["label"])
        return str(v)

    def many(self, path: str, vs: list[Any] | None) -> str:
        return ", ".join(self.one(path, v).lower() for v in vs or []) or "ничего"


def _references(L: Labels, refs: list[dict[str, Any]]) -> str:
    """«Свои картинки: 3. Нравится: цвет, свет»: пометки в порядке анкеты, без ключей файлов."""
    if not refs:
        return ""
    used = {t for r in refs for t in r["tags"]}
    opts = (L.by_path.get("style.references") or {}).get("options", [])
    tags = [str(o["label"]).lower() for o in opts if o["id"] in used]
    return f"Свои картинки: {len(refs)}" + (f". Нравится: {', '.join(tags)}" if tags else "")


def _notes(notes: dict[str, Any]) -> list[str]:
    """Пункты, которые мы поняли из текста клиента, и сам текст: он остаётся источником."""
    text = (notes.get("free_text") or "").strip()
    items = notes.get("free_text_structured") or []
    return [*items, f"Вашими словами: {text}"] if items else [text]


def build(profile: dict[str, Any], resolutions: list[dict[str, str]]) -> list[Section]:
    L = Labels()
    p = profile
    auto = set(p.get("defaults_used", []))
    qid_of = {path: q["id"] for path, q in L.by_path.items()}

    def it(title: str, path: str, value: str) -> str:
        if qid_of.get(path) not in auto:
            return f"{title}: {value}"
        # вопрос пропущен: «ничего» и «не знаю» клиент не говорил
        if value in ("ничего", "не знаю", "на усмотрение дизайнера"):
            value = "подберём по плану"
        return f"{title}: {value} (решит дизайнер)"

    h = p["household"]
    people = h["people"]
    kids = sorted(x.get("age", 0) for x in people if x["role"] == "child")
    who = f"{h['adults_count']} {_plural(h['adults_count'], 'взрослый', 'взрослых', 'взрослых')}"
    if kids:
        ages = ", ".join(str(a) for a in kids)
        who += f", {len(kids)} {_plural(len(kids), 'ребёнок', 'детей', 'детей')} ({ages} {_plural(kids[-1], 'год', 'года', 'лет')})"
    if h["elderly_count"]:
        who += f", пожилых: {h['elderly_count']}"
    s: list[Section] = []

    def sec(sid: str, title: str, block: str | None, items: list[str]) -> None:
        items = [i for i in items if i]
        if items:
            s.append({"id": sid, "title": title, "edit_block": block, "items": items})

    sec(
        "household",
        "Кто живёт",
        "b2_household",
        [
            f"Жильцы: {who}",
            it("Питомцы", "household.pets", L.many("household.pets", h["pets"]))
            if h["pets"]
            else "Питомцев нет",
            it("Для питомца", "household.pet_needs", L.many("household.pet_needs", h["pet_needs"]))
            if h["pets"]
            else "",
            it(
                "Пополнение семьи",
                "household.growth",
                L.one("household.growth", h["growth"]).lower(),
            ),
            it(
                "Гости",
                "lifestyle.guests",
                L.one("lifestyle.guests", p["lifestyle"]["guests"]).lower(),
            ),
            it(
                "Ночёвка гостей",
                "lifestyle.guests_overnight",
                L.one("lifestyle.guests_overnight", p["lifestyle"]["guests_overnight"]).lower(),
            )
            if p["lifestyle"]["guests_overnight"]
            else "",
        ],
    )

    sp = p["spaces"]
    kt = sp["kitchen_type"]
    kitchen = KITCHEN_TYPE_EXTRA.get(kt) or L.one("spaces.kitchen_type", kt).lower()
    lf = p["lifestyle"]
    sec(
        "spaces",
        "Помещения и зоны",
        "b4_spaces",
        [
            *[f"{SPACE_LABEL[r['type']]}: {MODE_LABEL[r['mode']]}" for r in sp["required"]],
            it("Детям", "spaces.kids_rooms", L.one("spaces.kids_rooms", sp["kids_rooms"]).lower())
            if h["kids_count"] >= 2
            else "",
            f"Кухня: {kitchen}",
            it(
                "Перегородки",
                "spaces.partitions_allowed",
                L.one("spaces.partitions_allowed", sp["partitions_allowed"]).lower(),
            )
            if sp["partitions_allowed"]
            else "",
            f"Главные зоны: {L.many('spaces.priority', sp['priority'])}" if sp["priority"] else "",
            f"Рабочих мест дома: {lf['workplaces']}" if lf["workplaces"] else "",
            it(
                "На рабочем месте",
                "lifestyle.wfh_needs",
                L.many("lifestyle.wfh_needs", lf["wfh_needs"]),
            )
            if lf["workplaces"]
            else "",
            it(
                "Место побыть одному",
                "lifestyle.privacy_place",
                L.one("lifestyle.privacy_place", lf["privacy_place"]).lower(),
            )
            if lf["privacy_place"]
            else "",
        ],
    )

    k = p["kitchen"]
    sec(
        "kitchen",
        "Кухня",
        "b6_kitchen",
        [
            it(
                "Готовят",
                "kitchen.cooking_freq",
                L.one("kitchen.cooking_freq", k["cooking_freq"]).lower(),
            ),
            it(
                "Рост того, кто готовит",
                "kitchen.cook_height",
                L.one("kitchen.cook_height", k["cook_height"]).lower(),
            )
            if k["cook_height"]
            else "",
            it("Техника", "kitchen.appliances", L.many("kitchen.appliances", k["appliances"])),
            it("Варочная панель", "kitchen.hob", L.one("kitchen.hob", k["hob"]).lower()),
            it(
                "Розетки над столешницей для",
                "kitchen.countertop",
                L.many("kitchen.countertop", k["countertop"]),
            ),
            f"Обеденный стол на каждый день: {k['dining_daily_derived']} "
            + _plural(k["dining_daily_derived"], "место", "места", "мест"),
            it(
                "Стол для гостей",
                "kitchen.dining_guests",
                L.one("kitchen.dining_guests", k["dining_guests"]).lower(),
            )
            if k["dining_guests"]
            else "",
            it(
                "Остров или барная стойка",
                "kitchen.island",
                L.one("kitchen.island", k["island"]).lower(),
            )
            if k["island"]
            else "",
            it(
                "Хранение",
                "kitchen.open_storage",
                L.one("kitchen.open_storage", k["open_storage"]).lower(),
            ),
        ],
    )

    lv = p.get("living") or {}
    if lv.get("functions"):
        sec(
            "living",
            "Гостиная",
            "b7_living",
            [
                it(
                    "Что происходит",
                    "living.functions",
                    L.many("living.functions", lv["functions"]),
                ),
                it("Экран", "living.screen", L.one("living.screen", lv["screen"]).lower()),
                f"Мест для сидения: не меньше {lv['seats_derived']}",
                "Диван раскладной" if lv.get("sofa_bed") else "",
            ],
        )

    b = p["bedroom"]
    sec(
        "bedroom",
        "Спальня",
        "b8_bedroom",
        [
            it("Кровать", "bedroom.bed_width", f"{b['bed_width'] // 10} см")
            if isinstance(b["bed_width"], int)
            else "",
            it(
                "Подход к кровати",
                "bedroom.bed_access",
                L.one("bedroom.bed_access", b["bed_access"]).lower(),
            ),
            it(
                "Чтение в кровати",
                "bedroom.reading_light",
                L.one("bedroom.reading_light", b["reading_light"]).lower(),
            ),
            it("Ещё нужно", "bedroom.extra", L.many("bedroom.extra", b["extra"])),
            it("Одежда", "bedroom.wardrobe", L.one("bedroom.wardrobe", b["wardrobe"]).lower()),
        ],
    )

    kd = p["kids"]
    if h["kids_count"]:
        sec(
            "kids",
            "Детская",
            "b9_kids",
            [
                it("Зоны", "kids.zones", L.many("kids.zones", kd["zones"])),
                "Мебель растёт вместе с ребёнком" if kd["grow"] else "",
                it("Безопасность", "kids.safety", L.many("kids.safety", kd["safety"]))
                if kd["safety"]
                else "",
                it("Кровать", "kids.bed", L.one("kids.bed", kd["bed"]).lower()),
            ],
        )

    ba, la = p["bath"], p["laundry"]
    sec(
        "bath",
        "Санузел и стирка",
        "b10_bath",
        [
            it("Ванна или душ", "bath.type", L.one("bath.type", ba["type"]).lower()),
            f"Раковин: {ba['sinks']}" if ba["sinks"] else "",
            it("Унитаз", "bath.toilet", L.one("bath.toilet", ba["toilet"]).lower()),
            "Гигиенический душ" if ba["bidet"] else "",
            it(
                "Стиральная машина",
                "laundry.washer_place",
                L.one("laundry.washer_place", la["washer_place"]).lower(),
            )
            + (", с насосом" if la.get("washer_pump") else ""),
            it("Сушка белья", "laundry.drying", L.one("laundry.drying", la["drying"]).lower()),
            it("Ещё нужно", "bath.extra", L.many("bath.extra", ba["extra"])),
        ],
    )

    st = p["storage"]
    sec(
        "storage",
        "Прихожая и хранение",
        "b11_storage",
        [
            it(
                "Одежда и обувь в прихожей",
                "storage.hall",
                L.one("storage.hall", st["hall"]).lower(),
            ),
            it("В прихожей", "spaces.hall_extra", L.many("spaces.hall_extra", sp["hall_extra"])),
            it("Одежды", "storage.clothes", L.one("storage.clothes", st["clothes"]).lower()),
            it("Хранить", "storage.items", L.many("storage.items", st["items"])),
            "Ниша и розетка для робота-пылесоса" if st["robot_vacuum"] else "",
            it("Шкафы", "storage.builtin", L.one("storage.builtin", st["builtin"]).lower()),
            f"Что раздражает сейчас: {L.many('lifestyle.pains', lf['pains'])}"
            if lf["pains"]
            else "",
        ],
    )

    li, pw = p["light"], p["power"]
    temp = li["temp"] or {}
    sec(
        "light",
        "Свет и электрика",
        "b12_light",
        [
            it("Свет", "light.level", L.one("light.level", li["level"]).lower()),
            f"Цветовая температура: {temp.get('rest')} К для отдыха, {temp.get('work')} К для работы"
            if temp
            else "",
            it("Верхний свет", "light.ceiling", L.many("light.ceiling", li["ceiling"])),
            it("Диммеры", "light.dimmers", L.many("light.dimmers", li["dimmers"])),
            it("Управление", "light.switching", L.many("light.switching", li["switching"])),
            it(
                "Зарядка с USB-A и Type-C",
                "power.charging",
                L.many("power.charging", pw["charging"]),
            ),
            it("Роутер", "power.router", L.one("power.router", pw["router"]).lower()),
            it("Приборы", "power.devices", L.many("power.devices", pw["devices"]))
            if pw["devices"]
            else "",
        ],
    )

    cl = p["climate"]
    sec(
        "climate",
        "Тёплые полы и климат",
        "b13_climate",
        [
            it("Тёплый пол", "climate.warm_floor", L.many("climate.warm_floor", cl["warm_floor"])),
            it("Кондиционер", "climate.ac", L.one("climate.ac", cl["ac"]).lower()),
            it(
                "Приток воздуха",
                "climate.ventilation",
                L.one("climate.ventilation", cl["ventilation"]).lower(),
            ),
            "Защита от протечек" if cl["leak_protection"] else "",
        ],
    )

    sy, fi = p["style"], p["finish"]
    pal = ", ".join(f"{L.palette.get(c, c).lower()} {c}" for c in sy["palette"])
    sec(
        "style",
        "Стиль и палитра",
        "b14_style",
        [
            f"Нравится: {L.many('style.likes', sy['likes'])}",
            f"Не нравится: {L.many('style.dislikes', sy['dislikes'])}" if sy["dislikes"] else "",
            _references(L, sy.get("references") or []),
            it("Тон", "style.tone", L.one("style.tone", sy["tone"]).lower()),
            it("Детали", "style.detail_level", f"{sy['detail_level']} из 5"),
            it("Основные цвета", "style.palette", pal or "по стилю"),
            f"Без цветов: {L.many('style.colors_excluded', sy['colors_excluded'])}"
            if sy["colors_excluded"]
            else "",
            it("Акценты", "style.accents", L.one("style.accents", sy["accents"]).lower()),
            it("Материалы", "style.materials", L.many("style.materials", sy["materials"]))
            if sy["materials"]
            else "",
            it("Стены", "finish.walls", L.many("finish.walls", fi["walls"])) if fi["walls"] else "",
            it("Пол", "finish.floor", L.one("finish.floor", fi["floor"]).lower()),
            it("Потолок", "finish.ceiling", L.one("finish.ceiling", fi["ceiling"]).lower()),
            it("Шторы", "finish.curtains", L.one("finish.curtains", fi["curtains"]).lower()),
        ],
    )

    bu, tl = p["budget"], p["timeline"]
    sec(
        "budget",
        "Бюджет и сроки",
        "b15_budget",
        [
            f"Уровень мебели: {L.one('budget.tier', bu['tier']).lower()}",
            f"Мебель, свет и техника: {L.one('budget.furniture', bu['furniture']).lower()}",
            f"Чистовые материалы: {L.one('budget.finish', bu['finish']).lower()}",
            "Покупки в два этапа: сначала главное" if bu.get("phased") else "",
            f"Можно сэкономить: {L.many('budget.save_on', bu['save_on'])}" if bu["save_on"] else "",
            f"Не экономить: {L.many('budget.no_save', bu['no_save'])}" if bu["no_save"] else "",
            it("Мебель на заказ", "budget.custom", L.one("budget.custom", bu["custom"]).lower()),
            it("Въезд", "timeline.move_in", L.one("timeline.move_in", tl["move_in"]).lower()),
            it(
                "Ремонт",
                "timeline.contractor",
                L.one("timeline.contractor", tl["contractor"]).lower(),
            ),
        ],
    )

    sec("notes", "Особые пожелания", "b16_final", _notes(p["notes"]))
    sec(
        "decisions",
        "Решения по ограничениям квартиры",
        None,
        [f"{r['title']}: {r['label'].lower()}" for r in resolutions],
    )
    sec("not_doing", "Что не делаем", None, NOT_DOING)
    return s


def to_text(sections: list[Section]) -> str:
    out = ["Техническое задание на дизайн-проект", ""]
    for sct in sections:
        out.append(sct["title"])
        out += [f"- {i}" for i in sct["items"]]
        out.append("")
    return "\n".join(out).strip() + "\n"
