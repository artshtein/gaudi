# Распознавание R1: векторный PDF → ApartmentModel

> **Для агентов:** выполнять по задачам через superpowers:executing-plans. Шаги отмечаются чекбоксами.

**Цель:** загруженный векторный PDF плана превращается в черновик ApartmentModel со стенами, проёмами, комнатами и оценкой уверенности. Клиент сразу получает план на проверку, а сложные случаи по-прежнему уходят инженеру.

**Архитектура:** пайплайн в `app/recognition/` из чистых функций без БД. Шаги: `extract → scale → walls → openings → assemble → rooms → confidence`. Сервис `app/services/recognition.py` ставит задачу в очередь RQ `recognition` по образцу `services/generation.py`, пишет квартиру и выбирает маршрут. Качество измеряет `make recog-eval` на наборе `tests/recognition/dataset/`. Набор состоит из синтетических PDF нашего же обмерного листа и обезличенных обмеров Влада.

**Стек:** Python 3.12, PyMuPDF (`get_drawings`, `get_text("dict")`), Shapely не берём, геометрия своя в целых мм.

**Спека:** `docs/SPEC.md` §6 (6.2 пайплайн, 6.3 R1, 6.5 уверенность, 6.6 набор и метрики), скилл `gaudi-recognition`, D-059.

## Глобальные ограничения

- Все размеры в модели целые мм (CLAUDE.md, правило 1). Площади считаются, а не хранятся.
- Домен и `app/recognition` не импортируют `db`, `routers`, `fastapi`.
- LLM в R1 не используется (D-059).
- Растр, фото и PDF без векторов идут как сейчас: задача `needs_operator`, `engine="none"`.
- Пороги из SPEC 6.5. План ≥ 0,85 уходит клиенту. План от 0,6 до 0,85 уходит клиенту со списком мест для проверки. План < 0,6 или с ошибкой уходит оператору. На пилоте всё ниже 0,85 дополнительно смотрит оператор. Пороги задаются в `core/config.py`.
- Цели R1 на векторных PDF: IoU стен ≥ 0,9, двери и окна ≥ 0,9 / 0,9, ошибка площади ≤ 2%. До достижения целей это ориентиры. Регресс любой метрики больше 1 п.п. блокирует PR (скилл).
- В набор кладём только обезличенное: `scripts/anonymize_plan.py --blank` на штамп, затем просмотр PDF глазами (D-060).
- Миграций нет: `RecognitionJob` уже содержит status, engine, confidence, issues, duration_ms.

## На что смотреть ревьюеру

1. **Лист повёрнут на 90 или 270 градусов, как у обмеров ArchiCAD** (`rotation=270`). Стены должны лечь так же, как на видимом листе, без зеркала. Тест `test_rotated_page` в задаче 1.
2. **На плане мебель, сантехника и штриховка плитки застройщика.** Тонкие линии и мелкие замкнутые контуры не должны становиться стенами. Тест `test_furniture_ignored` в задаче 3.
3. **Масштаб не находится:** размеров нет, «1:50» нет. Задача уходит оператору с issue `scale_unknown`, исключения нет. Тест `test_no_scale_goes_to_operator` в задаче 6.
4. **PDF на несколько страниц, клиент выбрал не первую.** Распознаётся `chosen_page`. Тест `test_uses_chosen_page` в задаче 6.
5. **Клиент правит план, пока идёт распознавание.** Квартира от распознавания пишется, только если версия не сменилась, иначе результат отбрасывается с issue `superseded`. Тест `test_user_edit_wins` в задаче 6.

---

### Задача 1: извлечение примитивов

**Файлы:**
- Создать: `apps/api/app/recognition/types.py`, `apps/api/app/recognition/extract.py`
- Тест: `apps/api/tests/recognition/test_extract.py`, фабрика синтетики `apps/api/tests/recognition/synth.py`

**Интерфейсы:**
- Создаёт `types.py` (dataclass, frozen). Координаты в пунктах видимого листа: начало сверху слева, поворот уже применён.
  - `Seg(a: tuple[float, float], b: tuple[float, float], width: float, color: tuple[float, float, float] | None)`
  - `Poly(points: list[tuple[float, float]], fill: tuple[float, float, float], hatch: bool)`
  - `Arc(center: tuple[float, float], radius: float, start_deg: float, end_deg: float)`
  - `Text(text: str, bbox: tuple[float, float, float, float], angle: int)`
  - `Prims(segs: list[Seg], polys: list[Poly], arcs: list[Arc], texts: list[Text], page_w: float, page_h: float)`
- Создаёт `extract.py`: `extract(pdf: bytes, page: int) -> Prims` и `is_vector(pdf: bytes, page: int) -> bool`. `is_vector` возвращает true, если на странице не меньше 200 отрезков и нет картинки на 50% листа и больше.
- Создаёт `tests/recognition/synth.py`: `synth_pdf(model: ApartmentModel, rotation: int = 0, fill: bool = True) -> bytes`. Рисует модель листом `app/generator/sheets/measure.render` на A3 и задаёт странице rotation.

- [ ] Тесты:
  - `test_extract_counts`: на synth_pdf двухкомнатной фикстуры `len(prims.polys) > 0` и `len(prims.texts) > 0`; каждый `Seg` внутри `page_w × page_h`;
  - `test_rotated_page`: для `rotation=270` координаты стен после `extract` совпадают с `rotation=0` с точностью 0,5 pt;
  - `test_arc_from_bezier`: дверная дуга, нарисованная `measure.render`, даёт `Arc` с радиусом, равным ширине двери в пунктах, ±2%;
  - `test_is_vector`: true для synth_pdf, false для PDF с одной картинкой (`pymupdf` insert_image).
- [ ] Реализация. Кривые `c` из `get_drawings` с 4 точками и почти равным радиусом склеивать в `Arc`. Повороты переводить через `page.rotation_matrix`.
- [ ] `uv run pytest tests/recognition/test_extract.py`, затем коммит.

### Задача 2: масштаб

**Файлы:** создать `app/recognition/scale.py`, тест `tests/recognition/test_scale.py`.

**Интерфейсы:**
- Использует `Prims` из задачи 1.
- Создаёт `Scale(mm_per_pt: float, source: Literal["dims", "ratio", "none"], confidence: float)` и `find_scale(prims: Prims) -> Scale`.

- [ ] Тесты:
  - `test_scale_from_dims`: на synth_pdf (лист 1:50) `abs(mm_per_pt - 25.4/72*50) / that < 0.01`, `source == "dims"`;
  - `test_scale_from_ratio`: тексты размеров убраны, остался «М 1:50», `source == "ratio"`;
  - `test_scale_none`: ни размеров, ни «1:N»: `source == "none"`, `confidence == 0`.
- [ ] Реализация:
  - **Размеры.** Целые от 300 до 15000 сопоставляются с ближайшим отрезком, параллельным подписи, не дальше 15 pt. Берётся медиана отношений. `confidence` это доля пар в пределах ±3% от медианы.
  - **Подпись масштаба.** Регулярка `1\s*:\s*(\d{2,3})` даёт масштаб, `confidence` 0,7.
- [ ] Тесты, затем коммит.

### Задача 3: стены

**Файлы:** создать `app/recognition/walls.py`, тест `tests/recognition/test_walls.py`.

**Интерфейсы:**
- Использует `Prims` и `Scale`.
- Создаёт `WallCand(a: tuple[int, int], b: tuple[int, int], thickness: int, source: Literal["fill", "pair"], confidence: float)` (мм, ось стены) и `detect_walls(prims: Prims, scale: Scale) -> list[WallCand]`.

- [ ] Тесты:
  - `test_walls_from_fill`: synth_pdf фикстуры. Каждая стена модели находит кандидата: ось ближе 30 мм, толщина ±20 мм.
  - `test_walls_from_pairs`: тот же план, нарисованный парами линий без заливки (флаг `fill=False` у `synth_pdf`).
  - `test_furniture_ignored`: в synth_pdf добавлены прямоугольники 600×600 и 1800×900 тонкой линией, лишних кандидатов нет.
- [ ] Реализация:
  - **Заливка.** Залитые полигоны с заливкой серой или чёрной (яркость < 0,8) либо со штриховкой разбиваются на прямоугольники вдоль осей. Короткая сторона прямоугольника от 80 до 700 мм это толщина, ось проходит по середине.
  - **Пары линий.** Параллельные отрезки толще 0,3 pt на расстоянии 80-700 мм с общей проекцией не меньше 300 мм.
  - Отрезки тоньше 0,25 pt и замкнутые контуры меньше 0,5 м² в стены не идут.
- [ ] Тесты, затем коммит.

### Задача 4: проёмы

**Файлы:** создать `app/recognition/openings.py`, тест `tests/recognition/test_openings.py`.

**Интерфейсы:**
- Использует `WallCand`, `Prims`, `Scale`.
- Создаёт `OpeningCand(type: OpeningType, center: tuple[int, int], width: int, wall_index: int, swing_hint: str, confidence: float)` и `detect_openings(prims: Prims, walls: list[WallCand], scale: Scale) -> list[OpeningCand]`.

- [ ] Тесты:
  - `test_doors`: у synth_pdf фикстуры каждая дверь найдена. Центр ±50 мм, ширина ±30 мм.
  - `test_windows`: в наружной стене каждое окно найдено как тройка параллельных тонких линий в разрыве.
  - `test_gap_without_symbol`: разрыв стены без дуги и без тройных линий даёт `type="arch"` с `confidence ≤ 0,5`.
- [ ] Реализация:
  - Разрывы между коллинеарными кандидатами одной толщины от 500 до 2500 мм это проёмы.
  - Дверь: дуга радиусом от 500 до 1100 мм в пределах 150 мм от разрыва.
  - Окно: от 2 до 4 параллельных отрезков внутри разрыва наружной стены.
- [ ] Тесты, затем коммит.

### Задача 5: сборка модели, комнаты, уверенность

**Файлы:**
- Создать: `app/recognition/assemble.py`, `app/recognition/rooms.py`, `app/recognition/confidence.py`, `app/recognition/pipeline.py`
- Тест: `tests/recognition/test_pipeline.py`

**Интерфейсы:**
- Использует задачи 1-4. Использует `geometry.detect_rooms`, `geometry.recompute`, `validate.validate`.
- Создаёт `Result(model: ApartmentModel | None, confidence: float, issues: list[dict], timings: dict[str, int])`.
- Создаёт `recognize_pdf(pdf: bytes, page: int) -> Result`. Не бросает исключений: любая ошибка превращается в `Result(None, 0, [{"code": "error", ...}])`.
- Issue это `{"code": str, "element_id": str | None, "text": str}` с текстом для клиента на «вы».
- Коды issue: `scale_unknown`, `low_wall_confidence`, `area_mismatch`, `opening_unsure`, `validation`, `error`, `superseded`.

- [ ] Тесты:
  - `test_roundtrip`: для фикстур `packages/apartment-schema/fixtures/demo-studio-27.json`, `demo-2k-54.json`, `demo-3k-68.json` `recognize_pdf(synth_pdf(m), 0)` даёт IoU стен ≥ 0,95, все двери и окна, площадь ±1%, `confidence ≥ 0,85`.
  - `test_room_labels`: подписи «Кухня», «Санузел», «С/у», «Спальня», «Гостиная», «Прихожая», «Балкон» дают правильный `RoomType`. Номер в кружке идёт в `Room.number`.
  - `test_explication_area`: площадь из экспликации, расходящаяся с посчитанной больше чем на 3%, даёт issue `area_mismatch`.
- [ ] Реализация:
  - **assemble.** Выпрямить к ортогонали ±2°. Склеить узлы ближе 30 мм. Перевести в целые мм с началом координат в левом верхнем углу. Задать id `w1..`, `o1..`. Проёму задать `offset` от начала стены. Высоты по умолчанию: двери 2100, окна 1500 и подоконник 800 (как в `builder.py`). `Meta.source="upload"`.
  - **rooms.** Взять `detect_rooms` и сопоставить каждой комнате текст подписи внутри полигона по словарю в `rooms.py`. Мокрые типы определить через существующее правило модели.
  - **confidence.** Взять минимум из четырёх величин по SPEC 6.5:
    - доля стен с `confidence > 0,8`;
    - `scale.confidence`;
    - `1 - |площадь - экспликация| / экспликация` (без экспликации 1);
    - 0, если `validate` дал ошибки, иначе 1.
- [ ] Тесты, затем коммит.

### Задача 6: подключение к загрузке плана

**Файлы:**
- Создать: `app/services/recognition.py`
- Изменить: `app/routers/plan.py` (`commit_upload`), `app/core/config.py` (пороги), `app/workers/worker.py` (докстринг)
- Тест: `tests/test_recognition_flow.py`

**Интерфейсы:**
- Использует `recognize_pdf` и `is_vector`.
- Создаёт `enqueue(db, job: RecognitionJob) -> None` и `run(job_id: str) -> None`. Инлайн-режим в тестах работает как `generation_inline`.
- Порог 0,85 задаётся в `config.recog_client_threshold`, порог 0,6 в `config.recog_operator_threshold`.

- [ ] Тесты (в `tests/test_recognition_flow.py`):
  - `test_vector_pdf_auto`: загрузка synth_pdf даёт `job.engine == "vector"`, `status == "done"` и проект в `plan_review`. У квартиры `author == "recognition"`, версия 1.
  - `test_mid_confidence`: подменённый `recognize_pdf` с confidence 0,7 даёт клиенту `plan_review`, а задаче `status == "needs_operator"` (пилот). Issues видны в `GET /projects/{id}/plan`.
  - `test_no_scale_goes_to_operator`: при `scale_unknown` проект остаётся в `plan_recognizing`, задача `needs_operator`.
  - `test_raster_unchanged`: PNG ведёт себя как сейчас (`engine == "none"`, `needs_operator`).
  - `test_uses_chosen_page`: двухстраничный PDF, план на второй странице.
  - `test_user_edit_wins`: квартира появилась раньше результата, значит результат отброшен, issue `superseded`.
  - `test_foreign_project_404`: к эндпоинтам, которые трогаем, применяется проверка владельца.
- [ ] Реализация:
  - `commit_upload`:
    - PDF и `is_vector` дают `status="queued"`, `engine="vector"` и `enqueue`;
    - иначе как сейчас.
  - `run`:
    - пишет `duration_ms`;
    - квартиру создаёт через `_new_apartment(..., author="recognition", job_id=job.id)`;
    - маршрут по порогам;
    - событие `plan_recognized` с `{confidence, engine}`, без ПДн.
- [ ] `make gen`, если меняется схема ответа, затем тесты и коммит.

### Задача 7: тестовый набор и make recog-eval

**Файлы:**
- Создать: `apps/api/scripts/recog_eval.py`, `apps/api/app/recognition/metrics.py`, `apps/api/tests/recognition/dataset/<id>/{source.pdf,expected.json,meta.yaml}`, `apps/api/tests/recognition/test_metrics.py`
- Изменить: `Makefile` (цель `recog-eval`), `.github/workflows/*` (шаг recog-eval в job api)

**Интерфейсы:**
- Создаёт `metrics.py`:
  - `wall_iou(a: ApartmentModel, b: ApartmentModel, cell: int = 20) -> float`: растеризация полигонов стен на сетке 20 мм;
  - `match_openings(a, b, tol: int = 300) -> tuple[float, float]`: точность и полнота по типу и центру;
  - `area_error(a, b) -> float`;
  - `scale_error(found: float, true: float) -> float`.
- Создаёт `recog_eval.py`. Прогоняет каждый каталог набора и печатает таблицу по подмножествам `synthetic` и `vector`. Дописывает строку в `apps/api/eval/history.jsonl`. Выходит с кодом 1, если любая метрика упала больше чем на 1 п.п. относительно последней строки истории.

- [ ] Тесты `test_metrics.py`:
  - IoU модели с самой собой равен 1;
  - сдвиг одной стены на 500 мм снижает IoU;
  - точность и полнота на подменённых проёмах считаются верно.
- [ ] Набор:
  - **synthetic.** 3 фикстуры. `source.pdf` строит `synth_pdf`, `expected.json` это сама модель. Плюс один вариант с rotation 270.
  - **vector.** Обмеры Влада, `meta.yaml` с `source: vector`:
    - у обмера 1 страница 3;
    - у обмера 2 страница 3;
    - у обмера 3 страница 3.

    Каждый обезличить скриптом с `--blank` на штамп и проверить глазами весь PDF. `expected.json` собрать через `builder.build` по размерам с листа, сверяя размерные цепочки.
- [ ] Прогнать `make recog-eval`. Первая строка истории это базовая линия. Записать числа в PROGRESS.
- [ ] Коммит.

### Задача 8: доводка до целей на наборе vector

**Файлы:** `app/recognition/*` по результатам eval.

- [ ] Разобрать ошибки на каждом плане набора vector и исправить пайплайн. Каждый новый тип ошибки сначала даёт тест в `tests/recognition/`, потом фикс (скилл).
- [ ] Цель: IoU ≥ 0,9, двери и окна ≥ 0,9, площадь ≤ 2% на подмножестве vector. Если цель не достигается, записать причины в PROGRESS и D-062.
- [ ] `make recog-eval` без регресса, затем коммит.
