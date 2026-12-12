# Прогресс
Обновлено: 12.12.2026, Claude

## Текущая задача
G7 генератора: статусы заказа, проверка проекта в админке, выдача PDF клиенту, сквозной e2e. Ветка `feat/generator-g7` от main, план docs/plans/2026-12-12-generator-g7.md. G0-G6 в main. Решения агента: docs/DECISIONS.md.

## Сделано
- Обезличенные эталонные листы: 8 PNG в `docs/examples/`, скрипт `apps/api/scripts/anonymize_plan.py`, поиск ПДн `app/recognition/anonymize.py` (D-060)
- e2e brief.spec на холодном `pnpm dev`: цикл блоков ждёт смены заголовка, а не `?b=` в адресе (fix/brief-e2e)
- Правка геометрии шаблона ЖК в админке через черновик (D-058, миграция 0006, PR #10 влит)
- Админка P1 (D-057): пользователи, проекты с анкетой и событиями, воронка (ветка feat/admin-p1, план docs/plans/2026-12-12-admin-p1.md)
- Ссылки-кнопки без предупреждения Base UI (D-055, PR #8)
- Экран «Проект заказа» в админке закрыт в G7 (/admin/orders/[id])
- Мелкое из ревью G5 (D-056): ведомость без пустых строк, петли дверей на развёртках, привязка выводов к центру прибора, второй ряд цепочки, числа листа 21 в правилах (ветка fix/generator-g5-minor)
- G7 слит в main (PR #5, 8ae7333): статусы заказа, проверка проекта в админке, выдача PDF клиенту, локальное хранилище, e2e до PDF (D-052..D-055)
- Фикстура DeepSeek для текстов листа 31 (site_texts): образец `cases.texts_sample`, `make llm-record`, тест `test_site_texts_replay_fixture` (ветка feat/llm-site-texts-fixture)
- G6 (листы 8-11, 29, 31, тексты) слит в main 12.12 после четырёх раундов ревью, PR #4
- G5 (листы 21-30, развёртки) слит в main 12.12 после трёх раундов ревью, PR #3
- MVP-путь клиента (этапы 1-5) смёржен в main, PR #1
- Спека генератора v1: docs/GENERATOR.md (DesignModel, пайплайн из 12 шагов, CP-SAT, правила электрики, проверки H1-H11, DeepSeek под капотом, делегирование картинок ChatGPT через Codex, этапы G0-G7, что нужно от Влада); ссылка из SPEC 13
- Настройки LLM: app/core/config.py, .env.example, infra/docker-compose.yml (ключ из infra/.env, не в git); pre-commit ловит ключи API и .env-файлы (scripts/hooks/check-pii.sh)
- Скиллы gaudi-generator и gaudi-delegation, строки в AGENTS.md
- G0 генератора готов: заказ → очередь RQ `generation` → воркер → Design v1 + PDF A3 в S3 (проверено в docker через e2e)
  - DesignModel v1: app/generator/design.py, packages/design-schema
  - правила с источниками: packages/rules/*.yaml, app/generator/rules.py; чек-лист для Влада docs/generator/rules-checklist.md (78 правил, 27 ждут подтверждения)
  - таблицы designs, generation_jobs, llm_calls (миграция 0003)
  - DeepSeek: app/llm (client, payload без ПДн, кеш в llm_calls, replay-фикстуры), make llm-record
  - лист: packages/drawing (style.yaml, PT Sans), app/generator/drawing (примитивы → PDF и SVG, рамка, штамп, таблицы)
  - листы 1 (титул) и 2 (ведомость чертежей с примечанием): app/generator/sheets
  - админка API: GET /admin/orders/{id}/design, POST /admin/orders/{id}/regenerate (экран делает фронтендер)
  - 25 тестовых случаев: app/generator/cases.py, make gen-eval → out/gen-eval
- G1: лист 3 «Обмерный план с экспликацией» (app/generator/plan/measure.py, plan/draw.py, sheets/measure.py): залитые стены с вырезанными проёмами, окна, двери с дугой, внутренние цепочки размеров с округлением до 5 мм, подписи h ок / h под / h пр, оборудование, метки помещений, экспликация, условные обозначения, примечание; подписи раскладываются без наложений (тест на 5 планировках в 1:50 и 1:75)
- G2 (план docs/plans/2026-12-11-generator-g2.md): разбор помещений (analyze), зонирование с выбором DeepSeek при близких вариантах (zoning), потребности (needs), варианты гарнитура (kitchen), расстановка CP-SAT (place), проверки H1-H6, H9, H11 (checks), сборка и ревью DeepSeek (furnish, review), листы 5, 6, 7 (sheets/zones, furniture, furniture_dims, plan/furniture). gen-eval: 0 нарушений H на 25 случаях, до 11 с на квартиру без LLM; если обязательное не встало, пробуется другое зонирование (D-037)
- G3 (план docs/plans/2026-12-11-generator-g3.md): точки на стенах (walls), розетки (sockets), свет и выключатели (lighting), группы и проверки H7, H8, H10 (electric), листы 17-20 (sheets/electric, sockets_table, plan/electric). gen-eval: 0 нарушений H на 25 случаях, 10 листов
- G4 (план docs/plans/2026-12-11-generator-g4.md): выводы сантехники (plumbing), полы, тёплый пол, плинтусы, потолки (finish), листы 12-16 (sheets/engineering, sheets/surfaces, plan/engineering), правила plumbing.yaml и finish.yaml. gen-eval: 0 нарушений H, 15 листов
- G5 (план docs/plans/2026-12-12-generator-g5.md): отделка стен по зонам (finish.walls), развёртки (elevations.py), листы 21, 22, 23-28, 30 (sheets/walls, sheets/elevation, plan/elevation). Площади стен сходятся с ручным подсчётом на 5 планировках; в PDF 20-24 листа
- G6 (план docs/plans/2026-12-12-generator-g6.md): листы 8 мудборд и 9-11 коллажи (sheets/concept.py), 29 спецификация по каталогу-заглушке (catalog.py, packages/catalog), 31 «что проверить» и «почему так» (texts.py, sheets/site_checks.py; DeepSeek только переписывает, чужие числа отклоняются). Весь комплект собирается, «Лист N из 31»
- Журнал решений агента docs/DECISIONS.md (D-001…D-017)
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
- Этап 4, ТЗ и концепции:
  - проверка реалистичности: 8 правил (app/domain/brief/realism.py, пороги в thresholds.yaml со ссылкой на СП 54.13330.2022), у каждого варианты решения с патчем профиля и «решит дизайнер»
  - ТЗ: app/domain/brief/tz.py (14 разделов, текст для заказа), services/tz.py, routers/tz.py (GET, resolve, confirm; правка анкеты сбрасывает подтверждение)
  - packages/concepts/concepts.yaml: 30 концепций (10 стилей × 3 палитры, NCS ориентировочно), коллажи с выносками строятся из материалов при сиде
  - подбор: app/domain/concepts.py (очки по стилю, тону, детализации, акцентам, материалам, цветам, уровню; не больше 2 одного стиля в тройке; причины «почему»), routers/concepts.py (тройка, ещё 2 подборки, выбор)
  - фронт: /app/p/[id]/tz (карточки конфликтов, разделы с «Изменить», «ТЗ верное»), /app/p/[id]/concepts (коллаж-плейсхолдер с выносками, палитра, материалы, причины)
  - тесты: pytest 84, e2e tz-concepts.spec.ts (семья 2+3: конфликт, решение меняет ТЗ, подтверждение, ещё варианты, выбор)
- Этап 5, итог, заказ, админка:
  - итог: GET /projects/{id}/finish (план, главное из ТЗ, концепция, состав листов из SPEC 14 в app/domain/sheets.py, лист перегородок только при q_partitions = yes), экран /app/p/[id]/finish
  - заказ: POST/GET /projects/{id}/order, идемпотентно (unique project_id), только из concept_selected; OrderPackage v1 в app/services/order.py без имени и email клиента; экран ожидания /app/p/[id]/order
  - админка (routers/admin.py, роль operator|admin, иначе 403): очередь планов (take создаёт модель с подложкой, тот же редактор с флагом operator, «Готово» возвращает клиенту), шаблоны ЖК из плана проекта (подложка вырезается, публикация), заказы (фильтр, статус, JSON), заявки на обмер (статус); фронт /admin/plans, /admin/plans/[jobId], /admin/templates, /admin/orders, /admin/measurers
  - роль: `uv run python -m app.cli set-role <email> operator`; в dev и e2e DEV_STAFF_EMAILS (в production не действует)
  - тесты: pytest 91, vitest 28, e2e 20 (full-journey.spec.ts: весь путь до заказа и заказ в админке; admin.spec.ts: доступ, очередь планов, шаблоны, обмерщики)

## Дальше
- [ ] Распознавание R1, векторный PDF (D-059): план в docs/plans/, набор из 5 обмеров (обезличить скриптом), `make recog-eval`, пайплайн в `app/recognition`
- [ ] 3D-просмотр квартиры в браузере (D-061): план в docs/plans/, сцена из ApartmentModel и расстановки
- [ ] Отложено Артёмом 12.12 («пока не надо»): письма «Заказ принят», восстановление пароля (нужен почтовый провайдер), контакт поддержки
- [ ] Владу: материалы и цвета акцента wall_finish по 30 концепциям (D-050) подобрал агент
- [ ] Картинки концепций (images в concepts.yaml) от фронтендера: сейчас на листах 8-11 рамки
- [ ] Владу: проверить правила электрики в чек-листе (новые числа с пометкой «нужно подтверждение Влада»), листы 12-30 на 5 планировках (в чек-листе 195 правил, новые разделы: сантехника, отделка)
- [ ] Влад: оценить лист 3 на out/gen-eval (make gen-eval), чек-лист правил
- [ ] Влад: чек-лист правил docs/generator/rules-checklist.md, эталон оформления листа, расстояния от стояка (GENERATOR §11)
- [ ] Артём добавляет фронтендера в репозиторий (Settings → Collaborators, роль Write)

## Решения и грабли
- `test_generator_place.py::test_whole_flat_respects_rules_and_time[demo-studio-27]` падает при нагрузке на Mac (load ~4, Chrome): CP-SAT с лимитом времени не успевает, «гарнитур выпал». Падает и без изменений G7, при перезапуске проходит. Если повторится в CI, поднять лимит времени теста
- DeepSeek: `deepseek-v4-pro` на ревью комнаты не уложился в 60 с, `deepseek-flash` отвечает за ~10 с, но рассуждает на 3-15 тыс. токенов. Фикстура ревью: `make llm-record` (спальня demo-2k-54), ключ запроса меняется при правке промпта или вариантов
- Сверка решателя с проверками (scratch cross.py): на 25 случаях 0 нарушений H1-H6
- CP-SAT в расстановке: постоянные прямоугольники (стояк, зона двери) нельзя класть в одну NoOverlap2D, если они пересекаются: модель сразу INFEASIBLE. Группы непересекающихся (`_consts`). Зоны обслуживания одного предмета тоже пересекаются (углы гарнитура), поэтому NoOverlap2D на каждый индекс зоны отдельно
- Решатель по часам (`max_time_in_seconds`) даёт разный результат под нагрузкой: в тестах на время брать `max_deterministic_time`, часы только страховка
- Выпадения на 25 случаях (scratch all_place.py): у больших семей в студии и однушке не помещаются диван, стол, шкаф в прихожей. Это честный результат, его покажет проверка задачи 5
- Правки файлов через python str.replace молча не применяются, если ruff format успел переразбить строку: так пропала заливка стен (Path не рисовался). Проверять результат, для многострочных правок брать Edit
- PDF собирает PyMuPDF, не WeasyPrint: тому нужен системный pango. Текст в SVG MuPDF рисует шрифтом Times, поэтому чертёж идёт своими примитивами прямо в PDF. Штамп через insert_htmlbox разъезжается на объединённых ячейках, рисуем сеткой с подгонкой шрифта
- httpx нужен в рантайме (клиент LLM), а стоял только в dev: тесты не ловили, упал образ api. Проверять docker после новых импортов
- В apps/api/.env лежит настоящий ключ DeepSeek: conftest ставит LLM_PROVIDER=none, тесты в сеть не ходят
- Подбор концепции в тестовых случаях у всех семей даёт scandi-warm: в families.yaml нет ответов про стиль. Для G6 дописать стиль в фикстуры
- Генератор первым, распознавание позже: на пилоте планы обводит инженер в админке (решение Артёма 11.12). Каталог мебели в v1 заглушка
- DeepSeek (OpenAI-совместимый API): модели deepseek-flash и deepseek-v4-pro, обе рассуждают перед ответом (1-2 тыс. токенов на короткий вопрос), JSON-режим работает. Ключ в infra/.env и apps/api/.env
- Картинки сайта и библиотеки делает фронтендер (решение 11.12). Если картинка понадобится функционалу: `codex exec` + встроенный image_gen через вход ChatGPT, ~1 мин на картинку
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
- Студия: спальня родителей по умолчанию «зона», если в плане 0 жилых комнат, иначе ложный конфликт «комнат меньше, чем нужно»
- Близость цветов: евклидово расстояние RGB < 40. При 60 шалфей совпадал с берёзой, и «почему» врало
- docker-compose: LOGIN_IP_LIMIT_PER_MINUTE=1000, иначе повторные прогоны e2e упираются в лимит входа
- Подготовка к передаче фронту: apps/web/AGENTS.md переписан под реальный код (Tailwind 4 без config, Base UI, роуты, вход в админку), картинки вариантов анкеты (`image`) и концепций (`images`) теперь рисуются, если путь задан, метка `frontend-needs` создана
- Пока план у инженера (job needs_operator, модель от operator), клиенту has_apartment = false: иначе экран ожидания уводил его в редактор посреди работы инженера
- e2e очереди планов пропускается без S3 (в CI S3 нет), локально в docker идёт. Тестовые ЖК e2e снимает с публикации, иначе они попадают в поиск клиентов dev-базы
- shadcn CardTitle это div, не heading: в e2e искать по data-slot=card-title
- Миграция 0002 сгенерирована по локальному Postgres; если модели меняются до мержа, откатить до 0001, удалить 0002 и сгенерировать заново с `--rev-id 0002`

- Названия помещений в текстах листа 31 и в коллажах берутся по новой функции (zones.renamed), как на листе 5: в 2k-54 «Гостиная» по обмеру стала «Спальней родителей».
- Проверка DeepSeek 12.12 на 2k-54: переписал 16 пунктов, чужих чисел нет, 4 тыс. токенов.
