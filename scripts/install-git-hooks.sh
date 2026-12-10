#!/usr/bin/env bash
# Ставит git pre-commit с ПДн-проверкой. Запустить один раз после клонирования.
set -euo pipefail
root=$(git rev-parse --show-toplevel)
printf '#!/usr/bin/env bash\nexec "%s/scripts/hooks/check-pii.sh"\n' "$root" > "$root/.git/hooks/pre-commit"
chmod +x "$root/.git/hooks/pre-commit"
echo "pre-commit установлен"
