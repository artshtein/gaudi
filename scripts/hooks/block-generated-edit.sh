#!/usr/bin/env bash
# Хук Claude Code (PreToolUse Edit|Write): не даёт править сгенерированный клиент API.
set -uo pipefail
file=$(python3 -c 'import json,sys; d=json.load(sys.stdin); print(d.get("tool_input",{}).get("file_path",""))')
case "$file" in
  */apps/web/lib/api/*)
    echo "apps/web/lib/api сгенерирован. Поменяй API и запусти make gen." >&2
    exit 2 ;;
esac
exit 0
