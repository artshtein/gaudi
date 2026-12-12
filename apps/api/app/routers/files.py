"""Файлы локального хранилища (STORAGE_BACKEND=local, dev и e2e): отдаёт по ссылке из
storage.presign_get. Ссылка подписана и живёт PRESIGN_SECONDS, как presigned URL в S3."""

import mimetypes

from fastapi import APIRouter
from fastapi.responses import FileResponse

from app.core import storage
from app.core.config import get_settings
from app.core.errors import ApiError, not_found
from app.schemas import ErrorResponse

router = APIRouter(prefix="/files", tags=["files"])


@router.get(
    "/{key:path}",
    responses={403: {"model": ErrorResponse}, 404: {"model": ErrorResponse}},
    response_class=FileResponse,
)
def local_file(key: str, exp: int, sig: str) -> FileResponse:
    if get_settings().storage_backend != "local":
        raise not_found()
    if not storage.check_sign(key, exp, sig):
        raise ApiError(403, "bad_link", "Ссылка устарела, обновите страницу")
    try:
        path = storage.local_path(key)
    except ValueError:
        raise not_found() from None
    if not path.is_file():
        raise not_found("Файл не найден")
    kind = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    # как у S3: PDF и превью открываются в браузере; имя для «Сохранить как» человеческое
    name = f"gaudi-proekt-{path.name}" if kind == "application/pdf" else path.name
    return FileResponse(
        path,
        media_type=kind,
        filename=name,
        content_disposition_type="inline",
        headers={"X-Content-Type-Options": "nosniff"},
    )
