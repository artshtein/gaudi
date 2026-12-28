"""Команды для команды gAudI.

    uv run python -m app.cli set-role user@example.com operator
    uv run python -m app.cli set-role user@example.com admin
    uv run python -m app.cli clean-raw

Пользователь сначала регистрируется на сайте, потом ему выдаётся роль. clean-raw удаляет
неподтверждённые исходники референсов старше суток, воркер делает это сам раз в час.
"""

import argparse
import sys

from sqlalchemy import select

from app.db.base import get_db
from app.db.models import User
from app.services import cleanup

ROLES = ("client", "operator", "admin")


def set_role(email: str, role: str) -> int:
    db = next(get_db())
    try:
        user = db.scalar(select(User).where(User.email == email.strip().lower()))
        if user is None:
            print("Пользователь не найден: сначала зарегистрируйтесь на сайте", file=sys.stderr)
            return 1
        user.role = role
        db.commit()
        print(f"Готово: роль {role}")
        return 0
    finally:
        db.close()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="app.cli")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sr = sub.add_parser("set-role", help="выдать роль пользователю")
    sr.add_argument("email")
    sr.add_argument("role", choices=ROLES)
    sub.add_parser("clean-raw", help="удалить неподтверждённые исходники референсов")
    args = ap.parse_args(argv)
    if args.cmd == "clean-raw":
        print(f"Удалено файлов: {cleanup.remove_stale_raw()}")
        return 0
    return set_role(args.email, args.role)


if __name__ == "__main__":
    raise SystemExit(main())
