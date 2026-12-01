"""Real SQLAlchemy-Aggregated Project Analytics API (Zero Hardcoded Numbers)."""

from datetime import date, datetime, timezone
from typing import Any, Dict, List

from fastapi import APIRouter, Depends
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.api.v1.endpoints.auth import get_current_user
from app.core.database import get_db
from app.dependencies.auth import require_project_access
from app.models.operations import (
    Drawing,
    DrawingRevision,
    QCChecklistCategory,
    QCChecklistItem,
    QCReviewResponse,
    WorkOrder,
    WorkOrderBreakdown,
    WorkOrderDocument,
)
from app.models.project import Project
from app.models.user import User

router = APIRouter()


@router.get("/projects/{project_id}/analytics")
async def get_project_analytics(
    project_id: str,
    project: Project = Depends(require_project_access),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Compute real-time Project Completion, QC Rejection Reasons (Pie), and Engineer Workload (Bar) from DB."""
    work_orders = (
        db.query(WorkOrder)
        .filter(WorkOrder.project_id == project.id)
        .all()
    )
    wo_ids = [w.id for w in work_orders]

    # 1. WBS Completion Math: Project Completion = (Completed WBS Tasks / Total WBS Tasks) * 100
    # Rejected work orders / tasks are NEVER counted as completed.
    breakdowns = (
        db.query(WorkOrderBreakdown)
        .filter(WorkOrderBreakdown.work_order_id.in_(wo_ids))
        .all()
        if wo_ids
        else []
    )
    wo_by_id = {w.id: w for w in work_orders}

    total_wbs_tasks = len(breakdowns)
    completed_wbs_tasks = 0
    overdue_tasks_count = 0
    today = datetime.now(timezone.utc).date()

    for b in breakdowns:
        parent_wo = wo_by_id.get(b.work_order_id)
        parent_rejected = bool(
            parent_wo
            and (
                (parent_wo.status or "").lower() == "rejected"
                or (parent_wo.qc_status or "").lower() == "rejected"
            )
        )
        st = (b.status or "").strip().lower()
        if st in {"done", "completed", "approved"} and not parent_rejected:
            completed_wbs_tasks += 1
        elif b.planned_date and isinstance(b.planned_date, date) and b.planned_date < today:
            overdue_tasks_count += 1

    completion_percent = (
        round((completed_wbs_tasks / total_wbs_tasks) * 100.0, 1)
        if total_wbs_tasks > 0
        else 0.0
    )

    # 2. Work Order Status Breakdown (Completed, In Progress, Awaiting QC, Rejected, Blocked, Not Started)
    status_counts = {
        "Completed": 0,
        "In Progress": 0,
        "Awaiting QC": 0,
        "Rejected": 0,
        "Blocked": 0,
        "Not Started": 0,
    }
    eng_est_total = 0.0
    eng_act_total = 0.0
    qc_est_total = 0.0
    qc_act_total = 0.0

    for w in work_orders:
        eng_est_total += float(w.eng_estimated_hours or w.estimated_hours or w.budget_hours or 0.0)
        eng_act_total += float(w.eng_actual_hours or w.actual_hours or 0.0)
        qc_est_total += float(w.qc_estimated_hours or w.estimated_qc_hours or 0.0)
        qc_act_total += float(w.qc_actual_hours or 0.0)

        st_low = (w.status or "").strip().lower()
        qc_low = (w.qc_status or "").strip().lower()
        if st_low == "rejected" or qc_low == "rejected":
            status_counts["Rejected"] += 1
        elif st_low in {"completed", "approved", "qc approved"} or qc_low == "approved":
            status_counts["Completed"] += 1
        elif st_low in {"ready for qc", "qc", "qc_review"}:
            status_counts["Awaiting QC"] += 1
        elif st_low == "blocked":
            status_counts["Blocked"] += 1
        elif st_low == "in progress":
            status_counts["In Progress"] += 1
        else:
            status_counts["Not Started"] += 1

    # 3. QC Rejection Reasons (Pie Chart) — aggregated from QCReviewResponse (Fail) + WorkOrder.qc_notes
    rejection_map: Dict[str, int] = {}
    if wo_ids:
        failed_cat_rows = (
            db.query(QCChecklistCategory.name, func.count(QCReviewResponse.id))
            .join(QCChecklistItem, QCChecklistItem.category_id == QCChecklistCategory.id)
            .join(QCReviewResponse, QCReviewResponse.checklist_item_id == QCChecklistItem.id)
            .filter(
                QCReviewResponse.work_order_id.in_(wo_ids),
                QCReviewResponse.status == "Fail",
            )
            .group_by(QCChecklistCategory.name)
            .all()
        )
        for cat_name, cnt in failed_cat_rows:
            rejection_map[cat_name] = rejection_map.get(cat_name, 0) + int(cnt)

        for w in work_orders:
            if (w.qc_status or "").lower() == "rejected" or (w.status or "").lower() == "rejected":
                note_bucket = "General QC Redline"
                note_low = (w.qc_notes or "").lower()
                if "dimension" in note_low or "scribe" in note_low:
                    note_bucket = "Dimensions"
                elif "veneer" in note_low or "finish" in note_low or "grain" in note_low:
                    note_bucket = "Material/Finish"
                elif "countertop" in note_low or "overhang" in note_low:
                    note_bucket = "Countertop"
                elif "hardware" in note_low or "hinge" in note_low:
                    note_bucket = "Hardware"
                if note_bucket not in rejection_map:
                    rejection_map[note_bucket] = 1

    qc_rejection_reasons: List[Dict[str, Any]] = [
        {"reason": k, "count": v}
        for k, v in sorted(rejection_map.items(), key=lambda x: x[1], reverse=True)
    ]

    # 4. Engineer Workload (Bar Chart) — aggregated from WorkOrderBreakdown & WorkOrder
    workload_by_eng: Dict[str, Dict[str, Any]] = {}
    user_ids = set()
    for w in work_orders:
        uid = w.assigned_engineer_id or w.engineer_id or w.assigned_to
        if uid:
            user_ids.add(uid)
    for b in breakdowns:
        if b.assigned_engineer_id:
            user_ids.add(b.assigned_engineer_id)

    users_map = (
        {u.id: u for u in db.query(User).filter(User.id.in_(list(user_ids))).all()}
        if user_ids
        else {}
    )

    for w in work_orders:
        uid = w.assigned_engineer_id or w.engineer_id or w.assigned_to or "unassigned"
        uname = users_map[uid].name if uid in users_map else (w.assigned_lead or "Unassigned")
        entry = workload_by_eng.setdefault(
            uid,
            {
                "engineer_id": uid,
                "engineer_name": uname,
                "estimated_hours": 0.0,
                "actual_hours": 0.0,
                "work_orders_count": 0,
                "completed_work_orders": 0,
            },
        )
        entry["estimated_hours"] = round(
            entry["estimated_hours"] + float(w.eng_estimated_hours or w.estimated_hours or 0.0), 2
        )
        entry["actual_hours"] = round(
            entry["actual_hours"] + float(w.eng_actual_hours or w.actual_hours or 0.0), 2
        )
        entry["work_orders_count"] += 1
        if (w.status or "").lower() in {"completed", "approved", "qc approved"}:
            entry["completed_work_orders"] += 1

    engineer_workload = sorted(
        workload_by_eng.values(), key=lambda x: x["estimated_hours"], reverse=True
    )

    # 5. Revision counts
    revision_count = (
        db.query(func.count(WorkOrderDocument.id))
        .filter(WorkOrderDocument.work_order_id.in_(wo_ids))
        .scalar()
        or 0
        if wo_ids
        else 0
    )
    drawing_rev_count = (
        db.query(func.count(DrawingRevision.id))
        .join(Drawing, Drawing.id == DrawingRevision.drawing_id)
        .filter(Drawing.project_id == project.id)
        .scalar()
        or 0
    )

    return {
        "project_id": project.id,
        "project_number": project.project_number,
        "project_name": project.name,
        "completion_formula": "(Completed WBS Tasks / Total WBS Tasks) * 100",
        "completed_wbs_tasks": completed_wbs_tasks,
        "total_wbs_tasks": total_wbs_tasks,
        "completion_percent": completion_percent,
        "total_work_orders": len(work_orders),
        "status_breakdown": status_counts,
        "qc_rejection_reasons": qc_rejection_reasons,
        "engineer_workload": engineer_workload,
        "estimated_vs_actual": {
            "eng_estimated_hours": round(eng_est_total, 2),
            "eng_actual_hours": round(eng_act_total, 2),
            "qc_estimated_hours": round(qc_est_total, 2),
            "qc_actual_hours": round(qc_act_total, 2),
            "total_estimated_hours": round(eng_est_total + qc_est_total, 2),
            "total_actual_hours": round(eng_act_total + qc_act_total, 2),
        },
        "overdue_tasks_count": overdue_tasks_count,
        "revision_count": int(revision_count + drawing_rev_count),
    }
