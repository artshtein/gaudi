from fastapi import Request
from fastapi.responses import JSONResponse


class ApiError(Exception):
    """Ошибка с кодом для фронта и понятным текстом для клиента."""

    def __init__(self, status: int, code: str, message: str, details: dict | None = None):
        self.status, self.code, self.message = status, code, message
        self.details = details


def not_found(what: str = "Не найдено") -> ApiError:
    return ApiError(404, "not_found", what)


async def api_error_handler(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, ApiError)
    body: dict = {"code": exc.code, "message": exc.message}
    if exc.details:
        body["details"] = exc.details
    return JSONResponse(status_code=exc.status, content={"error": body})
