---
name: gaudi-frontend-handoff
description: Границы работы фронтендера и его агента в репозитории gAudI: что можно перекрашивать и менять, что трогать нельзя, как запросить новые данные. Вызывать перед любой правкой в apps/web, если задача про внешний вид.
---

# Фронт gAudI: где граница

Полная версия: `apps/web/AGENTS.md`.

Можно: `components/**`, вёрстка `features/*/components/**` (пропсы и хуки не меняя), разметка и стили страниц `app/**`, лендинг `app/(marketing)/**`, тема в `app/globals.css` (Tailwind 4, `@theme`), тема редактора `features/editor/theme.ts`, картинки в `public/` и поля `image` в `brief.yaml` и `images` в `concepts.yaml`.

Нельзя: `features/*/model/**`, `features/*/logic.ts`, `lib/api/**`, `features/editor/geometry/**`, тексты и условия анкеты, порядок шагов, `data-*`/`role`/`aria-*` и тексты кнопок, на которые опираются e2e (меняешь текст, правь тест в том же PR).

Нужны данные или поведение: issue с меткой `frontend-needs`.

Перед PR: `pnpm check`, `pnpm e2e`, скриншоты 375 px и 1440 px, четыре состояния экрана (загрузка, пусто, ошибка, успех).

