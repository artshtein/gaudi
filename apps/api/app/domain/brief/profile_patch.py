"""Изменения профиля по решению конфликта: {"путь.через.точки": значение}."""

import copy
from typing import Any


def apply_patch(profile: dict[str, Any], patch: dict[str, Any]) -> dict[str, Any]:
    out = copy.deepcopy(profile)
    for path, value in patch.items():
        if path.startswith("spaces.required."):
            kind = path.rsplit(".", 1)[1]
            req = [r for r in out["spaces"]["required"] if r["type"] != kind]
            if value != "none":
                req.append({"type": kind, "mode": value})
            out["spaces"]["required"] = req
            continue
        *head, last = path.split(".")
        d = out
        for k in head:
            d = d.setdefault(k, {})
        d[last] = value
    return out


def required_mode(profile: dict[str, Any], kind: str) -> str:
    return next((r["mode"] for r in profile["spaces"]["required"] if r["type"] == kind), "none")
