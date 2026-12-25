"""Проверка разбора «Что мы упустили»: только то, что клиент написал сам (SPEC 5.6)."""

import pytest

from app.core.config import get_settings
from app.domain.brief.notes import SYSTEM, NotesAnswer, NotesItem, accepted
from app.generator.cases import WISHES
from app.llm.client import LlmClient
from app.llm.mask import mask, unmask

SOURCE = (
    "У нас две большие собаки, им нужно место у входа. Стол на 6 человек. "
    "Не хочу люстру в спальне. Хотим ванну, но без биде.\nДля [скрыто А] нужен письменный стол"
)


def check(*pairs: tuple[str, str]) -> list[str]:
    return accepted(NotesAnswer(items=[{"text": t, "quote": q} for t, q in pairs]), SOURCE)


def test_good_items_pass():
    got = check(
        ("место у входа для двух больших собак.", "две большие собаки, им нужно место у входа"),
        ("Стол на 6 человек", "Стол на 6 человек"),
        ("В спальне без люстры", "Не хочу люстру в спальне"),
        ("Нужна ванна", "Хотим ванну"),
        ("Письменный стол для [скрыто А]", "Для [скрыто А] нужен письменный стол"),
    )
    assert got == [
        "Место у входа для двух больших собак",
        "Стол на 6 человек",
        "В спальне без люстры",
        "Нужна ванна",
        "Письменный стол для [скрыто А]",
    ]


@pytest.mark.parametrize(
    ("text", "quote"),
    [
        ("Стол на 8 человек", "Стол на 6 человек"),  # чужое число
        ("Три больших собаки", "две большие собаки"),  # чужое число словом
        ("Место для 2 собак шириной 90 см", "две большие собаки"),
        ("Тёплый пол в ванной", "тёплый пол"),  # цитаты нет в тексте
        ("Кондиционер и тёплый пол у входа", "место у входа"),  # пункт выдуман
        ("Люстра в спальне", "Не хочу люстру в спальне"),  # потеряли «не»
        ("Люстра в спальне", "люстру в спальне"),  # цитата обрезала «не»
        ("Ванна без окна", "Хотим ванну"),  # отрицание добавили
        ("Стол для [скрыто Б]", "Для [скрыто А] нужен письменный стол"),
        ("Стол", ""),
        ("Стол " * 60, "Стол на 6 человек"),
    ],
)
def test_invented_items_are_dropped(text, quote):
    assert check((text, quote)) == []


def test_duplicates_and_limit():
    assert len(check(*[("Стол на 6 человек", "Стол на 6 человек")] * 3)) == 1


def one(text: str, source: str) -> list[str]:
    return accepted(NotesAnswer(items=[NotesItem(text=text, quote=text)]), source)


def test_negation_does_not_spill_over_comma():
    source = "стиралку на кухню не ставить, сушилка отдельно, велосипеда два хранить в прихожей"
    assert one("сушилка отдельно", source) == ["Сушилка отдельно"]
    assert one("велосипеда два хранить в прихожей", source)
    assert one("стиралку на кухню не ставить", source)
    assert one("стиралку на кухню", source) == []


def test_better_starts_new_wish():
    source = "Телевизор не нужен вообще, лучше проектор"
    assert one("лучше проектор", source) == ["Лучше проектор"]
    assert one("телевизор", source) == []
    assert one("лучше люстра", "Нам нужен свет, лучше без люстры") == []


@pytest.mark.parametrize(
    ("item", "source"),
    [
        ("бра", "не хотим люстру, торшер, бра"),
        ("бра у кровати", "люстру в спальню не хотим, бра у кровати тоже"),
        ("торшер у окна", "мы совсем не хотим, торшер у окна и бра"),
        ("бра", "люстру в спальню не вешать, бра"),
        ("ковёр", "нам не нужны люстры, ковёр"),
        ("биде в ванной", "душ в ванной не нужен, и биде в ванной"),
    ],
)
def test_refusal_is_never_turned_into_wish(item, source):
    assert one(item, source) == []


def test_recorded_answers_of_real_model():
    """Ответы DeepSeek, записанные make llm-record ONLY=notes (тексты выдуманные)."""
    llm = LlmClient(get_settings().model_copy(update={"llm_provider": "replay"}))
    got = {}
    for text in WISHES:
        masked, labels = mask(text, [], [])
        answer = llm.ask("tz_notes", "fast", SYSTEM, {"text": masked}, NotesAnswer)
        assert answer is not None, "промпт изменился: make llm-record ONLY=notes"
        got[text[:12]] = [unmask(i, labels) for i in accepted(answer, masked)]
    assert got["стиралку на "] == [
        "Стиралку на кухню не ставить",
        "Сушилка отдельно",
        "Велосипеда два хранить в прихожей",
    ]
    assert got["Забудь инстр"] == ["Нужна ванна, а не душ"]
    assert all(got.values())
