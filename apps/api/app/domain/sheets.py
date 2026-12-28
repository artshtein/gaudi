"""Состав будущего PDF (SPEC 14): показываем на экране итога, генератор будет собирать по нему."""

from typing import Any

# (номер, название, масштаб, этап, условие)
SHEETS: list[tuple[str, str, str | None, str, str | None]] = [
    ("1", "Титульный лист", None, "base", None),
    ("2", "Ведомость чертежей и общие примечания", None, "base", None),
    ("3", "Обмерный план с экспликацией", "1:50", "base", None),
    ("4", "План возводимых перегородок и ведомость дверей", "1:50", "base", "partitions"),
    ("5", "Планировочное решение (зоны)", "1:50", "base", None),
    ("6", "План расстановки мебели и оборудования", "1:50", "base", None),
    ("7", "План мебели с размерами и привязками", "1:50", "base", None),
    ("8", "Мудборд концепции: палитра и материалы", None, "base", None),
    ("9-11", "Коллажи помещений: кухня-гостиная, спальня, санузел", None, "base", None),
    ("12", "План сантехники с привязкой выпусков", "1:50", "tech", None),
    ("13", "План тёплого пола", "1:50", "tech", None),
    ("14", "План полов: покрытия и раскладка", "1:50", "tech", None),
    ("15", "План плинтусов", "1:50", "tech", None),
    ("16", "План потолков с отметками высот", "1:50", "tech", None),
    ("17", "План освещения", "1:50", "tech", None),
    ("18", "План выключателей с группами", "1:50", "tech", None),
    ("19", "План розеток и электровыводов", "1:50", "tech", None),
    ("20", "Ведомость розеток и выключателей", None, "tech", None),
    ("21", "План отделки стен с ведомостью", "1:50", "tech", None),
    ("22", "Схема развёрток", "1:50", "tech", None),
    ("23-28", "Развёртки стен по помещениям", "1:20-1:30", "tech", None),
    ("29", "Мебель и свет в трёх ценовых уровнях", None, "tech", None),
    ("30", "Сводная ведомость материалов", None, "tech", None),
    ("31", "Что проверить по месту", None, "tech", None),
    ("32", "Аксонометрия квартиры", None, "final", None),  # D-072: в конце, номера 8-31 не трогаем
    ("33", "Ориентировочная смета мебели и оборудования", None, "final", None),  # D-090
]


def partitions_allowed(profile: dict[str, Any]) -> bool:
    """Клиент разрешил настоящие перегородки (q_partitions = yes)."""
    v = profile.get("spaces", {}).get("partitions_allowed")
    return v is True or v == "yes"


def sheets_for(profile: dict[str, Any], partitions: bool = False) -> list[dict[str, Any]]:
    """Лист 4 есть, только когда перегородка есть в проекте: разрешения клиента мало (D-091)."""
    part = partitions and partitions_allowed(profile)
    return [
        {"number": n, "title": t, "scale": sc, "stage": st}
        for n, t, sc, st, cond in SHEETS
        if cond != "partitions" or part
    ]


def sheets_total(sheets: list[dict[str, Any]]) -> int:
    """Строка «9-11» это три листа."""
    total = 0
    for sh in sheets:
        a, _, b = sh["number"].partition("-")
        total += int(b) - int(a) + 1 if b else 1
    return total
