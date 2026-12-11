"""S3-хранилище (SeaweedFS локально, Yandex Object Storage в проде)."""

from functools import lru_cache
from typing import Any

import boto3
from botocore.client import Config
from botocore.exceptions import ClientError

from app.core.config import get_settings

PRESIGN_SECONDS = 15 * 60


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


def ensure_bucket() -> None:
    bucket = get_settings().s3_bucket
    try:
        client().head_bucket(Bucket=bucket)
    except ClientError:
        client().create_bucket(Bucket=bucket)


def presign_upload(key: str, content_type: str, max_bytes: int) -> dict[str, Any]:
    """Presigned POST: браузер грузит файл прямо в S3, размер ограничен политикой."""
    return public_client().generate_presigned_post(
        Bucket=get_settings().s3_bucket,
        Key=key,
        Fields={"Content-Type": content_type},
        Conditions=[{"Content-Type": content_type}, ["content-length-range", 1, max_bytes]],
        ExpiresIn=PRESIGN_SECONDS,
    )


def presign_get(key: str) -> str:
    return public_client().generate_presigned_url(
        "get_object",
        Params={"Bucket": get_settings().s3_bucket, "Key": key},
        ExpiresIn=PRESIGN_SECONDS,
    )


def get_bytes(key: str) -> bytes:
    obj = client().get_object(Bucket=get_settings().s3_bucket, Key=key)
    return obj["Body"].read()


def put_bytes(key: str, data: bytes, content_type: str) -> None:
    client().put_object(
        Bucket=get_settings().s3_bucket, Key=key, Body=data, ContentType=content_type
    )


def head_size(key: str) -> int | None:
    try:
        return int(client().head_object(Bucket=get_settings().s3_bucket, Key=key)["ContentLength"])
    except ClientError:
        return None
