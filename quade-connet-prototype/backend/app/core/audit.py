"""Centralized audit logging helper."""
from typing import Optional

from fastapi import Request
from sqlalchemy.orm import Session

from app.core.tenancy import get_current_request_ip
from app.models.audit_event import AuditEvent
from app.models.user import User


def _extract_ip(request: Optional[Request], explicit_ip: Optional[str]) -> Optional[str]:
    if explicit_ip:
        return str(explicit_ip).strip()
    if request is not None:
        forwarded = request.headers.get("x-forwarded-for")
        if forwarded:
            return forwarded.split(",")[0].strip()
        if request.client and request.client.host:
            return request.client.host
    return get_current_request_ip()


def log_audit_event(
    db: Session,
    user: Optional[User],
    action: str,
    entity_type: str,
    entity_id: str,
    ip_address: Optional[str] = None,
    project_id: Optional[str] = None,
    detail: Optional[dict] = None,
    request: Optional[Request] = None,
) -> AuditEvent:
    """Append an AuditEvent row to the current DB session (caller commits)."""
    event_row = AuditEvent(
        actor_id=user.id if user else None,
        action=action,
        entity_type=entity_type,
        entity_id=str(entity_id),
        project_id=project_id,
        detail=detail or {},
        ip_address=_extract_ip(request, ip_address),
    )
    db.add(event_row)
    return event_row
