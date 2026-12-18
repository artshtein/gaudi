#!/bin/sh
# recog_eval --check в Linux amd64, как на раннере CI (D-075 п. 6): macOS и Linux считают
# пограничные дуги по-разному, и проверка на одном Mac пропускала падение CI.
# Нужен запущенный Docker. Рабочая копия монтируется только на чтение.
set -e
root=$(cd "$(dirname "$0")/../../.." && pwd)
docker run --rm --platform linux/amd64 -v "$root":/src:ro -v gaudi-uv-cache:/root/.cache/uv \
  -e UV_PROJECT_ENVIRONMENT=/venv -e UV_LINK_MODE=copy -w /src/apps/api \
  ghcr.io/astral-sh/uv:python3.12-bookworm-slim \
  sh -c 'uv sync --frozen -q && uv run --no-sync python scripts/recog_eval.py --check "$@"' -- "$@"
