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
| `electric.switch.pass_corridor_min_len` | 4000 мм | длиннее этого коридор получает проходные | нужно подтверждение Влада | |
| `electric.safety.rcd_wet_ma` | 30 мА | ванная, санузел, кухня, стиральная машина | [ссылка](https://t-j.ru/guide/socket/) | |
| `electric.safety.ip_wet` | IP44 |  | [ссылка](https://t-j.ru/guide/socket/) | |
| `electric.light.cct_rest_k` | 2700 K | спальня, гостиная 2700-3000 | [ссылка](https://t-j.ru/design-checklist/) | |
| `electric.light.cct_kitchen_bath_k` | 3500 K | 3000-4000 | [ссылка](https://t-j.ru/design-checklist/) | |
| `electric.light.cct_work_k` | 4000 K |  | [ссылка](https://t-j.ru/design-checklist/) | |
| `electric.light.min_scenarios_per_room` | 2 шт |  | [ссылка](https://skillbox.ru/media/design/sdelat-i-pozhalet-realnye-oshibki-v-dizayne-interera/) | |
| `electric.light.pendant_above_counter_min` | 750 мм |  | [ссылка](https://t-j.ru/kukhonnaia-matematika/) | |
| `electric.light.spot_from_wall` | 500 мм | 450-600 в узкой кухне | [ссылка](https://t-j.ru/kukhonnaia-matematika/) | |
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
| `placement.kitchen.module_step` | 50 мм | модули 150-900 | нужно подтверждение Влада | |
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
| `placement.solver.room_time_limit_s` | 5 с |  | docs/GENERATOR.md 3.1 | |

## Типоразмеры мебели

| Правило | Значение | Пояснение | Источник | Согласен / поправка |
|---|---|---|---|---|
| `needs.furniture.bed_double` | 1600 × 2000 × 1000 мм | спальное место 160×200 плюс изголовье | нужно подтверждение Влада | |
| `needs.furniture.bed_single` | 900 × 2000 × 900 мм |  | нужно подтверждение Влада | |
| `needs.furniture.bedside` | 450 × 400 × 550 мм |  | нужно подтверждение Влада | |
| `needs.furniture.wardrobe` | 1800 × 600 × 2400 мм | глубина 600 | [ссылка](https://t-j.ru/vopros-dizaineru-kak-raspolozhit-vse/) | |
| `needs.furniture.sofa_3` | 2200 × 950 × 850 мм |  | нужно подтверждение Влада | |
| `needs.furniture.sofa_2` | 1700 × 900 × 850 мм |  | нужно подтверждение Влада | |
| `needs.furniture.dining_4` | 1200 × 800 × 750 мм |  | нужно подтверждение Влада | |
| `needs.furniture.desk` | 1200 × 600 × 750 мм |  | нужно подтверждение Влада | |
| `needs.furniture.tv_unit` | 1800 × 400 × 500 мм |  | нужно подтверждение Влада | |
| `needs.furniture.kids_bed` | 900 × 1900 × 900 мм |  | нужно подтверждение Влада | |
| `needs.furniture.washer` | 600 × 600 × 850 мм |  | нужно подтверждение Влада | |
| `needs.furniture.fridge` | 600 × 650 × 2000 мм |  | нужно подтверждение Влада | |
| `needs.furniture.hallway_wardrobe` | 1200 × 450 × 2400 мм | узкий шкаф 450 | [ссылка](https://t-j.ru/vopros-dizaineru-kak-raspolozhit-vse/) | |
