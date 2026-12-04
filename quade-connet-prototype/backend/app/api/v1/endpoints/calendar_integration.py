"""Isolated Calendar Plugins API (One-Way Push to Google Calendar / Outlook)."""

import os
from typing import Optional
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import RedirectResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.dependencies.auth import get_current_user
from app.models.calendar import CalendarConnection
from app.models.user import User
from app.services.calendar_sync_service import (
    create_oauth_auth_url,
    disconnect_calendar,
    handle_oauth_callback,
    sync_connection_push_only,
)

router = APIRouter(prefix="/calendar", tags=["Calendar Plugins (One-Way Push)"])

SUPPORTED_PROVIDERS = {"google", "outlook"}


class CalendarPreferencesUpdate(BaseModel):
    include_project_name: Optional[bool] = None
    include_client_name: Optional[bool] = None
    timezone: Optional[str] = None


class DisconnectRequest(BaseModel):
    provider: Optional[str] = None


def _validate_provider(provider: str) -> str:
    p = provider.lower().strip()
    if p not in SUPPORTED_PROVIDERS:
        raise HTTPException(status_code=400, detail="Unsupported calendar provider. Use 'google' or 'outlook'.")
    return p


@router.get("/connect/{provider}")
def connect_calendar(
    provider: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Return OAuth2 authorization URL for the current user's calendar."""
    prov = _validate_provider(provider)
    return create_oauth_auth_url(db, current_user, prov)


@router.get("/callback/{provider}")
def calendar_oauth_callback(
    provider: str,
    code: Optional[str] = Query(None),
    state: Optional[str] = Query(None),
    error: Optional[str] = Query(None),
    db: Session = Depends(get_db),
):
    """OAuth2 callback: verify CSRF state, exchange code, encrypt tokens, redirect to UI."""
    prov = _validate_provider(provider)
    vercel_host = (os.getenv("VERCEL_PROJECT_PRODUCTION_URL") or os.getenv("VERCEL_URL") or "").strip()
    default_frontend = f"https://{vercel_host}" if vercel_host else "http://127.0.0.1:3000"
    frontend_url = os.getenv("FRONTEND_URL", default_frontend).rstrip("/")
    redirect_base = f"{frontend_url}/dashboard/employee"

    if error or not code or not state:
        params = urlencode({"calendar_status": "error", "provider": prov, "reason": error or "missing_code_or_state"})
        return RedirectResponse(url=f"{redirect_base}?{params}")

    try:
        handle_oauth_callback(db, prov, code, state)
        params = urlencode({"calendar_status": "connected", "provider": prov})
        return RedirectResponse(url=f"{redirect_base}?{params}")
    except Exception as exc:
        params = urlencode({"calendar_status": "error", "provider": prov, "reason": str(exc)})
        return RedirectResponse(url=f"{redirect_base}?{params}")


@router.post("/disconnect")
def disconnect_user_calendar(
    payload: Optional[DisconnectRequest] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Disconnect and delete stored OAuth tokens for the current user."""
    provider = _validate_provider(payload.provider) if payload and payload.provider else None
    removed = disconnect_calendar(db, current_user, provider)
    return {"disconnected": removed, "provider": provider or "all"}


@router.get("/status")
def get_calendar_status(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Return calendar connection status for the current user only (never exposes tokens)."""
    connections = (
        db.query(CalendarConnection)
        .filter(CalendarConnection.user_id == current_user.id, CalendarConnection.revoked.is_(False))
        .all()
    )
    return {
        "timezone": current_user.timezone or "UTC",
        "connections": [
            {
                "id": c.id,
                "provider": c.provider,
                "scopes": c.scopes or [],
                "include_project_name": c.include_project_name,
                "include_client_name": c.include_client_name,
                "connected_at": c.connected_at.isoformat() if c.connected_at else None,
                "last_sync_at": c.last_sync_at.isoformat() if c.last_sync_at else None,
                "token_expired": c.token_expired,
            }
            for c in connections
        ],
    }


@router.patch("/preferences")
def update_calendar_preferences(
    payload: CalendarPreferencesUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Update privacy toggles and per-user timezone for calendar event rendering."""
    if payload.timezone is not None:
        current_user.timezone = payload.timezone.strip() or "UTC"

    connections = (
        db.query(CalendarConnection)
        .filter(CalendarConnection.user_id == current_user.id, CalendarConnection.revoked.is_(False))
        .all()
    )
    for conn in connections:
        if payload.include_project_name is not None:
            conn.include_project_name = payload.include_project_name
        if payload.include_client_name is not None:
            conn.include_client_name = payload.include_client_name

    db.commit()
    return {"status": "updated", "timezone": current_user.timezone}


@router.post("/sync-now")
def sync_calendar_now(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Trigger an immediate one-way push sync for the current user's calendar connections."""
    connections = (
        db.query(CalendarConnection)
        .filter(CalendarConnection.user_id == current_user.id, CalendarConnection.revoked.is_(False))
        .all()
    )
    if not connections:
        raise HTTPException(status_code=404, detail="No active calendar connection found.")

    results = {}
    for conn in connections:
        results[conn.provider] = sync_connection_push_only(db, conn)
    return {"status": "synced", "results": results}
