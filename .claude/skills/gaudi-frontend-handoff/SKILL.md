---
name: gaudi-frontend-handoff
description: Границы работы фронтендера и его агента в репозитории gAudI: что можно перекрашивать и менять, что трогать нельзя, как запросить новые данные. Вызывать перед любой правкой в apps/web, если задача про внешний вид.
---

# Фронт gAudI: где граница

Полная версия: `apps/web/AGENTS.md`.

Можно: `components/ui/**`, разметка и стили страниц `app/**`, лендинг `app/(marketing)/**`, тема редактора `features/editor/theme.ts`, картинки в `public/` и поле `image` в `brief.yaml` и `concepts.yaml`.

Нельзя: `features/*/model/**`, `lib/api/**`, `features/editor/geometry/**`, тексты и условия анкеты, порядок шагов.

Нужны данные или поведение: issue с меткой `frontend-needs`.

Перед PR: `pnpm check`, `pnpm e2e`, скриншоты 375 px и 1440 px, четыре состояния экрана (загрузка, пусто, ошибка, успех).

