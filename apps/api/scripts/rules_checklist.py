"""Чек-лист правил для Влада: docs/generator/rules-checklist.md из packages/rules/*.yaml."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))

from app.generator.rules import iter_leaves, load_rules

ROOT = Path(__file__).parents[3]
OUT = ROOT / "docs/generator/rules-checklist.md"
TITLES = {
    "electric": "Электрика и свет",
    "placement": "Расстановка и эргономика",
    "needs": "Типоразмеры мебели",
    "plumbing": "Сантехника: высоты выводов",
    "finish": "Полы, тёплый пол, плинтусы, потолки",
}


def fmt(v: object) -> str:
    return " × ".join(map(str, v)) if isinstance(v, list) else str(v)


lines = [
    "# Правила генератора: чек-лист для проверки",
    "",
    "Файл собирается из `packages/rules/*.yaml` командой `make gen`, руками не правится.",
    "Отметьте в последней колонке «да» или напишите своё значение и почему. Строки с источником",
    "«нужно подтверждение Влада» генератор использует как временные.",
    "",
]
total = 0
for name, title in TITLES.items():
    lines += [
        f"## {title}",
        "",
        "| Правило | Значение | Пояснение | Источник | Согласен / поправка |",
        "|---|---|---|---|---|",
    ]
    for path, leaf in iter_leaves(load_rules(name)):
        src = str(leaf.get("source", ""))
        src = f"[ссылка]({src})" if src.startswith("http") else src
        val = f"{fmt(leaf['value'])} {leaf.get('unit', '')}".strip()
        lines.append(f"| `{name}.{path}` | {val} | {leaf.get('note', '')} | {src} | |")
        total += 1
    lines.append("")
OUT.parent.mkdir(parents=True, exist_ok=True)
OUT.write_text("\n".join(lines))
print(f"Чек-лист правил ({total}) → {OUT}")
