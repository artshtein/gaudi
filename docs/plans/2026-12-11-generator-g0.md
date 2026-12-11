# Генератор G0: каркас. План реализации

> Для агентов: выполнять по задачам через superpowers:executing-plans, шаги отмечать `- [x]`.

**Цель:** заказ (OrderPackage v1) превращается в воркере в DesignModel и PDF A3 с титулом, рамкой и штампом; всё, на что опираются этапы G1-G7, уже на месте.

**Архитектура:** чистые функции в `apps/api/app/generator/`, LLM только через `app/llm/`, данные правил и оформления в `packages/rules` и `packages/drawing`. PDF собирает PyMuPDF (уже в зависимостях): чертёж строится из своих примитивов в мм модели и выводится и в PDF (шрифт PT Sans), и в SVG (превью, тесты).

**Стек:** Python 3.12, Pydantic v2, SQLAlchemy 2 + Alembic, RQ, PyMuPDF, httpx, Pillow; Codex CLI для картинок.

**Спека:** [docs/GENERATOR.md](../GENERATOR.md), разделы 2, 4, 5, 7, 8, 10 (G0).

## Глобальные ограничения

- Все размеры в DesignModel: целые мм (`int`), как в ApartmentModel.
- В LLM уходят только поля из белого списка `llm_payload()`; email и телефоны вырезаются из свободного текста.
- Тесты и CI без сети: `LLM_PROVIDER=replay` или `none`.
- Ключи только в `.env`; pre-commit их ловит.
- Каждый новый эндпоинт проекта или админки: тест на чужого (404 для клиента, 403 для не-сотрудника).
- Статусы заказа (`queued|in_work|done|cancelled`) в G0 не меняем: генерация живёт в своей таблице, увязка со статусами в G7.

## Отклонение от спеки

WeasyPrint заменён на PyMuPDF: WeasyPrint требует системный pango (нет ни на Mac, ни в образе), PyMuPDF уже стоит, `insert_htmlbox` даёт таблицы штампа с PT Sans. Текст внутри SVG MuPDF рисует шрифтом Times, поэтому чертёж идёт своими примитивами, а не SVG. GENERATOR.md 4 и 8.3 правятся в задаче 5.

## Фокус ревью

1. Модель без комнат или стен (пустой шаблон): генерация не падает, лист «нет данных».
2. Длинные названия концепции и проекта в штампе: текст не вылезает из ячейки (htmlbox сжимает или переносит).
3. LLM вернула не JSON, чужой id или таймаут: `None`, запись в журнал, без исключения наружу.
4. Повторная генерация того же заказа: новая версия design (v2), старая не теряется.
5. Воркер без S3 (локальные тесты): PDF пишется в хранилище-заглушку, ошибка S3 даёт job `failed` с текстом.

---

### Задача 1: DesignModel v1

**Файлы:** создать `apps/api/app/generator/__init__.py`, `apps/api/app/generator/design.py`, `packages/design-schema/design.schema.json` (пишет `make gen`); изменить `apps/api/scripts/export_openapi.py`; тест `apps/api/tests/test_generator_design.py`.

**Интерфейс:** `DesignModel` (Pydantic, `extra="forbid"`) с полями из GENERATOR 2.1; `GeneratorInfo(version, seed, llm: LlmUsage)`; `GENERATOR_VERSION = "0.1.0"`; `empty_design(order_id: str, apartment_version: int, profile_version: int, concept_slug: str) -> DesignModel`.

- [x] Тесты: `empty_design(...)` валиден и сериализуется туда-обратно; `Furniture(position={"x": 1.5, ...})` отклоняется (только int); лишнее поле отклоняется.
- [x] Реализация, экспорт схемы в `export_openapi.py`, `make gen`.

### Задача 2: правила с источниками

**Файлы:** `packages/rules/electric.yaml`, `placement.yaml`, `needs.yaml`; `apps/api/app/generator/rules.py`; `apps/api/scripts/rules_checklist.py` → `docs/generator/rules-checklist.md` (в `make gen`); тест `tests/test_generator_rules.py`.

**Интерфейс:** формат листа `{key: {value, unit, source, note?}}`, группы вложенные. `load_rules(name: str) -> dict`, `rule(name: str, path: str) -> Any` (путь через точку, `KeyError` с понятным текстом).

- [x] Тесты: у каждого листа есть непустой `source`; `rule("electric", "socket.default_h") == 300`; неизвестный путь даёт `KeyError`.
- [x] Числа из GENERATOR 3.2 и designer_process.md (разделы 3, 4); значения, которые подтверждает Влад, с `source: "нужно подтверждение Влада"`.
- [x] Чек-лист для Влада: таблица «правило, значение, источник, согласен / поправка».

### Задача 3: таблицы designs, generation_jobs, llm_calls

**Файлы:** `apps/api/app/db/models.py`, миграция `apps/api/alembic/versions/20261211_0003_generator.py`; тест в `tests/test_migrations.py` (уже сверяет модели и миграции на Postgres).

**Интерфейс:** `Design(id, order_id→orders, version:int, model:JSON, author:'generator'|'designer', pdf_key:str|None, report:JSON, status:'review'|'approved', created_at)`, уникальность (order_id, version); `GenerationJob(id, order_id, status:'queued'|'running'|'done'|'failed', error:Text|None, design_id|None, llm_tokens:int, started_at, finished_at, created_at)`; `LlmCall(id, key:str(64) unique, task:str, model:str, request:JSON, response:JSON|None, tokens:int, ms:int, ok:bool, created_at)`.

- [x] Модели, миграция, `make check` на SQLite и `TEST_DATABASE_URL` на Postgres.

### Задача 4: клиент LLM

**Файлы:** `apps/api/app/llm/__init__.py`, `client.py`, `payload.py`; `apps/api/tests/llm_fixtures/`; тесты `tests/test_llm.py`.

**Интерфейс:**
- `scrub(text: str) -> str` вырезает email и телефоны РФ.
- `llm_payload(package: dict) -> dict` белый список: `apartment.model` без `meta.underlay`, `brief_profile.effective`, `tz_sections`, `concept` (slug, name, palette, materials), `city`. Свободные строки через `scrub`.
- `LlmClient(settings, store: LlmStore | None)`, `ask(task: str, tier: Literal["fast","smart"], system: str, user: dict, out: type[T]) -> T | None`; бюджет `used_tokens`, при превышении `llm_tokens_per_project` сразу `None`.
- Провайдеры: `deepseek` (httpx, `response_format: json_object`, 1 повтор), `replay` (файл `tests/llm_fixtures/<key>.json`, нет файла → `None`), `none` (всегда `None`). `LLM_RECORD=1` с `deepseek` пишет фикстуру.
- `key = sha256(model + system + json(user, sort_keys))`.
- `LlmStore` протокол `get(key) -> dict|None`, `put(...)`; реализация на `LlmCall` в `app/llm/store.py`.

- [x] Тесты: `scrub` убирает email и телефон РФ (тестовые значения собираются в тесте из частей); `llm_payload` не содержит `client.user_id`, `brief_answers_raw`, `underlay`, строк с `@`; httpx `MockTransport`: ответ валиден → объект; не JSON → один повтор → `None`; таймаут → `None`; бюджет исчерпан → `None` без запроса; повторный запрос берётся из store без HTTP; replay читает фикстуру.
- [x] `make llm-record` гоняет `scripts/llm_smoke.py` с настоящим ключом и пишет одну фикстуру (проверка связи).

### Задача 5: оформление листа и PDF

**Файлы:** `packages/drawing/style.yaml`, `packages/drawing/fonts/` (PT Sans Regular/Bold, PT Sans Narrow Regular/Bold, OFL.txt); `apps/api/app/generator/drawing/{__init__,primitives,pdf,svg,sheet}.py`; тест `tests/test_generator_drawing.py`; правка GENERATOR.md 4 и 8.3.

**Интерфейс:**
- `primitives.py`: `Line(a, b, style)`, `Poly(points, style, closed=True)`, `Text(at, text, size_mm, style, anchor)`, `Drawing(items, bbox_mm)`; координаты в мм модели (int); стили по имени из `style.yaml` (`wall_cut`, `thin`, `dim`, `hidden`...).
- `svg.py`: `to_svg(d: Drawing, scale: int) -> str`.
- `pdf.py`: `place(page, d: Drawing, area: Rect, scale: int)` рисует векторно шрифтом PT Sans; `pick_scale(bbox_mm, area_mm) -> int` из (50, 75, 100).
- `sheet.py`: `SheetMeta(number:int, total:int, title:str, scale:int|None, project_code:str, concept:str, date:str)`; `new_sheet(doc, meta) -> (page, field: Rect)` рамка по ГОСТ 21.101 (поля 20/5/5/5 мм), штамп 185×55 мм справа снизу через `insert_htmlbox` с архивом шрифтов; `preview_png(pdf: bytes, dpi=150) -> list[bytes]`.

- [x] Тесты: страница A3 альбомная (1190,55 × 841,89 pt ±1); в шрифтах страницы есть PT Sans; текст штампа содержит «Лист 1 из 1» и название; `pick_scale` для квартиры 12×9 м даёт 50; SVG содержит `<polyline` и текст; длинное название не обрезается молча (htmlbox вернул spare ≥ 0, иначе уменьшаем шрифт).
- [x] Посмотреть PNG-превью глазами.

### Задача 6: пайплайн, воркер, админка

**Файлы:** `apps/api/app/generator/pipeline.py`, `apps/api/app/generator/sheets/title.py`, `apps/api/app/services/generation.py`, `apps/api/app/workers/worker.py` (очередь `generation`), `apps/api/app/routers/order.py` (постановка задачи), `apps/api/app/routers/admin.py` (дизайн заказа); тест `tests/test_generation.py`.

**Интерфейс:**
- `GenerationResult(design: DesignModel, pdf: bytes, report: dict)`; `generate(package: dict, llm: LlmClient) -> GenerationResult`. В G0 листы: 1 титульный (название, концепция, площадь, состав листов из `app.domain.sheets`), 2 ведомость чертежей.
- `services/generation.py`: `enqueue(db, order) -> GenerationJob` (Redis есть → RQ `generation`, нет → синхронно в тестах только при `GENERATION_INLINE=1`); `run(job_id: str)` грузит заказ, генерирует, кладёт PDF в S3 `designs/{order_id}/v{n}.pdf`, пишет `Design` и статус job.
- Админка: `GET /admin/orders/{id}/design` → последняя версия (`DesignOut`: version, status, report, pdf_url presigned, job статус/ошибка); `POST /admin/orders/{id}/regenerate` → новый job.

- [x] Тесты: `generate()` на кейсе demo-2k-54 × family_with_kids даёт PDF из 2 страниц и `design.order_id`; `run()` с moto S3 создаёт Design v1, повтор v2; ошибка S3 → job `failed` с текстом; создание заказа ставит job; клиент на `/admin/orders/{id}/design` получает 403; несуществующий заказ 404.
- [x] `make gen` (новые эндпоинты в OpenAPI для фронтендера).

### Задача 7: тестовые случаи и make gen-eval

**Файлы:** `apps/api/app/generator/cases.py`, `apps/api/scripts/gen_eval.py`, `Makefile` (`gen-eval`, `llm-record`), `.gitignore` (`out/`).

**Интерфейс:** `case_ids() -> list[tuple[str, str]]` (5 шаблонов × 5 семей); `build_case(template_slug, family_id) -> dict` OrderPackage без БД: `build(template)` → `plan_vars` → `normalize` → `check` → `tz.build` → лучшая концепция по `rank`.

- [x] Тест: `build_case` для всех 25 даёт пакет, который проходит `generate()` (проверка в `test_generation.py`, параметризованно, с `LLM_PROVIDER=none`).
- [x] `make gen-eval` пишет `out/gen-eval/<case>.pdf`, PNG первой страницы и `report.md` (время, листы, нарушения).

### Задача 8: снята

Картинки библиотеки делает фронтендер (решение Артёма 11.12).

### Финал

- [x] `make check`, `make e2e`, PROGRESS.md, коммит в `feat/generator`, push, черновой PR.
