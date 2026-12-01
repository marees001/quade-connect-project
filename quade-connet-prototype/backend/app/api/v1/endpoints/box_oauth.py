from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.v1.endpoints.auth import get_current_user
from app.core.database import get_db
from app.core.permissions import record_audit, require_roles
from app.models.user import User, UserRole
from app.services import box_oauth

router = APIRouter()

BOX_ADMIN_ROLES = {UserRole.ADMIN, UserRole.PROJECT_MANAGER, UserRole.OPERATIONS_HEAD}


class BoxOAuthCallbackRequest(BaseModel):
    code: str = Field(..., min_length=1)
    state: str = Field(..., min_length=1)
    redirect_uri: Optional[str] = None
    account_label: str = "default"


class BoxRefreshRequest(BaseModel):
    account_label: str = "default"


@router.get("/auth-url")
def get_box_auth_url(
    redirect_uri: Optional[str] = Query(default=None),
    current_user: User = Depends(get_current_user),
):
    """Generate a CSRF-protected Box OAuth 2.0 authorization URL for Admin/PM users."""
    require_roles(current_user, BOX_ADMIN_ROLES)
    try:
        state = box_oauth.create_oauth_state(current_user.id)
        authorize_url, resolved_redirect = box_oauth.build_authorize_url(state, redirect_uri=redirect_uri)
        return {
            "authorize_url": authorize_url,
            "state": state,
            "redirect_uri": resolved_redirect,
        }
    except box_oauth.BoxOAuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail)


@router.post("/callback")
def handle_box_oauth_callback(
    payload: BoxOAuthCallbackRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Exchange a Box OAuth 2.0 authorization code and store encrypted access/refresh tokens in DB."""
    require_roles(current_user, BOX_ADMIN_ROLES)
    try:
        box_oauth.consume_oauth_state(payload.state, current_user.id)
        row = box_oauth.exchange_code_for_tokens(
            db=db,
            code=payload.code,
            redirect_uri=payload.redirect_uri,
            connected_by_user_id=current_user.id,
            account_label=payload.account_label,
        )
        record_audit(
            db,
            current_user,
            action="box.oauth.connected",
            entity_type="oauth_token",
            entity_id=row.id,
            detail={
                "provider": "box",
                "account_label": row.account_label,
                "external_user_email": row.external_user_email,
            },
        )
        db.commit()
        return box_oauth.get_box_connection_status(db, account_label=payload.account_label)
    except box_oauth.BoxOAuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail)


@router.get("/status")
def get_box_status(
    account_label: str = Query(default="default"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Return safe Box OAuth connection status metadata without ever exposing tokens."""
    return box_oauth.get_box_connection_status(db, account_label=account_label)


@router.post("/refresh")
def force_refresh_box_token(
    payload: Optional[BoxRefreshRequest] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Explicitly trigger an immediate Box OAuth 2.0 refresh-token rotation."""
    require_roles(current_user, BOX_ADMIN_ROLES)
    label = payload.account_label if payload else "default"
    try:
        row = box_oauth.refresh_box_token(db, account_label=label, force=True)
        record_audit(
            db,
            current_user,
            action="box.oauth.refreshed",
            entity_type="oauth_token",
            entity_id=row.id,
            detail={"provider": "box", "account_label": row.account_label},
        )
        db.commit()
        return box_oauth.get_box_connection_status(db, account_label=label)
    except box_oauth.BoxOAuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail)


@router.delete("/disconnect")
def disconnect_box_oauth(
    account_label: str = Query(default="default"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Revoke and delete stored encrypted Box OAuth tokens."""
    require_roles(current_user, {UserRole.ADMIN, UserRole.PROJECT_MANAGER})
    removed = box_oauth.disconnect_box(db, account_label=account_label)
    if removed:
        record_audit(
            db,
            current_user,
            action="box.oauth.disconnected",
            entity_type="oauth_token",
            entity_id=f"box:{account_label}",
            detail={"provider": "box", "account_label": account_label},
        )
        db.commit()
    return {"connected": False, "disconnected": removed}
