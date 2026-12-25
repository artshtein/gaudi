"""Файлы локального хранилища (STORAGE_BACKEND=local: dev, e2e, демо-стенд): отдаёт по ссылке
из storage.presign_get и принимает загрузку плана формой из storage.presign_upload. Ссылка и
форма подписаны и живут PRESIGN_SECONDS, как presigned URL и POST в S3 (D-077)."""

import mimetypes
import os
from typing import Annotated

from fastapi import APIRouter, Form, Response, UploadFile
from fastapi.responses import FileResponse

from app.core import storage
from app.core.config import get_settings
from app.core.errors import ApiError, not_found
from app.schemas import ErrorResponse

router = APIRouter(prefix="/files", tags=["files"])
CHUNK = 1024 * 1024


@router.post(
    "/upload",
    status_code=204,
    responses={
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        413: {"model": ErrorResponse},
    },
)
def local_upload(
    key: Annotated[str, Form()],
    content_type: Annotated[str, Form()],
    max_bytes: Annotated[int, Form()],
    exp: Annotated[int, Form()],
    sig: Annotated[str, Form()],
    file: UploadFile,
) -> Response:
    """Загрузка плана без S3. Тип файла проверяет commit по содержимому, как и с S3."""
    if get_settings().storage_backend != "local":
        raise not_found()
    if not storage.check_upload_sign(key, content_type, max_bytes, exp, sig):
        raise ApiError(403, "bad_link", "Ссылка для загрузки устарела, загрузите файл ещё раз")
    try:
        path = storage.local_path(key)
    except ValueError:
        raise not_found() from None
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(path.name + ".part")
    size = 0
    try:
        with part.open("wb") as out:
            while chunk := file.file.read(CHUNK):
                size += len(chunk)
                if size > max_bytes:
                    raise ApiError(413, "file_size", "Файл больше допустимого размера")
                out.write(chunk)
        os.replace(part, path)
    finally:
        part.unlink(missing_ok=True)
    return Response(status_code=204)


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
