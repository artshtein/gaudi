"""Срок на распознавание (план R2.0, ревью задачи 1): у растра время правил R1 зависит
от формы контуров, и картинка не плана считалась минутами. `limit` задаёт срок на поток,
`check` бросает `Overtime` после него. Без `limit` (векторный путь) `check` ничего не делает."""

import time
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar

_deadline: ContextVar[float | None] = ContextVar("recognition_deadline", default=None)


class Overtime(Exception):
    """Срок распознавания вышел."""


@contextmanager
def limit(seconds: float) -> Iterator[None]:
    token = _deadline.set(time.perf_counter() + seconds)
    try:
        yield
    finally:
        _deadline.reset(token)


def check() -> None:
    d = _deadline.get()
    if d is not None and time.perf_counter() > d:
        raise Overtime
