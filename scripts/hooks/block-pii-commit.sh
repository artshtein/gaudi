#!/usr/bin/env bash
# Хук Claude Code (PreToolUse Bash): перед `git commit` запускает ПДн-проверку.
set -uo pipefail
cmd=$(python3 -c 'import json,sys; d=json.load(sys.stdin); print(d.get("tool_input",{}).get("command",""))')
case "$cmd" in
  *"git commit"*)
    if ! out=$("$(git rev-parse --show-toplevel)/scripts/hooks/check-pii.sh" 2>&1); then
      echo "$out" >&2
      exit 2
    fi ;;
esac
exit 0
