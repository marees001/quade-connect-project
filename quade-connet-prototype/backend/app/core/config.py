import os
from pathlib import Path
from typing import List
from pydantic import BaseModel


def _load_dotenv() -> None:
    """Minimal .env loader (no extra dependency). Real environment variables win."""
    env_file = Path(__file__).resolve().parents[2] / ".env"
    if not env_file.exists():
        return
    for raw in env_file.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_dotenv()

def _discover_database_url() -> str:
    explicit_keys = (
        "DATABASE_URL",
        "POSTGRES_URL",
        "STORAGE_DATABASE_URL",
        "STORAGE_POSTGRES_URL",
        "STORAGE_URL",
        "NEON_DATABASE_URL",
        "DB_DATABASE_URL",
        "DB_POSTGRES_URL",
        "DB_URL",
    )
    for k in explicit_keys:
        val = (os.getenv(k) or "").strip()
        if val.startswith(("postgres://", "postgresql://", "postgresql+asyncpg://", "sqlite:")):
            return val
    for k, v in os.environ.items():
        if k.endswith(("_DATABASE_URL", "_POSTGRES_URL")) and v.strip().startswith(("postgres://", "postgresql://")):
            return v.strip()
    return ""


APP_ENV = os.getenv("APP_ENV", "development")
_INSECURE_DEV_SECRET = "dev-only-insecure-secret-change-me"


def _secret_key() -> str:
    key = os.getenv("SECRET_KEY", "")
    if key:
        return key
    if APP_ENV == "production":
        raise RuntimeError("SECRET_KEY must be set when APP_ENV=production")
    return _INSECURE_DEV_SECRET


class Settings(BaseModel):
    PROJECT_NAME: str = "QUADE CONNECT"
    API_V1_STR: str = "/api/v1"
    APP_ENV: str = APP_ENV

    # Secret Key for JWT (never hard-code a real key; set SECRET_KEY in the environment)
    SECRET_KEY: str = _secret_key()
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = int(os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", "15"))
    REFRESH_TOKEN_EXPIRE_DAYS: int = int(os.getenv("REFRESH_TOKEN_EXPIRE_DAYS", "7"))

    # Database Configuration (PostgreSQL 16 + pgvector)
    POSTGRES_SERVER: str = os.getenv("POSTGRES_SERVER", "localhost")
    POSTGRES_USER: str = os.getenv("POSTGRES_USER", "quade_user")
    POSTGRES_PASSWORD: str = os.getenv("POSTGRES_PASSWORD", "quade_pass")
    POSTGRES_DB: str = os.getenv("POSTGRES_DB", "quade_db")
    POSTGRES_PORT: str = os.getenv("POSTGRES_PORT", "5432")

    # Monitoring (Sentry)
    SENTRY_DSN: str = os.getenv("SENTRY_DSN", "")

    @property
    def SQLALCHEMY_DATABASE_URI(self) -> str:
        custom_url = _discover_database_url()
        if custom_url:
            if custom_url.startswith("postgres://"):
                return custom_url.replace("postgres://", "postgresql://", 1)
            return custom_url
        return f"postgresql://{self.POSTGRES_USER}:{self.POSTGRES_PASSWORD}@{self.POSTGRES_SERVER}:{self.POSTGRES_PORT}/{self.POSTGRES_DB}"

    # Redis Configuration
    REDIS_HOST: str = os.getenv("REDIS_HOST", "localhost")
    REDIS_PORT: int = int(os.getenv("REDIS_PORT", "6379"))
    OTP_EXPIRE_SECONDS: int = 300  # 5 minutes

    # Real-Time Email (SMTP / Gmail App Password / Resend / SendGrid)
    SMTP_HOST: str = os.getenv("SMTP_HOST", "")
    SMTP_PORT: int = int(os.getenv("SMTP_PORT", "587"))
    SMTP_USER: str = os.getenv("SMTP_USER", "")
    SMTP_PASSWORD: str = os.getenv("SMTP_PASSWORD", "")
    EMAILS_FROM_EMAIL: str = os.getenv("EMAILS_FROM_EMAIL", "notifications@quadeconnect.com")
    EMAILS_FROM_NAME: str = os.getenv("EMAILS_FROM_NAME", "QUADE CONNECT Security")

    # Google OAuth 2.0 Credentials (secret must come from the environment only)
    GOOGLE_CLIENT_ID: str = os.getenv("GOOGLE_CLIENT_ID", "")
    GOOGLE_CLIENT_SECRET: str = os.getenv("GOOGLE_CLIENT_SECRET", "")

    # Object storage (S3 primary; MinIO locally via S3_ENDPOINT_URL)
    STORAGE_PROVIDER: str = os.getenv("STORAGE_PROVIDER", "s3")
    S3_ENDPOINT_URL: str = os.getenv("S3_ENDPOINT_URL", "")
    S3_BUCKET: str = os.getenv("S3_BUCKET") or os.getenv("AWS_S3_BUCKET") or "quadeconnectbucket"
    S3_REGION: str = (
        os.getenv("S3_REGION")
        or os.getenv("AWS_S3_REGION")
        or os.getenv("AWS_REGION")
        or "eu-north-1"
    )
    S3_ACCESS_KEY: str = os.getenv("S3_ACCESS_KEY") or os.getenv("AWS_ACCESS_KEY_ID", "")
    S3_SECRET_KEY: str = os.getenv("S3_SECRET_KEY") or os.getenv("AWS_SECRET_ACCESS_KEY", "")
    UPLOAD_MAX_BYTES: int = int(os.getenv("UPLOAD_MAX_BYTES", str(2 * 1024 ** 3)))
    PRESIGN_VIEW_SECONDS: int = int(os.getenv("PRESIGN_VIEW_SECONDS", "300"))
    PRESIGN_UPLOAD_SECONDS: int = int(os.getenv("PRESIGN_UPLOAD_SECONDS", "900"))

    # Token encryption (Fernet base64 key; falls back to SHA-256(SECRET_KEY) in dev)
    TOKEN_ENCRYPTION_KEY: str = os.getenv("TOKEN_ENCRYPTION_KEY", "")

    # Box OAuth 2.0 integration
    BOX_CLIENT_ID: str = os.getenv("BOX_CLIENT_ID", "")
    BOX_CLIENT_SECRET: str = os.getenv("BOX_CLIENT_SECRET", "")
    BOX_ENTERPRISE_ID: str = os.getenv("BOX_ENTERPRISE_ID", "")
    BOX_REDIRECT_URI: str = os.getenv("BOX_REDIRECT_URI", "http://localhost:3000/dashboard/client")

    # CORS (explicit origins only; configurable via BACKEND_CORS_ORIGINS, FRONTEND_URL, or Vercel deployment host)
    BACKEND_CORS_ORIGINS: List[str] = (
        [
            o.strip().rstrip("/")
            for o in (
                os.getenv("BACKEND_CORS_ORIGINS", "")
                + ("," + os.getenv("FRONTEND_URL", "") if os.getenv("FRONTEND_URL") else "")
                + (
                    ",https://" + os.getenv("VERCEL_PROJECT_PRODUCTION_URL", "").strip()
                    if os.getenv("VERCEL_PROJECT_PRODUCTION_URL")
                    else ""
                )
                + (
                    ",https://" + os.getenv("VERCEL_URL", "").strip()
                    if os.getenv("VERCEL_URL")
                    else ""
                )
            ).split(",")
            if o.strip()
        ]
        or (
            ["https://quadeconnect.com"]
            if APP_ENV == "production"
            else ["http://localhost:3000", "http://127.0.0.1:3000"]
        )
    )

settings = Settings()
