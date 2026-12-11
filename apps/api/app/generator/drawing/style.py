"""Оформление из packages/drawing/style.yaml."""

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from app.core.config import get_settings

PT_PER_MM = 72 / 25.4


@dataclass(frozen=True)
class Style:
    stroke: str | None
    width: float
    fill: str | None
    dash: tuple[float, ...] | None = None


def drawing_dir() -> Path:
    return Path(get_settings().packages_dir) / "drawing"


@lru_cache
def config() -> dict[str, Any]:
    data: dict[str, Any] = yaml.safe_load((drawing_dir() / "style.yaml").read_text())
    return data


def style(name: str) -> Style:
    s = config()["styles"][name]
    dash = tuple(s["dash"]) if s.get("dash") else None
    return Style(
        stroke=s.get("stroke"), width=float(s.get("width", 0)), fill=s.get("fill"), dash=dash
    )


def font_path(kind: str = "narrow") -> Path:
    return drawing_dir() / "fonts" / config()["fonts"][kind]


def rgb(hex_color: str) -> tuple[float, float, float]:
    h = hex_color.lstrip("#")
    return (int(h[0:2], 16) / 255, int(h[2:4], 16) / 255, int(h[4:6], 16) / 255)
