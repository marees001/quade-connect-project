"""Stage 2 API contract: resubmit, team assignment, start build, member removal,
generic workflow events, notification inbox and spec metadata (matrix + state machine)."""
from datetime import datetime, timezone
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.api.v1.endpoints.auth import get_current_user
from app.core.database import get_db
from app.core.permissions import INTERNAL_ROLES, record_audit, visible_projects_query
from app.core.rbac_matrix import matrix_as_json, require_action, role_can
from app.dependencies.auth import require_approver
from app.models.notification import Notification
from app.models.project import Project, ProjectMember, ProjectRole
from app.models.project_review import ProjectReview
from app.models.user import User, UserRole
from app.services.notifications import (
    notify_build_started,
    notify_client_resubmitted,
    notify_member_removed,
    notify_members_assigned,
)
from app.services.project_workflow import apply_transition, current_state, workflow_as_json

router = APIRouter()

# Events that have a dedicated endpoint (they carry side effects such as notifications).
DEDICATED_EVENTS = {
    "submit", "approve", "reject", "request_info", "resubmit", "assign_team", "start_build",
}
TEAM_EDITABLE_STATES = {"approved", "team_assigned", "in_progress", "qc_review", "client_review"}


# ---------------------------------------------------------------- metadata
@router.get("/meta/permission-matrix", tags=["Spec Metadata"])
def get_permission_matrix(_: User = Depends(get_current_user)):
    """Role Permission Matrix (spec 1.2) as data for the UI."""
    return matrix_as_json()


@router.get("/meta/workflow", tags=["Spec Metadata"])
def get_workflow_definition(_: User = Depends(get_current_user)):
    """Project Status State Machine (spec 1.3): states and allowed transitions."""
    return workflow_as_json()


# ---------------------------------------------------------------- helpers
def _get_project(db: Session, project_id: str) -> Project:
    project = db.get(Project, project_id)
    if not project:
        raise HTTPException(404, "Project not found")
    return project


def _serialize_member(db: Session, m: ProjectMember) -> dict:
    u = db.get(User, m.user_id)
    return {
        "user_id": m.user_id,
        "name": u.name if u else None,
        "email": u.email if u else None,
        "role": u.role.value if u else None,
        "project_role": m.project_role.value,
        "is_active": m.is_active,
        "assigned_at": m.assigned_at.isoformat() if m.assigned_at else None,
        "assigned_by": m.assigned_by,
    }


def _team(db: Session, project_id: str, include_inactive: bool = False) -> List[dict]:
    q = select(ProjectMember).where(ProjectMember.project_id == project_id)
    if not include_inactive:
        q = q.where(ProjectMember.is_active.is_(True))
    rows = db.execute(q.order_by(ProjectMember.assigned_at)).scalars().all()
    return [_serialize_member(db, m) for m in rows]


# ---------------------------------------------------------------- client resubmit
class ResubmitPayload(BaseModel):
    notes: Optional[str] = None


@router.post("/client/projects/{project_id}/resubmit", tags=["Client Portal & Intake"])
async def resubmit_project(
    project_id: str,
    payload: Optional[ResubmitPayload] = None,
    current_user: User = Depends(require_action("resubmit_after_rejection")),
    db: Session = Depends(get_db),
):
    project = _get_project(db, project_id)
    if project.created_by != current_user.id:
        raise HTTPException(404, "Project not found")  # never reveal other clients' projects

    req = payload or ResubmitPayload()
    apply_transition(project, "resubmit", current_user)  # 400 unless rejected/info_requested
    project.rejection_reason = None
    project.info_request_notes = None
    db.add(
        ProjectReview(
            project_id=project.id, reviewer_id=current_user.id, action="resubmit", notes=req.notes
        )
    )
    record_audit(
        db, current_user, "project.resubmitted", "project", project.id,
        project_id=project.id, detail={"notes": req.notes},
    )
    db.commit()
    await notify_client_resubmitted(project, db)
    return {
        "status": "success",
        "project_id": project.id,
        "review_status": project.review_status,
        "workflow_state": project.workflow_state,
    }


# ---------------------------------------------------------------- team assignment
class MemberAssign(BaseModel):
    user_id: str
    project_role: ProjectRole = ProjectRole.ENGINEER


class AssignTeamPayload(BaseModel):
    members: List[MemberAssign] = Field(..., min_length=1)
    manager_id: Optional[str] = None


@router.get("/admin/assignable-users", tags=["Admin Review Workflow"])
def list_assignable_users(
    q: Optional[str] = None,
    _: User = Depends(require_approver),
    db: Session = Depends(get_db),
):
    query = db.query(User).filter(User.is_active.is_(True), User.role.in_(INTERNAL_ROLES))
    if q:
        like = f"%{q.strip().lower()}%"
        query = query.filter(func.lower(User.name).like(like) | func.lower(User.email).like(like))
    return [
        {"id": u.id, "name": u.name, "email": u.email, "role": u.role.value}
        for u in query.order_by(User.name).limit(100).all()
    ]


@router.get("/admin/projects/{project_id}/team", tags=["Admin Review Workflow"])
def get_team(
    project_id: str,
    _: User = Depends(require_approver),
    db: Session = Depends(get_db),
):
    project = _get_project(db, project_id)
    return {
        "project_id": project.id,
        "workflow_state": current_state(project),
        "manager_id": project.manager_id,
        "members": _team(db, project.id),
    }


@router.post("/admin/projects/{project_id}/assign-team", tags=["Admin Review Workflow"])
async def assign_team(
    project_id: str,
    payload: AssignTeamPayload,
    current_user: User = Depends(require_action("assign_team_members")),
    db: Session = Depends(get_db),
):
    project = _get_project(db, project_id)
    state = current_state(project)
    if state not in TEAM_EDITABLE_STATES:
        raise HTTPException(400, f"Cannot assign a team while project is '{state}'.")

    # Validate every user before touching anything.
    wanted = {m.user_id: m for m in payload.members}
    if payload.manager_id and payload.manager_id not in wanted:
        wanted[payload.manager_id] = MemberAssign(user_id=payload.manager_id, project_role=ProjectRole.MANAGER)
    users = {u.id: u for u in db.query(User).filter(User.id.in_(list(wanted))).all()}
    for uid in wanted:
        u = users.get(uid)
        if u is None or not u.is_active:
            raise HTTPException(422, f"User {uid} does not exist or is inactive.")
        if u.role == UserRole.CLIENT:
            raise HTTPException(422, f"{u.name} is a client and cannot join the build team.")

    if state == "approved":
        apply_transition(project, "assign_team", current_user)

    now = datetime.now(timezone.utc)
    newly_assigned: List[str] = []
    for uid, spec in wanted.items():
        role = ProjectRole.MANAGER if uid == payload.manager_id else spec.project_role
        existing = db.execute(
            select(ProjectMember).where(
                ProjectMember.project_id == project.id, ProjectMember.user_id == uid
            )
        ).scalar_one_or_none()
        if existing is None:
            db.add(
                ProjectMember(
                    project_id=project.id, user_id=uid, project_role=role,
                    granted_by=current_user.id, assigned_by=current_user.id,
                    assigned_at=now, is_active=True,
                )
            )
            newly_assigned.append(uid)
        else:
            if not existing.is_active:
                newly_assigned.append(uid)
            existing.is_active = True
            existing.project_role = role
            existing.assigned_by = current_user.id
            existing.assigned_at = now
    if payload.manager_id:
        project.manager_id = payload.manager_id

    record_audit(
        db, current_user, "project.team_assigned", "project", project.id, project_id=project.id,
        detail={"user_ids": list(wanted), "manager_id": payload.manager_id},
    )
    db.commit()
    if newly_assigned:
        await notify_members_assigned(project, newly_assigned, db)
    return {
        "status": "success",
        "project_id": project.id,
        "workflow_state": project.workflow_state,
        "members": _team(db, project.id),
    }


@router.delete("/admin/projects/{project_id}/members/{user_id}", tags=["Admin Review Workflow"])
async def remove_member(
    project_id: str,
    user_id: str,
    current_user: User = Depends(require_action("assign_team_members")),
    db: Session = Depends(get_db),
):
    project = _get_project(db, project_id)
    member = db.execute(
        select(ProjectMember).where(
            ProjectMember.project_id == project.id,
            ProjectMember.user_id == user_id,
            ProjectMember.is_active.is_(True),
        )
    ).scalar_one_or_none()
    if member is None:
        raise HTTPException(404, "Active team member not found")

    member.is_active = False
    # Notify first (PM resolution needs the pre-removal manager), then clear manager_id.
    record_audit(
        db, current_user, "project.member_removed", "project", project.id, project_id=project.id,
        detail={"user_id": user_id},
    )
    db.commit()
    await notify_member_removed(project, user_id, db)
    if project.manager_id == user_id:
        project.manager_id = None
        db.commit()
    return {"status": "success", "project_id": project.id, "members": _team(db, project.id)}


# ---------------------------------------------------------------- generic later-stage events
class WorkflowEventPayload(BaseModel):
    notes: Optional[str] = None


@router.post("/projects/{project_id}/workflow/{event}", tags=["Project Management"])
async def run_workflow_event(
    project_id: str,
    event: str,
    payload: Optional[WorkflowEventPayload] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Advance the project through the later stages (drawings_ready, qc_approved, ...)."""
    if event in DEDICATED_EVENTS:
        raise HTTPException(400, f"Use the dedicated endpoint for '{event}'.")
    project = visible_projects_query(db, current_user).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(404, "Project not found")
    is_member = (
        db.execute(
            select(ProjectMember.id).where(
                ProjectMember.project_id == project.id,
                ProjectMember.user_id == current_user.id,
                ProjectMember.is_active.is_(True),
            )
        ).first()
        is not None
    )
    before = current_state(project)
    transition = apply_transition(project, event, current_user, is_project_member=is_member)
    record_audit(
        db, current_user, f"project.workflow.{event}", "project", project.id, project_id=project.id,
        detail={"from": before, "to": transition.target, "notes": (payload.notes if payload else None)},
    )
    db.commit()
    return {
        "status": "success",
        "project_id": project.id,
        "event": event,
        "from": before,
        "workflow_state": project.workflow_state,
        "project_status": project.status.value,
    }


# ---------------------------------------------------------------- notification inbox
def _ensure_pending_review_notifications(db: Session, user: User) -> None:
    """Ensure any Admin / Product Engineer / Team Lead sees notifications for all pending-review projects,
    even if their account was registered after the client uploaded the project."""
    if user.role not in (UserRole.ADMIN, UserRole.PRODUCT_ENGINEER, UserRole.TEAM_LEAD):
        return
    pending_projects = (
        db.query(Project)
        .filter(Project.review_status == "pending", Project.is_archived.is_(False))
        .all()
    )
    if not pending_projects:
        return
    existing_ids = {
        r[0]
        for r in db.query(Notification.entity_id)
        .filter(
            Notification.user_id == user.id,
            Notification.type == "project_submitted",
        )
        .all()
    }
    added = False
    for p in pending_projects:
        if p.id not in existing_ids:
            db.add(
                Notification(
                    user_id=user.id,
                    type="project_submitted",
                    title="New project submitted for review",
                    message=f"{p.name} ({p.project_number}) submitted with files.",
                    entity_type="project",
                    entity_id=p.id,
                    action_url=f"/dashboard/admin/review?project={p.id}",
                )
            )
            added = True
    if added:
        db.commit()


def _serialize_notification(n: Notification) -> dict:
    return {
        "id": n.id,
        "type": n.type,
        "title": n.title,
        "message": n.message,
        "entity_type": n.entity_type,
        "entity_id": n.entity_id,
        "action_url": n.action_url,
        "is_read": bool(n.is_read),
        "created_at": n.created_at.isoformat() if n.created_at else None,
    }


@router.get("/notifications", tags=["Notifications"])
def list_notifications(
    unread_only: bool = False,
    limit: int = Query(30, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _ensure_pending_review_notifications(db, current_user)
    q = db.query(Notification).filter(Notification.user_id == current_user.id)
    if unread_only:
        q = q.filter(Notification.is_read.is_(False))
    rows = q.order_by(Notification.created_at.desc(), Notification.id).limit(limit).all()
    return [_serialize_notification(n) for n in rows]


@router.get("/notifications/unread-count", tags=["Notifications"])
def unread_count(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _ensure_pending_review_notifications(db, current_user)
    count = (
        db.query(func.count(Notification.id))
        .filter(Notification.user_id == current_user.id, Notification.is_read.is_(False))
        .scalar()
    )
    return {"unread": count or 0}


@router.post("/notifications/read-all", tags=["Notifications"])
def mark_all_read(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    res = db.execute(
        update(Notification)
        .where(Notification.user_id == current_user.id, Notification.is_read.is_(False))
        .values(is_read=True)
    )
    db.commit()
    return {"updated": res.rowcount or 0}


@router.post("/notifications/{notification_id}/read", tags=["Notifications"])
@router.patch("/notifications/{notification_id}/read", tags=["Notifications"])
def mark_read(
    notification_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    n = db.get(Notification, notification_id)
    if n is None or n.user_id != current_user.id:
        raise HTTPException(404, "Notification not found")
    n.is_read = True
    db.commit()
    return _serialize_notification(n)
