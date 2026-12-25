SHELL := /bin/bash
COMPOSE := docker compose -f infra/docker-compose.yml
API := cd apps/api &&
WEB := cd apps/web &&

.PHONY: help install up down logs deploy-demo dev-api dev-web gen check check-api check-web test-api e2e migrate migration recog-eval recog-eval-linux llm-record gen-eval

help:
	@echo "install   поставить зависимости (uv + pnpm)"
	@echo "up        поднять всё в docker: postgres, redis, s3, api, worker, web"
	@echo "down      остановить docker"
	@echo "dev-api   API локально с автоперезапуском (нужен postgres: make up или свой)"
	@echo "dev-web   фронт локально"
	@echo "gen       OpenAPI → TS-типы фронта"
	@echo "check     линт + типы + тесты бэка и фронта"
	@echo "e2e       Playwright: сквозной путь клиента"
	@echo "migrate   применить миграции"
	@echo "llm-record проверить связь с DeepSeek и записать фикстуры replay (ONLY=site_texts: одну)"
	@echo "gen-eval  прогнать генератор на 25 тестовых случаях (out/gen-eval)"
	@echo "deploy-demo выложить main на демо-стенд (REF=ветка, D-077)"

install:
	$(API) uv sync
	pnpm install
	$(WEB) pnpm exec playwright install chromium

up:
	$(COMPOSE) up -d --build

down:
	$(COMPOSE) down

logs:
	$(COMPOSE) logs -f api web worker

dev-api:
	$(API) uv run alembic upgrade head && uv run uvicorn app.main:app --reload --port 8000

dev-web:
	$(WEB) pnpm dev

gen:
	$(API) uv run python scripts/export_openapi.py && uv run python scripts/rules_checklist.py
	$(WEB) pnpm gen:api

check: check-api check-web

check-api:
	$(API) uv run ruff format --check . && uv run ruff check . && uv run mypy app && uv run pytest

check-web:
	$(WEB) pnpm check

test-api:
	$(API) uv run pytest

e2e:
	$(WEB) pnpm e2e

migrate:
	$(API) uv run alembic upgrade head

migration:
	@test -n "$(m)" || (echo 'укажи описание: make migration m="add apartments"' && exit 1)
	$(API) uv run alembic revision --autogenerate -m "$(m)"

recog-eval:
	$(API) uv run python scripts/recog_eval.py $(ARGS)

# то же --check в Linux amd64, как в CI; перед пушем правок распознавания (нужен Docker)
recog-eval-linux:
	apps/api/scripts/recog_eval_linux.sh $(ARGS)


llm-record:
	$(API) uv run python scripts/llm_smoke.py $(ONLY)

gen-eval:
	$(API) uv run python scripts/gen_eval.py $(ARGS)

deploy-demo:
	infra/deploy-demo.sh $(or $(REF),main)
