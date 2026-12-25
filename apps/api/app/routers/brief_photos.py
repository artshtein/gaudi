"""Картинки в анкете (вопросы типа photos, SPEC 5.5): загрузка, просмотр, удаление.

Как у плана: браузер кладёт файл в хранилище по подписанной форме, commit проверяет тип по
содержимому. Хранится только копия без метаданных, исходник с EXIF удаляется сразу.
"""

import logging
import uuid
from typing import Any

from fastapi import APIRouter, Response

from app.core import storage
from app.core.config import get_settings
from app.core.errors import ApiError, not_found
from app.db.models import BriefAnswers, Project
from app.deps import DB, CurrentUser, owned_project
from app.domain import files
from app.domain.brief import photos
from app.domain.brief.config import question_map
from app.routers.brief import ERR, store_answers
from app.schemas import BriefPhoto, BriefPhotosOut, PhotoCommitIn, UploadUrlIn, UploadUrlOut
from app.services.projects import brief_answers, ensure_not_ordered

router = APIRouter(prefix="/projects/{project_id}/brief/photos/{question_id}", tags=["brief"])
log = logging.getLogger(__name__)
WRONG_TYPE = "Подойдёт JPG, PNG, WEBP или HEIC"


def _question(question_id: str) -> dict[str, Any]:
    q = question_map().get(question_id)
    if q is None or q["type"] != "photos":
        raise not_found("Нет такого вопроса")
    return q


def _saved(row: BriefAnswers | None, question_id: str) -> list[photos.Photo]:
    return photos.stored((row.answers or {}).get(question_id)) if row else []


def _out(items: list[photos.Photo]) -> BriefPhotosOut:
    return BriefPhotosOut(photos=[BriefPhoto(**x) for x in items])


def _check_limit(q: dict[str, Any], count: int) -> None:
    if count >= q["limit"]:
        raise ApiError(409, "photos_limit", f"Можно добавить не больше {q['limit']} картинок")


def photo_redirect(db: DB, p: Project, question_id: str, name: str) -> Response:
    """Ссылка на картинку, которая сейчас есть в ответе этого проекта."""
    key = photos.prefix(p.id) + name
    saved = _saved(brief_answers(db, p.id), question_id)
    if not photos.NAME.fullmatch(name) or all(x["key"] != key for x in saved):
        raise not_found("Картинка не найдена")
    return Response(
        status_code=302,
        headers={"Location": storage.presign_get(key), "Cache-Control": "no-store"},
    )


@router.post("/upload-url", responses=ERR)
def photo_upload_url(
    project_id: uuid.UUID, question_id: str, body: UploadUrlIn, user: CurrentUser, db: DB
) -> UploadUrlOut:
    p = owned_project(db, user, project_id)
    ensure_not_ordered(p)
    q = _question(question_id)
    limit = get_settings().upload_max_bytes
    if body.content_type not in files.PHOTOS:
        raise ApiError(400, "file_type", WRONG_TYPE)
    if body.size > limit:
        raise ApiError(400, "file_size", "Картинка больше 25 МБ. Уменьшите её и добавьте снова")
    _check_limit(q, len(_saved(brief_answers(db, p.id), question_id)))
    key = photos.raw_key(p.id)
    post = storage.presign_upload(key, body.content_type, limit)
    return UploadUrlOut(url=post["url"], fields=post["fields"], file_key=key)


def _clean_copy(raw: str) -> bytes:
    """Копия без метаданных. Исходник удаляется в любом случае, даже если файл не подошёл."""
    if storage.head_size(raw) is None:
        raise ApiError(400, "file_missing", "Файл не загрузился. Попробуйте ещё раз")
    try:
        data = storage.get_bytes(raw)
        if files.sniff(data) not in files.PHOTOS:
            raise ApiError(400, "file_type", f"Это не картинка. {WRONG_TYPE}")
        return files.photo_to_jpeg(files.open_heic(data))
    except ApiError:
        raise
    except Exception as e:  # битый файл
        log.warning("brief photo broken: %s", type(e).__name__)
        raise ApiError(400, "file_broken", "Картинка не открывается. Попробуйте другую") from e
    finally:
        storage.delete(raw)


@router.post("/commit", responses=ERR)
def photo_commit(
    project_id: uuid.UUID, question_id: str, body: PhotoCommitIn, user: CurrentUser, db: DB
) -> BriefPhotosOut:
    p = owned_project(db, user, project_id)
    ensure_not_ordered(p)
    q = _question(question_id)
    key = photos.key_from_raw(p.id, body.file_key)
    if key is None:
        raise not_found("Файл не найден")
    saved = _saved(brief_answers(db, p.id), question_id)
    if any(x["key"] == key for x in saved):  # повтор запроса
        return _out(saved)
    jpeg = _clean_copy(body.file_key)

    # картинка готовилась без блокировки: ответы и статус перечитываем
    db.rollback()
    p = owned_project(db, user, project_id, lock=True)
    ensure_not_ordered(p)
    row = brief_answers(db, p.id)
    saved = _saved(row, question_id)
    if any(x["key"] == key for x in saved):  # такой же запрос успел раньше
        return _out(saved)
    _check_limit(q, len(saved))
    storage.put_bytes(key, jpeg, "image/jpeg")
    saved = [*saved, {"key": key, "tags": []}]
    store_answers(db, p, row, {**(row.answers if row else {}), question_id: saved})
    db.commit()
    return _out(saved)


@router.get("/{name}", responses=ERR, status_code=302)
def photo(
    project_id: uuid.UUID, question_id: str, name: str, user: CurrentUser, db: DB
) -> Response:
    return photo_redirect(db, owned_project(db, user, project_id), question_id, name)


@router.delete("/{name}", responses=ERR)
def photo_delete(
    project_id: uuid.UUID, question_id: str, name: str, user: CurrentUser, db: DB
) -> BriefPhotosOut:
    p = owned_project(db, user, project_id, lock=True)
    ensure_not_ordered(p)
    row = brief_answers(db, p.id)
    saved = _saved(row, question_id)
    key = photos.prefix(p.id) + name
    left = [x for x in saved if x["key"] != key]
    if row is None or len(left) == len(saved):
        raise not_found("Картинка не найдена")
    merged = {k: v for k, v in row.answers.items() if k != question_id}
    store_answers(db, p, row, {**merged, question_id: left} if left else merged)
    db.commit()
    storage.delete(key)
    return _out(left)
