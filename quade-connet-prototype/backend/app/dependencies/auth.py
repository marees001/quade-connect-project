"""Centralized authentication, RBAC, and tenant isolation dependencies."""
import inspect
from typing import Callable, List, Union
from uuid import UUID

from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.permissions import strip_sensitive_data  # noqa: F401 - re-export canonical helper
from app.core.security import decode_access_token
from app.core.tenancy import set_current_tenant_org_id
from app.models.project import Project, ProjectMember
from app.models.user import User

APPROVER_ROLES = ("admin", "product_engineer", "team_lead")

_ROLE_ALIASES = {
    "qc": {"qc", "qc_reviewer"},
    "qc_reviewer": {"qc", "qc_reviewer"},
    "pm": {"pm", "project_manager"},
    "project_manager": {"pm", "project_manager"},
}

oauth2_scheme = OAuth2PasswordBearer(tokenUrl=f"{settings.API_V1_STR}/auth/login")


def _normalize_role(role) -> str:
    val = getattr(role, "value", role)
    return str(val or "").strip().lower()


def _expand_role_names(roles: List[str]) -> set[str]:
    expanded: set[str] = set()
    for role in roles:
        key = _normalize_role(role)
        expanded.add(key)
        expanded.update(_ROLE_ALIASES.get(key, set()))
    return expanded


async def _maybe_await(value):
    if inspect.isawaitable(value):
        return await value
    return value


def get_current_user(
    token: str = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
) -> User:
    payload = decode_access_token(token)
    if not payload:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Could not validate credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )
    user_id = payload.get("sub")
    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token payload",
            headers={"WWW-Authenticate": "Bearer"},
        )

    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session expired or user no longer exists. Please sign in again.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is disabled.",
        )

    set_current_tenant_org_id(user.organization_id or payload.get("org_id"))
    return user


def require_role(allowed_roles: List[str]) -> Callable[..., User]:
    """Dependency factory requiring the authenticated user's role to match `allowed_roles`."""
    normalized_allowed = _expand_role_names(allowed_roles)

    def _role_dependency(current_user: User = Depends(get_current_user)) -> User:
        if _normalize_role(current_user.role) not in normalized_allowed:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Insufficient permissions for this action.",
            )
        return current_user

    return _role_dependency


async def require_approver(
    current_user: User = Depends(get_current_user),
) -> User:
    """Ensure the current user is an Admin, Product Engineer, or Team Lead."""
    if _normalize_role(current_user.role) not in APPROVER_ROLES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only Admin, Product Engineer, or Team Lead can perform this action.",
        )
    return current_user


async def require_project_access(
    project_id: Union[str, UUID],
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Project:
    pid = str(project_id)
    project = await _maybe_await(db.get(Project, pid))
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    if current_user.organization_id and project.organization_id != current_user.organization_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cross-tenant project access denied")

    user_role = _normalize_role(current_user.role)
    # 1. Admins / Approvers and assigned Project Manager bypass the membership row check
    if user_role in APPROVER_ROLES:
        return project
    if project.manager_id and project.manager_id == current_user.id:
        return project

    # 2. Everyone else must be an active member of the project
    member = await _maybe_await(
        db.execute(
            select(ProjectMember).where(
                ProjectMember.project_id == pid,
                ProjectMember.user_id == current_user.id,
                ProjectMember.is_active.is_(True),
            )
        )
    )
    if not member.scalar_one_or_none():
        raise HTTPException(status_code=403, detail="Not a project member")

    return project
