#!/usr/bin/env bash
# Хук Claude Code (PostToolUse Edit|Write): форматирует изменённый файл.
set -euo pipefail
file=$(python3 -c 'import json,sys; d=json.load(sys.stdin); print(d.get("tool_input",{}).get("file_path",""))')
[ -z "$file" ] || [ ! -f "$file" ] && exit 0
root=$(git rev-parse --show-toplevel)
case "$file" in
  "$root"/apps/api/*.py) (cd "$root/apps/api" && uv run --quiet ruff format "$file" >/dev/null 2>&1) || true ;;
  "$root"/apps/web/lib/api/*) ;;
  "$root"/apps/web/*.ts|"$root"/apps/web/*.tsx|"$root"/apps/web/*.css)
    (cd "$root/apps/web" && pnpm exec prettier --write "$file" >/dev/null 2>&1) || true ;;
esac
exit 0
