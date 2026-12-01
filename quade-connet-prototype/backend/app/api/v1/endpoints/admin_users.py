"""Admin User Management API (Add / List / Activate / Deactivate internal employees)."""
import secrets
from typing import Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.core.audit import log_audit_event
from app.core.database import get_db
from app.core.permissions import record_audit
from app.core.security import get_password_hash
from app.dependencies.auth import require_approver, require_role
from app.models.user import User, UserRole

router = APIRouter(prefix="/admin/users", tags=["Admin User Management"])

# Spec role inputs -> SQLAlchemy UserRole enum
ALLOWED_EMPLOYEE_ROLE_MAP: Dict[str, UserRole] = {
    "admin": UserRole.ADMIN,
    "product_engineer": UserRole.PRODUCT_ENGINEER,
    "team_lead": UserRole.TEAM_LEAD,
    "pm": UserRole.PROJECT_MANAGER,
    "project_manager": UserRole.PROJECT_MANAGER,
    "engineer": UserRole.ENGINEER,
    "qc": UserRole.QC_REVIEWER,
    "qc_reviewer": UserRole.QC_REVIEWER,
    "field": UserRole.FIELD,
}

# SQLAlchemy UserRole enum -> canonical short role name
ROLE_TO_SHORT: Dict[UserRole, str] = {
    UserRole.ADMIN: "admin",
    UserRole.PRODUCT_ENGINEER: "product_engineer",
    UserRole.TEAM_LEAD: "team_lead",
    UserRole.PROJECT_MANAGER: "pm",
    UserRole.ENGINEER: "engineer",
    UserRole.QC_REVIEWER: "qc",
    UserRole.FIELD: "field",
    UserRole.OPERATIONS_HEAD: "operations_head",
    UserRole.FINANCE: "finance",
    UserRole.SALES: "sales",
    UserRole.HR: "hr",
    UserRole.USER: "user",
    UserRole.CLIENT: "client",
}


class CreateEmployeePayload(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    email: str = Field(..., min_length=3, max_length=255)
    password: str = Field(..., min_length=6, max_length=128)
    role: str = Field(..., min_length=2, max_length=50)
    phone: Optional[str] = None


class UpdateEmployeeStatusPayload(BaseModel):
    is_active: bool


class UpdateUserRolePayload(BaseModel):
    role: str = Field(..., min_length=2, max_length=50)


def serialize_employee(user: User) -> dict:
    return {
        "id": user.id,
        "name": user.name,
        "email": user.email,
        "phone": user.phone,
        "role": ROLE_TO_SHORT.get(user.role, user.role.value.lower()),
        "role_enum": user.role.value,
        "organization_id": user.organization_id,
        "is_active": bool(user.is_active),
        "is_verified": bool(user.is_verified),
        "created_at": user.created_at.isoformat() if user.created_at else None,
    }


def _resolve_employee_role(raw_role: str) -> UserRole:
    key = (raw_role or "").strip().lower()
    if key == "client":
        raise HTTPException(
            status_code=400,
            detail="Cannot create a client account via Admin User Management.",
        )
    mapped = ALLOWED_EMPLOYEE_ROLE_MAP.get(key)
    if mapped is None:
        raise HTTPException(
            status_code=400,
            detail=(
                f"Invalid employee role '{raw_role}'. Allowed roles: "
                "admin, product_engineer, team_lead, pm, engineer, qc, field."
            ),
        )
    return mapped


def _allocate_unique_phone(db: Session, requested_phone: Optional[str]) -> str:
    cleaned = (requested_phone or "").strip()
    if cleaned:
        dup = db.query(User).filter(User.phone == cleaned).first()
        if dup:
            raise HTTPException(status_code=400, detail="An employee with this phone number already exists.")
        return cleaned
    while True:
        candidate = f"+1555{secrets.randbelow(9000000) + 1000000}"
        if not db.query(User).filter(User.phone == candidate).first():
            return candidate


@router.get("")
def list_employees(
    current_user: User = Depends(require_approver),
    db: Session = Depends(get_db),
) -> List[dict]:
    """Return all internal employees (excluding role='client')."""
    query = db.query(User).filter(User.role != UserRole.CLIENT)
    if current_user.organization_id:
        query = query.filter(
            or_(
                User.organization_id == current_user.organization_id,
                User.organization_id.is_(None),
            )
        )
    employees = query.order_by(User.created_at.desc(), User.name.asc()).all()
    return [serialize_employee(u) for u in employees]


@router.post("", status_code=201)
def create_employee(
    payload: CreateEmployeePayload,
    current_user: User = Depends(require_approver),
    db: Session = Depends(get_db),
) -> dict:
    """Create a new verified internal employee under the Admin's organization."""
    clean_email = payload.email.strip().lower()
    if "@" not in clean_email:
        raise HTTPException(status_code=400, detail="Please provide a valid email address.")

    existing = db.query(User).filter(func.lower(User.email) == clean_email).first()
    if existing:
        raise HTTPException(status_code=400, detail="An account with this email already exists.")

    resolved_role = _resolve_employee_role(payload.role)
    phone_val = _allocate_unique_phone(db, payload.phone)

    new_user = User(
        name=payload.name.strip(),
        email=clean_email,
        phone=phone_val,
        password_hash=get_password_hash(payload.password),
        role=resolved_role,
        organization_id=current_user.organization_id,
        is_verified=True,
        is_active=True,
    )
    db.add(new_user)
    db.flush()

    record_audit(
        db,
        current_user,
        action="admin.employee_created",
        entity_type="user",
        entity_id=new_user.id,
        detail={"email": new_user.email, "role": ROLE_TO_SHORT.get(new_user.role)},
    )
    db.commit()
    db.refresh(new_user)
    return serialize_employee(new_user)


@router.patch("/{user_id}/status")
def update_employee_status(
    user_id: str,
    payload: UpdateEmployeeStatusPayload,
    current_user: User = Depends(require_approver),
    db: Session = Depends(get_db),
) -> dict:
    """Activate or soft-deactivate an internal employee (prevents deactivating the last active admin)."""
    target = db.get(User, user_id)
    if target is None or target.role == UserRole.CLIENT:
        raise HTTPException(status_code=404, detail="Employee not found.")

    if not payload.is_active and target.role == UserRole.ADMIN and target.is_active:
        active_admins = (
            db.query(func.count(User.id))
            .filter(User.role == UserRole.ADMIN, User.is_active.is_(True))
            .scalar()
            or 0
        )
        if active_admins <= 1:
            raise HTTPException(
                status_code=400,
                detail="Cannot deactivate the last active admin.",
            )

    target.is_active = bool(payload.is_active)
    record_audit(
        db,
        current_user,
        action="admin.employee_status_updated",
        entity_type="user",
        entity_id=target.id,
        detail={"is_active": target.is_active},
    )
    db.commit()
    db.refresh(target)
    return serialize_employee(target)


@router.patch("/{user_id}/role")
def update_employee_role(
    user_id: str,
    payload: UpdateUserRolePayload,
    request: Request,
    current_user: User = Depends(require_role(["ADMIN"])),
    db: Session = Depends(get_db),
) -> dict:
    """Change a user's RBAC role (Admin only) and record a role-change audit event."""
    target = db.get(User, user_id)
    if target is None:
        raise HTTPException(status_code=404, detail="User not found.")

    resolved_role = _resolve_employee_role(payload.role)
    previous_role = target.role.value
    target.role = resolved_role

    log_audit_event(
        db,
        current_user,
        action="user.role_changed",
        entity_type="user",
        entity_id=target.id,
        request=request,
        detail={"old_role": previous_role, "new_role": resolved_role.value},
    )
    db.commit()
    db.refresh(target)
    return serialize_employee(target)
