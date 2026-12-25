"""Структурные логи (SPEC 9): одна строка JSON на событие, в stdout.

Персональных данных в них нет: у запроса пишется шаблон пути без идентификаторов и без строки
запроса, тело и заголовки не пишутся.
"""

import json
import logging
import sys
import time
from datetime import UTC, datetime

from fastapi import Request

FIELDS = ("method", "route", "status", "ms")
access = logging.getLogger("app.access")
QUIET = "/health"  # проверка живости раз в несколько секунд забивает журнал


class JsonFormatter(logging.Formatter):
    def format(self, r: logging.LogRecord) -> str:
        out: dict[str, object] = {
            "ts": datetime.fromtimestamp(r.created, UTC).isoformat(timespec="milliseconds"),
            "level": r.levelname.lower(),
            "logger": r.name,
            "msg": r.getMessage(),
        }
        out |= {k: v for k in FIELDS if (v := getattr(r, k, None)) is not None}
        if r.exc_info:
            out["error"] = self.formatException(r.exc_info)
        return json.dumps(out, ensure_ascii=False)


def setup(level: int = logging.INFO) -> None:
    """Свой вывод у логгера `app`: корневой ни uvicorn, ни RQ не настраивают, и без этого
    записи уровня info пропадали. Повторный вызов ничего не меняет."""
    log = logging.getLogger("app")
    log.setLevel(level)
    if not any(isinstance(h.formatter, JsonFormatter) for h in log.handlers):
        h = logging.StreamHandler(sys.stdout)
        h.setFormatter(JsonFormatter())
        log.addHandler(h)


async def log_request(request: Request, call_next):
    t0 = time.perf_counter()
    status = 500
    try:
        response = await call_next(request)
        status = response.status_code
        return response
    finally:
        route = getattr(request.scope.get("route"), "path", None)
        if not (route or "").endswith(QUIET):
            ms = round((time.perf_counter() - t0) * 1000)
            access.log(
                logging.ERROR if status >= 500 else logging.INFO,
                "%s %s %d",
                request.method,
                route or "нет такого пути",
                status,
                extra={"method": request.method, "route": route, "status": status, "ms": ms},
            )
