# apps/web: инструкции для фронтендера и его агента

Общие правила проекта в корневом `AGENTS.md`. Что за продукт и зачем: `docs/SPEC.md`.

## Твоя задача

Сделать продукт красивым: лендинг, визуальный стиль, компоненты, анимации, адаптив. Весь путь клиента и админка уже работают на простых shadcn-компонентах без дизайна. Ты меняешь вид, а не поведение.

## Стек

- Next.js 15 (App Router), React 19, TypeScript.
- Tailwind 4: тема (цвета, радиусы, шрифты) задаётся в `app/globals.css` в блоке `@theme`. Файла `tailwind.config.ts` нет.
- shadcn/ui на Base UI (`components.json`, стиль base-nova). Кнопка-ссылка делается так: `<Button render={<Link href="..." />}>`, а не через `asChild`.
- TanStack Query для данных, zustand в редакторе плана, иконки lucide-react, тосты sonner.

## Запуск

```bash
make install
make up            # всё в docker: http://localhost:3000
# или: make dev-api в одном терминале, make dev-web в другом (горячая перезагрузка фронта)
```

Пройти путь целиком: зарегистрируйтесь с любым email вида `имя@example.com`, выберите «Найти мой ЖК» → «Двухкомнатная». Анкету можно пройти быстро: обязательных вопросов шесть.

Админка: зарегистрируйте локально `operator@example.com` (пароль любой). Этот email в dev получает роль инженера, в шапке появится ссылка «Админка».

## Экраны

| Роут                                                                                                   | Экран                                                 |
| ------------------------------------------------------------------------------------------------------ | ----------------------------------------------------- |
| `/`                                                                                                    | лендинг, `app/(marketing)/page.tsx`                   |
| `/auth/register`, `/auth/login`                                                                        | регистрация, вход                                     |
| `/app`                                                                                                 | мои проекты                                           |
| `/app/new`                                                                                             | новый проект                                          |
| `/app/p/[id]/plan`, `.../plan/upload`, `.../plan/templates`, `.../plan/no-plan`, `.../plan/processing` | способ добавить план                                  |
| `/app/p/[id]/plan/review`                                                                              | редактор плана                                        |
| `/app/p/[id]/brief?b=<блок>`                                                                           | анкета, один блок на экран                            |
| `/app/p/[id]/tz`                                                                                       | несовпадения с квартирой и ТЗ                         |
| `/app/p/[id]/concepts`                                                                                 | три концепции                                         |
| `/app/p/[id]/finish`                                                                                   | итог и «Создать проект»                               |
| `/app/p/[id]/order`                                                                                    | экран ожидания                                        |
| `/admin/plans`, `/admin/templates`, `/admin/orders`, `/admin/measurers`                                | админка (внутренний инструмент, достаточно аккуратно) |

## Можно

- `components/ui/**`: перекрашивать, заменять, добавлять компоненты.
- `components/*.tsx` (шапка, прогресс по шагам, состояния экранов).
- `features/*/components/**`: вёрстка компонентов шагов (карточки концепций, вопросы анкеты, карточки несовпадений). Пропсы и вызовы хуков сохраняй.
- `app/**/page.tsx`, `app/**/layout.tsx`: разметка и стили страниц.
- `app/(marketing)/**`: лендинг целиком твой.
- `app/globals.css`, шрифты (`next/font` в `app/layout.tsx`), иконки, картинки в `public/`.
- Тема линий и заливок редактора плана: `features/editor/theme.ts`.
- Картинки:
  - вариантов анкеты: файл в `public/brief/...`, путь в поле `image` у варианта в `packages/brief/brief.yaml` (у стилей в списке `styles` тоже есть `image`);
  - концепций: файлы в `public/concepts/<slug>/...`, пути в поле `images` у концепции в `packages/concepts/concepts.yaml` (`moodboard`, `kitchen_living`, `bedroom`, `bathroom`).
  - После правки `brief.yaml` запусти `make gen` (пересоберёт `brief.json`, CI это проверяет). Концепции подхватятся при перезапуске API. Больше ничего в этих файлах не трогай.

## Нельзя

- `features/*/model/**`: состояние, хуки, переходы между шагами.
- `features/*/logic.ts`, `features/editor/geometry/**`: логика анкеты и геометрия, их сверяют тесты с бэкендом.
- `lib/api/**`: сгенерированный клиент, руками не правится.
- Тексты вопросов, варианты и условия показа в `brief.yaml`, порядок шагов.
- Атрибуты `data-*`, `role`, `aria-*` и тексты кнопок, на которые опираются e2e-тесты (`e2e/*.spec.ts`). Если меняешь текст кнопки, поправь тест в том же PR.

## Нужны новые данные или поведение

Заведи issue с меткой `frontend-needs`: экран, что нужно, зачем. Не дописывай запросы к API сам.

## Состояния экранов

У каждого экрана есть загрузка, пусто, ошибка, успех (`components/screen-states.tsx`).

- На `/app` состояние включается параметром `?state=loading|empty|error|success` (только в dev).
- На остальных экранах: загрузка видна при throttling в DevTools, ошибка при остановленном API (`docker compose -f infra/docker-compose.yml stop api`).

## Тексты

Коротко, на «вы», без канцелярита. Скиллы `gaudi-ru-copy` и `humanizer-ru`.

## Скиллы для агента

`gaudi-frontend-handoff` (эти границы), `emil-design-eng`, `design-taste-frontend`, `impeccable`, `ui-ux-pro-max`, `web-design-guidelines`, `design:accessibility-review`. Для GSAP: `gsap-core`, `gsap-react`, `gsap-performance`.

## Проверка перед PR

```bash
pnpm check     # линт, типы, юнит-тесты, prettier
pnpm e2e       # весь путь клиента и админка, компьютер и телефон
```

В описании PR скриншоты изменённых экранов на 375 px и 1440 px. Ветка `feat/...` от `main`, PR в `main`.
