#!/bin/sh
# recog_eval --check в Linux amd64, как на раннере CI (D-075 п. 6): macOS и Linux считают
# пограничные дуги по-разному, и проверка на одном Mac пропускала падение CI.
# Ловит разницу ARM и x86, Accelerate и OpenBLAS. Разницу внутри x86 не ловит: на Apple
# Silicon контейнер amd64 идёт без AVX-512, который бывает на раннерах, так что совпадение
# не гарантия зелёного CI, остаётся шум последних знаков.
# Образ закреплён на uv 0.9.30: варианта python3.12-bookworm-slim с uv 0.11 (как в
# Dockerfile API) нет, а lock этой версией читается.
# Нужен запущенный Docker. Рабочая копия монтируется только на чтение.
set -e
root=$(cd "$(dirname "$0")/../../.." && pwd)
docker run --rm --platform linux/amd64 -v "$root":/src:ro -v gaudi-uv-cache:/root/.cache/uv \
  -e UV_PROJECT_ENVIRONMENT=/venv -e UV_LINK_MODE=copy -w /src/apps/api \
  ghcr.io/astral-sh/uv:0.9.30-python3.12-bookworm-slim \
  sh -c 'uv sync --frozen -q && uv run --no-sync python scripts/recog_eval.py --check "$@"' -- "$@"
