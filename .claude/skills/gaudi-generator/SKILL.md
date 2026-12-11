---
name: gaudi-generator
description: Генератор дизайн-проекта gAudI: DesignModel, расстановка (CP-SAT), правила электрики и света, отделка, развёртки, листы и PDF, DeepSeek под капотом. Вызывать при любой работе в apps/api/app/generator, apps/api/app/llm, packages/rules, packages/drawing, packages/design-schema.
---

# Генератор проекта

Источник правды: `docs/GENERATOR.md`. Состав листов: `docs/SPEC.md` раздел 14. Правила с источниками: `docs/research/designer_process.md` и `packages/rules/*.yaml`.

## Жёсткие правила

1. Решает код, LLM только выбирает из присланных вариантов и пишет текст. Никаких координат, размеров и количеств из ответа модели.
2. Все размеры в целых мм, как в ApartmentModel. Площади считаются функцией, а не пишутся руками.
3. Каждый шаг пайплайна: чистая функция в `app/generator/<шаг>.py`, юнит-тест и фикстура. Шаги 1-9, 11, 12 работают без сети.
4. Числа правил живут в `packages/rules/*.yaml` с полем `source` (ссылка или «Влад, дата»). Число без источника не добавляем.
5. Жёсткие проверки H1-H11 (GENERATOR 6.1): тест на каждое правило, с нарушением и без. Нарушение останавливает выдачу проекта.
6. LLM вызывается только через `app/llm/client.py`. Запрос собирает `llm_payload()` из белого списка полей; имя, email, телефон и адрес в запрос не попадают. Тест на это обязателен при новом типе запроса.
7. Тесты и CI без сети: `LLM_PROVIDER=replay`, ответы в `apps/api/tests/llm_fixtures/`. Новый вызов: записать фикстуру командой `make llm-record`.
8. Если LLM не ответила, бюджет токенов кончился или ответ не прошёл проверку: детерминированный запасной путь и запись в `designer_todo`. Генерация не падает из-за сети.

## Проверка листа

После изменения отрисовки: собрать PDF на демо-планировке, отрендерить PNG-превью (PyMuPDF, 150 dpi), посмотреть глазами (Read на PNG) и сверить с эталоном из `docs/EXAMPLES.md`. Для PR с отрисовкой запустить субагент `drawing-reviewer`.

## Тестовые случаи

5 демо-планировок (`packages/templates/demo.yaml`) × 5 семей (`packages/brief/fixtures/families.yaml`) = 25 случаев. Пакет случая без базы: `app/generator/cases.py` (`build_case`). Прогон всех случаев с отчётом: `make gen-eval` (PDF и PNG в `out/gen-eval/`, с DeepSeek: `make gen-eval ARGS=--llm`).

## Как устроено

- `pipeline.generate(package, llm)` → DesignModel + PDF + отчёт. Новый лист: модуль в `app/generator/sheets/`, номер в `RENDERED`, вызов в `generate`.
- Лист: `drawing/sheet.new_sheet` даёт рамку, штамп и области `field`, `side`; чертёж строится из `drawing/primitives` и ставится `drawing/pdf.place` в масштабе `pick_scale`; таблицы `drawing/text.table`.
- Воркер: `services/generation.run(job_id)`, очередь `generation`; каждая генерация даёт новую версию `Design`.
