"""Обезличивание свободного текста клиента перед внешней LLM (152-ФЗ, SPEC 9).

Телефоны, почта, ссылки, адреса и имена заменяются метками «[скрыто А]», соответствие остаётся у
нас, и в ответе модели метки меняются обратно. Поэтому прячем с запасом: любое слово с большой
буквы в середине фразы, даже если это название магазина. Смысл для клиента не теряется.
"""

import re
from collections.abc import Callable, Iterable

from app.llm.payload import EMAIL

LETTERS = "АБВГДЕЖЗИКЛМНОПРСТУФХЦЧШЭЮЯ"
LABEL = re.compile(r"\[скрыто ([А-Я]+)\]")
# внутри модуля метка это один символ из служебной области Юникода: следующие правила её не заденут
PUA = 0xE000
MARK = re.compile(r"[\uE000-\uF8FF]")

CONTACTS = [
    EMAIL,
    re.compile(r"[\w.+-]+\s+(?:собака|at)\s+[\w-]+\s*(?:\.|точка)\s*[a-zа-я]{2,}", re.I),
    re.compile(r"(?:https?://|www\.|(?:t|wa|vk)\.(?:me|com)/)\S+", re.I),
    re.compile(r"@\w{3,}"),
    # 10-15 цифр с любыми разделителями: телефон, паспорт, карта. Размеры через «на» и «x» не берём
    re.compile(r"(?<!\d)\+?\d(?:[\s().–—-]*\d){9,14}(?!\d)"),
    re.compile(r"(?<!\d)\d{3}[ -]\d{2}[ -]\d{2}(?!\d)"),
]

STREET = (
    r"(?:ул\.|ул(?=\s)|улиц\w{1,2}|просп\.|проспект\w{0,2}|пр-?к?т\.?|пр\.|пер\.|переул\w+|шоссе|"
    r"бульвар\w{0,2}|б-р|бул\.|наб\.|набережн\w+|проезд\w{0,2}|пл\.|площад\w+|алле\w+|лини\w+|"
    r"тупик\w{0,2})"
)
HOUSE = r"(?:,?\s*(?:дом|д\.?)?\s*\d+[а-я]?(?:\s*[/-]\s*\d+)?(?!\d|\s*(?:м|см|мм)\b))"
CAP = r"(?-i:[А-ЯЁ])[\w-]*"
PLACES = [
    re.compile(rf"\b{STREET}\s+{CAP}(?:\s+{CAP})*{HOUSE}?", re.I),
    re.compile(rf"\b{STREET}\s+[а-яё][\w-]*(?:\s+[а-яё][\w-]*)?{HOUSE}", re.I),
    # «Большая площадь кухни» и «Нужна линия света» не адреса
    re.compile(rf"{CAP}\s+(?!площад|лини){STREET}{HOUSE}?", re.I),
    re.compile(rf"\b[а-яё][\w-]+\s+{STREET}{HOUSE}", re.I),
    re.compile(
        r"\b(?:дом|д|квартир[аеуы]|кв|корпус\w?|корп|строени[ея]|стр|подъезд\w?)\.?\s*№?\s*"
        r"\d+[а-я]?\b(?!\s*(?:м\b|м²|кв\.?\s*м|комнат|год))",
        re.I,
    ),
    re.compile(rf"{CAP},?\s+\d+[а-я]?(?=[\s,]*[\uE000-\uF8FF])", re.I),
]

COMMON_NAMES = """
Александр Алексей Анатолий Андрей Антон Аркадий Арсений Артём Артем Артур Богдан Борис Вадим Валентин
Валерий Василий Виктор Виталий Владимир Владислав Всеволод Вячеслав Геннадий Георгий Герман Глеб
Григорий Даниил Данила Денис Дмитрий Евгений Егор Захар Иван Игорь Илья Кирилл Константин Лев Леонид
Макар Максим Марк Матвей Михаил Никита Николай Олег Павел Пётр Петр Роман Руслан Савелий Святослав
Семён Семен Сергей Станислав Степан Тимофей Тимур Фёдор Федор Эдуард Юрий Ярослав Яков
Алина Алиса Алла Анастасия Анна Арина Валентина Валерия Варвара Василиса Вера Вероника Виктория Галина
Дарья Диана Ева Евгения Екатерина Елена Елизавета Жанна Зинаида Злата Инна Ирина Карина Кира Кристина
Ксения Лариса Лидия Любовь Людмила Маргарита Марина Мария Милана Мирослава Надежда Наталья Наталия
Нина Оксана Ольга Полина Раиса Регина Римма Светлана София Софья Таисия Тамара Татьяна Ульяна Эльвира
Юлия Яна Ярослава
Саша Лёша Леша Толя Тоша Боря Вадик Валера Вася Витя Вова Володя Слава Гена Гоша Гриша Даня Дима Женя
Ваня Костя Лёня Макс Мотя Миша Коля Паша Петя Рома Сёва Сева Сёма Сема Серёжа Сережа Стас Стёпа Тёма
Федя Юра Ярик Аля Настя Аня Варя Вика Галя Даша Катя Лена Лиза Ира Ксюша Лида Люба Люда Рита Маша Надя
Наташа Оля Поля Света Соня Тая Тома Таня Уля Юля
""".split()  # noqa: SIM905
PATRONYMIC = re.compile(r"\b[А-ЯЁ][а-яё]+(?:ович|евич|ьич|овн|евн|ичн|иничн)[а-яё]{0,3}\b")
CALLED = re.compile(r"(?<=зовут)\s+[\w-]+(?:\s+и\s+[А-ЯЁ][\w-]+)?", re.I)
WORD = re.compile(r"[A-ZА-ЯЁ][A-Za-zА-Яа-яЁё]*[a-zа-яё][A-Za-zА-Яа-яЁё]*(?:-[\w]+)*")
SENTENCE_START = re.compile(r"(?:^|[.!?…\n])[\s\-•*–—\"«„(\d)]*$")
# в начале фразы эти слова стоят перед именем: «Муж Сергей», «У Маши»
NOT_NAMES = set(
    [
        "вы",
        "вас",
        "вам",
        "вами",
        "ваш",
        "ваша",
        "ваше",
        "ваши",
        "муж",
        "мужу",
        "мужа",
        "жена",
        "жене",
        "жены",
        "сын",
        "сыну",
        "сына",
        "дочь",
        "дочка",
        "дочке",
        "дочки",
        "мама",
        "маме",
        "мамы",
        "папа",
        "папе",
        "папы",
        "брат",
        "брату",
        "сестра",
        "сестре",
        "бабушка",
        "бабушке",
        "дедушка",
        "дедушке",
        "ребёнок",
        "ребёнку",
        "друг",
        "подруга",
        "няня",
        "кот",
        "кошка",
        "собака",
        "у",
        "в",
        "на",
        "для",
        "и",
        "а",
        "но",
        "к",
        "с",
        "от",
        "по",
        "мы",
        "наш",
        "наша",
        "наши",
        "нам",
        "если",
        "когда",
        "ещё",
        "также",
        "чтобы",
        "это",
        "там",
    ]
)
ADDRESS_NOISE = {"город", "улица", "дом", "корпус", "квартира", "проспект", "область", "район"}


def _forms(name: str) -> str:
    """Имя во всех падежах: «Анна» находит «Анне», «Сергей» находит «Сергея»."""
    w = name.lower()
    if re.search(r"(?:ий|ый|ой|ая|яя)$", w) and len(w) > 5:
        return re.escape(w[:-2]) + r"[а-яё]{1,3}"
    if w[-1] in "ая":
        return re.escape(w[:-1]) + r"(?:а|я|ы|и|е|у|ю|ой|ей|ёй|ою|ею)"
    if w[-1] in "йь":
        return re.escape(w[:-1]) + r"(?:й|ь|я|ю|ем|ём|е|и|ью)"
    if re.search(r"[а-яё]$", w):
        return re.escape(w) + r"(?:а|у|ом|ем|е|ы|и|ым|ой|ых|ыми?)?"
    return re.escape(w)


def _names(names: Iterable[str]) -> re.Pattern[str] | None:
    words = {w for n in names for w in re.findall(r"[^\W\d_]{2,}", n)}
    if not words:
        return None
    own = [re.escape(w[:-1].lower()) + r"ин[а-яё]{0,3}" for w in words if w[-1].lower() in "ая"]
    return re.compile(rf"\b(?:{'|'.join(sorted([*map(_forms, words), *own]))})\b", re.I)


def _address(addresses: Iterable[str]) -> re.Pattern[str] | None:
    """Слова из адреса клиента, даже без «улицы» и с маленькой буквы, вместе с номером дома."""
    words = {w.lower() for a in addresses for w in re.findall(r"[^\W\d_]{4,}", a)}
    words = {w for w in words if w not in ADDRESS_NOISE}
    if not words:
        return None
    stems = sorted(re.escape(w[:-2] if len(w) > 5 else w) for w in words)
    return re.compile(rf"\b(?:{'|'.join(stems)})\w{{0,3}}\b{HOUSE}?", re.I)


# с маленькой буквы эти имена совпадают с обычными словами: «света», «роман», «любой», «варю»
ALSO_WORDS = set(
    [
        "Света",
        "Вера",
        "Надежда",
        "Любовь",
        "Люба",
        "Роман",
        "Рома",
        "Марк",
        "Лев",
        "Слава",
        "Поля",
        "Лена",
        "Тома",
        "Тёма",
        "Сёма",
        "Сема",
        "Гена",
        "Мотя",
        "Макс",
        "Злата",
        "Толя",
        "Стас",
        "Варя",
        "Костя",
        "Дима",
        "Мила",
        "Уля",
        "Аля",
        "Даня",
        "Рита",
        "Илья",
    ]
)
LOWER = re.compile(rf"\b(?:{'|'.join(_forms(n) for n in COMMON_NAMES if n not in ALSO_WORDS)})\b")
INITIALS = re.compile(
    r"\b[А-ЯЁ]\.\s?(?:[А-ЯЁ]\.\s?)?[А-ЯЁ][а-яё]+|\b[А-ЯЁ][а-яё]+\s+[А-ЯЁ]\.\s?[А-ЯЁ]\."
)
COMMON = re.compile(rf"\b(?:{'|'.join(f'(?i:{_forms(n)})' for n in COMMON_NAMES)})\b")


def _capital(m: re.Match[str]) -> bool:
    """Слово с большой буквы не в начале фразы, или два таких слова подряд в начале."""
    if m[0].lower() in NOT_NAMES:
        return False
    before, after = m.string[: m.start()], m.string[m.end() :]
    return not SENTENCE_START.search(before) or bool(re.match(r"\s+[А-ЯЁ\uE000-\uF8FF]", after))


def _label(n: int) -> str:
    out = ""
    n += 1
    while n:
        n, r = divmod(n - 1, len(LETTERS))
        out = LETTERS[r] + out
    return f"[скрыто {out}]"


def mask(text: str, names: Iterable[str], addresses: Iterable[str]) -> tuple[str, dict[str, str]]:
    """Текст без личных данных и соответствие «метка → что было»."""
    found: list[str] = []

    def hide(m: re.Match[str]) -> str:
        lead = m[0][: len(m[0]) - len(m[0].lstrip())]
        # правило могло захватить уже спрятанное: раскрываем, чтобы метка была одна
        value = MARK.sub(lambda x: found[ord(x[0]) - PUA], m[0].strip())
        if value not in found:
            found.append(value)
        return lead + chr(PUA + found.index(value))

    def hide_if(ok: Callable[[re.Match[str]], bool]) -> Callable[[re.Match[str]], str]:
        return lambda m: hide(m) if ok(m) else m[0]

    out = MARK.sub("", text).replace("[", "(").replace("]", ")")
    for p in (
        *CONTACTS,
        _address(addresses),
        *PLACES,
        CALLED,
        _names(names),
        INITIALS,
        PATRONYMIC,
        LOWER,
    ):
        if p is not None:
            out = p.sub(hide, out)
    out = COMMON.sub(hide_if(lambda m: m[0][0].isupper()), out)
    out = WORD.sub(hide_if(_capital), out)
    order = list(dict.fromkeys(MARK.findall(out)))  # метки по порядку появления в тексте
    names_of = {c: _label(i) for i, c in enumerate(order)}
    return MARK.sub(lambda m: names_of[m[0]], out), {
        label: found[ord(c) - PUA] for c, label in names_of.items()
    }


def unmask(text: str, labels: dict[str, str]) -> str | None:
    """Возвращает спрятанное на место. None, если в тексте есть метка, которой мы не давали."""
    if any(m[0] not in labels for m in LABEL.finditer(text)):
        return None
    if re.search(r"[\[\]]", LABEL.sub("", text)):
        return None
    return LABEL.sub(lambda m: labels[m[0]], text)
