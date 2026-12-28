# Правила генератора: чек-лист для проверки

Файл собирается из `packages/rules/*.yaml` командой `make gen`, руками не правится.
Отметьте в последней колонке «да» или напишите своё значение и почему. Строки с источником
«нужно подтверждение Влада» генератор использует как временные.

## Электрика и свет

| Правило | Значение | Пояснение | Источник | Согласен / поправка |
|---|---|---|---|---|
| `electric.socket.default_h` | 300 мм |  | [ссылка](https://t-j.ru/guide/socket/) | |
| `electric.socket.desk_h` | 900 мм |  | [ссылка](https://t-j.ru/guide/socket/) | |
| `electric.socket.bedside_h` | 650 мм | 650-700, или 300 у тумбы | [ссылка](https://t-j.ru/guide/socket/) | |
| `electric.socket.kitchen_counter_h` | 1050 мм | 1000-1050 от пола при столешнице 900 | [ссылка](https://t-j.ru/guide/socket/) | |
| `electric.socket.builtin_appliance_h` | 300 мм | 100-300, в соседнем модуле, не за прибором | [ссылка](https://t-j.ru/kukhonnaia-matematika/) | |
| `electric.socket.hood_above_counter` | 1100 мм | над столешницей | [ссылка](https://t-j.ru/kukhonnaia-matematika/) | |
| `electric.socket.tv_wall_h` | 1100 мм | за настенным ТВ, 1000-1200 | нужно подтверждение Влада | |
| `electric.socket.from_corner_min` | 100 мм | от угла, наличника, откоса | [ссылка](https://t-j.ru/guide/socket/) | |
| `electric.socket.from_water_min` | 600 мм | от ванны, душа, смесителя; СП 256.1325800.2016 по iEK | [ссылка](https://t-j.ru/guide/socket/) | |
| `electric.socket.from_sink_kitchen_min` | 300 мм |  | [ссылка](https://t-j.ru/kukhonnaia-matematika/) | |
| `electric.socket.above_furniture_min` | 50 мм | от верха мебели до центра блока; ниже точка считается закрытой | нужно подтверждение Влада | |
| `electric.socket.washer_h` | 1100 мм | над стиральной машиной, не за ней | нужно подтверждение Влада | |
| `electric.socket.hair_dryer_h` | 1100 мм | у зеркала, вне 600 мм от воды | нужно подтверждение Влада | |
| `electric.socket.mirror_out_h` | 1600 мм | вывод под зеркало с подсветкой | docs/EXAMPLES.md (Пример A л.18, Пример C л.14) | |
| `electric.socket.ac_h` | 2200 мм | вывод внутреннего блока кондиционера | docs/EXAMPLES.md (Пример A л.18, Пример C л.14) | |
| `electric.socket.router_h` | 2300 мм | Wi-Fi роутер | docs/EXAMPLES.md (Пример A л.18, Пример C л.14) | |
| `electric.socket.vacuum_h` | 300 мм | база робота-пылесоса | docs/EXAMPLES.md (Пример A л.18, Пример C л.14) | |
| `electric.socket.hood_h` | 2200 мм | вывод под вытяжку | docs/EXAMPLES.md (Пример A л.18, Пример C л.14) | |
| `electric.socket.from_gas_pipe_min` | 500 мм | другой гид Т-Ж даёт 400; берём больше | [ссылка](https://t-j.ru/kukhonnaia-matematika/) | |
| `electric.count.room_per_perimeter_m` | 3 м | не меньше одной розетки на 3 м периметра | [ссылка](https://t-j.ru/guide/socket/) | |
| `electric.count.corridor_per_area_m2` | 10 м² |  | [ссылка](https://t-j.ru/guide/socket/) | |
| `electric.count.kitchen_counter_min` | 4 шт | сдвоенная на кухне считается за две | [ссылка](https://t-j.ru/guide/socket/) | |
| `electric.count.per_window` | 2 шт |  | [ссылка](https://skillbox.ru/media/design/sdelat-i-pozhalet-realnye-oshibki-v-dizayne-interera/) | |
| `electric.count.tv_power` | 2 шт | плюс ТВ и LAN | [ссылка](https://t-j.ru/guide/socket/) | |
| `electric.count.bedside_each_side` | 2 шт |  | [ссылка](https://t-j.ru/design-checklist/) | |
| `electric.count.desk_power` | 3 шт | плюс LAN | нужно подтверждение Влада | |
| `electric.switch.h` | 900 мм |  | [ссылка](https://realty.rbc.ru/news/641036e59a794772d22de18f) | |
| `electric.switch.from_casing_min` | 100 мм |  | [ссылка](https://t-j.ru/guide/socket/) | |
| `electric.switch.max_keys` | 2 шт | трёхклавишных нет | [ссылка](https://t-j.ru/design-checklist/) | |
| `electric.switch.from_water_min` | 600 мм |  | [ссылка](https://realty.rbc.ru/news/641036e59a794772d22de18f) | |
| `electric.switch.bed_h` | 700 мм | у кровати, над тумбой | нужно подтверждение Влада | |
| `electric.switch.casing_w` | 70 мм | ширина наличника, выключатель ставится за ним | нужно подтверждение Влада | |
| `electric.switch.pass_corridor_min_len` | 4000 мм | длиннее этого коридор получает проходные | нужно подтверждение Влада | |
| `electric.safety.rcd_wet_ma` | 30 мА | ванная, санузел, кухня, стиральная машина | [ссылка](https://t-j.ru/guide/socket/) | |
| `electric.safety.ip_wet` | IP44 |  | [ссылка](https://t-j.ru/guide/socket/) | |
| `electric.light.cct_rest_k` | 2700 K | спальня, гостиная 2700-3000 | [ссылка](https://t-j.ru/design-checklist/) | |
| `electric.light.cct_kitchen_bath_k` | 3500 K | 3000-4000 | [ссылка](https://t-j.ru/design-checklist/) | |
| `electric.light.cct_work_k` | 4000 K |  | [ссылка](https://t-j.ru/design-checklist/) | |
| `electric.light.min_scenarios_per_room` | 2 шт |  | [ссылка](https://skillbox.ru/media/design/sdelat-i-pozhalet-realnye-oshibki-v-dizayne-interera/) | |
| `electric.light.pendant_above_counter_min` | 750 мм |  | [ссылка](https://t-j.ru/kukhonnaia-matematika/) | |
| `electric.light.spot_step` | 1500 мм | шаг сетки точечных; уже шага помещение получает один ряд | нужно подтверждение Влада | |
| `electric.light.spot_from_wall` | 500 мм | 450-600 в узкой кухне | [ссылка](https://t-j.ru/kukhonnaia-matematika/) | |
| `electric.light.bra_h` | 1600 мм | бра у кровати | docs/EXAMPLES.md (Пример A л.18, Пример C л.14) | |
| `electric.light.counter_strip_h` | 2500 мм | кухонная подсветка под верхними шкафами | docs/EXAMPLES.md (Пример A л.18, Пример C л.14) | |
| `electric.light.lux_living` | 150 лк | сверить с редакцией 2016 | СП 52.13330.2011, прил. К, п. 79 | |
| `electric.light.lux_kitchen` | 150 лк |  | СП 52.13330.2011, прил. К, п. 80 | |
| `electric.light.lux_corridor_bath` | 50 лк |  | СП 52.13330.2011, прил. К, п. 81 | |

## Расстановка и эргономика

| Правило | Значение | Пояснение | Источник | Согласен / поправка |
|---|---|---|---|---|
| `placement.passage.door_margin` | 50 мм | запас у откосов двери под наличник и выключатель | нужно подтверждение Влада | |
| `placement.passage.min` | 600 мм |  | [ссылка](https://t-j.ru/design-checklist/) | |
| `placement.passage.target` | 800 мм | комфортно 700-900 | [ссылка](https://t-j.ru/design-checklist/) | |
| `placement.passage.elderly` | 1000 мм |  | [ссылка](https://fb.ru/article/259037/planirovka-spalni-obustraivaem-komnatu-dlya-sna-pravilno) | |
| `placement.passage.wet_max` | 600 мм | в санузле и кладовой проход не шире этого даже для пожилых: типовой санузел 1350-1700 в глубину иначе пуст | нужно подтверждение Влада | |
| `placement.bed.side_clear` | 600 мм | двуспальная с двух сторон, односпальная с одной | [ссылка](https://fb.ru/article/259037/planirovka-spalni-obustraivaem-komnatu-dlya-sna-pravilno) | |
| `placement.bed.foot_clear` | 700 мм |  | [ссылка](https://t-j.ru/vopros-dizaineru-kak-raspolozhit-vse/) | |
| `placement.wardrobe.depth` | 600 мм |  | [ссылка](https://t-j.ru/vopros-dizaineru-kak-raspolozhit-vse/) | |
| `placement.wardrobe.depth_narrow` | 450 мм |  | [ссылка](https://t-j.ru/vopros-dizaineru-kak-raspolozhit-vse/) | |
| `placement.wardrobe.front_clear_hinged` | 700 мм |  | [ссылка](https://fb.ru/article/259037/planirovka-spalni-obustraivaem-komnatu-dlya-sna-pravilno) | |
| `placement.wardrobe.front_clear_sliding` | 600 мм |  | нужно подтверждение Влада | |
| `placement.kitchen.counter_h` | 900 мм | 850-900 | [ссылка](https://www.cian.ru/stati-gramotnaja-ergonomika-kuhni-za-8-shagov-343227/) | |
| `placement.kitchen.tier_gap` | 600 мм | 450-600, меньше 450 нельзя | [ссылка](https://t-j.ru/kukhonnaia-matematika/) | |
| `placement.kitchen.sink_hob_min` | 400 мм | комфортно ~800 | [ссылка](https://t-j.ru/kukhonnaia-matematika/) | |
| `placement.kitchen.sink_fridge_min` | 400 мм |  | [ссылка](https://t-j.ru/kukhonnaia-matematika/) | |
| `placement.kitchen.triangle_side_min` | 900 мм |  | [ссылка](https://t-j.ru/kukhonnaia-matematika/) | |
| `placement.kitchen.triangle_side_max` | 1500 мм |  | [ссылка](https://t-j.ru/kukhonnaia-matematika/) | |
| `placement.kitchen.aisle_one_cook` | 1060 мм |  | [ссылка](https://www.cian.ru/stati-gramotnaja-ergonomika-kuhni-za-8-shagov-343227/) | |
| `placement.kitchen.island_clear` | 1000 мм | 1000-1500 | [ссылка](https://t-j.ru/kukhonnaia-matematika/) | |
| `placement.kitchen.counter_d` | 600 мм | глубина нижних модулей и столешницы | нужно подтверждение Влада | |
| `placement.kitchen.hob_edge_min` | 300 мм | плита не в углу и не у торца: столешница с каждой стороны | нужно подтверждение Влада | |
| `placement.kitchen.run_max` | 3600 мм | длина одного ряда гарнитура | нужно подтверждение Влада | |
| `placement.kitchen.module_step` | 50 мм | модули 150-900 | нужно подтверждение Влада | |
| `placement.desk.chair_clear` | 700 мм | стул и место встать | нужно подтверждение Влада | |
| `placement.sofa.front_clear` | 800 мм | как комфортный проход | [ссылка](https://t-j.ru/design-checklist/) | |
| `placement.sofa.bed_front_clear` | 1100 мм | разложенный диван-кровать | нужно подтверждение Влада | |
| `placement.hallway.front_clear` | 600 мм | перед шкафом-купе в прихожей | нужно подтверждение Влада | |
| `placement.dining.per_person_w` | 600 мм |  | нужно подтверждение Влада | |
| `placement.dining.chair_clear` | 750 мм | от края стола до стены, 750-900 | нужно подтверждение Влада | |
| `placement.bathroom.front_of_toilet` | 600 мм |  | нужно подтверждение Влада | |
| `placement.bathroom.front_of_sink` | 600 мм |  | нужно подтверждение Влада | |
| `placement.bathroom.front_of_bath` | 700 мм |  | нужно подтверждение Влада | |
| `placement.bathroom.toilet_axis_from_wall` | 400 мм | 350-400 | нужно подтверждение Влада | |
| `placement.riser.sink_max` | 3000 мм | GENERATOR §11 вопрос 1; уклон канализации | нужно подтверждение Влада | |
| `placement.riser.toilet_max` | 1000 мм | без насоса | нужно подтверждение Влада | |
| `placement.riser.washer_max` | 3000 мм |  | нужно подтверждение Влада | |
| `placement.riser.dishwasher_max` | 2000 мм |  | нужно подтверждение Влада | |
| `placement.window.front_clear` | 500 мм | полоса перед окном, куда не ставим мебель выше furniture_max_h | нужно подтверждение Влада | |
| `placement.window.furniture_max_h` | 900 мм | мебель не мешает открыванию окна | [ссылка](https://t-j.ru/design-checklist/) | |
| `placement.solver.variants` | 8 шт |  | docs/GENERATOR.md 3.1 | |
| `placement.solver.room_time_limit_s` | 5 с | условные секунды решателя (deterministic time), не часы: результат не зависит от скорости машины | docs/GENERATOR.md 3.1 | |
| `placement.solver.room_wall_guard_s` | 60 с | страховка по часам для зависшей машины; обычно комната считается не дольше 5-8 с | docs/DECISIONS.md D-110 | |
| `placement.weights.required` | 1000 балл | обязательный предмет выпадает только если не помещается | docs/plans/2026-12-11-generator-g2.md | |
| `placement.weights.required_core` | 5000 балл | спальные места, гарнитур, унитаз, раковина, ванна или душ: важнее любой суммы остального в комнате | docs/plans/2026-12-11-generator-g2.md | |
| `placement.weights.required_work` | 700 балл | рабочее место уступает шкафу, если оба не помещаются | docs/plans/2026-12-11-generator-g2.md | |
| `placement.weights.optional` | 50 балл |  | docs/plans/2026-12-11-generator-g2.md | |
| `placement.weights.alt_rank` | 10 балл | вес подбирается по оценкам Влада | docs/GENERATOR.md 6.2 | |
| `placement.weights.compact_step` | -100 балл | за каждый шаг размера меньше обычного: дороже любого удобства, но дешевле, чем потерять предмет | нужно подтверждение Влада | |
| `placement.weights.compact_step_optional` | -15 балл | то же для необязательного предмета (сам он весит optional) | нужно подтверждение Влада | |
| `placement.weights.bed_window_wall` | -40 балл | изголовье у окна | docs/GENERATOR.md 6.2 | |
| `placement.weights.bed_door_wall` | -20 балл | изголовье на стене с дверью: кровать не видит дверь | docs/GENERATOR.md 6.2 | |
| `placement.weights.bed_center_per_100mm` | -1 балл | вес подбирается по оценкам Влада | docs/GENERATOR.md 6.2 | |
| `placement.weights.tv_facing_sofa` | 30 балл | вес подбирается по оценкам Влада | docs/GENERATOR.md 6.2 | |
| `placement.weights.tv_facing_window` | -20 балл | вес подбирается по оценкам Влада | docs/GENERATOR.md 6.2 | |
| `placement.weights.sofa_window_wall` | -10 балл | вес подбирается по оценкам Влада | docs/GENERATOR.md 6.2 | |
| `placement.weights.desk_light_left` | 25 балл | окно слева от сидящего | docs/GENERATOR.md 6.2 | |
| `placement.weights.desk_facing_window` | 15 балл | вес подбирается по оценкам Влада | docs/GENERATOR.md 6.2 | |
| `placement.weights.desk_from_window_per_100mm` | -1 балл | вес подбирается по оценкам Влада | docs/GENERATOR.md 6.2 | |
| `placement.weights.wardrobe_corner` | 10 балл | вес подбирается по оценкам Влада | docs/GENERATOR.md 6.2 | |
| `placement.weights.dining_window_wall` | 5 балл | вес подбирается по оценкам Влада | docs/GENERATOR.md 6.2 | |
| `placement.weights.sewer_per_100mm` | -1 балл | вес подбирается по оценкам Влада | docs/GENERATOR.md 6.2 | |
| `placement.weights.kitchen_score` | 1 балл | множитель оценки варианта кухни | docs/GENERATOR.md 6.2 | |

## Типоразмеры мебели

| Правило | Значение | Пояснение | Источник | Согласен / поправка |
|---|---|---|---|---|
| `needs.furniture.bed_double` | 1600 × 2000 × 550 мм | спальное место 160×200 плюс изголовье; высота по матрасу: окно закрывает только изголовье, это мягкое правило | нужно подтверждение Влада | |
| `needs.furniture.bed_single` | 900 × 2000 × 550 мм | высота по матрасу | нужно подтверждение Влада | |
| `needs.furniture.bedside` | 450 × 400 × 550 мм |  | нужно подтверждение Влада | |
| `needs.furniture.wardrobe` | 1800 × 600 × 2400 мм | глубина 600 | [ссылка](https://t-j.ru/vopros-dizaineru-kak-raspolozhit-vse/) | |
| `needs.furniture.sofa_3` | 2200 × 950 × 850 мм |  | нужно подтверждение Влада | |
| `needs.furniture.sofa_2` | 1700 × 900 × 850 мм |  | нужно подтверждение Влада | |
| `needs.furniture.dining_4` | 1200 × 800 × 750 мм |  | нужно подтверждение Влада | |
| `needs.furniture.desk` | 1200 × 600 × 750 мм |  | нужно подтверждение Влада | |
| `needs.furniture.tv_unit` | 1800 × 400 × 500 мм |  | нужно подтверждение Влада | |
| `needs.furniture.kids_bed` | 900 × 1900 × 550 мм | высота по матрасу | нужно подтверждение Влада | |
| `needs.furniture.washer` | 600 × 600 × 850 мм |  | нужно подтверждение Влада | |
| `needs.furniture.fridge` | 600 × 650 × 2000 мм |  | нужно подтверждение Влада | |
| `needs.furniture.hallway_wardrobe` | 1200 × 450 × 2400 мм | узкий шкаф 450 | [ссылка](https://t-j.ru/vopros-dizaineru-kak-raspolozhit-vse/) | |
| `needs.furniture.bunk_bed` | 900 × 2000 × 1700 мм |  | нужно подтверждение Влада | |
| `needs.furniture.cot` | 650 × 1250 × 900 мм | до 3 лет | нужно подтверждение Влада | |
| `needs.furniture.dining_2` | 800 × 600 × 750 мм |  | нужно подтверждение Влада | |
| `needs.furniture.dining_6` | 1600 × 900 × 750 мм |  | нужно подтверждение Влада | |
| `needs.furniture.kids_desk` | 1000 × 600 × 750 мм |  | нужно подтверждение Влада | |
| `needs.furniture.hallway_bench` | 800 × 350 × 450 мм |  | нужно подтверждение Влада | |
| `needs.furniture.bath` | 1700 × 700 × 600 мм |  | нужно подтверждение Влада | |
| `needs.furniture.shower` | 900 × 900 × 2000 мм | поддон со стеклом | нужно подтверждение Влада | |
| `needs.furniture.shower_small` | 700 × 700 × 2000 мм | минимальный поддон, для тесных санузлов | нужно подтверждение Влада | |
| `needs.furniture.toilet_wall_hung` | 400 × 550 × 400 мм |  | нужно подтверждение Влада | |
| `needs.furniture.toilet_floor` | 380 × 650 × 800 мм |  | нужно подтверждение Влада | |
| `needs.furniture.bath_sink` | 600 × 500 × 850 мм | тумба с раковиной | нужно подтверждение Влада | |
| `needs.furniture.bath_sink_small` | 450 × 350 × 850 мм | мини-раковина для тесного санузла | нужно подтверждение Влада | |
| `needs.furniture.rack` | 1000 × 400 × 2000 мм | стеллаж в кладовой | нужно подтверждение Влада | |
| `needs.compact.sofa` | [1700, 900] × [1500, 900] мм | диван и диван-кровать | нужно подтверждение Влада | |
| `needs.compact.desk` | [1000, 600] × [800, 500] мм | рабочий и детский стол | нужно подтверждение Влада | |
| `needs.compact.wardrobe` | 1200 × 900 мм | ширина шкафа в комнате и прихожей | нужно подтверждение Влада | |
| `needs.wardrobe_width.few` | 1200 мм |  | нужно подтверждение Влада | |
| `needs.wardrobe_width.medium` | 1800 мм |  | нужно подтверждение Влада | |
| `needs.wardrobe_width.many` | 2400 мм |  | нужно подтверждение Влада | |
| `needs.hallway_width.small` | 800 мм |  | нужно подтверждение Влада | |
| `needs.hallway_width.medium` | 1200 мм |  | нужно подтверждение Влада | |
| `needs.hallway_width.large` | 1800 мм |  | нужно подтверждение Влада | |
| `needs.kids.desk_from_age` | 6 лет | школьный стол | нужно подтверждение Влада | |
| `needs.kids.cot_until_age` | 3 лет |  | нужно подтверждение Влада | |
| `needs.kids.play_zone` | 1200 мм | свободный квадрат для игр | нужно подтверждение Влада | |
| `needs.kids.room_per_kid_m2` | 8 м² | меньше на ребёнка тесно | нужно подтверждение Влада | |
| `needs.sport.mat` | 1800 × 800 мм | коврик и место вокруг | нужно подтверждение Влада | |
| `needs.dining.seats_2` | 2 чел | до двух мест стол dining_2 | нужно подтверждение Влада | |
| `needs.dining.seats_4` | 4 чел | до четырёх мест dining_4, больше dining_6 | нужно подтверждение Влада | |
| `needs.zoning.kitchen_living_min_m2` | 12 м² | в кухню от 12 м² помещается диван | нужно подтверждение Влада | |
| `needs.zoning.weights.kids` | 100 балл |  | docs/DECISIONS.md D-020 | |
| `needs.zoning.weights.sleep_parents` | 90 балл |  | docs/DECISIONS.md D-020 | |
| `needs.zoning.weights.sleep_elderly` | 85 балл |  | docs/DECISIONS.md D-020 | |
| `needs.zoning.weights.living` | 60 балл |  | docs/DECISIONS.md D-020 | |
| `needs.zoning.weights.work` | 30 балл |  | docs/DECISIONS.md D-020 | |
| `needs.zoning.weights.guest` | 20 балл |  | docs/DECISIONS.md D-020 | |
| `needs.zoning.close_ratio` | 0.9 доля | если второй вариант не хуже 90% лучшего, выбирает DeepSeek | docs/plans/2026-12-11-generator-g2.md | |
| `needs.zoning.retry_options` | 3 шт | сколько вариантов зонирования пробовать, если обязательная мебель не помещается | docs/DECISIONS.md D-037 | |
| `needs.kitchen_modules.sink` | 600 мм |  | нужно подтверждение Влада | |
| `needs.kitchen_modules.hob` | 600 мм | induction4, gas; духовка под варочной | нужно подтверждение Влада | |
| `needs.kitchen_modules.hob_small` | 450 мм | induction2 | нужно подтверждение Влада | |
| `needs.kitchen_modules.dw45` | 450 мм |  | нужно подтверждение Влада | |
| `needs.kitchen_modules.dw60` | 600 мм |  | нужно подтверждение Влада | |
| `needs.kitchen_modules.fridge_sbs` | 900 мм | двухдверный | нужно подтверждение Влада | |
| `needs.kitchen_modules.washer` | 600 мм |  | нужно подтверждение Влада | |
| `needs.kitchen_modules.min` | 150 мм |  | docs/GENERATOR.md 3, шаг 4 | |
| `needs.kitchen_modules.max` | 900 мм |  | docs/GENERATOR.md 3, шаг 4 | |

## Сантехника: высоты выводов

| Правило | Значение | Пояснение | Источник | Согласен / поправка |
|---|---|---|---|---|
| `plumbing.outlet.bath_sink.sewer_h` | 550 мм |  | нужно подтверждение Влада | |
| `plumbing.outlet.bath_sink.water_h` | 600 мм |  | нужно подтверждение Влада | |
| `plumbing.outlet.kitchen_sink.sewer_h` | 500 мм |  | нужно подтверждение Влада | |
| `plumbing.outlet.kitchen_sink.water_h` | 550 мм |  | нужно подтверждение Влада | |
| `plumbing.outlet.bath.sewer_h` | 50 мм | сифон ванны у пола | нужно подтверждение Влада | |
| `plumbing.outlet.bath.water_h` | 800 мм | смеситель на 150-200 над бортом | нужно подтверждение Влада | |
| `plumbing.outlet.shower.sewer_h` | 0 мм | трап или сифон поддона в полу | нужно подтверждение Влада | |
| `plumbing.outlet.shower.water_h` | 1100 мм |  | нужно подтверждение Влада | |
| `plumbing.outlet.toilet_wall_hung.sewer_h` | 230 мм | инсталляция | нужно подтверждение Влада | |
| `plumbing.outlet.toilet_wall_hung.water_h` | 1000 мм | подвод к бачку инсталляции | нужно подтверждение Влада | |
| `plumbing.outlet.toilet_floor.sewer_h` | 180 мм |  | нужно подтверждение Влада | |
| `plumbing.outlet.toilet_floor.water_h` | 200 мм |  | нужно подтверждение Влада | |
| `plumbing.outlet.bidet.sewer_h` | 200 мм |  | нужно подтверждение Влада | |
| `plumbing.outlet.bidet.water_h` | 250 мм |  | нужно подтверждение Влада | |
| `plumbing.outlet.washer.sewer_h` | 600 мм |  | нужно подтверждение Влада | |
| `plumbing.outlet.washer.water_h` | 800 мм | кран на холодной воде | нужно подтверждение Влада | |
| `plumbing.outlet.towel_rail.water_h` | 850 мм | водяной полотенцесушитель, ось нижнего подвода | docs/EXAMPLES.md (Пример A л.18) | |
| `plumbing.diameter.toilet` | 110 мм | унитаз и биде с инсталляцией | нужно подтверждение Влада | |
| `plumbing.diameter.other` | 50 мм |  | нужно подтверждение Влада | |
| `plumbing.water_gap` | 150 мм | между выводами холодной и горячей воды | нужно подтверждение Влада | |
| `plumbing.from_sink_max` | 1200 мм | посудомойка и стиральная ближе этого к мойке подключаются под мойкой | нужно подтверждение Влада | |

## Полы, тёплый пол, плинтусы, потолки

| Правило | Значение | Пояснение | Источник | Согласен / поправка |
|---|---|---|---|---|
| `finish.floor.build_up` | 60 мм | стяжка и покрытие от чернового пола | нужно подтверждение Влада | |
| `finish.floor.reserve` | 10 % | запас покрытия на подрезку | нужно подтверждение Влада | |
| `finish.floor.kitchen_work_depth` | 600 мм | плитка перед гарнитуром в кухне-гостиной | нужно подтверждение Влада | |
| `finish.warm.offset` | 50 мм | от стен и мебели на полу | нужно подтверждение Влада | |
| `finish.warm.thermostat_h` | 900 мм | терморегулятор рядом с выключателем | нужно подтверждение Влада | |
| `finish.skirting.h` | 80 мм | МДФ под покраску | нужно подтверждение Влада | |
| `finish.ceiling.stretch_drop` | 50 мм | натяжной ниже бетона | нужно подтверждение Влада | |
| `finish.ceiling.gkl_drop` | 100 мм |  | нужно подтверждение Влада | |
| `finish.ceiling.min_level` | 2400 мм | ниже не опускаем, замечание дизайнеру | нужно подтверждение Влада | |
| `finish.ceiling.curtain_niche` | 150 мм | ширина скрытой ниши для штор | нужно подтверждение Влада | |
| `finish.walls.backsplash_h` | 600 мм | фартук между столешницей и верхними шкафами, 550-650 | docs/research/designer_process.md 5 | |
| `finish.walls.bath_tile_full` | 1 да/нет | плитка в санузле до потолка; 0: до 2000 и краска выше | нужно подтверждение Влада | |
| `finish.walls.accent_rooms` | bedroom × living × kitchen_living типы помещений | акцентная стена за изголовьем или ТВ; в детской и кабинете нет, нужно подтверждение Влада | docs/plans/2026-12-12-generator-g5.md (Review Focus 2) | |
| `finish.walls.bath_tile_h` | 2000 мм | высота плитки, если не до потолка | docs/research/designer_process.md 5 | |
| `finish.walls.waterproof_up` | 200 мм | гидроизоляция пола санузла с заходом на стены, примечание листа 21 | нужно подтверждение Влада | |
| `finish.walls.counter_h` | 900 мм | столешница, если кухни в проекте нет данных | [ссылка](https://t-j.ru/guide/socket/) | |
| `finish.walls.counter_max_h` | 1000 мм | модуль гарнитура ниже стоит под столешницей и даёт фартук над собой | нужно подтверждение Влада | |
| `finish.elevations.scale` | 25 1: | развёртки 1:20-1:30 | docs/EXAMPLES.md | |
| `finish.elevations.min_scale` | 30 1: | мельче не делаем, лишнее дизайнеру | docs/EXAMPLES.md | |
| `finish.elevations.wall_light_near` | 200 мм | настенный светильник ближе к стене считаем на ней и рисуем на развёртке | нужно подтверждение Влада | |
| `finish.elevations.sheets` | 6 шт | листы 23-28 | app/domain/sheets.py | |
