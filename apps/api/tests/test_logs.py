"""Структурные логи (SPEC 9): строка JSON на запрос, без персональных данных."""

import json
import logging

from app.core import logs
from tests.conftest import API, new_project, register


def _lines(caplog) -> list[dict]:
    return [
        json.loads(logs.JsonFormatter().format(r)) for r in caplog.records if r.name == "app.access"
    ]


def test_request_line_has_route_not_ids(client, caplog):
    register(client)
    pid = new_project(client)
    caplog.clear()  # регистрация и создание проекта тоже пишут строки
    with caplog.at_level(logging.INFO, logger="app.access"):
        client.get(f"{API}/projects/{pid}?email=anna@example.com")
        client.get(f"{API}/projects/00000000-0000-0000-0000-000000000000")
        client.get(f"{API}/health")
    ok, missing = _lines(caplog)
    assert ok["route"].endswith("/projects/{project_id}") and ok["method"] == "GET"
    assert ok["status"] == 200 and isinstance(ok["ms"], int) and ok["level"] == "info"
    assert missing["status"] == 404
    assert pid not in caplog.text and "anna@example.com" not in caplog.text


def test_exception_is_one_line():
    try:
        raise ValueError("сломалось")
    except ValueError:
        import sys

        r = logging.LogRecord("app.x", logging.ERROR, "", 0, "беда", None, sys.exc_info())
    line = logs.JsonFormatter().format(r)
    assert "\n" not in line and "ValueError: сломалось" in json.loads(line)["error"]


def test_setup_twice_keeps_one_handler():
    logs.setup()
    logs.setup()
    own = [
        h for h in logging.getLogger("app").handlers if isinstance(h.formatter, logs.JsonFormatter)
    ]
    assert len(own) == 1


def test_security_headers_even_on_refusal(client):
    ok = client.get(f"{API}/health")
    refused = client.post(f"{API}/projects", json={}, headers={"x-gaudi-csrf": "0"})
    assert refused.status_code == 403
    for r in (ok, refused):
        assert r.headers["x-content-type-options"] == "nosniff"
        assert r.headers["x-frame-options"] == "SAMEORIGIN"
