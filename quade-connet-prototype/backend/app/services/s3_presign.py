"""S3 presigned upload/download URL generation and validation helpers (never proxies bytes through backend)."""

import os
import re
from typing import Any, Dict, Optional

import boto3
from botocore.client import Config
from botocore.exceptions import ClientError

from app.core.config import settings

ALLOWED_EXTENSIONS = {
    ".pdf",
    ".dwg",
    ".dxf",
    ".cad",
    ".xlsx",
    ".xls",
    ".csv",
    ".png",
    ".jpg",
    ".jpeg",
    ".webp",
    ".doc",
    ".docx",
    ".txt",
    ".zip",
}


class S3PresignError(Exception):
    """Domain error raised for invalid upload metadata or unconfigured S3 signing."""

    def __init__(self, status_code: int, detail: str):
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


def _resolve_s3_config() -> Dict[str, str]:
    bucket = (os.getenv("S3_BUCKET") or settings.S3_BUCKET or "").strip()
    region = (os.getenv("S3_REGION") or os.getenv("AWS_REGION") or settings.S3_REGION or "ap-south-1").strip()
    endpoint = (os.getenv("S3_ENDPOINT_URL") or settings.S3_ENDPOINT_URL or "").strip()
    access_key = (os.getenv("S3_ACCESS_KEY") or os.getenv("AWS_ACCESS_KEY_ID") or settings.S3_ACCESS_KEY or "").strip()
    secret_key = (
        os.getenv("S3_SECRET_KEY") or os.getenv("AWS_SECRET_ACCESS_KEY") or settings.S3_SECRET_KEY or ""
    ).strip()
    return {
        "bucket": bucket,
        "region": region,
        "endpoint": endpoint,
        "access_key": access_key,
        "secret_key": secret_key,
    }


def _get_s3_client():
    cfg = _resolve_s3_config()
    if not cfg["bucket"] or not cfg["access_key"] or not cfg["secret_key"]:
        raise S3PresignError(
            503,
            "S3 storage credentials/bucket are not configured (set S3_BUCKET, S3_ACCESS_KEY, S3_SECRET_KEY).",
        )
    kwargs: Dict[str, Any] = {
        "region_name": cfg["region"],
        "aws_access_key_id": cfg["access_key"],
        "aws_secret_access_key": cfg["secret_key"],
        "config": Config(signature_version="s3v4"),
    }
    if cfg["endpoint"]:
        kwargs["endpoint_url"] = cfg["endpoint"]
    return boto3.client("s3", **kwargs), cfg["bucket"]


def sanitize_filename(file_name: str) -> str:
    """Strip directories/path traversal and normalize unsafe characters."""
    base = os.path.basename((file_name or "").replace("\\", "/")).strip()
    if not base or base in (".", ".."):
        raise S3PresignError(400, "Invalid file name.")
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", base)
    cleaned = cleaned.strip("._") or "document"
    return cleaned[:240]


def validate_upload_request(file_name: str, mime_type: str, size_bytes: int) -> str:
    """Validate file size limit and allowed extensions; returns sanitized file name."""
    max_bytes = int(os.getenv("UPLOAD_MAX_BYTES") or settings.UPLOAD_MAX_BYTES)
    if size_bytes <= 0:
        raise S3PresignError(400, "File size_bytes must be greater than zero.")
    if size_bytes > max_bytes:
        raise S3PresignError(413, f"File exceeds maximum allowed upload size of {max_bytes} bytes.")

    safe_name = sanitize_filename(file_name)
    _, ext = os.path.splitext(safe_name.lower())
    if ext not in ALLOWED_EXTENSIONS:
        raise S3PresignError(
            415,
            f"Unsupported file extension '{ext or 'none'}'. Allowed: {', '.join(sorted(ALLOWED_EXTENSIONS))}",
        )
    if not mime_type or "/" not in mime_type:
        raise S3PresignError(400, "Valid MIME type is required.")
    return safe_name


def build_object_key(project_id: str, document_id: str, version_number: int, safe_file_name: str) -> str:
    """Build collision-safe internal S3 object key (never returned to external clients)."""
    return f"projects/{project_id}/documents/{document_id}/v{version_number}/{safe_file_name}"


def create_presigned_upload_url(
    object_key: str,
    content_type: str,
    bucket: Optional[str] = None,
    expires_in: Optional[int] = None,
) -> tuple[str, str, int]:
    """Generate a short-lived S3 presigned PUT URL; returns (url, resolved_bucket, expires_in_seconds)."""
    client, default_bucket = _get_s3_client()
    resolved_bucket = bucket or default_bucket
    ttl = int(expires_in or os.getenv("PRESIGN_UPLOAD_SECONDS") or settings.PRESIGN_UPLOAD_SECONDS)
    url = client.generate_presigned_url(
        ClientMethod="put_object",
        Params={
            "Bucket": resolved_bucket,
            "Key": object_key,
            "ContentType": content_type,
        },
        ExpiresIn=ttl,
        HttpMethod="PUT",
    )
    return url, resolved_bucket, ttl


def create_presigned_download_url(
    object_key: str,
    file_name: str,
    mime_type: str,
    bucket: Optional[str] = None,
    disposition: str = "inline",
    expires_in: Optional[int] = None,
) -> tuple[str, int]:
    """Generate a short-lived S3 presigned GET URL; returns (url, expires_in_seconds)."""
    if disposition not in ("inline", "attachment"):
        raise S3PresignError(400, "disposition must be 'inline' or 'attachment'.")
    client, default_bucket = _get_s3_client()
    resolved_bucket = bucket or default_bucket
    ttl = int(expires_in or os.getenv("PRESIGN_VIEW_SECONDS") or settings.PRESIGN_VIEW_SECONDS)
    safe_name = sanitize_filename(file_name)
    url = client.generate_presigned_url(
        ClientMethod="get_object",
        Params={
            "Bucket": resolved_bucket,
            "Key": object_key,
            "ResponseContentDisposition": f'{disposition}; filename="{safe_name}"',
            "ResponseContentType": mime_type or "application/octet-stream",
        },
        ExpiresIn=ttl,
        HttpMethod="GET",
    )
    return url, ttl


def verify_object_in_s3(bucket: str, object_key: str) -> Optional[int]:
    """Optional S3 HeadObject verification returning ContentLength when configured."""
    client, _ = _get_s3_client()
    try:
        resp = client.head_object(Bucket=bucket, Key=object_key)
        return int(resp.get("ContentLength", 0))
    except ClientError as exc:
        code = exc.response.get("Error", {}).get("Code", "")
        if code in ("404", "NoSuchKey", "NotFound"):
            raise S3PresignError(404, "Uploaded object was not found in S3 storage.") from exc
        raise S3PresignError(502, f"Unable to verify S3 object: {exc}") from exc
