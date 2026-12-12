#!/usr/bin/env bash
# Проверка staged-файлов на персональные данные. Вызывается из git pre-commit и из хука Claude.
# Блокирует: PDF и картинки вне обезличенных фикстур; телефоны РФ и email вне тестов;
# ключи API (sk-... или переменная *_API_KEY со значением) в любом файле.
set -uo pipefail
root=$(git rev-parse --show-toplevel)
cd "$root"
fail=0
while IFS= read -r f; do
  [ -f "$f" ] || continue
  case "$f" in
    *.pdf|*.png|*.jpg|*.jpeg|*.heic|*.dwg)
      case "$f" in
        packages/*/fixtures/anonymized/*|apps/api/tests/recognition/dataset/*|apps/web/public/*) ;;
        docs/examples/*.png) ;;  # обезличенные эталоны, D-060: скрипт и просмотр глазами
        *) echo "ПДн-проверка: бинарный файл вне обезличенных фикстур: $f"; fail=1 ;;
      esac ;;
  esac
  case "$f" in
    *.env|*.env.*|.env*|*/.env|*/.env.*)
      case "$f" in *.env.example) ;; *) echo "Секреты: файл окружения в коммите: $f"; fail=1 ;; esac ;;
  esac
  if grep -IqE '(sk-[A-Za-z0-9]{24,}|(DEEPSEEK|OPENAI|ANTHROPIC)_API_KEY *= *[^ $<{]+)' "$f" 2>/dev/null; then
    echo "Секреты: похоже на ключ API в $f. Ключи живут только в .env"; fail=1
  fi
  case "$f" in
    *.md|*.ts|*.tsx|*.py|*.json|*.yaml|*.yml|*.txt)
      case "$f" in
        */tests/*|*/e2e/*|apps/web/lib/api/*|*/fixtures/*|*.lock|pnpm-lock.yaml) continue ;;
      esac
      if grep -nE '(\+7|8)[ (-]*9[0-9]{2}[ )-]*[0-9]{3}[ -]?[0-9]{2}[ -]?[0-9]{2}' "$f" >/dev/null; then
        echo "ПДн-проверка: похоже на номер телефона в $f"; fail=1
      fi
      if grep -noE '[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}' "$f" \
          | grep -vE '@(example\.(com|org)|users\.noreply\.github\.com|anthropic\.com)' \
          | grep -vE '@(base-ui|tanstack|types|playwright|tailwindcss|eslint|radix-ui)' >/dev/null; then
        echo "ПДн-проверка: email в $f (разрешены только @example.com)"; fail=1
      fi ;;
  esac
done < <(git diff --cached --name-only --diff-filter=ACM)
[ $fail -eq 0 ] || echo "Обезличь данные или положи файл в fixtures/anonymized/."
exit $fail
