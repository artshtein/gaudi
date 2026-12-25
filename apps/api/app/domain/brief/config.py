"""Конфиг анкеты из packages/brief/brief.yaml."""

from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from app.core.config import get_settings

AUTO = "auto"


@lru_cache
def load_config() -> dict[str, Any]:
    path = Path(get_settings().packages_dir) / "brief" / "brief.yaml"
    cfg = yaml.safe_load(path.read_text())
    styles = [{"id": s["id"], "label": s["label"], "image": s.get("image")} for s in cfg["styles"]]
    palette = [{"id": c["id"], "label": c["label"], "hex": c["hex"]} for c in cfg["palette"]]
    for b in cfg["blocks"]:
        for q in b["questions"]:
            src = q.pop("options_from", None)
            if src == "styles":
                q["options"] = [dict(o) for o in styles]
            elif src == "palette":
                q["options"] = [dict(o) for o in palette]
            for o in q.get("options", []):
                o["label"] = str(o["label"])
                o["id"] = str(o["id"])
                if q.get("images"):
                    o.setdefault("image", None)
            if "default" in q and isinstance(q["default"], (int, float)) and q["type"] == "single":
                q["default"] = str(q["default"])
    return cfg


def questions(cfg: dict[str, Any] | None = None) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    """Пары (блок, вопрос) в порядке анкеты."""
    cfg = cfg or load_config()
    return [(b, q) for b in cfg["blocks"] for q in b["questions"]]


def question_map(cfg: dict[str, Any] | None = None) -> dict[str, dict[str, Any]]:
    return {q["id"]: q for _, q in questions(cfg)}
