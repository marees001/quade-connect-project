"""Role-specific dashboard analytics endpoints backed by real SQLAlchemy queries."""
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends
from sqlalchemy import and_, func, or_
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.dependencies.auth import get_current_user, require_role
from app.models.audit_event import AuditEvent
from app.models.operations import TimeLog, WorkOrder, WorkOrderBreakdown
from app.models.project import Project, ProjectStatus
from app.models.user import User, UserRole

router = APIRouter()

_QC_REJECT_ACTIONS = ("qc.work_order_rejected", "qc.review_rejected", "qc.rejected")
_QC_APPROVE_ACTIONS = ("qc.work_order_approved", "qc.review_approved", "qc.approved")


def _org_project_filter(model, org_id: Optional[str]):
    if org_id:
        return model.organization_id == org_id
    return True


def _utc_today_bounds() -> tuple[datetime, datetime]:
    today = datetime.now(timezone.utc).date()
    start = datetime.combine(today, datetime.min.time(), tzinfo=timezone.utc)
    end = start + timedelta(days=1)
    return start, end


@router.get("/admin")
def get_admin_dashboard(
    current_user: User = Depends(require_role(["ADMIN", "OPERATIONS_HEAD", "FINANCE"])),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Organization-scoped overview metrics, status breakdown, 7-day hours, and recent projects."""
    org_id = current_user.organization_id

    proj_filter = [_org_project_filter(Project, org_id), Project.is_archived.is_(False)]
    wo_filter = [_org_project_filter(WorkOrder, org_id)]
    tl_filter = [_org_project_filter(TimeLog, org_id)]

    total_projects = db.query(func.count(Project.id)).filter(*proj_filter).scalar() or 0
    active_work_orders = (
        db.query(func.count(WorkOrder.id))
        .filter(*wo_filter, WorkOrder.status == "In Progress")
        .scalar()
        or 0
    )
    pending_qc = (
        db.query(func.count(WorkOrder.id))
        .filter(*wo_filter, WorkOrder.status == "Ready for QC")
        .scalar()
        or 0
    )
    total_hours_raw = db.query(func.coalesce(func.sum(TimeLog.hours), 0.0)).filter(*tl_filter).scalar() or 0.0
    total_hours = round(float(total_hours_raw), 2)

    status_rows = (
        db.query(Project.status, func.count(Project.id))
        .filter(*proj_filter)
        .group_by(Project.status)
        .all()
    )
    project_status_breakdown: List[Dict[str, Any]] = [
        {
            "status": row[0].value if hasattr(row[0], "value") else str(row[0]),
            "count": int(row[1]),
        }
        for row in status_rows
    ]

    today = datetime.now(timezone.utc).date()
    start_day = today - timedelta(days=6)
    day_rows = (
        db.query(TimeLog.work_date, func.coalesce(func.sum(TimeLog.hours), 0.0))
        .filter(*tl_filter, TimeLog.work_date >= start_day, TimeLog.work_date <= today)
        .group_by(TimeLog.work_date)
        .all()
    )
    hours_by_day: Dict[date, float] = {row[0]: float(row[1] or 0.0) for row in day_rows if row[0] is not None}

    weekly_hours: List[Dict[str, Any]] = []
    for offset in range(6, -1, -1):
        d = today - timedelta(days=offset)
        weekly_hours.append(
            {
                "day": d.strftime("%a"),
                "date": d.isoformat(),
                "hours": round(hours_by_day.get(d, 0.0), 2),
            }
        )

    recent_rows = (
        db.query(Project)
        .filter(*proj_filter)
        .order_by(Project.created_at.desc())
        .limit(5)
        .all()
    )
    recent_projects = [
        {
            "id": p.id,
            "project_number": p.project_number,
            "name": p.name,
            "status": p.status.value if hasattr(p.status, "value") else str(p.status),
            "priority": p.priority.value if hasattr(p.priority, "value") else str(p.priority),
            "progress": float(p.progress or 0.0),
            "due_date": p.due_date.isoformat() if p.due_date else None,
            "created_at": p.created_at.isoformat() if p.created_at else None,
        }
        for p in recent_rows
    ]

    return {
        "total_projects": int(total_projects),
        "active_work_orders": int(active_work_orders),
        "pending_qc": int(pending_qc),
        "total_hours": total_hours,
        "project_status_breakdown": project_status_breakdown,
        "weekly_hours": weekly_hours,
        "recent_projects": recent_projects,
    }


@router.get("/product-engineer")
def get_product_engineer_dashboard(
    current_user: User = Depends(require_role(["ADMIN", "PRODUCT_ENGINEER", "TEAM_LEAD", "PROJECT_MANAGER"])),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """PE backlog metrics, engineer hour allocation chart, and unassigned WO action list."""
    org_id = current_user.organization_id
    wo_filter = [_org_project_filter(WorkOrder, org_id)]

    unassigned_clause = and_(
        WorkOrder.engineer_id.is_(None),
        WorkOrder.assigned_engineer_id.is_(None),
        WorkOrder.assigned_2d_engineer_id.is_(None),
    )

    unassigned_work_orders = (
        db.query(func.count(WorkOrder.id)).filter(*wo_filter, unassigned_clause).scalar() or 0
    )
    pending_estimations = (
        db.query(func.count(WorkOrder.id)).filter(*wo_filter, WorkOrder.status == "Draft").scalar() or 0
    )
    rejected_by_qc = (
        db.query(func.count(WorkOrder.id)).filter(*wo_filter, WorkOrder.qc_status == "Rejected").scalar() or 0
    )

    assigned_expr = func.coalesce(WorkOrder.engineer_id, WorkOrder.assigned_engineer_id, WorkOrder.assigned_2d_engineer_id)
    est_hours_expr = func.coalesce(WorkOrder.estimated_engineer_hours, WorkOrder.estimated_hours, 0.0)

    workload_rows = (
        db.query(User.id, User.name, func.coalesce(func.sum(est_hours_expr), 0.0))
        .join(WorkOrder, assigned_expr == User.id)
        .filter(*wo_filter)
        .group_by(User.id, User.name)
        .order_by(func.sum(est_hours_expr).desc())
        .all()
    )
    engineer_workload = [
        {
            "engineer_id": row[0],
            "engineer_name": row[1],
            "assigned_hours": round(float(row[2] or 0.0), 2),
        }
        for row in workload_rows
    ]

    unassigned_rows = (
        db.query(WorkOrder)
        .filter(*wo_filter, unassigned_clause)
        .order_by(WorkOrder.created_at.desc())
        .limit(15)
        .all()
    )
    unassigned_list = [
        {
            "id": w.id,
            "project_id": w.project_id,
            "wo_number": w.wo_number,
            "code": w.code or w.wo_number,
            "title": w.title or w.scope,
            "room_name": w.room_name or "",
            "status": w.status,
            "priority": w.priority,
            "estimated_hours": float(w.estimated_engineer_hours or w.estimated_hours or 0.0),
            "due_date": w.due_date.isoformat() if w.due_date else None,
        }
        for w in unassigned_rows
    ]

    return {
        "unassigned_work_orders": int(unassigned_work_orders),
        "pending_estimations": int(pending_estimations),
        "rejected_by_qc": int(rejected_by_qc),
        "engineer_workload": engineer_workload,
        "unassigned_list": unassigned_list,
    }


@router.get("/engineer")
def get_engineer_dashboard(
    current_user: User = Depends(
        require_role(["ENGINEER", "ADMIN", "PRODUCT_ENGINEER", "TEAM_LEAD", "PROJECT_MANAGER"])
    ),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Engineer personal task focus list, logged hours, and QC-rejected action items."""
    org_id = current_user.organization_id
    today = datetime.now(timezone.utc).date()

    wo_assigned_clause = or_(
        WorkOrder.engineer_id == current_user.id,
        WorkOrder.assigned_engineer_id == current_user.id,
        WorkOrder.assigned_2d_engineer_id == current_user.id,
        WorkOrder.assigned_to == current_user.id,
    )
    wo_filter = [_org_project_filter(WorkOrder, org_id), wo_assigned_clause]

    wbs_due_today_rows = (
        db.query(WorkOrderBreakdown, WorkOrder)
        .join(WorkOrder, WorkOrderBreakdown.work_order_id == WorkOrder.id)
        .filter(
            _org_project_filter(WorkOrder, org_id),
            WorkOrderBreakdown.assigned_engineer_id == current_user.id,
            WorkOrderBreakdown.planned_date == today,
        )
        .order_by(WorkOrderBreakdown.sequence_order.asc())
        .all()
    )

    my_tasks_today_count = len(wbs_due_today_rows)
    if my_tasks_today_count == 0:
        my_tasks_today_count = (
            db.query(func.count(WorkOrder.id))
            .filter(*wo_filter, WorkOrder.due_date == today)
            .scalar()
            or 0
        )

    my_hours_raw = (
        db.query(func.coalesce(func.sum(TimeLog.hours), 0.0))
        .filter(_org_project_filter(TimeLog, org_id), TimeLog.user_id == current_user.id)
        .scalar()
        or 0.0
    )
    my_hours_logged = round(float(my_hours_raw), 2)

    rejected_wos = (
        db.query(WorkOrder)
        .filter(*wo_filter, WorkOrder.qc_status == "Rejected")
        .order_by(WorkOrder.updated_at.desc())
        .all()
    )
    action_required = [
        {
            "id": w.id,
            "project_id": w.project_id,
            "wo_number": w.wo_number,
            "code": w.code or w.wo_number,
            "room_name": w.room_name or w.title or w.scope,
            "qc_notes": w.qc_notes or "Revisions requested by QC.",
            "updated_at": w.updated_at.isoformat() if w.updated_at else None,
        }
        for w in rejected_wos
    ]

    today_tasks: List[Dict[str, Any]] = []
    if wbs_due_today_rows:
        for b, w in wbs_due_today_rows:
            today_tasks.append(
                {
                    "id": b.id,
                    "work_order_id": w.id,
                    "project_id": w.project_id,
                    "code": w.code or w.wo_number,
                    "title": b.task_name,
                    "room_name": w.room_name or w.title or "",
                    "status": b.status,
                    "estimated_hours": float(b.estimated_hours or 0.0),
                    "actual_hours": float(b.actual_hours or 0.0),
                    "due_date": b.planned_date.isoformat() if b.planned_date else None,
                }
            )
    else:
        active_wos = (
            db.query(WorkOrder)
            .filter(*wo_filter, WorkOrder.status.notin_(["Completed", "Approved"]))
            .order_by(WorkOrder.due_date.asc(), WorkOrder.updated_at.desc())
            .limit(15)
            .all()
        )
        for w in active_wos:
            today_tasks.append(
                {
                    "id": w.id,
                    "work_order_id": w.id,
                    "project_id": w.project_id,
                    "code": w.code or w.wo_number,
                    "title": w.title or w.scope,
                    "room_name": w.room_name or "",
                    "status": w.status,
                    "estimated_hours": float(w.estimated_engineer_hours or w.estimated_hours or 0.0),
                    "actual_hours": float(w.actual_hours or 0.0),
                    "due_date": w.due_date.isoformat() if w.due_date else None,
                }
            )

    return {
        "my_tasks_today": int(my_tasks_today_count),
        "my_hours_logged": my_hours_logged,
        "action_required": action_required,
        "today_tasks": today_tasks,
    }


@router.get("/qc")
def get_qc_dashboard(
    current_user: User = Depends(
        require_role(["QC", "QC_REVIEWER", "ADMIN", "PRODUCT_ENGINEER", "TEAM_LEAD", "PROJECT_MANAGER"])
    ),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """QC review queue counts, same-day review stats, and recent QC action history."""
    org_id = current_user.organization_id
    day_start, day_end = _utc_today_bounds()

    wo_filter = [_org_project_filter(WorkOrder, org_id)]

    pending_reviews = (
        db.query(func.count(WorkOrder.id))
        .filter(*wo_filter, WorkOrder.status == "Ready for QC")
        .scalar()
        or 0
    )

    rejected_today = (
        db.query(func.count(AuditEvent.id))
        .filter(
            AuditEvent.actor_id == current_user.id,
            AuditEvent.action.in_(_QC_REJECT_ACTIONS),
            AuditEvent.created_at >= day_start,
            AuditEvent.created_at < day_end,
        )
        .scalar()
        or 0
    )
    approved_today = (
        db.query(func.count(AuditEvent.id))
        .filter(
            AuditEvent.actor_id == current_user.id,
            AuditEvent.action.in_(_QC_APPROVE_ACTIONS),
            AuditEvent.created_at >= day_start,
            AuditEvent.created_at < day_end,
        )
        .scalar()
        or 0
    )

    queue_rows = (
        db.query(WorkOrder, User.name)
        .outerjoin(User, User.id == func.coalesce(WorkOrder.engineer_id, WorkOrder.assigned_engineer_id))
        .filter(*wo_filter, WorkOrder.status == "Ready for QC")
        .order_by(WorkOrder.updated_at.desc())
        .limit(25)
        .all()
    )
    queue = [
        {
            "id": w.id,
            "project_id": w.project_id,
            "wo_number": w.wo_number,
            "code": w.code or w.wo_number,
            "room_name": w.room_name or w.title or w.scope,
            "engineer_name": eng_name or "Unassigned",
            "submitted_date": (w.drawing_uploaded_at or w.updated_at).isoformat()
            if (w.drawing_uploaded_at or w.updated_at)
            else None,
            "priority": w.priority,
        }
        for w, eng_name in queue_rows
    ]

    hist_rows = (
        db.query(AuditEvent)
        .filter(
            AuditEvent.actor_id == current_user.id,
            AuditEvent.action.in_(_QC_APPROVE_ACTIONS + _QC_REJECT_ACTIONS),
        )
        .order_by(AuditEvent.created_at.desc())
        .limit(10)
        .all()
    )

    wo_ids = [ev.entity_id for ev in hist_rows if ev.entity_id]
    wos_by_id: Dict[str, WorkOrder] = {}
    if wo_ids:
        for w in db.query(WorkOrder).filter(*wo_filter, WorkOrder.id.in_(wo_ids)).all():
            wos_by_id[w.id] = w

    recent_history: List[Dict[str, Any]] = []
    for ev in hist_rows:
        wo_obj = wos_by_id.get(ev.entity_id)
        if wo_ids and wo_obj is None and org_id is not None:
            continue
        is_approved = ev.action in _QC_APPROVE_ACTIONS
        detail = ev.detail if isinstance(ev.detail, dict) else {}
        recent_history.append(
            {
                "id": ev.id,
                "work_order_id": ev.entity_id,
                "project_id": ev.project_id or (wo_obj.project_id if wo_obj else None),
                "wo_code": (wo_obj.code or wo_obj.wo_number) if wo_obj else detail.get("wo_number") or ev.entity_id[:8],
                "action": "Approved" if is_approved else "Rejected",
                "notes": detail.get("reason") or detail.get("notes") or "",
                "timestamp": ev.created_at.isoformat() if ev.created_at else None,
            }
        )

    return {
        "pending_reviews": int(pending_reviews),
        "approved_today": int(approved_today),
        "rejected_today": int(rejected_today),
        "queue": queue,
        "recent_history": recent_history,
    }
