"""AWS S3 Presigned Upload & Download Service for Phase 3 Client Portal & Document Vault."""
import os
import re
from typing import Any, Dict, Optional

import boto3
from botocore.config import Config

from app.core.config import settings

UPLOAD_EXPIRES_SECONDS = 900  # 15 minutes
DOWNLOAD_EXPIRES_SECONDS = 300  # 5 minutes

MANDATORY_FILE_TYPES = ("Arch PDF", "PMWB", "CTA")
OPTIONAL_FILE_TYPES = ("CAD",)
ALLOWED_FILE_TYPES = MANDATORY_FILE_TYPES + OPTIONAL_FILE_TYPES

_FILE_TYPE_ALIASES: Dict[str, str] = {
    "arch pdf": "Arch PDF",
    "architecture pdf": "Arch PDF",
    "architecture file": "Arch PDF",
    "1. architecture file (pdf)": "Arch PDF",
    "arch_pdf": "Arch PDF",
    "arch-pdf": "Arch PDF",
    "cad": "CAD",
    "cad file": "CAD",
    "cut sheet": "CAD",
    "2. cut sheet (cad file)": "CAD",
    "cut-sheet-cad": "CAD",
    "pmwb": "PMWB",
    "pmwb excel": "PMWB",
    "3. pmwb (excel file)": "PMWB",
    "pmwb-excel": "PMWB",
    "cta": "CTA",
    "cta pdf": "CTA",
    "4. cta (pdf)": "CTA",
    "cta-pdf": "CTA",
}


class PresignedUrlResult(str):
    """String subclass that behaves both as a URL string and as a dict with metadata."""

    upload_url: str
    presigned_url: str
    download_url: str
    s3_key: str
    bucket: str
    file_type: str
    content_type: str
    expires_in: int

    def __new__(
        cls,
        url: str,
        *,
        s3_key: str = "",
        bucket: str = "",
        file_type: str = "",
        content_type: str = "application/octet-stream",
        expires_in: int = UPLOAD_EXPIRES_SECONDS,
    ) -> "PresignedUrlResult":
        obj = super().__new__(cls, url)
        obj.upload_url = url
        obj.presigned_url = url
        obj.download_url = url
        obj.s3_key = s3_key
        obj.bucket = bucket
        obj.file_type = file_type
        obj.content_type = content_type
        obj.expires_in = expires_in
        return obj

    def to_dict(self) -> Dict[str, Any]:
        return {
            "url": str(self),
            "presigned_url": self.presigned_url,
            "upload_url": self.upload_url,
            "download_url": self.download_url,
            "s3_key": self.s3_key,
            "bucket": self.bucket,
            "file_type": self.file_type,
            "content_type": self.content_type,
            "expires_in": self.expires_in,
        }

    def __getitem__(self, key: Any) -> Any:
        if isinstance(key, (int, slice)):
            return super().__getitem__(key)
        d = self.to_dict()
        if key in d:
            return d[key]
        raise KeyError(key)

    def get(self, key: str, default: Any = None) -> Any:
        return self.to_dict().get(key, default)

    def keys(self):
        return self.to_dict().keys()


def normalize_file_type(file_type: str) -> str:
    """Normalize a client intake file_type into one of ('Arch PDF', 'CAD', 'PMWB', 'CTA')."""
    raw = (file_type or "").strip()
    if raw in ALLOWED_FILE_TYPES:
        return raw
    lowered = raw.lower()
    if lowered in _FILE_TYPE_ALIASES:
        return _FILE_TYPE_ALIASES[lowered]
    for prefix, canonical in (("1.", "Arch PDF"), ("2.", "CAD"), ("3.", "PMWB"), ("4.", "CTA")):
        if lowered.startswith(prefix):
            return canonical
    raise ValueError(
        f"Invalid file_type '{file_type}'. Allowed file types: {', '.join(ALLOWED_FILE_TYPES)}"
    )


def _clean_segment(value: str, fallback: str) -> str:
    cleaned = re.sub(r"[^\w\-. ]+", "_", (value or "").strip())
    cleaned = re.sub(r"\s+", "_", cleaned).strip("._/")
    return cleaned or fallback


def _get_s3_config() -> Dict[str, Optional[str]]:
    access_key = (
        os.getenv("AWS_ACCESS_KEY_ID")
        or settings.S3_ACCESS_KEY
        or "AKIAIOSFODNN7EXAMPLE"
    )
    secret_key = (
        os.getenv("AWS_SECRET_ACCESS_KEY")
        or settings.S3_SECRET_KEY
        or "wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY"
    )
    region = (
        os.getenv("AWS_REGION")
        or os.getenv("AWS_S3_REGION")
        or settings.S3_REGION
        or "eu-north-1"
    )
    bucket = (
        os.getenv("AWS_S3_BUCKET")
        or os.getenv("S3_BUCKET")
        or settings.S3_BUCKET
        or "quade-dev-files"
    )
    endpoint_url = os.getenv("S3_ENDPOINT_URL") or settings.S3_ENDPOINT_URL or None
    return {
        "access_key": access_key,
        "secret_key": secret_key,
        "region": region,
        "bucket": bucket,
        "endpoint_url": endpoint_url,
    }


def get_s3_client():
    """Initialize and return a boto3 S3 client using AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY, and AWS_REGION."""
    cfg = _get_s3_config()
    kwargs: Dict[str, Any] = {
        "service_name": "s3",
        "region_name": cfg["region"],
        "aws_access_key_id": cfg["access_key"],
        "aws_secret_access_key": cfg["secret_key"],
        "config": Config(signature_version="s3v4", s3={"addressing_style": "virtual"}),
    }
    if cfg["endpoint_url"]:
        kwargs["endpoint_url"] = cfg["endpoint_url"]
    return boto3.client(**kwargs)


def build_intake_s3_key(
    *,
    file_name: str,
    file_type: str,
    client_name: str = "Client",
    project_name: str = "Project",
) -> str:
    """Build object key matching `{client_name}-{project_name}/input/{file_type}/{file_name}`."""
    canonical_type = normalize_file_type(file_type)
    safe_client = _clean_segment(client_name, "Client")
    safe_project = _clean_segment(project_name, "Project")
    safe_type = _clean_segment(canonical_type, "General")
    safe_file = _clean_segment(os.path.basename(file_name or "document.bin"), "document.bin")
    return f"{safe_client}-{safe_project}/input/{safe_type}/{safe_file}"


def generate_presigned_upload_url(
    file_name: str,
    project_id: str,
    file_type: str,
    content_type: str = "application/octet-stream",
    *,
    client_name: Optional[str] = None,
    project_name: Optional[str] = None,
    expires_in: int = UPLOAD_EXPIRES_SECONDS,
) -> PresignedUrlResult:
    """Generate a 15-minute presigned S3 PUT URL for `{client_name}-{project_name}/input/{file_type}/{file_name}`."""
    canonical_type = normalize_file_type(file_type)
    resolved_client = client_name or "Client"
    resolved_project = project_name or (project_id or "Project")
    s3_key = build_intake_s3_key(
        file_name=file_name,
        file_type=canonical_type,
        client_name=resolved_client,
        project_name=resolved_project,
    )
    cfg = _get_s3_config()
    bucket = cfg["bucket"] or "quade-dev-files"
    client = get_s3_client()
    url = client.generate_presigned_url(
        ClientMethod="put_object",
        Params={
            "Bucket": bucket,
            "Key": s3_key,
            "ContentType": content_type or "application/octet-stream",
        },
        ExpiresIn=expires_in,
    )
    return PresignedUrlResult(
        url,
        s3_key=s3_key,
        bucket=bucket,
        file_type=canonical_type,
        content_type=content_type or "application/octet-stream",
        expires_in=expires_in,
    )


def generate_presigned_download_url(
    s3_key: str,
    *,
    expires_in: int = DOWNLOAD_EXPIRES_SECONDS,
) -> PresignedUrlResult:
    """Generate a 5-minute presigned S3 GET URL for `s3_key`."""
    if not s3_key or not str(s3_key).strip():
        raise ValueError("s3_key is required to generate a presigned download URL")
    cfg = _get_s3_config()
    bucket = cfg["bucket"] or "quade-dev-files"
    client = get_s3_client()
    url = client.generate_presigned_url(
        ClientMethod="get_object",
        Params={
            "Bucket": bucket,
            "Key": s3_key,
        },
        ExpiresIn=expires_in,
    )
    return PresignedUrlResult(
        url,
        s3_key=s3_key,
        bucket=bucket,
        expires_in=expires_in,
    )
