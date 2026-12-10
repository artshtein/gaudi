from pathlib import Path

import pytest

from tests.conftest import IS_PG


@pytest.mark.skipif(not IS_PG, reason="сверка миграций с моделями только на Postgres")
def test_models_match_migrations():
    from alembic.config import Config

    from alembic import command

    root = Path(__file__).parents[1]
    cfg = Config(str(root / "alembic.ini"))
    cfg.set_main_option("script_location", str(root / "alembic"))
    command.check(cfg)  # падает, если модели разошлись с миграциями
