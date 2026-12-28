from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


def _default_packages() -> Path:
    # в репозитории packages/ лежит на 4 уровня выше; в docker-образе путь задаёт PACKAGES_DIR
    parents = Path(__file__).resolve().parents
    return parents[4] / "packages" if len(parents) > 4 else Path("/packages")


# demo: стенд для показа на одной машине без S3 (D-077), не прод с клиентами
LOCAL_STORAGE_ENVS = ("dev", "test", "e2e", "demo")


# окружения разработчика: тут годятся значения по умолчанию, известные всем из репозитория
DEV_ENVS = ("dev", "test", "e2e")
DEV_JWT_SECRET = "dev-secret-change-me-dev-secret-change-me"  # noqa: S105


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    env: str = "dev"
    database_url: str = "postgresql+psycopg://gaudi:gaudi@localhost:5432/gaudi"
    redis_url: str | None = None

    jwt_secret: str = Field(default=DEV_JWT_SECRET, min_length=32)
    access_ttl_seconds: int = 15 * 60
    refresh_ttl_seconds: int = 30 * 24 * 3600
    cookie_secure: bool = False
    cookie_domain: str | None = None

    cors_origins: list[str] = ["http://localhost:3000"]

    # S3: внутренний адрес для API и публичный для ссылок, которые открывает браузер
    s3_endpoint: str | None = None
    s3_public_endpoint: str | None = None
    s3_access_key: str = "gaudi"
    s3_secret_key: str = "gaudi-secret"  # noqa: S105  локальный SeaweedFS
    s3_bucket: str = "gaudi"
    s3_region: str = "ru-central1"
    upload_max_bytes: int = 25 * 1024 * 1024
    # local: файлы проекта на диске API, ссылки подписаны (dev и e2e без S3); в production нельзя
    storage_backend: Literal["s3", "local"] = "s3"
    local_storage_dir: str = str(Path(__file__).resolve().parents[2] / ".storage")  # apps/api

    # packages/ с анкетой, концепциями и демо-шаблонами
    packages_dir: str = str(_default_packages())
    seed_on_startup: bool = True

    # LLM под капотом генератора (docs/GENERATOR.md, раздел 5). Ключ только в .env
    llm_provider: str = "none"  # deepseek | replay | none
    deepseek_api_key: str | None = None
    deepseek_base_url: str = "https://api.deepseek.com"
    llm_model_fast: str = "deepseek-flash"
    llm_model_smart: str = "deepseek-v4-pro"
    llm_timeout_s: int = 60
    llm_notes_timeout_s: float = 20  # разбор «Что мы упустили» на экране ТЗ, вместе с повтором
    llm_tokens_per_project: int = 60_000
    llm_max_output_tokens: int = 8000
    # без Redis (тесты, скрипты) задача генерации выполняется сразу в процессе API
    generation_inline: bool = False
    # распознавание плана (SPEC 6.5): от client план сразу у клиента, от operator у клиента
    # со списком мест для проверки (на пилоте его ещё смотрит инженер), ниже только у инженера
    recog_client_threshold: float = 0.85
    recog_operator_threshold: float = 0.6
    recognition_inline: bool = False
    # растр, фото и PDF без векторов распознаются черновиком для инженера (R2.0, D-074);
    # выключение возвращает R0: сразу инженеру без черновика
    recognition_raster: bool = True
    # маска стен растра от своей модели сегментации (R3, D-076); без walls.onnx классика.
    # Включена с весами круга 2 (D-094); выключение возвращает классику
    recognition_model: bool = True
    # срок распознавания растра, с; пусто: RASTER_BUDGET_S. На медленном CPU демо-стенда больше
    recognition_raster_budget_s: float | None = None
    llm_record: bool = False  # с deepseek пишет ответы в фикстуры replay (make llm-record)

    login_ip_limit_per_minute: int = 10
    login_email_max_failures: int = 5
    login_email_lock_seconds: int = 15 * 60

    # только dev и e2e: эти email при регистрации получают роль operator. В production не действует,
    # потому что email при регистрации не подтверждается. В проде роль выдаёт `python -m app.cli`
    dev_staff_emails: list[str] = []

    @model_validator(mode="after")
    def _no_local_storage_in_production(self) -> "Settings":
        # белый список: «prod», «staging» и любое новое окружение local не получат
        if self.storage_backend == "local" and self.env not in LOCAL_STORAGE_ENVS:
            raise ValueError("STORAGE_BACKEND=local только для dev, test и e2e")
        return self

    @model_validator(mode="after")
    def _own_secrets_outside_dev(self) -> "Settings":
        # секрет из репозитория знает каждый: с ним подделывается вход и ссылка на чужой файл
        if self.env not in DEV_ENVS and self.jwt_secret == DEV_JWT_SECRET:
            raise ValueError("Задайте свой JWT_SECRET: значение по умолчанию только для разработки")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
