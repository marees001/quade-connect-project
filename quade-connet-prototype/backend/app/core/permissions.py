"""Server-side authorization and field-level security for QUADE CONNECT."""
from typing import Optional
from fastapi import HTTPException, Request, status
from sqlalchemy import or_
from sqlalchemy.orm import Session, Query

from app.core.audit import log_audit_event
from app.models.user import User, UserRole
from app.models.project import (
    Project, ProjectMember, CustomerUser, ProjectClientShare, AuditEvent, ProjectRole,
)

APPROVER_USER_ROLES = {UserRole.ADMIN, UserRole.PRODUCT_ENGINEER, UserRole.TEAM_LEAD}
ALL_PROJECT_ROLES = {UserRole.ADMIN, UserRole.FINANCE, UserRole.PRODUCT_ENGINEER, UserRole.TEAM_LEAD}
CREATE_ROLES = {UserRole.ADMIN, UserRole.PROJECT_MANAGER}
FINANCE_ROLES = {UserRole.ADMIN, UserRole.FINANCE}
INTERNAL_ROLES = {
    UserRole.ADMIN, UserRole.PROJECT_MANAGER, UserRole.OPERATIONS_HEAD,
    UserRole.ENGINEER, UserRole.QC_REVIEWER, UserRole.FIELD, UserRole.FINANCE,
    UserRole.USER, UserRole.PRODUCT_ENGINEER, UserRole.TEAM_LEAD, UserRole.SALES, UserRole.HR,
}

SENSITIVE_FINANCIAL_KEYS = {
    "contract_value",
    "budget",
    "actual_cost",
    "profit_margin",
}
FINANCIAL_KEYS = SENSITIVE_FINANCIAL_KEYS | {
    "turnover",
    "total_contract_value",
    "total_budget",
}
_SENSITIVE_STRIP_ROLES = {"ENGINEER", "QC", "QC_REVIEWER", "CLIENT"}
_FINANCE_ALLOWED_ROLE_NAMES = {"ADMIN", "FINANCE"}


def is_client(user: User) -> bool:
    return user.role == UserRole.CLIENT


def can_view_finance(user: User) -> bool:
    return user.role in FINANCE_ROLES


def strip_sensitive_data(data: dict, user_role: str) -> dict:
    """Strip financial fields (`contract_value`, `budget`, `actual_cost`, `profit_margin`) for restricted roles."""
    raw = getattr(user_role, "value", user_role)
    normalized = str(raw or "").strip().upper()
    if normalized in _FINANCE_ALLOWED_ROLE_NAMES:
        return data
    if normalized in _SENSITIVE_STRIP_ROLES or normalized not in _FINANCE_ALLOWED_ROLE_NAMES:
        for key in FINANCIAL_KEYS:
            data.pop(key, None)
    return data


def strip_financial_fields(payload: dict, user: User) -> dict:
    """Remove all commercial/financial fields for Product Engineers, Engineers, QC, and Clients."""
    return strip_sensitive_data(payload, user.role.value if hasattr(user.role, "value") else str(user.role))


def can_create_project(user: User) -> bool:
    return user.role in CREATE_ROLES


def require_roles(user: User, roles: set) -> None:
    if user.role not in roles:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient permissions")


def client_customer_ids(db: Session, user: User) -> list:
    rows = db.query(CustomerUser.customer_id).filter(CustomerUser.user_id == user.id).all()
    return [r[0] for r in rows]


def visible_projects_query(db: Session, user: User) -> Query:
    """Projects this user may see at all, scoped to their organization when set."""
    q = db.query(Project)
    if user.organization_id:
        q = q.filter(Project.organization_id == user.organization_id)
    if user.role in ALL_PROJECT_ROLES:
        return q
    if is_client(user):
        cust_ids = client_customer_ids(db, user)
        if not cust_ids:
            return q.filter(Project.id == None)  # noqa: E711
        shared = db.query(ProjectClientShare.project_id).filter(
            ProjectClientShare.customer_id.in_(cust_ids)
        )
        return q.filter(Project.id.in_(shared), Project.customer_id.in_(cust_ids))
    member_of = db.query(ProjectMember.project_id).filter(
        ProjectMember.user_id == user.id, ProjectMember.is_active.is_(True)
    )
    return q.filter(or_(Project.id.in_(member_of), Project.manager_id == user.id))


def get_member_role(db: Session, user: User, project: Project) -> Optional[ProjectRole]:
    if project.manager_id == user.id:
        return ProjectRole.MANAGER
    m = db.query(ProjectMember).filter(
        ProjectMember.project_id == project.id,
        ProjectMember.user_id == user.id,
        ProjectMember.is_active.is_(True),
    ).first()
    return m.project_role if m else None


def can_manage_project(db: Session, user: User, project: Project) -> bool:
    if user.role in APPROVER_USER_ROLES:
        return True
    if user.role != UserRole.PROJECT_MANAGER:
        return False
    return get_member_role(db, user, project) == ProjectRole.MANAGER


def get_project_or_404(db: Session, user: User, project_id: str, manage: bool = False) -> Project:
    project = visible_projects_query(db, user).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")
    if manage and not can_manage_project(db, user, project):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient permissions")
    return project


def record_audit(
    db: Session,
    actor: Optional[User],
    action: str,
    entity_type: str,
    entity_id: str,
    project_id: Optional[str] = None,
    detail: Optional[dict] = None,
    ip_address: Optional[str] = None,
    request: Optional[Request] = None,
) -> AuditEvent:
    """Adds an audit row in the caller's transaction (caller commits)."""
    return log_audit_event(
        db=db,
        user=actor,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        ip_address=ip_address,
        project_id=project_id,
        detail=detail,
        request=request,
    )
