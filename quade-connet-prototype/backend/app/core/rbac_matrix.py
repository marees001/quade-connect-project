"""Stage 2 Role Permission Matrix (spec section 1.2 "Final").

Columns: Admin | Product Engineer | Team Lead | Common Engineer | QC | Client.
A cell value is ``True`` (always), a scope string ("assigned", "own", "qc_reviews")
or absent (denied). Project Managers are not a matrix column: they are treated as
a Common Engineer-level member role (visibility via project membership/manager_id).
"""
from typing import Dict, Optional, Union

from fastapi import Depends, HTTPException, status

from app.api.v1.endpoints.auth import get_current_user
from app.models.user import User, UserRole

Scope = Union[bool, str]

_APPROVERS = {
    UserRole.ADMIN: True,
    UserRole.PRODUCT_ENGINEER: True,
    UserRole.TEAM_LEAD: True,
}

PERMISSION_MATRIX: Dict[str, Dict[UserRole, Scope]] = {
    "submit_project": {UserRole.CLIENT: True},
    "receive_submission_notification": dict(_APPROVERS),
    "view_pending_review_queue": dict(_APPROVERS),
    "view_project_review_detail": dict(_APPROVERS),
    "approve_project": dict(_APPROVERS),
    "reject_project": dict(_APPROVERS),
    "request_info": dict(_APPROVERS),
    "assign_team_members": dict(_APPROVERS),
    "start_build": dict(_APPROVERS),
    "create_work_orders": dict(_APPROVERS),
    "see_assigned_projects": {
        **_APPROVERS,
        UserRole.ENGINEER: "assigned",
        UserRole.QC_REVIEWER: "assigned",
        UserRole.CLIENT: "own",
    },
    "execute_tasks": {
        **_APPROVERS,
        UserRole.ENGINEER: "assigned",
        UserRole.QC_REVIEWER: "qc_reviews",
    },
    "view_own_project_status": {UserRole.CLIENT: True},
    "resubmit_after_rejection": {UserRole.CLIENT: True},
}

MATRIX_COLUMNS = [
    ("ADMIN", "Admin"),
    ("PRODUCT_ENGINEER", "Product Engineer"),
    ("TEAM_LEAD", "Team Lead"),
    ("ENGINEER", "Common Engineer"),
    ("QC_REVIEWER", "QC"),
    ("CLIENT", "Client"),
]


def permission_scope(role: UserRole, action: str) -> Optional[Scope]:
    """Return the scope granted to ``role`` for ``action`` (None when denied)."""
    return PERMISSION_MATRIX.get(action, {}).get(role)


def role_can(role: UserRole, action: str) -> bool:
    return permission_scope(role, action) is not None


def require_action(action: str):
    """FastAPI dependency factory: 403 unless the caller's role holds ``action``."""
    if action not in PERMISSION_MATRIX:
        raise KeyError(f"Unknown permission action: {action}")

    def _dep(current_user: User = Depends(get_current_user)) -> User:
        if not role_can(current_user.role, action):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Your role is not permitted to perform: {action.replace('_', ' ')}.",
            )
        return current_user

    return _dep


def matrix_as_json() -> dict:
    rows = []
    for action, grants in PERMISSION_MATRIX.items():
        rows.append(
            {
                "action": action,
                "label": action.replace("_", " ").capitalize(),
                "grants": {col: grants.get(UserRole(col)) for col, _ in MATRIX_COLUMNS if _has(col)},
            }
        )
    return {"columns": [{"key": k, "label": lbl} for k, lbl in MATRIX_COLUMNS], "rows": rows}


def _has(col: str) -> bool:
    try:
        UserRole(col)
        return True
    except ValueError:
        return False
