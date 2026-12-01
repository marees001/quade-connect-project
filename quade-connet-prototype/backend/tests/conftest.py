import os
import sys
import tempfile
from typing import Optional

from alembic import command as alembic_command
from alembic.config import Config as AlembicConfig
import pytest

# Must configure isolated test environment BEFORE importing app modules
_TEST_DIR = tempfile.mkdtemp(prefix="quade_pytest_suite_")
_TEST_DB_PATH = os.path.join(_TEST_DIR, "suite.db").replace("\\", "/")

os.environ["DATABASE_URL"] = f"sqlite:///{_TEST_DB_PATH}"
os.environ["DISABLE_REDIS"] = "1"
os.environ["TESTING"] = "1"
os.environ["BOX_CLIENT_ID"] = "test-box-client-id"
os.environ["BOX_CLIENT_SECRET"] = "test-box-client-secret"
os.environ["BOX_REDIRECT_URI"] = "http://localhost:3000/dashboard/client"
os.environ["TOKEN_ENCRYPTION_KEY"] = ""
os.environ["S3_BUCKET"] = "quade-test-bucket"
os.environ["S3_REGION"] = "us-east-1"
os.environ["S3_ENDPOINT_URL"] = ""
os.environ["S3_ACCESS_KEY"] = "AKIAIOSFODNN7EXAMPLE"
os.environ["S3_SECRET_KEY"] = "wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY"
os.environ["PRESIGN_UPLOAD_SECONDS"] = "900"
os.environ["PRESIGN_VIEW_SECONDS"] = "300"

BACKEND_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

# Migrate fresh test database with Alembic before starting FastAPI app
_alembic_cfg = AlembicConfig(os.path.join(BACKEND_DIR, "alembic.ini"))
_alembic_cfg.set_main_option("script_location", os.path.join(BACKEND_DIR, "alembic"))
_alembic_cfg.set_main_option("sqlalchemy.url", os.environ["DATABASE_URL"])
alembic_command.upgrade(_alembic_cfg, "head")

from fastapi.testclient import TestClient  # noqa: E402
from app.core.database import SessionLocal  # noqa: E402
from app.core.security import create_access_token, get_password_hash  # noqa: E402
from app.main import app  # noqa: E402
from app.models.user import User, UserRole  # noqa: E402


_client = TestClient(app)


def create_or_get_user_headers(
    email: str,
    role: UserRole,
    name: Optional[str] = None,
    phone: Optional[str] = None,
) -> tuple[str, dict]:
    db = SessionLocal()
    try:
        clean_email = email.strip().lower()
        user = db.query(User).filter(User.email == clean_email).first()
        if user is None:
            user = User(
                name=name or f"Test {role.value}",
                email=clean_email,
                phone=phone or f"+1777{abs(hash(clean_email)) % 10000000:07d}",
                password_hash=get_password_hash("SecretPass123!"),
                role=role,
                is_verified=True,
                is_active=True,
            )
            db.add(user)
            db.commit()
            db.refresh(user)
        token = create_access_token({"sub": user.id, "role": user.role.value})
        return user.id, {"Authorization": f"Bearer {token}"}
    finally:
        db.close()


@pytest.fixture(scope="session")
def client() -> TestClient:
    return _client


@pytest.fixture
def db_session():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@pytest.fixture
def make_user_headers():
    return create_or_get_user_headers


@pytest.fixture
def admin_headers():
    return create_or_get_user_headers("suite-admin@quade.io", UserRole.ADMIN)


@pytest.fixture
def pm_headers():
    return create_or_get_user_headers("suite-pm@quade.io", UserRole.PROJECT_MANAGER)


@pytest.fixture
def finance_headers():
    return create_or_get_user_headers("suite-finance@quade.io", UserRole.FINANCE)


@pytest.fixture
def engineer_headers():
    return create_or_get_user_headers("suite-eng@quade.io", UserRole.ENGINEER)


@pytest.fixture
def client_headers():
    return create_or_get_user_headers("suite-client@quade.io", UserRole.CLIENT)
