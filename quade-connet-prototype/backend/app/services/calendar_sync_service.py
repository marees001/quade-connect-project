"""Isolated one-way Calendar Push Sync Service (QUADE CONNECT -> Google Calendar / Outlook).

HARD CONSTRAINTS:
- ONE-WAY PUSH ONLY. No pull-sync, no reading external personal events.
- Minimal OAuth scopes:
  - Google: https://www.googleapis.com/auth/calendar.events
  - Outlook: Calendars.ReadWrite
- Tokens encrypted at rest via Fernet (app.core.crypto). Never log token values.
"""

import hashlib
import logging
import os
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

import httpx
from sqlalchemy.orm import Session

from app.core.audit import log_audit_event
from app.core.crypto import decrypt_secret, encrypt_secret
from app.models.calendar import CalendarConnection, CalendarEventLink, CalendarOAuthState
from app.models.operations import WorkOrder
from app.models.project import Customer, Project
from app.models.task import Task
from app.models.user import User

logger = logging.getLogger("quade.calendar_sync")

GOOGLE_SCOPES = ["https://www.googleapis.com/auth/calendar.events"]
OUTLOOK_SCOPES = ["Calendars.ReadWrite"]

COMPLETED_WORK_ORDER_STATUSES = {"completed", "cancelled", "archived", "done"}
COMPLETED_TASK_STATUSES = {"done", "completed", "cancelled", "archived"}


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _default_public_base_url(fallback: str) -> str:
    vercel_host = (
        os.getenv("VERCEL_PROJECT_PRODUCTION_URL")
        or os.getenv("VERCEL_URL")
        or ""
    ).strip()
    if vercel_host:
        return f"https://{vercel_host}" if not vercel_host.startswith("http") else vercel_host.rstrip("/")
    return fallback


def _get_oauth_config(provider: str) -> Dict[str, str]:
    backend_url = os.getenv(
        "BACKEND_PUBLIC_URL",
        _default_public_base_url("http://127.0.0.1:8000"),
    ).rstrip("/")
    if provider == "google":
        return {
            "client_id": os.getenv("GOOGLE_CALENDAR_CLIENT_ID", ""),
            "client_secret": os.getenv("GOOGLE_CALENDAR_CLIENT_SECRET", ""),
            "auth_url": "https://accounts.google.com/o/oauth2/v2/auth",
            "token_url": "https://oauth2.googleapis.com/token",
            "redirect_uri": f"{backend_url}/api/v1/calendar/callback/google",
        }
    if provider == "outlook":
        return {
            "client_id": os.getenv("OUTLOOK_CALENDAR_CLIENT_ID", ""),
            "client_secret": os.getenv("OUTLOOK_CALENDAR_CLIENT_SECRET", ""),
            "auth_url": "https://login.microsoftonline.com/common/oauth2/v2.0/authorize",
            "token_url": "https://login.microsoftonline.com/common/oauth2/v2.0/token",
            "redirect_uri": f"{backend_url}/api/v1/calendar/callback/outlook",
        }
    raise ValueError(f"Unsupported calendar provider: {provider}")


def create_oauth_auth_url(db: Session, user: User, provider: str) -> Dict[str, str]:
    """Generate an OAuth2 authorization URL with CSRF state stored in DB."""
    provider = provider.lower().strip()
    cfg = _get_oauth_config(provider)
    state = secrets.token_urlsafe(32)
    expires_at = _utc_now() + timedelta(minutes=15)

    db.add(
        CalendarOAuthState(
            state=state,
            user_id=user.id,
            provider=provider,
            expires_at=expires_at,
        )
    )
    db.commit()

    if provider == "google":
        params = {
            "client_id": cfg["client_id"],
            "redirect_uri": cfg["redirect_uri"],
            "response_type": "code",
            "scope": " ".join(GOOGLE_SCOPES),
            "access_type": "offline",
            "prompt": "consent",
            "state": state,
        }
    else:
        params = {
            "client_id": cfg["client_id"],
            "redirect_uri": cfg["redirect_uri"],
            "response_type": "code",
            "scope": " ".join(OUTLOOK_SCOPES),
            "response_mode": "query",
            "state": state,
        }

    return {"auth_url": f"{cfg['auth_url']}?{urlencode(params)}", "state": state, "provider": provider}


def handle_oauth_callback(
    db: Session,
    provider: str,
    code: str,
    state: str,
) -> CalendarConnection:
    """Verify CSRF state, exchange code for tokens, encrypt at rest, and persist connection."""
    provider = provider.lower().strip()
    state_row = (
        db.query(CalendarOAuthState)
        .filter(CalendarOAuthState.state == state, CalendarOAuthState.provider == provider)
        .first()
    )
    if not state_row:
        raise ValueError("Invalid or unknown OAuth state parameter.")
    if state_row.expires_at.replace(tzinfo=timezone.utc) < _utc_now():
        db.delete(state_row)
        db.commit()
        raise ValueError("OAuth state expired. Please retry connecting.")

    user = db.query(User).filter(User.id == state_row.user_id).first()
    if not user:
        raise ValueError("User not found for OAuth state.")

    db.delete(state_row)
    cfg = _get_oauth_config(provider)

    # Exchange authorization code for tokens
    with httpx.Client(timeout=15.0) as client:
        resp = client.post(
            cfg["token_url"],
            data={
                "client_id": cfg["client_id"],
                "client_secret": cfg["client_secret"],
                "code": code,
                "redirect_uri": cfg["redirect_uri"],
                "grant_type": "authorization_code",
            },
        )
        if resp.status_code >= 400:
            raise ValueError(f"OAuth token exchange failed with status {resp.status_code}.")
        token_data = resp.json()

    access_token = token_data.get("access_token", "")
    refresh_token = token_data.get("refresh_token", "")
    expires_in = int(token_data.get("expires_in", 3600))
    if not access_token:
        raise ValueError("OAuth provider did not return an access_token.")

    scopes = GOOGLE_SCOPES if provider == "google" else OUTLOOK_SCOPES
    conn = (
        db.query(CalendarConnection)
        .filter(CalendarConnection.user_id == user.id, CalendarConnection.provider == provider)
        .first()
    )
    if not conn:
        conn = CalendarConnection(
            user_id=user.id,
            provider=provider,
            encrypted_access_token=encrypt_secret(access_token),
            encrypted_refresh_token=encrypt_secret(refresh_token) if refresh_token else None,
            token_expires_at=_utc_now() + timedelta(seconds=expires_in),
            scopes=scopes,
            revoked=False,
            token_expired=False,
        )
        db.add(conn)
    else:
        conn.encrypted_access_token = encrypt_secret(access_token)
        if refresh_token:
            conn.encrypted_refresh_token = encrypt_secret(refresh_token)
        conn.token_expires_at = _utc_now() + timedelta(seconds=expires_in)
        conn.scopes = scopes
        conn.revoked = False
        conn.token_expired = False
        conn.connected_at = _utc_now()

    log_audit_event(
        db=db,
        user=user,
        action="calendar.connected",
        entity_type="calendar_connection",
        entity_id=conn.id or f"{user.id}:{provider}",
        detail={"provider": provider, "scopes": scopes},
    )
    db.commit()
    db.refresh(conn)
    return conn


def disconnect_calendar(db: Session, user: User, provider: Optional[str] = None) -> int:
    """Delete/revoke stored tokens for the current user and stop future pushes."""
    query = db.query(CalendarConnection).filter(CalendarConnection.user_id == user.id)
    if provider:
        query = query.filter(CalendarConnection.provider == provider.lower().strip())
    connections = query.all()
    count = 0
    for conn in connections:
        prov = conn.provider
        conn_id = conn.id
        db.delete(conn)
        log_audit_event(
            db=db,
            user=user,
            action="calendar.disconnected",
            entity_type="calendar_connection",
            entity_id=conn_id,
            detail={"provider": prov},
        )
        count += 1
    db.commit()
    return count


def _refresh_access_token(db: Session, conn: CalendarConnection, user: User) -> Optional[str]:
    """Refresh OAuth access token if expired; log audit event on failure."""
    if not conn.encrypted_refresh_token:
        conn.token_expired = True
        log_audit_event(
            db=db,
            user=user,
            action="calendar.token_refresh_failed",
            entity_type="calendar_connection",
            entity_id=conn.id,
            detail={"provider": conn.provider, "reason": "missing_refresh_token"},
        )
        db.commit()
        return None

    cfg = _get_oauth_config(conn.provider)
    refresh_token = decrypt_secret(conn.encrypted_refresh_token)
    try:
        with httpx.Client(timeout=15.0) as client:
            resp = client.post(
                cfg["token_url"],
                data={
                    "client_id": cfg["client_id"],
                    "client_secret": cfg["client_secret"],
                    "refresh_token": refresh_token,
                    "grant_type": "refresh_token",
                },
            )
        if resp.status_code >= 400:
            raise RuntimeError(f"HTTP {resp.status_code}")
        data = resp.json()
        new_access = data.get("access_token")
        if not new_access:
            raise RuntimeError("No access_token in refresh response")
        conn.encrypted_access_token = encrypt_secret(new_access)
        if data.get("refresh_token"):
            conn.encrypted_refresh_token = encrypt_secret(data["refresh_token"])
        conn.token_expires_at = _utc_now() + timedelta(seconds=int(data.get("expires_in", 3600)))
        conn.token_expired = False
        db.commit()
        return new_access
    except Exception as exc:
        logger.warning("Calendar token refresh failed for connection %s (%s)", conn.id, type(exc).__name__)
        conn.token_expired = True
        log_audit_event(
            db=db,
            user=user,
            action="calendar.token_refresh_failed",
            entity_type="calendar_connection",
            entity_id=conn.id,
            detail={"provider": conn.provider, "reason": type(exc).__name__},
        )
        db.commit()
        return None


def _get_valid_access_token(db: Session, conn: CalendarConnection, user: User) -> Optional[str]:
    if conn.revoked or conn.token_expired:
        return None
    if conn.token_expires_at:
        exp = conn.token_expires_at
        if exp.tzinfo is None:
            exp = exp.replace(tzinfo=timezone.utc)
        if exp <= _utc_now() + timedelta(minutes=2):
            return _refresh_access_token(db, conn, user)
    return decrypt_secret(conn.encrypted_access_token)


def build_event_title(
    base_label: str,
    conn: CalendarConnection,
    project_name: Optional[str] = None,
    client_name: Optional[str] = None,
) -> str:
    """Build privacy-preserving event title. Never leaks client name unless explicitly enabled."""
    title = f"QUADE: {base_label}"
    parts: List[str] = []
    if conn.include_project_name and project_name:
        parts.append(project_name)
    if conn.include_client_name and client_name:
        parts.append(client_name)
    if parts:
        title = f"{title} ({' - '.join(parts)})"
    return title


def _render_utc_date_in_user_tz(due_date: Any, user_tz: str) -> Dict[str, str]:
    """Render a UTC date/datetime into the user's configured timezone."""
    try:
        tz = ZoneInfo(user_tz or "UTC")
    except Exception:
        tz = ZoneInfo("UTC")

    if isinstance(due_date, datetime):
        dt_utc = due_date if due_date.tzinfo else due_date.replace(tzinfo=timezone.utc)
    else:
        dt_utc = datetime(due_date.year, due_date.month, due_date.day, 9, 0, 0, tzinfo=timezone.utc)

    local_start = dt_utc.astimezone(tz)
    local_end = local_start + timedelta(hours=1)
    return {
        "start_iso": local_start.isoformat(),
        "end_iso": local_end.isoformat(),
        "timezone": str(tz),
    }


def _compute_checksum(title: str, start_iso: str, end_iso: str) -> str:
    payload = f"{title}|{start_iso}|{end_iso}".encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _push_event_to_provider(
    provider: str,
    access_token: str,
    title: str,
    start_iso: str,
    end_iso: str,
    tz_name: str,
    external_event_id: Optional[str] = None,
) -> str:
    """One-way push (create or update) to Google Calendar or Outlook."""
    headers = {"Authorization": f"Bearer {access_token}", "Content-Type": "application/json"}
    with httpx.Client(timeout=15.0) as client:
        if provider == "google":
            body = {
                "summary": title,
                "start": {"dateTime": start_iso, "timeZone": tz_name},
                "end": {"dateTime": end_iso, "timeZone": tz_name},
            }
            if external_event_id:
                resp = client.patch(
                    f"https://www.googleapis.com/calendar/v3/calendars/primary/events/{external_event_id}",
                    headers=headers,
                    json=body,
                )
            else:
                resp = client.post(
                    "https://www.googleapis.com/calendar/v3/calendars/primary/events",
                    headers=headers,
                    json=body,
                )
            resp.raise_for_status()
            return resp.json()["id"]

        # Outlook (Microsoft Graph)
        body = {
            "subject": title,
            "start": {"dateTime": start_iso, "timeZone": tz_name},
            "end": {"dateTime": end_iso, "timeZone": tz_name},
        }
        if external_event_id:
            resp = client.patch(
                f"https://graph.microsoft.com/v1.0/me/events/{external_event_id}",
                headers=headers,
                json=body,
            )
        else:
            resp = client.post(
                "https://graph.microsoft.com/v1.0/me/events",
                headers=headers,
                json=body,
            )
        resp.raise_for_status()
        return resp.json()["id"]


def _delete_event_from_provider(provider: str, access_token: str, external_event_id: str) -> None:
    headers = {"Authorization": f"Bearer {access_token}"}
    with httpx.Client(timeout=15.0) as client:
        if provider == "google":
            resp = client.delete(
                f"https://www.googleapis.com/calendar/v3/calendars/primary/events/{external_event_id}",
                headers=headers,
            )
        else:
            resp = client.delete(
                f"https://graph.microsoft.com/v1.0/me/events/{external_event_id}",
                headers=headers,
            )
        if resp.status_code not in (200, 204, 404, 410):
            resp.raise_for_status()


def sync_connection_push_only(db: Session, conn: CalendarConnection) -> Dict[str, int]:
    """Push-only sync for a single user's calendar connection.

    - Pushes WorkOrder due dates and Task due dates assigned to the user.
    - Updates existing events via external_event_id when checksum changes.
    - Deletes external events when the entity is completed.
    - Never creates duplicates (deduped by connection_id + entity_type + entity_id).
    """
    stats = {"created": 0, "updated": 0, "deleted": 0, "skipped": 0}
    user = db.query(User).filter(User.id == conn.user_id).first()
    if not user or conn.revoked:
        return stats

    access_token = _get_valid_access_token(db, conn, user)
    if not access_token:
        return stats

    # Collect entities for this user
    desired_entities: Dict[tuple, Dict[str, Any]] = {}

    work_orders = (
        db.query(WorkOrder)
        .filter(WorkOrder.assigned_to == user.id, WorkOrder.due_date.isnot(None))
        .all()
    )
    for wo in work_orders:
        is_completed = (wo.status or "").strip().lower() in COMPLETED_WORK_ORDER_STATUSES
        if is_completed:
            continue
        proj = db.query(Project).filter(Project.id == wo.project_id).first() if wo.project_id else None
        cust = db.query(Customer).filter(Customer.id == proj.customer_id).first() if proj and proj.customer_id else None
        is_qc = (wo.qc_status or "").strip().lower() in {"ready for qc", "in review"}
        entity_type = "qc_review" if is_qc else "work_order"
        label = "QC Review" if is_qc else "Work Order due"
        desired_entities[(entity_type, wo.id)] = {
            "title": build_event_title(label, conn, proj.name if proj else None, cust.name if cust else None),
            "due_date": wo.due_date,
        }

    tasks = (
        db.query(Task)
        .filter(Task.assigned_user_id == user.id, Task.due_date.isnot(None))
        .all()
    )
    for task in tasks:
        if (task.status or "").strip().lower() in COMPLETED_TASK_STATUSES:
            continue
        proj = db.query(Project).filter(Project.id == task.project_id).first() if task.project_id else None
        cust = db.query(Customer).filter(Customer.id == proj.customer_id).first() if proj and proj.customer_id else None
        desired_entities[("task", task.id)] = {
            "title": build_event_title("Task due", conn, proj.name if proj else None, cust.name if cust else None),
            "due_date": task.due_date,
        }

    existing_links = db.query(CalendarEventLink).filter(CalendarEventLink.connection_id == conn.id).all()
    link_map = {(lnk.entity_type, lnk.entity_id): lnk for lnk in existing_links}

    # 1. Delete events for completed/removed entities
    for key, link in list(link_map.items()):
        if key not in desired_entities:
            try:
                _delete_event_from_provider(conn.provider, access_token, link.external_event_id)
                db.delete(link)
                stats["deleted"] += 1
            except Exception as exc:
                logger.warning("Failed to delete calendar event %s: %s", link.id, type(exc).__name__)

    # 2. Create or update desired events
    for key, item in desired_entities.items():
        entity_type, entity_id = key
        rendered = _render_utc_date_in_user_tz(item["due_date"], user.timezone)
        checksum = _compute_checksum(item["title"], rendered["start_iso"], rendered["end_iso"])
        existing = link_map.get(key)

        if existing and existing.checksum == checksum:
            stats["skipped"] += 1
            continue

        try:
            ext_id = _push_event_to_provider(
                provider=conn.provider,
                access_token=access_token,
                title=item["title"],
                start_iso=rendered["start_iso"],
                end_iso=rendered["end_iso"],
                tz_name=rendered["timezone"],
                external_event_id=existing.external_event_id if existing else None,
            )
            if existing:
                existing.checksum = checksum
                existing.last_pushed_at = _utc_now()
                stats["updated"] += 1
            else:
                db.add(
                    CalendarEventLink(
                        connection_id=conn.id,
                        entity_type=entity_type,
                        entity_id=entity_id,
                        external_event_id=ext_id,
                        last_pushed_at=_utc_now(),
                        checksum=checksum,
                    )
                )
                stats["created"] += 1
        except Exception as exc:
            logger.warning("Failed to push calendar event for %s/%s: %s", entity_type, entity_id, type(exc).__name__)

    conn.last_sync_at = _utc_now()
    db.commit()
    return stats


def sync_all_active_connections(db: Session) -> Dict[str, int]:
    """Scheduled 15-minute job: push updates for all active, non-revoked connections."""
    connections = (
        db.query(CalendarConnection)
        .filter(CalendarConnection.revoked.is_(False), CalendarConnection.token_expired.is_(False))
        .all()
    )
    totals = {"connections": 0, "created": 0, "updated": 0, "deleted": 0, "skipped": 0}
    for conn in connections:
        res = sync_connection_push_only(db, conn)
        totals["connections"] += 1
        totals["created"] += res["created"]
        totals["updated"] += res["updated"]
        totals["deleted"] += res["deleted"]
        totals["skipped"] += res["skipped"]
    return totals
