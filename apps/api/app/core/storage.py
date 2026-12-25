"""Хранилище файлов: S3 (SeaweedFS локально, Yandex Object Storage в проде) или каталог на диске
для dev, e2e и демо-стенда без S3 (STORAGE_BACKEND=local, ссылки на роут /files с подписью и
сроком, загрузка плана формой на /files/upload, D-077)."""

import hashlib
import hmac
import time
from collections.abc import Iterator
from functools import lru_cache
from pathlib import Path
from typing import Any
from urllib.parse import quote

import boto3
from botocore.client import Config
from botocore.exceptions import ClientError

from app.core.config import get_settings

PRESIGN_SECONDS = 15 * 60
UPLOAD_URL = "/api/v1/files/upload"


def _client(endpoint: str | None):
    s = get_settings()
    return boto3.client(
        "s3",
        endpoint_url=endpoint,
        aws_access_key_id=s.s3_access_key,
        aws_secret_access_key=s.s3_secret_key,
        region_name=s.s3_region,
        config=Config(signature_version="s3v4", s3={"addressing_style": "path"}),
    )


@lru_cache
def client():
    return _client(get_settings().s3_endpoint)


@lru_cache
def public_client():
    s = get_settings()
    return _client(s.s3_public_endpoint or s.s3_endpoint)


def _local() -> bool:
    return get_settings().storage_backend == "local"


def local_path(key: str) -> Path:
    """Путь файла в каталоге хранилища; ключ с «..» или абсолютный не выходит за каталог."""
    root = Path(get_settings().local_storage_dir).resolve()
    path = (root / key).resolve()
    if root not in path.parents:
        raise ValueError(f"ключ вне хранилища: {key}")
    return path


def _files_secret() -> bytes:
    """Отдельный ключ ссылок, выведенный из секрета: подпись файла не годится как JWT и наоборот."""
    return hmac.new(get_settings().jwt_secret.encode(), b"files", hashlib.sha256).digest()


def sign(key: str, exp: int) -> str:
    return hmac.new(_files_secret(), f"{key}|{exp}".encode(), hashlib.sha256).hexdigest()


def check_sign(key: str, exp: int, sig: str) -> bool:
    return exp >= time.time() and hmac.compare_digest(sign(key, exp), sig)


def upload_sign(key: str, content_type: str, max_bytes: int, exp: int) -> str:
    """Подпись формы загрузки, как политика presigned POST в S3: ключ, тип, предел и срок."""
    msg = f"upload|{key}|{content_type}|{max_bytes}|{exp}".encode()
    return hmac.new(_files_secret(), msg, hashlib.sha256).hexdigest()


def check_upload_sign(key: str, content_type: str, max_bytes: int, exp: int, sig: str) -> bool:
    good = upload_sign(key, content_type, max_bytes, exp)
    return exp >= time.time() and hmac.compare_digest(good, sig)


def ensure_bucket() -> None:
    bucket = get_settings().s3_bucket
    try:
        client().head_bucket(Bucket=bucket)
    except ClientError:
        client().create_bucket(Bucket=bucket)


def presign_upload(key: str, content_type: str, max_bytes: int) -> dict[str, Any]:
    """Presigned POST: браузер грузит файл прямо в S3, размер ограничен политикой. В local
    форма того же вида идёт на роут /files/upload (D-077): фронт шлёт `fields` и файл туда,
    куда указывает `url`, и разницы не видит."""
    if _local():
        exp = int(time.time()) + PRESIGN_SECONDS
        return {
            "url": UPLOAD_URL,
            "fields": {
                "key": key,
                "content_type": content_type,
                "max_bytes": str(max_bytes),
                "exp": str(exp),
                "sig": upload_sign(key, content_type, max_bytes, exp),
            },
        }
    return public_client().generate_presigned_post(
        Bucket=get_settings().s3_bucket,
        Key=key,
        Fields={"Content-Type": content_type},
        Conditions=[{"Content-Type": content_type}, ["content-length-range", 1, max_bytes]],
        ExpiresIn=PRESIGN_SECONDS,
    )


def presign_get(key: str) -> str:
    if _local():
        exp = int(time.time()) + PRESIGN_SECONDS
        return f"/api/v1/files/{quote(key)}?exp={exp}&sig={sign(key, exp)}"
    return public_client().generate_presigned_url(
        "get_object",
        Params={"Bucket": get_settings().s3_bucket, "Key": key},
        ExpiresIn=PRESIGN_SECONDS,
    )


def get_bytes(key: str) -> bytes:
    if _local():
        return local_path(key).read_bytes()
    obj = client().get_object(Bucket=get_settings().s3_bucket, Key=key)
    return obj["Body"].read()


def put_bytes(key: str, data: bytes, content_type: str) -> None:
    if _local():
        path = local_path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return
    client().put_object(
        Bucket=get_settings().s3_bucket, Key=key, Body=data, ContentType=content_type
    )


def delete(key: str) -> None:
    """Удаляет файл; если его уже нет, ничего не делает."""
    if _local():
        local_path(key).unlink(missing_ok=True)
        return
    client().delete_object(Bucket=get_settings().s3_bucket, Key=key)


def list_files(prefix: str) -> Iterator[tuple[str, float]]:
    """Файлы папки (prefix с «/» на конце) со всеми вложенными: ключ и время записи, unix."""
    if _local():
        root = Path(get_settings().local_storage_dir).resolve()
        for path in local_path(prefix).rglob("*"):
            if path.is_file() and not path.is_symlink():
                yield path.relative_to(root).as_posix(), path.stat().st_mtime
        return
    pages = client().get_paginator("list_objects_v2")
    for page in pages.paginate(Bucket=get_settings().s3_bucket, Prefix=prefix):
        for obj in page.get("Contents", []):
            yield obj["Key"], obj["LastModified"].timestamp()


def head_size(key: str) -> int | None:
    if _local():
        path = local_path(key)
        return path.stat().st_size if path.is_file() else None
    try:
        return int(client().head_object(Bucket=get_settings().s3_bucket, Key=key)["ContentLength"])
    except ClientError:
        return None
