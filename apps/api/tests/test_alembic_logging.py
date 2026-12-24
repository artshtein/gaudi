import logging

from alembic.config import Config

from alembic import command


def test_migrations_keep_app_loggers(capsys):
    """env.py настраивает логи через fileConfig, а он по умолчанию глушит чужие логгеры:
    в CI на Postgres пропадали предупреждения приложения."""
    log = logging.getLogger("app.created_before_migrations")
    root = logging.getLogger()
    handlers, level = root.handlers[:], root.level
    cfg = Config("alembic.ini")
    cfg.set_main_option("sqlalchemy.url", "postgresql+psycopg://u:p@localhost/x")
    try:
        command.upgrade(cfg, "0001", sql=True)  # офлайн: печатает SQL, база не нужна
    finally:
        root.handlers[:] = handlers
        root.setLevel(level)
    assert "CREATE TABLE" in capsys.readouterr().out
    assert not log.disabled
