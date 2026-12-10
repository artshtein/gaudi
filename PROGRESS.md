# Прогресс
Обновлено: 2026-12-10, Claude

## Текущая задача
Этап 0 из docs/SPEC.md раздел 11: каркас, где регистрация → пустой проект работает локально и в CI.

## Сделано
- Документы: docs/SPEC.md v1.1, docs/BRIEF.md (91 вопрос), docs/EXAMPLES.md (обезличенный разбор 6 проектов), docs/research/designer_process.md, ADR 0001
- Агенты: AGENTS.md (+ CLAUDE.md), apps/web/AGENTS.md, apps/api/AGENTS.md, 7 скиллов .claude/skills/gaudi-*, 3 субагента .claude/agents, хуки .claude/settings.json + scripts/hooks
- API (apps/api): регистрация с согласием 152-ФЗ, вход, refresh с ротацией, выход, /me, лимиты входа, CSRF-заголовок, проекты (CRUD, 404 для чужих, шаг из статуса), события воронки; миграция 0001; 27 тестов (SQLite и Postgres)
- Web (apps/web): лендинг-заглушка, регистрация, вход, мои проекты (4 состояния, ?state= в dev), новый проект, /app/p/[id] → текущий шаг, шаг «План» (выбор способа, пока «Скоро»); генерация типов из OpenAPI
- e2e Playwright: сквозной путь на компьютере и телефоне, зелёный
- docker-compose: postgres, redis, s3 (SeaweedFS), api, worker, web; проверено `make up`
- CI: .github/workflows/ci.yml (api на Postgres, web, e2e), первый прогон зелёный. Репозиторий https://github.com/artshtein/gaudi (приватный)

## Дальше
- [ ] Этап 1: packages/apartment-schema (JSON Schema из SPEC 4.2), валидация на shapely, SVG-редактор с размерами по скиллу gaudi-drawing
- [ ] Обезличенные рендеры эталонных листов в docs/examples/ (нужны скиллу gaudi-drawing и субагенту drawing-reviewer)
- [ ] Восстановление пароля (P1, нужен почтовый провайдер)

## Решения и грабли
- Фронт и API на одном origin через rewrites Next.js, см. docs/adr/0001
- shadcn теперь на Base UI: кнопка-ссылка через `render={<Link />}`; init поставил пакет `cn` вместо clsx + tailwind-merge, заменено
- openapi-typescript без `--default-non-nullable false` делает поля с default обязательными
- minio/minio не скачивается с Docker Hub, локальный S3 на SeaweedFS
- Next.js rewrites не ставит X-Forwarded-For: в docker все входы идут с IP контейнера web. До запуска нужен nginx с X-Real-IP (ADR 0001)
- alembic.ini: `prepend_sys_path = .`, иначе env.py не видит пакет app
