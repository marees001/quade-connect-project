"""Box OAuth 2.0 service with encrypted DB storage and automatic refresh-token rotation."""

import secrets
import threading
import urllib.error
import urllib.parse
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, Optional, Tuple, TypeVar
import os

import httpx
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.crypto import decrypt_secret, encrypt_secret
from app.core.redis_client import redis_client
from app.models.oauth_token import OAuthToken

BOX_AUTHORIZE_URL = "https://account.box.com/api/oauth2/authorize"
BOX_TOKEN_URL = "https://api.box.com/oauth2/token"
BOX_REVOKE_URL = "https://api.box.com/oauth2/revoke"
BOX_USERS_ME_URL = "https://api.box.com/2.0/users/me"
PROVIDER_NAME = "box"
REFRESH_LEEWAY_SECONDS = 120
OAUTH_STATE_TTL_SECONDS = 600

T = TypeVar("T")
_refresh_lock = threading.RLock()


class BoxOAuthError(Exception):
    """Domain error raised for Box OAuth configuration, authorization, or refresh failures."""

    def __init__(self, status_code: int, detail: str, code: Optional[str] = None):
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail
        self.code = code


def _ensure_utc(dt: Optional[datetime]) -> Optional[datetime]:
    """Normalize SQLite naive datetimes or aware datetimes to UTC."""
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _get_box_config(require_secret: bool = True) -> Tuple[str, str, str]:
    client_id = (os.getenv("BOX_CLIENT_ID") or settings.BOX_CLIENT_ID or "").strip()
    client_secret = (os.getenv("BOX_CLIENT_SECRET") or settings.BOX_CLIENT_SECRET or "").strip()
    redirect_uri = (
        os.getenv("BOX_REDIRECT_URI") or settings.BOX_REDIRECT_URI or "http://localhost:3000/dashboard/client"
    ).strip()
    if not client_id or (require_secret and not client_secret):
        raise BoxOAuthError(
            status_code=503,
            detail="Box OAuth 2.0 credentials (BOX_CLIENT_ID / BOX_CLIENT_SECRET) are not configured.",
            code="box_not_configured",
        )
    return client_id, client_secret, redirect_uri


def _request_box_token(payload: Dict[str, str]) -> Dict[str, Any]:
    """Perform a token grant or refresh POST against Box's OAuth 2.0 token endpoint."""
    try:
        response = httpx.post(
            BOX_TOKEN_URL,
            data=payload,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            timeout=15.0,
        )
    except httpx.HTTPError as exc:
        raise BoxOAuthError(502, f"Network error contacting Box OAuth server: {exc}", code="box_network_error") from exc

    if response.status_code >= 400:
        err_code = "box_oauth_error"
        err_desc = response.text
        try:
            err_json = response.json()
            err_code = err_json.get("error", err_code)
            err_desc = err_json.get("error_description") or err_json.get("message") or response.text
        except Exception:
            pass
        status = 401 if err_code == "invalid_grant" or response.status_code == 401 else 400
        raise BoxOAuthError(status, f"Box OAuth error ({err_code}): {err_desc}", code=err_code)

    return response.json()


def _fetch_box_user(access_token: str) -> Optional[Dict[str, Any]]:
    """Best-effort fetch of the connected Box user's profile."""
    try:
        response = httpx.get(
            BOX_USERS_ME_URL,
            headers={"Authorization": f"Bearer {access_token}"},
            timeout=10.0,
        )
        if response.status_code == 200:
            return response.json()
    except Exception:
        pass
    return None


def _revoke_box_token_remote(client_id: str, client_secret: str, token: str) -> None:
    """Best-effort remote revocation when disconnecting Box."""
    if not token or not client_id or not client_secret:
        return
    try:
        httpx.post(
            BOX_REVOKE_URL,
            data={
                "client_id": client_id,
                "client_secret": client_secret,
                "token": token,
            },
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            timeout=10.0,
        )
    except Exception:
        pass


def create_oauth_state(user_id: str) -> str:
    """Generate and cache a single-use CSRF state token bound to the initiating user."""
    state = secrets.token_urlsafe(32)
    redis_client.set_otp(
        f"box:oauth:state:{state}",
        {"user_id": str(user_id), "consumed": False},
        expiry_seconds=OAUTH_STATE_TTL_SECONDS,
    )
    return state


def consume_oauth_state(state: Optional[str], user_id: str) -> None:
    """Validate and consume a CSRF OAuth state token."""
    if not state or not state.strip():
        raise BoxOAuthError(400, "Missing OAuth state parameter.", code="invalid_state")
    cache_key = f"box:oauth:state:{state.strip()}"
    cached = redis_client.get_otp(cache_key)
    if not cached or cached.get("consumed") is True or cached.get("user_id") != str(user_id):
        raise BoxOAuthError(400, "Invalid, expired, or already-used OAuth state parameter.", code="invalid_state")
    redis_client.delete_otp(cache_key)


def build_authorize_url(state: str, redirect_uri: Optional[str] = None) -> Tuple[str, str]:
    """Construct the Box OAuth 2.0 authorization URL and resolved redirect_uri."""
    client_id, _, default_redirect = _get_box_config(require_secret=False)
    resolved_redirect = (redirect_uri or default_redirect).strip()
    query = urllib.parse.urlencode(
        {
            "response_type": "code",
            "client_id": client_id,
            "redirect_uri": resolved_redirect,
            "state": state,
        }
    )
    return f"{BOX_AUTHORIZE_URL}?{query}", resolved_redirect


def _upsert_token_row(
    db: Session,
    tokens: Dict[str, Any],
    account_label: str = "default",
    connected_by_user_id: Optional[str] = None,
    box_user: Optional[Dict[str, Any]] = None,
    fallback_refresh_token: Optional[str] = None,
    is_refresh: bool = False,
) -> OAuthToken:
    access_token = tokens.get("access_token")
    refresh_token = tokens.get("refresh_token") or fallback_refresh_token
    if not access_token or not refresh_token:
        raise BoxOAuthError(
            502,
            "Box OAuth response did not include required access_token and refresh_token.",
            code="incomplete_token_response",
        )

    expires_in = int(tokens.get("expires_in", 3600) or 3600)
    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(seconds=expires_in)

    row = (
        db.query(OAuthToken)
        .filter(OAuthToken.provider == PROVIDER_NAME, OAuthToken.account_label == account_label)
        .first()
    )
    if row is None:
        row = OAuthToken(
            provider=PROVIDER_NAME,
            account_label=account_label,
            connected_by_user_id=connected_by_user_id,
        )
        db.add(row)

    row.access_token_encrypted = encrypt_secret(access_token)
    row.refresh_token_encrypted = encrypt_secret(refresh_token)
    row.token_type = str(tokens.get("token_type") or "bearer")
    if tokens.get("scope") is not None:
        row.scope = str(tokens.get("scope"))
    row.expires_at = expires_at
    if connected_by_user_id:
        row.connected_by_user_id = connected_by_user_id
    if is_refresh:
        row.last_refreshed_at = now
    if box_user:
        row.external_user_id = str(box_user.get("id") or "") or row.external_user_id
        row.external_user_email = box_user.get("login") or row.external_user_email
        row.external_user_name = box_user.get("name") or row.external_user_name

    db.commit()
    db.refresh(row)
    return row


def exchange_code_for_tokens(
    db: Session,
    code: str,
    redirect_uri: Optional[str] = None,
    connected_by_user_id: Optional[str] = None,
    account_label: str = "default",
) -> OAuthToken:
    """Exchange an authorization code for encrypted Box access and rotating refresh tokens."""
    if not code or not code.strip():
        raise BoxOAuthError(400, "Missing Box authorization code.", code="missing_code")

    client_id, client_secret, default_redirect = _get_box_config(require_secret=True)
    resolved_redirect = (redirect_uri or default_redirect).strip()

    tokens = _request_box_token(
        {
            "grant_type": "authorization_code",
            "code": code.strip(),
            "client_id": client_id,
            "client_secret": client_secret,
            "redirect_uri": resolved_redirect,
        }
    )
    box_user = _fetch_box_user(tokens["access_token"]) if tokens.get("access_token") else None
    return _upsert_token_row(
        db=db,
        tokens=tokens,
        account_label=account_label,
        connected_by_user_id=connected_by_user_id,
        box_user=box_user,
        is_refresh=False,
    )


def refresh_box_token(
    db: Session,
    account_label: str = "default",
    force: bool = True,
) -> OAuthToken:
    """Refresh Box OAuth tokens with mutex locking and immediate single-use refresh rotation."""
    client_id, client_secret, _ = _get_box_config(require_secret=True)

    with _refresh_lock:
        row = (
            db.query(OAuthToken)
            .filter(OAuthToken.provider == PROVIDER_NAME, OAuthToken.account_label == account_label)
            .first()
        )
        if row is None:
            raise BoxOAuthError(404, "Box integration is not connected.", code="box_not_connected")

        db.refresh(row)
        now = datetime.now(timezone.utc)
        expires_at = _ensure_utc(row.expires_at)
        if not force and expires_at and expires_at > now + timedelta(seconds=REFRESH_LEEWAY_SECONDS):
            return row

        current_refresh_token = decrypt_secret(row.refresh_token_encrypted)
        if not current_refresh_token:
            raise BoxOAuthError(
                401,
                "Stored Box refresh token is missing; reconnect Box via OAuth 2.0.",
                code="missing_refresh_token",
            )

        tokens = _request_box_token(
            {
                "grant_type": "refresh_token",
                "refresh_token": current_refresh_token,
                "client_id": client_id,
                "client_secret": client_secret,
            }
        )
        return _upsert_token_row(
            db=db,
            tokens=tokens,
            account_label=account_label,
            fallback_refresh_token=current_refresh_token,
            is_refresh=True,
        )


def get_valid_access_token(
    db: Session,
    account_label: str = "default",
    force_refresh: bool = False,
) -> str:
    """Return a decrypted Box access token, proactively refreshing when expired or near expiry."""
    row = (
        db.query(OAuthToken)
        .filter(OAuthToken.provider == PROVIDER_NAME, OAuthToken.account_label == account_label)
        .first()
    )
    if row is None:
        raise BoxOAuthError(
            status_code=404,
            detail="Box OAuth is not connected. Authorize Box in Admin Settings first.",
            code="box_not_connected",
        )

    now = datetime.now(timezone.utc)
    expires_at = _ensure_utc(row.expires_at)
    needs_refresh = force_refresh or (expires_at is None) or (
        expires_at <= now + timedelta(seconds=REFRESH_LEEWAY_SECONDS)
    )
    if needs_refresh:
        row = refresh_box_token(db, account_label=account_label, force=force_refresh)

    return decrypt_secret(row.access_token_encrypted)


def execute_with_box_retry(
    db: Session,
    fn: Callable[[str], T],
    account_label: str = "default",
) -> T:
    """Execute a Box API callable with proactive refresh and a single reactive 401 refresh retry."""
    access_token = get_valid_access_token(db, account_label=account_label, force_refresh=False)
    try:
        return fn(access_token)
    except urllib.error.HTTPError as exc:
        if exc.code != 401:
            raise
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code != 401:
            raise
    except BoxOAuthError as exc:
        if exc.status_code != 401:
            raise

    refreshed_token = get_valid_access_token(db, account_label=account_label, force_refresh=True)
    return fn(refreshed_token)


def get_box_connection_status(db: Session, account_label: str = "default") -> Dict[str, Any]:
    """Return safe Box OAuth connection metadata without ever exposing token values."""
    client_id = (os.getenv("BOX_CLIENT_ID") or settings.BOX_CLIENT_ID or "").strip()
    client_secret = (os.getenv("BOX_CLIENT_SECRET") or settings.BOX_CLIENT_SECRET or "").strip()
    redirect_uri = (
        os.getenv("BOX_REDIRECT_URI") or settings.BOX_REDIRECT_URI or "http://localhost:3000/dashboard/client"
    ).strip()

    row = (
        db.query(OAuthToken)
        .filter(OAuthToken.provider == PROVIDER_NAME, OAuthToken.account_label == account_label)
        .first()
    )
    if row is None:
        return {
            "provider": PROVIDER_NAME,
            "account_label": account_label,
            "connected": False,
            "oauth_configured": bool(client_id and client_secret),
            "client_id": client_id or None,
            "redirect_uri": redirect_uri,
            "has_refresh_token": False,
            "expires_at": None,
            "expires_in_seconds": 0,
            "needs_refresh": False,
            "last_refreshed_at": None,
            "external_user_id": None,
            "external_user_email": None,
            "external_user_name": None,
            "message": "Box is not connected. Authorize via Box OAuth 2.0.",
        }

    now = datetime.now(timezone.utc)
    expires_at = _ensure_utc(row.expires_at)
    remaining = max(0, int((expires_at - now).total_seconds())) if expires_at else 0
    needs_refresh = remaining <= REFRESH_LEEWAY_SECONDS

    return {
        "provider": PROVIDER_NAME,
        "account_label": row.account_label,
        "connected": True,
        "oauth_configured": bool(client_id and client_secret),
        "client_id": client_id or None,
        "redirect_uri": redirect_uri,
        "has_refresh_token": bool(row.refresh_token_encrypted),
        "expires_at": expires_at.isoformat() if expires_at else None,
        "expires_in_seconds": remaining,
        "needs_refresh": needs_refresh,
        "last_refreshed_at": (
            _ensure_utc(row.last_refreshed_at).isoformat() if row.last_refreshed_at else None
        ),
        "external_user_id": row.external_user_id,
        "external_user_email": row.external_user_email,
        "external_user_name": row.external_user_name,
        "message": (
            f"Connected to Box as {row.external_user_name or 'Box Account'}"
            + (f" ({row.external_user_email})" if row.external_user_email else "")
        ),
    }


def disconnect_box(db: Session, account_label: str = "default") -> bool:
    """Revoke Box tokens best-effort remotely and remove the encrypted DB record."""
    row = (
        db.query(OAuthToken)
        .filter(OAuthToken.provider == PROVIDER_NAME, OAuthToken.account_label == account_label)
        .first()
    )
    if row is None:
        return False

    client_id = (os.getenv("BOX_CLIENT_ID") or settings.BOX_CLIENT_ID or "").strip()
    client_secret = (os.getenv("BOX_CLIENT_SECRET") or settings.BOX_CLIENT_SECRET or "").strip()
    try:
        token_to_revoke = decrypt_secret(row.refresh_token_encrypted) or decrypt_secret(row.access_token_encrypted)
        _revoke_box_token_remote(client_id, client_secret, token_to_revoke)
    except Exception:
        pass

    db.delete(row)
    db.commit()
    return True
