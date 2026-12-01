import os
import sys
import urllib.error
import email.message
from datetime import datetime, timedelta, timezone

import pytest

BACKEND_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from fastapi.testclient import TestClient  # noqa: E402
from cryptography.fernet import Fernet  # noqa: E402

from app.core.crypto import decrypt_secret, encrypt_secret  # noqa: E402
from app.core.database import SessionLocal  # noqa: E402
from app.core.security import create_access_token, get_password_hash  # noqa: E402
from app.main import app  # noqa: E402
from app.models.oauth_token import OAuthToken  # noqa: E402
from app.models.project import AuditEvent  # noqa: E402
from app.models.user import User, UserRole  # noqa: E402
from app.services import box_oauth  # noqa: E402


client = TestClient(app)


def _ensure_user(email: str, role: UserRole) -> tuple[str, dict]:
    db = SessionLocal()
    try:
        user = db.query(User).filter(User.email == email).first()
        if user is None:
            user = User(
                name=f"Test {role.value}",
                email=email,
                phone=f"+1555{abs(hash(email)) % 10000000:07d}",
                password_hash=get_password_hash("SecretPass123!"),
                role=role,
                is_verified=True,
            )
            db.add(user)
            db.commit()
            db.refresh(user)
        token = create_access_token({"sub": user.id})
        return user.id, {"Authorization": f"Bearer {token}"}
    finally:
        db.close()


@pytest.fixture(autouse=True)
def clean_oauth_tokens():
    db = SessionLocal()
    try:
        db.query(OAuthToken).delete()
        db.query(AuditEvent).delete()
        db.commit()
    finally:
        db.close()
    yield


def test_fernet_encryption_roundtrip_and_key_tamper(monkeypatch):
    key1 = Fernet.generate_key().decode("utf-8")
    key2 = Fernet.generate_key().decode("utf-8")
    monkeypatch.setenv("TOKEN_ENCRYPTION_KEY", key1)

    secret = "box_live_access_token_xyz_987"
    encrypted = encrypt_secret(secret)
    assert encrypted != secret
    assert secret not in encrypted
    assert decrypt_secret(encrypted) == secret

    # Wrong key fails decryption explicitly
    monkeypatch.setenv("TOKEN_ENCRYPTION_KEY", key2)
    with pytest.raises(ValueError, match="Failed to decrypt"):
        decrypt_secret(encrypted)


def test_legacy_developer_token_endpoint_removed():
    _, admin_headers = _ensure_user("box-admin@quade.io", UserRole.ADMIN)
    resp = client.post(
        "/api/v1/box/token",
        json={"developer_token": "dev-token-should-not-exist"},
        headers=admin_headers,
    )
    assert resp.status_code == 404


def test_box_oauth_rbac_and_auth_required():
    # Unauthenticated requests must fail with 401
    assert client.get("/api/v1/box/status").status_code == 401
    assert client.get("/api/v1/box/auth-url").status_code == 401
    assert client.post("/api/v1/box/refresh").status_code == 401
    assert client.delete("/api/v1/box/disconnect").status_code == 401

    # CLIENT and ENGINEER cannot manage Box OAuth
    _, client_headers = _ensure_user("box-client@quade.io", UserRole.CLIENT)
    _, eng_headers = _ensure_user("box-eng@quade.io", UserRole.ENGINEER)
    assert client.get("/api/v1/box/auth-url", headers=client_headers).status_code == 403
    assert client.get("/api/v1/box/auth-url", headers=eng_headers).status_code == 403
    assert client.post("/api/v1/box/refresh", headers=client_headers).status_code == 403
    assert client.delete("/api/v1/box/disconnect", headers=eng_headers).status_code == 403

    # Any authenticated user can inspect safe connection status
    status_resp = client.get("/api/v1/box/status", headers=client_headers)
    assert status_resp.status_code == 200
    assert status_resp.json()["connected"] is False


def test_box_oauth_full_code_exchange_and_encrypted_storage(monkeypatch):
    monkeypatch.setenv("TOKEN_ENCRYPTION_KEY", Fernet.generate_key().decode("utf-8"))
    _, admin_headers = _ensure_user("box-admin2@quade.io", UserRole.ADMIN)

    # 1. Request authorize URL & CSRF state
    auth_resp = client.get("/api/v1/box/auth-url", headers=admin_headers)
    assert auth_resp.status_code == 200
    auth_data = auth_resp.json()
    assert "https://account.box.com/api/oauth2/authorize" in auth_data["authorize_url"]
    assert "client_id=test-box-client-id" in auth_data["authorize_url"]
    state = auth_data["state"]
    assert len(state) >= 16

    # Reject bad CSRF state
    bad_cb = client.post(
        "/api/v1/box/callback",
        json={"code": "auth-code-1", "state": "wrong-state"},
        headers=admin_headers,
    )
    assert bad_cb.status_code == 400

    # Mock Box OAuth token exchange & /users/me lookup
    captured_payloads = []

    def fake_token_post(payload):
        captured_payloads.append(payload)
        return {
            "access_token": "plain_access_token_111",
            "refresh_token": "plain_refresh_token_111",
            "expires_in": 3600,
            "token_type": "bearer",
            "scope": "root_readwrite",
        }

    monkeypatch.setattr(box_oauth, "_request_box_token", fake_token_post)
    monkeypatch.setattr(
        box_oauth,
        "_fetch_box_user",
        lambda tok: {"id": "998877", "name": "Quade Service Box", "login": "box-svc@quade.io"},
    )

    # 2. Complete OAuth callback
    cb_resp = client.post(
        "/api/v1/box/callback",
        json={"code": "auth-code-1", "state": state},
        headers=admin_headers,
    )
    assert cb_resp.status_code == 200
    cb_json = cb_resp.json()
    assert cb_json["connected"] is True
    assert cb_json["has_refresh_token"] is True
    assert cb_json["external_user_email"] == "box-svc@quade.io"
    # Never leak raw tokens in API response
    assert "plain_access_token_111" not in str(cb_json)
    assert "plain_refresh_token_111" not in str(cb_json)
    assert captured_payloads[0]["grant_type"] == "authorization_code"
    assert captured_payloads[0]["code"] == "auth-code-1"

    # Replaying consumed CSRF state fails
    replay_resp = client.post(
        "/api/v1/box/callback",
        json={"code": "auth-code-2", "state": state},
        headers=admin_headers,
    )
    assert replay_resp.status_code == 400

    # Verify DB row stores ENCRYPTED tokens (not plaintext) + audit event exists
    db = SessionLocal()
    try:
        row = db.query(OAuthToken).filter(OAuthToken.provider == "box").first()
        assert row is not None
        assert row.access_token_encrypted != "plain_access_token_111"
        assert row.refresh_token_encrypted != "plain_refresh_token_111"
        assert "plain_access_token_111" not in row.access_token_encrypted
        assert decrypt_secret(row.access_token_encrypted) == "plain_access_token_111"
        assert decrypt_secret(row.refresh_token_encrypted) == "plain_refresh_token_111"
        audit = db.query(AuditEvent).filter(AuditEvent.action == "box.oauth.connected").first()
        assert audit is not None
    finally:
        db.close()


def test_proactive_expiry_refresh_and_token_rotation(monkeypatch):
    monkeypatch.setenv("TOKEN_ENCRYPTION_KEY", Fernet.generate_key().decode("utf-8"))

    # Seed expired token in DB
    db = SessionLocal()
    try:
        row = OAuthToken(
            provider="box",
            account_label="default",
            access_token_encrypted=encrypt_secret("expired_access_0"),
            refresh_token_encrypted=encrypt_secret("refresh_0"),
            expires_at=datetime.now(timezone.utc) - timedelta(seconds=30),
        )
        db.add(row)
        db.commit()
    finally:
        db.close()

    refresh_calls = []

    def fake_refresh(payload):
        refresh_calls.append(payload)
        step = len(refresh_calls)
        return {
            "access_token": f"rotated_access_{step}",
            "refresh_token": f"rotated_refresh_{step}",
            "expires_in": 3600,
            "token_type": "bearer",
        }

    monkeypatch.setattr(box_oauth, "_request_box_token", fake_refresh)

    db = SessionLocal()
    try:
        # 1. Expired token triggers automatic refresh & rotation
        token1 = box_oauth.get_valid_access_token(db)
        assert token1 == "rotated_access_1"
        assert len(refresh_calls) == 1
        assert refresh_calls[0]["grant_type"] == "refresh_token"
        assert refresh_calls[0]["refresh_token"] == "refresh_0"

        # Verify rotated refresh_token was persisted
        row = db.query(OAuthToken).filter(OAuthToken.provider == "box").first()
        assert decrypt_secret(row.refresh_token_encrypted) == "rotated_refresh_1"

        # 2. Valid non-expired token reuses cached DB token without another HTTP refresh
        token1_cached = box_oauth.get_valid_access_token(db)
        assert token1_cached == "rotated_access_1"
        assert len(refresh_calls) == 1

        # 3. Simulate expiry within leeway -> second refresh uses ROTATED refresh_token ('rotated_refresh_1')
        row.expires_at = datetime.now(timezone.utc) + timedelta(seconds=30)
        db.commit()

        token2 = box_oauth.get_valid_access_token(db)
        assert token2 == "rotated_access_2"
        assert len(refresh_calls) == 2
        assert refresh_calls[1]["refresh_token"] == "rotated_refresh_1"
    finally:
        db.close()


def test_reactive_401_retry_and_endpoint_refresh_disconnect(monkeypatch):
    monkeypatch.setenv("TOKEN_ENCRYPTION_KEY", Fernet.generate_key().decode("utf-8"))
    _, admin_headers = _ensure_user("box-pm@quade.io", UserRole.PROJECT_MANAGER)

    db = SessionLocal()
    try:
        row = OAuthToken(
            provider="box",
            account_label="default",
            access_token_encrypted=encrypt_secret("stale_but_unexpired_access"),
            refresh_token_encrypted=encrypt_secret("refresh_before_401"),
            expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
        )
        db.add(row)
        db.commit()
    finally:
        db.close()

    call_count = 0

    def fake_token_endpoint(payload):
        nonlocal call_count
        call_count += 1
        return {
            "access_token": f"fresh_after_refresh_{call_count}",
            "refresh_token": f"new_refresh_{call_count}",
            "expires_in": 3600,
            "token_type": "bearer",
        }

    monkeypatch.setattr(box_oauth, "_request_box_token", fake_token_endpoint)
    revoked_calls = []
    monkeypatch.setattr(
        box_oauth,
        "_revoke_box_token_remote",
        lambda cid, sec, tok: revoked_calls.append(tok),
    )

    # Execute callable that gets 401 on first attempt -> automatic refresh & retry
    attempts = []

    def flaky_box_api(token: str) -> str:
        attempts.append(token)
        if len(attempts) == 1:
            raise urllib.error.HTTPError(
                url="https://api.box.com/2.0/folders/0/items",
                code=401,
                msg="Unauthorized",
                hdrs=email.message.Message(),
                fp=None,
            )
        return f"ok:{token}"

    db = SessionLocal()
    try:
        result = box_oauth.execute_with_box_retry(db, flaky_box_api)
        assert result == "ok:fresh_after_refresh_1"
        assert attempts == ["stale_but_unexpired_access", "fresh_after_refresh_1"]
    finally:
        db.close()

    # Manual POST /api/v1/box/refresh endpoint rotates again
    refresh_resp = client.post("/api/v1/box/refresh", headers=admin_headers)
    assert refresh_resp.status_code == 200
    assert refresh_resp.json()["connected"] is True
    assert refresh_resp.json()["last_refreshed_at"] is not None

    # DELETE /api/v1/box/disconnect revokes and deletes token row
    disc_resp = client.delete("/api/v1/box/disconnect", headers=admin_headers)
    assert disc_resp.status_code == 200
    assert disc_resp.json() == {"connected": False, "disconnected": True}
    assert revoked_calls == ["new_refresh_2"]

    status_after = client.get("/api/v1/box/status", headers=admin_headers)
    assert status_after.status_code == 200
    assert status_after.json()["connected"] is False
