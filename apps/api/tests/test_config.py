import pytest
from pydantic import ValidationError

from app.core.config import DEV_JWT_SECRET, Settings


@pytest.mark.parametrize("env", ["production", "demo", "staging"])
def test_default_jwt_secret_does_not_start_outside_dev(env: str) -> None:
    with pytest.raises(ValidationError, match="JWT_SECRET"):
        Settings(_env_file=None, env=env, jwt_secret=DEV_JWT_SECRET)
    assert Settings(_env_file=None, env=env, jwt_secret="x" * 40).env == env


def test_default_jwt_secret_is_fine_in_dev() -> None:
    assert Settings(_env_file=None, env="dev", jwt_secret=DEV_JWT_SECRET).env == "dev"
