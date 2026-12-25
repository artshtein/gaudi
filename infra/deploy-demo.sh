#!/bin/sh
# Выкладка демо-стенда (D-077) с Mac на сервер: исходники коммита REF (по умолчанию main)
# уезжают архивом git, на сервере docker compose собирает и перезапускает стенд.
# Секреты в ~/gaudi-demo/.env на сервере, в архив не попадают (там только отслеживаемые файлы).
#   infra/deploy-demo.sh            # main
#   infra/deploy-demo.sh develop
# Сервер задаёт DEPLOY_HOST (по умолчанию agent из ~/.ssh/config).
set -eu
ref=${1:-main}
host=${DEPLOY_HOST:-agent}
dir=gaudi-demo
cd "$(dirname "$0")/.."
commit=$(git rev-parse --short "$ref")
echo "выкладываю $ref ($commit) на $host"
git archive --format=tar "$ref" | ssh "$host" "set -e; mkdir -p ~/$dir; cd ~/$dir; \
  test -f .env || { echo 'нет ~/$dir/.env'; exit 1; }; \
  rm -rf src.new; mkdir src.new; tar -x -C src.new; echo $commit > src.new/COMMIT; \
  rm -rf src.old; if [ -d src ]; then mv src src.old; fi; mv src.new src"
ssh "$host" "cd ~/$dir/src && docker compose -f infra/docker-compose.demo.yml --env-file ../.env up -d --build --remove-orphans"
ssh "$host" "cd ~/$dir/src && docker compose -f infra/docker-compose.demo.yml --env-file ../.env ps"
