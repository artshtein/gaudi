# gAudI

Дизайн-проект квартиры онлайн для массового покупателя: план, анкета, ТЗ, концепция и проект на ~30 листов A3. MVP: путь клиента от плана квартиры до заказа (генерации PDF пока нет, заказ уходит команде) и админка для инженера.

Что строим и почему: [docs/SPEC.md](docs/SPEC.md). Анкета: [docs/BRIEF.md](docs/BRIEF.md). Как выглядят настоящие проекты: [docs/EXAMPLES.md](docs/EXAMPLES.md). Состояние работы: [PROGRESS.md](PROGRESS.md). Правила для агентов: [AGENTS.md](AGENTS.md).

## Запуск

Нужны Docker, Node 22 + pnpm 9, Python 3.12 + [uv](https://docs.astral.sh/uv/).

```bash
make install                 # зависимости, браузер для e2e
scripts/install-git-hooks.sh # pre-commit с проверкой персональных данных
make up                      # всё в docker: http://localhost:3000, API http://localhost:8000/api/v1/docs
```

Разработка без docker для api и web:

```bash
docker compose -f infra/docker-compose.yml up -d postgres redis
make dev-api    # http://localhost:8000
make dev-web    # http://localhost:3000 (проксирует /api/v1 на 8000)
```

## Проверки

```bash
make check   # ruff, mypy, pytest, eslint, tsc, prettier
make e2e     # Playwright: весь путь клиента до заказа и админка (компьютер и телефон)
make gen     # после изменения API: OpenAPI → apps/web/lib/api
```

## Устройство

```
apps/api     FastAPI, SQLAlchemy, Alembic, RQ-воркер
apps/web     Next.js 15, Tailwind, shadcn/ui (Base UI), TanStack Query
packages/    схема модели квартиры, анкета (brief.yaml), 30 концепций, демо-шаблоны ЖК
infra/       docker-compose
docs/        спека, анкета, примеры, ADR
.claude/     скиллы и субагенты проекта (для Codex: .agents/skills)
```

Фронтендеру: [apps/web/AGENTS.md](apps/web/AGENTS.md): запуск, экраны, что можно менять и что нельзя.

Локально роль инженера получает `operator@example.com` (настройка `DEV_STAFF_EMAILS`, в production не действует). На сервере роль выдаёт `cd apps/api && uv run python -m app.cli set-role <email> operator`.
