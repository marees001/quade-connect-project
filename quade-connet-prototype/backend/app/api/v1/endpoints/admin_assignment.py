"""Stage 6 — Team Assignment & Start Build endpoints (protected by require_approver)."""
from datetime import datetime, timezone
from typing import Dict, List, Optional, Tuple

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.endpoints.admin_users import ROLE_TO_SHORT
from app.core.database import get_db
from app.core.permissions import record_audit
from app.dependencies.auth import require_approver
from app.models.project import Project, ProjectMember, ProjectRole, ProjectStatus
from app.models.user import User, UserRole
from app.services.notifications import notify_build_started, notify_members_assigned
from app.services.project_workflow import current_state

router = APIRouter(prefix="/admin/projects", tags=["Stage 6 Team Assignment & Start Build"])

AVAILABLE_MEMBER_ROLES = (
    UserRole.PROJECT_MANAGER,
    UserRole.ENGINEER,
    UserRole.QC_REVIEWER,
    UserRole.FIELD,
)


class AssignMembersPayload(BaseModel):
    pm_id: Optional[str] = None
    engineer_ids: List[str] = Field(default_factory=list)
    qc_ids: List[str] = Field(default_factory=list)
    field_ids: Optional[List[str]] = Field(default_factory=list)


def _get_project_or_404(db: Session, project_id: str) -> Project:
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    return project


def _is_assignable_project_state(project: Project) -> bool:
    state = (current_state(project) or "").lower()
    # In_Progress projects may still have their team edited (members added/swapped mid-build).
    if state in ("approved", "team_assigned", "in_progress"):
        return True
    rev = (project.review_status or "").lower()
    if rev in ("approved", "team_assigned") and state not in (
        "in_progress",
        "qc_review",
        "client_review",
        "approved_released",
        "production_field",
        "closeout",
        "archived",
        "rejected",
        "info_requested",
    ):
        return True
    if project.status == ProjectStatus.APPROVED and rev not in ("pending", "rejected", "info_requested"):
        return True
    return False


def _is_team_assigned_state(project: Project) -> bool:
    state = (current_state(project) or "").lower()
    rev = (project.review_status or "").lower()
    return state == "team_assigned" or rev == "team_assigned"


@router.get("/{project_id}/available-members")
def get_available_members(
    project_id: str,
    current_user: User = Depends(require_approver),
    db: Session = Depends(get_db),
) -> List[dict]:
    """Return active users with role in ('pm', 'engineer', 'qc', 'field') matching project.organization_id."""
    project = _get_project_or_404(db, project_id)

    query = db.query(User).filter(
        User.is_active.is_(True),
        User.role.in_(AVAILABLE_MEMBER_ROLES),
    )
    if project.organization_id is not None:
        query = query.filter(User.organization_id == project.organization_id)
    else:
        query = query.filter(User.organization_id.is_(None))

    users = query.order_by(User.name.asc()).all()
    return [
        {
            "id": u.id,
            "name": u.name,
            "email": u.email,
            "role": ROLE_TO_SHORT.get(u.role, u.role.value.lower()),
            "role_enum": u.role.value,
        }
        for u in users
    ]


@router.post("/{project_id}/assign-members")
async def assign_members(
    project_id: str,
    payload: AssignMembersPayload,
    current_user: User = Depends(require_approver),
    db: Session = Depends(get_db),
) -> dict:
    """Assign PM, Engineers, QC, and optional Field members to an Approved or Team_Assigned project."""
    project = _get_project_or_404(db, project_id)

    if not _is_assignable_project_state(project):
        raise HTTPException(
            status_code=400,
            detail=f"Project status must be Approved, Team_Assigned or In_Progress (current: {current_state(project)}).",
        )

    pm_id = (payload.pm_id or "").strip()
    engineer_ids = [uid.strip() for uid in (payload.engineer_ids or []) if uid and uid.strip()]
    qc_ids = [uid.strip() for uid in (payload.qc_ids or []) if uid and uid.strip()]
    field_ids = [uid.strip() for uid in (payload.field_ids or []) if uid and uid.strip()]

    if not pm_id:
        raise HTTPException(status_code=400, detail="Project Manager (pm_id) is required.")
    if not engineer_ids:
        raise HTTPException(status_code=400, detail="At least 1 Engineer (engineer_ids) is required.")
    if not qc_ids:
        raise HTTPException(status_code=400, detail="At least 1 QC member (qc_ids) is required.")

    # Build ordered assignments (user_id, ProjectRole)
    role_assignments: List[Tuple[str, ProjectRole]] = []
    for uid in field_ids:
        role_assignments.append((uid, ProjectRole.FIELD))
    for uid in qc_ids:
        role_assignments.append((uid, ProjectRole.QC))
    for uid in engineer_ids:
        role_assignments.append((uid, ProjectRole.ENGINEER))
    role_assignments.append((pm_id, ProjectRole.MANAGER))

    all_requested_ids = list({uid for uid, _ in role_assignments})
    users_by_id: Dict[str, User] = {
        u.id: u for u in db.query(User).filter(User.id.in_(all_requested_ids)).all()
    }
    for uid in all_requested_ids:
        u = users_by_id.get(uid)
        if u is None or not u.is_active:
            raise HTTPException(status_code=400, detail=f"User '{uid}' does not exist or is inactive.")
        if u.role == UserRole.CLIENT:
            raise HTTPException(status_code=400, detail="Client users cannot be assigned to a build team.")

    now = datetime.now(timezone.utc)

    # 1. Soft-delete all existing members on this project
    existing_members = (
        db.execute(select(ProjectMember).where(ProjectMember.project_id == project.id))
        .scalars()
        .all()
    )
    existing_by_uid: Dict[str, ProjectMember] = {}
    for m in existing_members:
        m.is_active = False
        existing_by_uid[m.user_id] = m

    # 2. Activate / insert assigned members
    final_role_by_uid: Dict[str, ProjectRole] = {}
    for uid, proj_role in role_assignments:
        final_role_by_uid[uid] = proj_role

    for uid, proj_role in final_role_by_uid.items():
        if uid in existing_by_uid:
            row = existing_by_uid[uid]
            row.project_role = proj_role
            row.is_active = True
            row.assigned_by = current_user.id
            row.assigned_at = now
        else:
            db.add(
                ProjectMember(
                    project_id=project.id,
                    user_id=uid,
                    project_role=proj_role,
                    granted_by=current_user.id,
                    assigned_by=current_user.id,
                    assigned_at=now,
                    is_active=True,
                )
            )

    # Total assigned slots (counting distinct role assignments or unique members)
    all_assigned_ids = list(final_role_by_uid.keys())

    # 3. Update project state -> Team_Assigned (but never knock an In_Progress build back)
    already_in_progress = (current_state(project) or "").lower() == "in_progress"
    project.manager_id = pm_id
    if not already_in_progress:
        project.workflow_state = "team_assigned"
        project.review_status = "approved"
        project.status = ProjectStatus.PLANNING
    project.version = (project.version or 1) + 1

    record_audit(
        db,
        current_user,
        action="project.members_assigned",
        entity_type="project",
        entity_id=project.id,
        project_id=project.id,
        detail={
            "pm_id": pm_id,
            "engineer_ids": engineer_ids,
            "qc_ids": qc_ids,
            "field_ids": field_ids,
        },
    )
    db.commit()

    await notify_members_assigned(project, all_assigned_ids, db)

    return {
        "status": "success",
        "assigned_count": len(all_assigned_ids),
        "project_id": project.id,
        "workflow_state": project.workflow_state,
        "project_status": "In_Progress" if already_in_progress else "Team_Assigned",
    }


@router.post("/{project_id}/start-build")
async def start_build(
    project_id: str,
    current_user: User = Depends(require_approver),
    db: Session = Depends(get_db),
) -> dict:
    """Transition a Team_Assigned project with active PM, ≥1 Engineer, and ≥1 QC to In_Progress."""
    project = _get_project_or_404(db, project_id)

    if not _is_team_assigned_state(project):
        raise HTTPException(
            status_code=400,
            detail=f"Project status must be Team_Assigned before starting build (current: {current_state(project)}).",
        )

    active_members = (
        db.execute(
            select(ProjectMember).where(
                ProjectMember.project_id == project.id,
                ProjectMember.is_active.is_(True),
            )
        )
        .scalars()
        .all()
    )
    if not active_members:
        raise HTTPException(
            status_code=400,
            detail="Assign a PM, at least 1 Engineer, and at least 1 QC before starting the build.",
        )

    active_roles = {m.project_role for m in active_members}
    active_uids = {m.user_id for m in active_members}

    # Also inspect User.role for active members in case a test inserted ProjectMember with default role
    active_users = (
        db.query(User).filter(User.id.in_(list(active_uids))).all() if active_uids else []
    )
    user_roles = {u.role for u in active_users}

    has_pm = (
        ProjectRole.MANAGER in active_roles
        or UserRole.PROJECT_MANAGER in user_roles
        or (project.manager_id is not None and project.manager_id in active_uids)
    )
    has_engineer = (
        ProjectRole.ENGINEER in active_roles or UserRole.ENGINEER in user_roles
    )
    has_qc = (
        ProjectRole.QC in active_roles or UserRole.QC_REVIEWER in user_roles
    )

    if not (has_pm and has_engineer and has_qc):
        missing = []
        if not has_pm:
            missing.append("PM")
        if not has_engineer:
            missing.append("Engineer")
        if not has_qc:
            missing.append("QC")
        raise HTTPException(
            status_code=400,
            detail=f"Cannot start build: missing required active team roles ({', '.join(missing)}).",
        )

    now = datetime.now(timezone.utc)
    project.workflow_state = "in_progress"
    project.status = ProjectStatus.ENGINEERING
    project.started_at = now
    project.version = (project.version or 1) + 1

    record_audit(
        db,
        current_user,
        action="project.build_started",
        entity_type="project",
        entity_id=project.id,
        project_id=project.id,
        detail={},
    )
    db.commit()

    await notify_build_started(project, db)

    return {
        "status": "success",
        "project_id": project.id,
        "workflow_state": project.workflow_state,
        "project_status": "ENGINEERING",
        "started_at": project.started_at.isoformat() if project.started_at else None,
    }
