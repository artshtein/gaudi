"""Минимальный JSONLogic для условий анкеты. Та же логика во фронте: apps/web/features/brief/logic.ts.

Отличие от стандартного json-logic-js: сравнение с null всегда false (в JS null приводится к 0,
и «min_kid_age <= 6» срабатывало бы для семьи без детей).
"""

from typing import Any

Data = dict[str, Any]


def truthy(v: Any) -> bool:
    if isinstance(v, list):
        return len(v) > 0
    return bool(v) and v is not None


def get_var(data: Any, path: str, default: Any = None) -> Any:
    if path in ("", None):
        return data
    cur = data
    for part in str(path).split("."):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        elif isinstance(cur, list) and part.isdigit() and int(part) < len(cur):
            cur = cur[int(part)]
        else:
            return default
    return default if cur is None else cur


def _num(v: Any) -> float | None:
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, str):
        try:
            return float(v)
        except ValueError:
            return None
    return None


def _cmp(op: str, a: Any, b: Any) -> bool:
    x, y = _num(a), _num(b)
    if x is None or y is None:
        return False
    return {"<": x < y, "<=": x <= y, ">": x > y, ">=": x >= y}[op]


def _eq(a: Any, b: Any) -> bool:
    if a is None or b is None:
        return a is None and b is None
    x, y = _num(a), _num(b)
    if x is not None and y is not None and not isinstance(a, str) and not isinstance(b, str):
        return x == y
    return bool(a == b)


def apply(rule: Any, data: Data) -> Any:
    if isinstance(rule, list):
        return [apply(r, data) for r in rule]
    if not isinstance(rule, dict) or len(rule) != 1:
        return rule
    op, raw = next(iter(rule.items()))
    args = raw if isinstance(raw, list) else [raw]

    if op == "var":
        path = apply(args[0], data) if args else ""
        default = apply(args[1], data) if len(args) > 1 else None
        return get_var(data, path, default)
    if op == "if":
        i = 0
        while i + 1 < len(args):
            if truthy(apply(args[i], data)):
                return apply(args[i + 1], data)
            i += 2
        return apply(args[i], data) if i < len(args) else None
    if op == "and":
        v: Any = True
        for a in args:
            v = apply(a, data)
            if not truthy(v):
                return v
        return v
    if op == "or":
        v = False
        for a in args:
            v = apply(a, data)
            if truthy(v):
                return v
        return v

    vals = [apply(a, data) for a in args]
    if op == "!":
        return not truthy(vals[0])
    if op == "!!":
        return truthy(vals[0])
    if op in ("==", "==="):
        return _eq(vals[0], vals[1])
    if op in ("!=", "!=="):
        return not _eq(vals[0], vals[1])
    if op in ("<", "<=", ">", ">="):
        if len(vals) == 3:  # между: a < b < c
            return _cmp(op, vals[0], vals[1]) and _cmp(op, vals[1], vals[2])
        return _cmp(op, vals[0], vals[1])
    if op == "in":
        a, b = vals[0], vals[1]
        if isinstance(b, list):
            return a in b
        if isinstance(b, str) and isinstance(a, str):
            return a in b
        return False
    raise ValueError(f"Неизвестная операция JSONLogic: {op}")
