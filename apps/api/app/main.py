import logging
import sys
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute

from app.core import logs, storage
from app.core.config import get_settings
from app.core.errors import ApiError, api_error_handler
from app.core.ratelimit import LoginLimiter, MemoryBackend, RedisBackend
from app.db.base import get_db
from app.routers import (
    admin,
    admin_people,
    apartment,
    auth,
    brief,
    brief_photos,
    concepts,
    consents,
    events,
    files,
    order,
    plan,
    projects,
    scene,
    tz,
)
from app.services.seed import seed_all

log = logging.getLogger(__name__)
API_PREFIX = "/api/v1"
CSRF_HEADER = "x-gaudi-csrf"
UPLOAD_FORM_EXTRA = 64 * 1024  # подписи и разметка формы сверх самого файла
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def _operation_id(route: APIRoute) -> str:
    return route.name


@asynccontextmanager
async def lifespan(app: FastAPI):
    s = get_settings()
    if s.generation_inline:
        # проект считается в этом же процессе (dev, e2e): отрисовка делает тысячи коротких вызовов
        # и на каждом ждёт соседний поток, со стандартными 5 мс 10 с превращались в минуту
        sys.setswitchinterval(0.0002)
    backend = RedisBackend(s.redis_url) if s.redis_url else MemoryBackend()
    app.state.limiter = LoginLimiter(
        backend, s.login_ip_limit_per_minute, s.login_email_max_failures, s.login_email_lock_seconds
    )
    if s.s3_endpoint:
        try:
            storage.ensure_bucket()
        except Exception as e:  # хранилище может подняться позже API
            log.warning("S3 недоступно при старте: %s", e)
    if s.seed_on_startup:
        db = next(get_db())
        try:
            seed_all(db)
        finally:
            db.close()
    yield


def create_app() -> FastAPI:
    logs.setup()
    s = get_settings()
    app = FastAPI(
        title="gAudI API",
        version="0.1.0",
        openapi_url=f"{API_PREFIX}/openapi.json",
        docs_url=f"{API_PREFIX}/docs",
        generate_unique_id_function=_operation_id,
        lifespan=lifespan,
    )
    app.add_exception_handler(ApiError, api_error_handler)

    @app.middleware("http")
    async def upload_size_guard(request: Request, call_next):
        """Форма загрузки читается целиком до проверки подписи: слишком большую не начинаем."""
        if request.method == "POST" and request.url.path == storage.UPLOAD_URL:
            size = request.headers.get("content-length", "")
            if not size.isdigit() or int(size) > s.upload_max_bytes + UPLOAD_FORM_EXTRA:
                return JSONResponse(
                    status_code=413,
                    content={
                        "error": {
                            "code": "file_size",
                            "message": "Файл больше допустимого размера",
                        }
                    },
                )
        return await call_next(request)

    @app.middleware("http")
    async def csrf_guard(request: Request, call_next):
        # Изменяющие запросы обязаны нести заголовок, который нельзя поставить из чужой формы.
        if (
            request.method not in SAFE_METHODS
            and request.url.path.startswith(API_PREFIX)
            # форму загрузки браузер шлёт как в S3, без наших заголовков: её защищает подпись
            and request.url.path != storage.UPLOAD_URL
            and request.headers.get(CSRF_HEADER) != "1"
        ):
            return JSONResponse(
                status_code=403,
                content={
                    "error": {"code": "csrf", "message": "Запрос отклонён. Обновите страницу"}
                },
            )
        return await call_next(request)

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        """Прокси Next.js заголовки из next.config.ts к ответам API не добавляет, а здесь
        отдаются файлы клиентов: браузер не должен угадывать их тип."""
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "SAMEORIGIN"
        response.headers["Content-Security-Policy"] = "frame-ancestors 'self'"
        return response

    # добавлен последним из своих, поэтому видит и отказы проверок выше
    app.middleware("http")(logs.log_request)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=s.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["content-type", CSRF_HEADER],
    )

    for r in (
        auth.router,
        consents.router,
        projects.router,
        events.router,
        plan.router,
        apartment.router,
        brief.router,
        brief_photos.router,
        tz.router,
        concepts.router,
        order.router,
        scene.router,
        admin.router,
        admin_people.router,
        files.router,
    ):
        app.include_router(r, prefix=API_PREFIX)

    @app.get(f"{API_PREFIX}/health", tags=["meta"])
    def health() -> dict[str, str]:
        return {"status": "ok"}

    return app


app = create_app()
