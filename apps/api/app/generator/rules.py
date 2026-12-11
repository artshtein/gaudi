"""Правила генератора с источниками: packages/rules/*.yaml (docs/GENERATOR.md 3.2, 6).

Лист правила: {value, unit, source, note?}. Код берёт только value через rule().
"""

from collections.abc import Iterator
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from app.core.config import get_settings


@lru_cache
def load_rules(name: str) -> dict[str, Any]:
    path = Path(get_settings().packages_dir) / "rules" / f"{name}.yaml"
    data: dict[str, Any] = yaml.safe_load(path.read_text())
    return data


def iter_leaves(node: dict[str, Any], prefix: str = "") -> Iterator[tuple[str, dict[str, Any]]]:
    for k, v in node.items():
        path = f"{prefix}.{k}" if prefix else k
        if isinstance(v, dict) and "value" in v:
            yield path, v
        elif isinstance(v, dict):
            yield from iter_leaves(v, path)
        else:
            yield path, {"value": v}  # лист без обёртки: тест на source его поймает


def rule(name: str, path: str) -> Any:
    node: Any = load_rules(name)
    for part in path.split("."):
        if not isinstance(node, dict) or part not in node:
            raise KeyError(f"нет правила {name}.{path}")
        node = node[part]
    if not isinstance(node, dict) or "value" not in node:
        raise KeyError(f"{name}.{path} не лист правила")
    return node["value"]
