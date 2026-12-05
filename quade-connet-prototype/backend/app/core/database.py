import os
import socket
import tempfile
from pathlib import Path
from typing import Optional
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from sqlalchemy import create_engine, event
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import Session, declarative_base, sessionmaker

from app.core.config import settings

Base = declarative_base()

BACKEND_DIR = Path(__file__).resolve().parents[2]
_SQLITE_PATH = (
    Path(tempfile.gettempdir()) / "quade_connect.db"
    if os.getenv("VERCEL")
    else (BACKEND_DIR / "quade_connect.db")
)
DEFAULT_SQLITE_URL = f"sqlite:///{_SQLITE_PATH.as_posix()}"
DEFAULT_ASYNC_PG_URL = "postgresql+asyncpg://quade_user:quade_pass@localhost:5432/quade_db"


def _tcp_reachable(host: str, port: int, timeout: float = 0.2) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def _to_sync_url(url: str) -> str:
    if url.startswith("postgres://"):
        return url.replace("postgres://", "postgresql://", 1)
    if url.startswith("postgresql+asyncpg://"):
        return url.replace("postgresql+asyncpg://", "postgresql://", 1)
    return url


def _to_async_url(url: str) -> tuple[str, dict]:
    if url.startswith("postgres://"):
        url = url.replace("postgres://", "postgresql+asyncpg://", 1)
    elif url.startswith("postgresql://"):
        url = url.replace("postgresql://", "postgresql+asyncpg://", 1)

    parsed = urlparse(url)
    query_items = parse_qsl(parsed.query, keep_blank_values=True)
    connect_args: dict = {}
    filtered = []
    for k, v in query_items:
        lk = k.lower()
        if lk == "sslmode":
            if v.lower() in ("require", "verify-ca", "verify-full"):
                connect_args["ssl"] = "require"
        elif lk == "channel_binding":
            continue
        else:
            filtered.append((k, v))
    clean_url = urlunparse(parsed._replace(query=urlencode(filtered)))
    return clean_url, connect_args


ENV_DATABASE_URL = (
    os.getenv("DATABASE_URL")
    or os.getenv("POSTGRES_URL")
    or os.getenv("NEON_DATABASE_URL")
    or os.getenv("DB_POSTGRES_URL")
    or os.getenv("DB_URL")
    or os.getenv("STORAGE_URL")
    or ""
).strip()
RAW_DATABASE_URL = ENV_DATABASE_URL or DEFAULT_ASYNC_PG_URL
SYNC_DATABASE_URL = _to_sync_url(RAW_DATABASE_URL)

# Primary PostgreSQL sync engine (pool_size=20, max_overflow=10, pool_pre_ping=True)
# Falls back cleanly to local SQLite in offline dev/test environments when PostgreSQL is unavailable.
try:
    if "postgresql" in SYNC_DATABASE_URL:
        parsed = urlparse(SYNC_DATABASE_URL)
        pg_host = parsed.hostname or settings.POSTGRES_SERVER
        pg_port = parsed.port or int(settings.POSTGRES_PORT)
        if not ENV_DATABASE_URL and not _tcp_reachable(pg_host, pg_port, timeout=0.2):
            raise ConnectionError("PostgreSQL port unreachable")
        engine = create_engine(
            SYNC_DATABASE_URL,
            pool_size=20,
            max_overflow=10,
            pool_pre_ping=True,
            connect_args={"connect_timeout": 2},
        )
        with engine.connect():
            pass
    else:
        engine = create_engine(SYNC_DATABASE_URL, connect_args={"check_same_thread": False})
except Exception:
    engine = create_engine(DEFAULT_SQLITE_URL, connect_args={"check_same_thread": False})

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

# Async PostgreSQL + pgvector engine (postgresql+asyncpg)
ASYNC_DATABASE_URL, _ASYNC_CONNECT_ARGS = (
    _to_async_url(RAW_DATABASE_URL) if "postgresql" in RAW_DATABASE_URL else (DEFAULT_ASYNC_PG_URL, {})
)
async_engine = create_async_engine(
    ASYNC_DATABASE_URL,
    pool_size=5 if os.getenv("VERCEL") else 20,
    max_overflow=5 if os.getenv("VERCEL") else 10,
    pool_pre_ping=True,
    connect_args=_ASYNC_CONNECT_ARGS,
)


@event.listens_for(async_engine.sync_engine, "connect")
def _register_pgvector_codec(dbapi_connection, connection_record) -> None:
    """Register pgvector codec on every new asyncpg PostgreSQL connection."""
    try:
        from pgvector.asyncpg import register_vector

        if hasattr(dbapi_connection, "await_") and hasattr(dbapi_connection, "driver_connection"):
            dbapi_connection.await_(register_vector(dbapi_connection.driver_connection))
        else:
            register_vector(dbapi_connection)
    except Exception:
        pass


AsyncSessionLocal = async_sessionmaker(
    bind=async_engine,
    class_=AsyncSession,
    expire_on_commit=False,
)


def get_db():
    db: Session = SessionLocal()
    try:
        yield db
    finally:
        db.close()


async def get_async_db():
    async with AsyncSessionLocal() as session:
        yield session
