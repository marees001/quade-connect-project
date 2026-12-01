"""Notification Trigger Matrix (spec section 1.6).

| Event                    | Notify who                      | Channel        |
|--------------------------|---------------------------------|----------------|
| Client submits project   | All Admin + PE + TL             | In-app + Email |
| Approver approves        | Client + all approvers          | In-app + Email |
| Approver rejects         | Client + submitting approver    | In-app + Email |
| Approver requests info   | Client                          | In-app + Email |
| Client resubmits         | Original reviewers              | In-app + Email |
| Team members assigned    | Each assigned member + PM       | In-app + Email |
| Build starts             | All members + Client            | In-app         |
| Member removed           | Removed member + PM             | In-app         |

"submitting approver" is read as the approver who actioned the rejection (the acting reviewer).
"PM" is the project manager: ``Project.manager_id`` plus active members with the MANAGER role.
"""
import asyncio
import inspect
import json
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional

from sqlalchemy import String, cast, func, select
from sqlalchemy.orm import Session

from app.core.email import send_notification_email
from app.dependencies.auth import APPROVER_ROLES
from app.models.email_log import EmailLog
from app.models.notification import Notification
from app.models.project import ProjectMember, ProjectRole
from app.models.project_review import ProjectReview
from app.models.user import User, UserRole

# Optional: Safe import for Redis so it doesn't crash if Redis is off
try:
    from app.core.redis_client import redis_client as _redis_mgr

    redis = (
        getattr(_redis_mgr, "_client", None)
        if getattr(_redis_mgr, "_is_redis_available", False)
        else None
    )
except Exception:
    redis = None


async def _maybe_await(value: Any) -> Any:
    if inspect.isawaitable(value):
        return await value
    return value


def _proj_attr(project: Any, key: str, default: Any = None) -> Any:
    if isinstance(project, dict):
        return project.get(key, default)
    return getattr(project, key, default)


# ---------------------------------------------------------------------------
# Low-level primitives (kept for backwards compatibility)
# ---------------------------------------------------------------------------
async def create_notification(
    db: Session,
    user_id: str,
    type: str,
    title: str,
    message: Optional[str] = None,
    entity_type: Optional[str] = None,
    entity_id: Optional[str] = None,
    action_url: Optional[str] = None,
):
    notif = Notification(
        user_id=user_id,
        type=type,
        title=title,
        message=message,
        entity_type=entity_type,
        entity_id=entity_id,
        action_url=action_url,
    )
    db.add(notif)
    return notif


async def queue_email(
    db: Session,
    recipient: str,
    subject: str,
    body_preview: str,
    template: str,
    context: dict,
):
    log = EmailLog(
        recipient_email=recipient,
        subject=subject,
        body_preview=body_preview,
        status="pending",
    )
    db.add(log)
    return log


# ---------------------------------------------------------------------------
# Recipient resolution
# ---------------------------------------------------------------------------
def _approvers(db: Session) -> List[User]:
    rows = db.execute(
        select(User).where(
            func.lower(cast(User.role, String)).in_(APPROVER_ROLES),
            User.is_active.is_(True),
        )
    )
    return list(rows.scalars().all())


def _user(db: Session, user_id: Optional[str]) -> Optional[User]:
    return db.get(User, user_id) if user_id else None


def _client_user(db: Session, project: Any) -> Optional[User]:
    return _user(db, _proj_attr(project, "created_by"))


def _project_managers(db: Session, project: Any) -> List[User]:
    pid = str(_proj_attr(project, "id", ""))
    ids = set()
    mgr = _proj_attr(project, "manager_id")
    if mgr:
        ids.add(mgr)
    rows = db.execute(
        select(ProjectMember.user_id).where(
            ProjectMember.project_id == pid,
            ProjectMember.project_role == ProjectRole.MANAGER,
            ProjectMember.is_active.is_(True),
        )
    )
    ids.update(r[0] for r in rows.all())
    return [u for u in (_user(db, i) for i in ids) if u]


def _active_members(db: Session, project: Any) -> List[User]:
    pid = str(_proj_attr(project, "id", ""))
    rows = db.execute(
        select(ProjectMember.user_id).where(
            ProjectMember.project_id == pid, ProjectMember.is_active.is_(True)
        )
    )
    return [u for u in (_user(db, r[0]) for r in rows.all()) if u]


def _original_reviewers(db: Session, project: Any) -> List[User]:
    pid = str(_proj_attr(project, "id", ""))
    rows = db.execute(
        select(ProjectReview.reviewer_id)
        .where(
            ProjectReview.project_id == pid,
            ProjectReview.reviewer_id.is_not(None),
            ProjectReview.action.in_(("approve", "reject", "request_info")),
        )
        .distinct()
    )
    reviewers = [u for u in (_user(db, r[0]) for r in rows.all()) if u and u.is_active]
    return reviewers or _approvers(db)


def _action_url(user: User, project_id: str) -> str:
    if user.role == UserRole.CLIENT:
        return f"/dashboard/client?project={project_id}"
    if user.role in (UserRole.ADMIN, UserRole.PRODUCT_ENGINEER, UserRole.TEAM_LEAD):
        return f"/dashboard/admin/review?project={project_id}"
    return f"/dashboard/admin?project={project_id}"


# ---------------------------------------------------------------------------
# Delivery engine
# ---------------------------------------------------------------------------
async def _deliver(
    db: Session,
    recipients: Iterable[Optional[User]],
    *,
    type: str,
    title: str,
    message: str,
    project: Any,
    email: bool,
    email_subject: Optional[str] = None,
) -> List[Notification]:
    """Create one in-app notification per unique recipient (+ email_log row when ``email``)."""
    proj_id = str(_proj_attr(project, "id", ""))
    unique: Dict[str, User] = {}
    for u in recipients:
        if u is not None and u.id not in unique:
            unique[u.id] = u

    created: List[Notification] = []
    pending_emails: List[EmailLog] = []
    for u in unique.values():
        created.append(
            await create_notification(
                db, u.id, type, title, message, "project", proj_id, _action_url(u, proj_id)
            )
        )
        if email and u.email:
            pending_emails.append(
                await queue_email(
                    db,
                    u.email,
                    email_subject or f"[QUADE CONNECT] {title}",
                    message[:500],
                    type,
                    {"project_id": proj_id},
                )
            )
    await _maybe_await(db.commit())

    # Real/dev email dispatch (SMTP runs in a worker thread so the request is not blocked).
    for log in pending_emails:
        status, error = await asyncio.to_thread(
            send_notification_email, log.recipient_email, log.subject or "", log.body_preview or ""
        )
        log.status = status
        log.error_message = error
        if status in ("sent", "logged"):
            log.sent_at = datetime.now(timezone.utc)
    if pending_emails:
        await _maybe_await(db.commit())

    if redis:
        for u in unique.values():
            try:
                await _maybe_await(
                    redis.publish(f"notifications:{u.id}", json.dumps({"type": "new_notification"}))
                )
            except Exception:
                pass
    return created


def _name_num(project: Any) -> str:
    name = _proj_attr(project, "name", "Project")
    num = _proj_attr(project, "project_number", "")
    return f"{name} ({num})" if num else str(name)


# ---------------------------------------------------------------------------
# Trigger matrix events
# ---------------------------------------------------------------------------
async def notify_approvers_project_submitted(project: Any, db: Session):
    """Client submits project -> all Admin + PE + TL (in-app + email)."""
    label = _name_num(project)
    return await _deliver(
        db,
        _approvers(db),
        type="project_submitted",
        title="New project submitted for review",
        message=f"{label} submitted with files.",
        project=project,
        email=True,
        email_subject=f"[QUADE CONNECT] New project: {label}",
    )


async def notify_client_approved(project: Any, db: Session, actor: Optional[User] = None):
    """Approver approves -> client + all approvers (in-app + email)."""
    label = _name_num(project)
    client = _client_user(db, project)
    notifs = await _deliver(
        db,
        [client] if client else [],
        type="project_approved",
        title="Your project has been approved",
        message=f"{label} is approved.",
        project=project,
        email=True,
        email_subject=f"[QUADE CONNECT] Project approved: {_proj_attr(project, 'name', 'Project')}",
    )
    notifs += await _deliver(
        db,
        _approvers(db),
        type="project_approved_staff",
        title="Project approved",
        message=f"{label} was approved" + (f" by {actor.name}." if actor else "."),
        project=project,
        email=True,
        email_subject=f"[QUADE CONNECT] Project approved: {label}",
    )
    return notifs


async def notify_client_rejected(
    project: Any, db: Session, reason: str, actor: Optional[User] = None
):
    """Approver rejects -> client + the approver who rejected (in-app + email)."""
    label = _name_num(project)
    client = _client_user(db, project)
    notifs = await _deliver(
        db,
        [client] if client else [],
        type="project_rejected",
        title="Your project requires changes",
        message=f"Reason: {reason}",
        project=project,
        email=True,
        email_subject=f"[QUADE CONNECT] Project requires changes: {_proj_attr(project, 'name', 'Project')}",
    )
    if actor is not None:
        notifs += await _deliver(
            db,
            [actor],
            type="project_rejected_staff",
            title="You rejected a project",
            message=f"{label} rejected. Reason: {reason}",
            project=project,
            email=True,
            email_subject=f"[QUADE CONNECT] Rejection recorded: {label}",
        )
    return notifs


async def notify_client_info_requested(project: Any, db: Session, notes: str):
    """Approver requests info -> client (in-app + email)."""
    client = _client_user(db, project)
    return await _deliver(
        db,
        [client] if client else [],
        type="project_info_requested",
        title="Additional information needed",
        message=f"Notes: {notes}",
        project=project,
        email=True,
        email_subject=f"[QUADE CONNECT] More info needed: {_proj_attr(project, 'name', 'Project')}",
    )


async def notify_client_resubmitted(project: Any, db: Session):
    """Client resubmits -> original reviewers (in-app + email)."""
    label = _name_num(project)
    return await _deliver(
        db,
        _original_reviewers(db, project),
        type="project_resubmitted",
        title="Project resubmitted for review",
        message=f"{label} was resubmitted by the client.",
        project=project,
        email=True,
        email_subject=f"[QUADE CONNECT] Project resubmitted: {label}",
    )


async def notify_members_assigned(project: Any, user_ids: List[str], db: Session):
    """Team members assigned -> each assigned member + PM (in-app + email)."""
    label = _name_num(project)
    assigned = [u for u in (_user(db, uid) for uid in user_ids) if u]
    notifs = await _deliver(
        db,
        assigned,
        type="team_assigned",
        title="You've been assigned to a project",
        message=f"You are now part of {label}.",
        project=project,
        email=True,
        email_subject=f"[QUADE CONNECT] Assigned to {label}",
    )
    names = ", ".join(u.name for u in assigned) or "no one"
    notifs += await _deliver(
        db,
        _project_managers(db, project),
        type="team_assigned_pm",
        title="Team assigned to your project",
        message=f"{names} assigned to {label}.",
        project=project,
        email=True,
        email_subject=f"[QUADE CONNECT] Team assigned: {label}",
    )
    return notifs


async def notify_build_started(project: Any, db: Session):
    """Build starts -> all members + client (in-app only)."""
    label = _name_num(project)
    recipients = list(_active_members(db, project))
    client = _client_user(db, project)
    if client:
        recipients.append(client)
    return await _deliver(
        db,
        recipients,
        type="build_started",
        title="Project build has started",
        message=f"{label} is now in progress.",
        project=project,
        email=False,
    )


async def notify_member_removed(project: Any, removed_user_id: str, db: Session):
    """Member removed -> removed member + PM (in-app only)."""
    label = _name_num(project)
    removed = _user(db, removed_user_id)
    notifs = await _deliver(
        db,
        [removed] if removed else [],
        type="member_removed",
        title="You were removed from a project",
        message=f"You are no longer assigned to {label}.",
        project=project,
        email=False,
    )
    notifs += await _deliver(
        db,
        _project_managers(db, project),
        type="member_removed_pm",
        title="Team member removed",
        message=f"{removed.name if removed else 'A member'} was removed from {label}.",
        project=project,
        email=False,
    )
    return notifs


async def notify_engineer_rejected(
    db: Session,
    work_order: Any,
    project: Any,
    reason: str,
    reviewer: Optional[User] = None,
    engineer_id: Optional[str] = None,
    sheet_id: Optional[str] = None,
):
    """QC rejects a Work Order / shop drawing -> notify assigned Engineer (in-app + email)."""
    eng_id = (
        engineer_id
        or getattr(work_order, "assigned_engineer_id", None)
        or getattr(work_order, "engineer_id", None)
        or getattr(work_order, "assigned_to", None)
    )
    engineer = _user(db, eng_id)
    if not engineer:
        return []
    wo_id = getattr(work_order, "id", "")
    project_id = getattr(work_order, "project_id", "")
    wo_code = getattr(work_order, "code", None) or getattr(work_order, "wo_number", "WO")
    resolved_sheet = (
        sheet_id
        or getattr(work_order, "sheet_id", None)
        or getattr(work_order, "room_name", "Sheet")
    )
    title = f"Drawing Rejected by QC ({wo_code} · Sheet {resolved_sheet})"
    msg = f"Your drawing for {wo_code} was rejected. Reason: {reason}"
    notif = await create_notification(
        db,
        user_id=engineer.id,
        type="QC_REJECTED",
        title=title,
        message=msg,
        entity_type="work_order",
        entity_id=wo_id,
        action_url=f"/projects/{project_id}/work-orders/{wo_id}?tab=engineering",
    )
    return [notif]
