# Прогресс
Обновлено: 2026-12-10 22:40, Claude

## Текущая задача
Полный путь клиента (SPEC этапы 1-5) до кнопки «Создать PDF» в ветке `feat/cjm`. Этапы 1-3 (план, редактор, анкета) готовы, дальше ТЗ и концепции.

## Сделано
- Документы: docs/SPEC.md v1.1, docs/BRIEF.md (91 вопрос), docs/EXAMPLES.md (обезличенный разбор 6 проектов), docs/research/designer_process.md, ADR 0001
- Агенты: AGENTS.md (+ CLAUDE.md), apps/web/AGENTS.md, apps/api/AGENTS.md, 7 скиллов .claude/skills/gaudi-*, 3 субагента .claude/agents, хуки .claude/settings.json + scripts/hooks
- API (apps/api): регистрация с согласием 152-ФЗ, вход, refresh с ротацией, выход, /me, лимиты входа, CSRF-заголовок, проекты (CRUD, 404 для чужих, шаг из статуса), события воронки; миграция 0001; 27 тестов (SQLite и Postgres)
- Web (apps/web): лендинг-заглушка, регистрация, вход, мои проекты (4 состояния, ?state= в dev), новый проект, /app/p/[id] → текущий шаг, шаг «План» (выбор способа, пока «Скоро»); генерация типов из OpenAPI
- e2e Playwright: сквозной путь на компьютере и телефоне, зелёный
- docker-compose: postgres, redis, s3 (SeaweedFS), api, worker, web; проверено `make up`
- CI: .github/workflows/ci.yml (api на Postgres, web, e2e), первый прогон зелёный. Репозиторий https://github.com/artshtein/gaudi (приватный)
- Этап 1-2, план квартиры:
  - модель ApartmentModel v1, геометрия, валидатор, построитель шаблонов (apps/api/app/domain/apartment/), 5 демо-планировок (packages/templates/demo.yaml)
  - API: загрузка presigned POST в S3 + commit (PDF-страницы, подложка), шаблоны, ручной план, заявка на обмерщика, GET/PUT/validate/detect-rooms/confirm квартиры (routers/plan.py, routers/apartment.py), миграция 0002 со всеми таблицами CJM
  - Web: выбор способа, загрузка с прогрессом и выбором страницы, ожидание распознавания, поиск шаблонов с превью, «плана нет» (инструкция обмера + заявка), SVG-редактор (features/editor: стены, проёмы, стояки, цепочки размеров, узлы, undo/redo, автосохранение 5 с, 409, проверки, «Найти помещения», масштаб по стене, подложка)
  - Тесты: pytest 45, vitest 11 (площади TS сверяются с Python по packages/apartment-schema/fixtures), e2e plan.spec.ts
  - docker: packages в образ api через additional_contexts, S3_PUBLIC_ENDPOINT
- Этап 3, анкета:
  - packages/brief/brief.yaml: 91 вопрос, 16 блоков, стиль после помещений, условия на JSONLogic; make gen пишет brief.json и fixtures/families.expected.json
  - бэк: app/domain/brief (свой JSONLogic, производные, видимость по порядку, проверка ответов, нормализация в профиль), routers/brief.py (config, GET/PATCH ответов, complete → BriefProfile, статусы)
  - фронт: features/brief (та же логика на TS, 9 типов вопросов, автосохранение 700 мс, «на усмотрение», промежуточный экран после «Помещений»), /app/p/[id]/brief?b=<блок>
  - тесты: pytest 64, vitest 19 (логика анкеты сверяется с Python на 5 семьях), e2e brief.spec.ts

## Дальше
- [ ] Этап 4: проверка реалистичности, ТЗ, 30 концепций, подбор
- [ ] Этап 5: финиш, заказ (OrderPackage), экран ожидания, админка (очередь планов, шаблоны, заказы, обмерщики), сквозной e2e, PR
- [ ] Распознавание планов (сейчас все загрузки уходят инженеру, needs_operator)
- [ ] Обезличенные рендеры эталонных листов в docs/examples/ (нужны скиллу gaudi-drawing и субагенту drawing-reviewer)
- [ ] Восстановление пароля (P1, нужен почтовый провайдер)

## Решения и грабли
- Фронт и API на одном origin через rewrites Next.js, см. docs/adr/0001
- shadcn теперь на Base UI: кнопка-ссылка через `render={<Link />}`; init поставил пакет `cn` вместо clsx + tailwind-merge, заменено
- openapi-typescript без `--default-non-nullable false` делает поля с default обязательными
- minio/minio не скачивается с Docker Hub, локальный S3 на SeaweedFS
- Next.js rewrites не ставит X-Forwarded-For: в docker все входы идут с IP контейнера web. До запуска нужен nginx с X-Real-IP (ADR 0001)
- alembic.ini: `prepend_sys_path = .`, иначе env.py не видит пакет app
- Площади округляются «половина вверх» и на бэке (round_area), и на фронте: банковский round() в Python расходился с Math.round на 0,01 м²
- Новая версия квартиры создаётся после подтверждения или при смене автора клиент ↔ инженер, иначе правка пишется в ту же версию (base_version защищает от гонок)
- JSONLogic свой, не json-logic-js: там null при сравнении становится 0, и «min_kid_age <= 6» срабатывает у семьи без детей. У нас сравнение с null всегда false
- Видимость считается по порядку: условие видит только ответы на видимые выше вопросы (иначе скрытый ответ «гости ночуют» продолжал бы показывать вопрос про диван)
- Расхождение со спекой: BRIEF.md обещает 72-88 видимых вопросов, семья с детьми, кошкой, работой из дома и частыми гостями видит 89 (взаимоисключающие только q_done_works и q_keep). Тест держит 72-90, нужно решение Артёма
- Миграция 0002 сгенерирована по локальному Postgres; если модели меняются до мержа, откатить до 0001, удалить 0002 и сгенерировать заново с `--rev-id 0002`
