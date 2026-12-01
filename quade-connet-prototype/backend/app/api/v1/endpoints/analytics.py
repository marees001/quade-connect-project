"""
Phase 7: Advanced Business Analytics & Executive Dashboards API.

All endpoints are strictly guarded by `require_role(["admin", "product_engineer"])`
and scoped to the caller's `organization_id` using real SQLAlchemy aggregations.
"""

from collections import Counter
from datetime import date, timedelta
import json
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import case, func, or_
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.dependencies.auth import require_role
from app.models.audit_event import AuditEvent
from app.models.employee import AIDrawingInspection, DailyLog
from app.models.operations import TimeLog, WorkOrder, WorkOrderBreakdown
from app.models.project import Project
from app.models.user import User, UserRole

router = APIRouter(tags=["Phase 7 Executive Analytics"])

RULE_DISPLAY_NAMES: Dict[str, str] = {
    "R1": "R1 Title Block Completeness",
    "R2": "R2 Cross-Sheet Consistency",
    "R3": "R3 Sheet Number Validation",
    "R4": "R4 View Naming & Numbering",
    "R5": "R5 Scale Annotation",
    "R6": "R6 Architectural Reference",
    "B1": "B1 Material & Hardware Tags",
}


def _org_project_ids_subquery(db: Session, org_id: Optional[str]):
    q = db.query(Project.id)
    if org_id:
        q = q.filter(Project.organization_id == org_id)
    return q.subquery()


def _normalize_rule_label(rule_id: Optional[str], condition: Optional[str] = None) -> tuple[str, str]:
    raw_id = str(rule_id or "").strip().upper()
    prefix = raw_id.split(".")[0].split("-")[0] if raw_id else ""
    if prefix in RULE_DISPLAY_NAMES:
        return prefix, RULE_DISPLAY_NAMES[prefix]
    if raw_id and condition:
        return raw_id, f"{raw_id} {condition}".strip()
    if raw_id:
        return raw_id, raw_id
    if condition:
        return condition[:16], condition
    return "QC", "General QC Rule Violation"


@router.get("/profitability")
def get_profitability_analytics(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role(["admin", "product_engineer"])),
) -> Dict[str, Any]:
    """
    Real SQLAlchemy profitability analytics across all projects in the organization:
    - total_estimated_hours: Sum of (eng_estimated_hours + qc_estimated_hours), falling back to estimated_hours
    - total_actual_hours: Sum of TimeLog hours (or duration_minutes / 60), falling back to WorkOrder.actual_hours
    - efficiency_ratio: (total_estimated_hours / total_actual_hours) * 100
    - project_profitability: Per-project estimated, actual, and variance hours
    """
    org_id = current_user.organization_id

    est_expr = case(
        (
            (func.coalesce(WorkOrder.eng_estimated_hours, 0.0) + func.coalesce(WorkOrder.qc_estimated_hours, 0.0)) > 0,
            func.coalesce(WorkOrder.eng_estimated_hours, 0.0) + func.coalesce(WorkOrder.qc_estimated_hours, 0.0),
        ),
        else_=func.coalesce(WorkOrder.estimated_hours, 0.0),
    )

    wo_q = (
        db.query(
            Project.id.label("project_id"),
            Project.name.label("project_name"),
            func.coalesce(func.sum(est_expr), 0.0).label("estimated_hours"),
            func.coalesce(func.sum(WorkOrder.actual_hours), 0.0).label("wo_actual_hours"),
        )
        .outerjoin(WorkOrder, WorkOrder.project_id == Project.id)
    )
    if org_id:
        wo_q = wo_q.filter(Project.organization_id == org_id)
    wo_rows = wo_q.group_by(Project.id, Project.name).all()

    timelog_hours_expr = case(
        (func.coalesce(TimeLog.hours, 0.0) > 0, func.coalesce(TimeLog.hours, 0.0)),
        else_=func.coalesce(TimeLog.duration_minutes, 0.0) / 60.0,
    )

    tl_q = db.query(
        TimeLog.project_id.label("project_id"),
        func.coalesce(func.sum(timelog_hours_expr), 0.0).label("logged_hours"),
    )
    if org_id:
        proj_subq = _org_project_ids_subquery(db, org_id)
        tl_q = tl_q.filter(
            or_(
                TimeLog.organization_id == org_id,
                TimeLog.project_id.in_(db.query(proj_subq.c.id)),
            )
        )
    tl_rows = tl_q.group_by(TimeLog.project_id).all()
    tl_by_project: Dict[str, float] = {
        str(row.project_id): float(row.logged_hours or 0.0)
        for row in tl_rows
        if row.project_id
    }

    # Also capture total TimeLog hours even if some TimeLogs only have work_order_id and no project_id
    orphan_tl_q = (
        db.query(
            WorkOrder.project_id.label("project_id"),
            func.coalesce(func.sum(timelog_hours_expr), 0.0).label("logged_hours"),
        )
        .join(WorkOrder, TimeLog.work_order_id == WorkOrder.id)
        .filter(TimeLog.project_id.is_(None))
    )
    if org_id:
        proj_subq = _org_project_ids_subquery(db, org_id)
        orphan_tl_q = orphan_tl_q.filter(WorkOrder.project_id.in_(db.query(proj_subq.c.id)))
    for row in orphan_tl_q.group_by(WorkOrder.project_id).all():
        if row.project_id:
            pid = str(row.project_id)
            tl_by_project[pid] = tl_by_project.get(pid, 0.0) + float(row.logged_hours or 0.0)

    project_profitability: List[Dict[str, Any]] = []
    total_estimated = 0.0
    total_actual = 0.0

    for row in wo_rows:
        pid = str(row.project_id)
        est_h = round(float(row.estimated_hours or 0.0), 2)
        tl_h = tl_by_project.get(pid, 0.0)
        wo_act_h = float(row.wo_actual_hours or 0.0)
        act_h = round(tl_h if tl_h > 0 else wo_act_h, 2)
        variance_h = round(est_h - act_h, 2)

        total_estimated += est_h
        total_actual += act_h

        project_profitability.append(
            {
                "project_id": pid,
                "project_name": row.project_name or "Untitled Project",
                "estimated_hours": est_h,
                "actual_hours": act_h,
                "variance_hours": variance_h,
            }
        )

    project_profitability.sort(key=lambda item: (item["estimated_hours"], item["actual_hours"]), reverse=True)

    total_estimated = round(total_estimated, 2)
    total_actual = round(total_actual, 2)
    efficiency_ratio = round((total_estimated / total_actual) * 100.0, 1) if total_actual > 0 else 0.0

    return {
        "total_estimated_hours": total_estimated,
        "total_actual_hours": total_actual,
        "efficiency_ratio": efficiency_ratio,
        "project_profitability": project_profitability,
    }


@router.get("/engineer-performance")
def get_engineer_performance(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role(["admin", "product_engineer"])),
) -> Dict[str, Any]:
    """
    Aggregates per-engineer performance metrics:
    - total_tasks_completed
    - total_hours_logged
    - qc_rejections
    Sorted by total_hours_logged descending.
    """
    org_id = current_user.organization_id

    eng_q = db.query(User).filter(User.role == UserRole.ENGINEER)
    if org_id:
        eng_q = eng_q.filter(User.organization_id == org_id)
    engineers = eng_q.all()

    if not engineers:
        return {"engineer_stats": []}

    eng_ids = [u.id for u in engineers]

    # 1. Total hours logged per engineer from TimeLog
    timelog_hours_expr = case(
        (func.coalesce(TimeLog.hours, 0.0) > 0, func.coalesce(TimeLog.hours, 0.0)),
        else_=func.coalesce(TimeLog.duration_minutes, 0.0) / 60.0,
    )
    tl_rows = (
        db.query(
            TimeLog.user_id.label("user_id"),
            func.coalesce(func.sum(timelog_hours_expr), 0.0).label("hours_logged"),
        )
        .filter(TimeLog.user_id.in_(eng_ids))
        .group_by(TimeLog.user_id)
        .all()
    )
    hours_by_user: Dict[str, float] = {
        str(r.user_id): float(r.hours_logged or 0.0) for r in tl_rows
    }

    # 2. Completed WBS Breakdown micro-tasks per engineer
    completed_statuses = ("Completed", "Done", "Approved", "Verified_Completed")
    bd_rows = (
        db.query(
            WorkOrderBreakdown.assigned_engineer_id.label("user_id"),
            func.count(WorkOrderBreakdown.id).label("completed_count"),
        )
        .filter(
            WorkOrderBreakdown.assigned_engineer_id.in_(eng_ids),
            WorkOrderBreakdown.status.in_(completed_statuses),
        )
        .group_by(WorkOrderBreakdown.assigned_engineer_id)
        .all()
    )
    bd_completed_by_user: Dict[str, int] = {
        str(r.user_id): int(r.completed_count or 0) for r in bd_rows
    }

    # 3. Completed Work Orders & currently rejected Work Orders per engineer
    wo_q = db.query(WorkOrder).filter(
        or_(
            WorkOrder.assigned_engineer_id.in_(eng_ids),
            WorkOrder.engineer_id.in_(eng_ids),
            WorkOrder.assigned_to.in_(eng_ids),
        )
    )
    if org_id:
        proj_subq = _org_project_ids_subquery(db, org_id)
        wo_q = wo_q.filter(
            or_(
                WorkOrder.organization_id == org_id,
                WorkOrder.project_id.in_(db.query(proj_subq.c.id)),
            )
        )
    work_orders = wo_q.all()

    wo_completed_by_user: Counter[str] = Counter()
    wo_rejected_by_user: Counter[str] = Counter()
    wo_hours_fallback: Dict[str, float] = {}
    wo_owner_map: Dict[str, str] = {}

    for wo in work_orders:
        owner = wo.assigned_engineer_id or wo.engineer_id or wo.assigned_to
        if not owner or owner not in eng_ids:
            continue
        wo_owner_map[wo.id] = owner

        if (
            wo.eng_status in ("Completed", "Approved", "Ready for QC")
            or wo.status in ("Completed", "Approved", "Verified_Completed", "Ready for QC")
        ):
            wo_completed_by_user[owner] += 1

        if wo.qc_status == "Rejected" or wo.status == "Rejected":
            wo_rejected_by_user[owner] += 1

        wo_hours_fallback[owner] = wo_hours_fallback.get(owner, 0.0) + float(
            wo.eng_actual_hours or wo.actual_hours or 0.0
        )

    # 4. Historical QC Rejection audit events mapped to the work order's assigned engineer
    audit_rejections_by_user: Counter[str] = Counter()
    if wo_owner_map:
        rej_events = (
            db.query(AuditEvent.entity_id, func.count(AuditEvent.id).label("cnt"))
            .filter(
                AuditEvent.entity_id.in_(list(wo_owner_map.keys())),
                AuditEvent.action.in_(("QC_AUTOMATION_REJECTED", "QC_REJECTED", "WORK_ORDER_REJECTED")),
            )
            .group_by(AuditEvent.entity_id)
            .all()
        )
        for ev in rej_events:
            eng_id = wo_owner_map.get(str(ev.entity_id))
            if eng_id:
                audit_rejections_by_user[eng_id] += int(ev.cnt or 0)

    engineer_stats: List[Dict[str, Any]] = []
    for eng in engineers:
        uid = str(eng.id)
        tl_hours = hours_by_user.get(uid, 0.0)
        total_hours = round(tl_hours if tl_hours > 0 else wo_hours_fallback.get(uid, 0.0), 2)
        tasks_completed = bd_completed_by_user.get(uid, 0) + wo_completed_by_user.get(uid, 0)
        qc_rejections = max(audit_rejections_by_user.get(uid, 0), wo_rejected_by_user.get(uid, 0))

        engineer_stats.append(
            {
                "engineer_id": uid,
                "name": eng.name or eng.email,
                "email": eng.email,
                "total_tasks_completed": tasks_completed,
                "total_hours_logged": total_hours,
                "qc_rejections": qc_rejections,
            }
        )

    engineer_stats.sort(
        key=lambda item: (item["total_hours_logged"], item["total_tasks_completed"]),
        reverse=True,
    )

    return {"engineer_stats": engineer_stats}


@router.get("/qc-insights")
def get_qc_insights(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role(["admin", "product_engineer"])),
) -> Dict[str, Any]:
    """
    Aggregates QC quality metrics across the organization:
    - rejection_rate: Percentage of Work Orders rejected by QC
    - top_failed_rules: Most frequently failed automated QC rules (R1-R6, B1)
    - avg_time_in_qc: Average hours a Work Order spends in QC
    """
    org_id = current_user.organization_id

    wo_q = db.query(WorkOrder)
    if org_id:
        proj_subq = _org_project_ids_subquery(db, org_id)
        wo_q = wo_q.filter(
            or_(
                WorkOrder.organization_id == org_id,
                WorkOrder.project_id.in_(db.query(proj_subq.c.id)),
            )
        )

    total_wos = wo_q.count()
    wo_ids = [row[0] for row in wo_q.with_entities(WorkOrder.id).all()]

    # 1. Rejection rate (currently rejected OR historically rejected in AuditEvent)
    rejected_wo_ids = set(
        row[0]
        for row in wo_q.filter(
            or_(WorkOrder.qc_status == "Rejected", WorkOrder.status == "Rejected")
        )
        .with_entities(WorkOrder.id)
        .all()
    )
    if wo_ids:
        hist_rejected = (
            db.query(AuditEvent.entity_id)
            .filter(
                AuditEvent.entity_id.in_(wo_ids),
                AuditEvent.action.in_(("QC_AUTOMATION_REJECTED", "QC_REJECTED", "WORK_ORDER_REJECTED")),
            )
            .distinct()
            .all()
        )
        for row in hist_rejected:
            if row[0]:
                rejected_wo_ids.add(str(row[0]))

    rejection_rate = round((len(rejected_wo_ids) / total_wos) * 100.0, 1) if total_wos > 0 else 0.0

    # 2. Top failed QC rules from AIDrawingInspection records
    rule_counter: Counter[str] = Counter()
    rule_id_for_label: Dict[str, str] = {}

    if wo_ids:
        inspections = (
            db.query(AIDrawingInspection)
            .filter(AIDrawingInspection.work_order_id.in_(wo_ids))
            .all()
        )
        for insp in inspections:
            counted_from_missing = False
            if insp.missing_annotations_json:
                try:
                    parsed = json.loads(insp.missing_annotations_json)
                    if isinstance(parsed, list):
                        for item in parsed:
                            if isinstance(item, dict):
                                rid, label = _normalize_rule_label(
                                    item.get("rule_id") or item.get("condition_id"),
                                    item.get("condition") or item.get("message"),
                                )
                                rule_counter[label] += 1
                                rule_id_for_label[label] = rid
                                counted_from_missing = True
                            elif isinstance(item, str) and item.strip():
                                rid, label = _normalize_rule_label(item.strip()[:4], item.strip())
                                rule_counter[label] += 1
                                rule_id_for_label[label] = rid
                                counted_from_missing = True
                except Exception:
                    pass

            if not counted_from_missing and insp.qc_101_precheck_json:
                try:
                    report = json.loads(insp.qc_101_precheck_json)
                    if isinstance(report, dict):
                        # Parse R1-R6/B1 structured report if present
                        rules_list = report.get("rules") or report.get("document_rules") or []
                        if isinstance(rules_list, list):
                            for r in rules_list:
                                if isinstance(r, dict) and str(r.get("status", "")).upper() in ("FAIL", "FALSE"):
                                    rid, label = _normalize_rule_label(
                                        r.get("rule_id"),
                                        r.get("rule_name") or r.get("name"),
                                    )
                                    rule_counter[label] += 1
                                    rule_id_for_label[label] = rid
                except Exception:
                    pass

    top_failed_rules = [
        {
            "rule_id": rule_id_for_label.get(label, "QC"),
            "rule_name": label,
            "count": count,
        }
        for label, count in rule_counter.most_common(8)
    ]

    # 3. Average time in QC (hours)
    avg_time_in_qc = 0.0
    if wo_ids:
        # Primary: average qc_actual_hours on WorkOrders where > 0
        avg_wo_qc = (
            db.query(func.avg(WorkOrder.qc_actual_hours))
            .filter(WorkOrder.id.in_(wo_ids), WorkOrder.qc_actual_hours > 0)
            .scalar()
        )
        if avg_wo_qc and float(avg_wo_qc) > 0:
            avg_time_in_qc = round(float(avg_wo_qc), 2)
        else:
            # Secondary: average TimeLog hours on QC breakdowns or by QC users
            timelog_hours_expr = case(
                (func.coalesce(TimeLog.hours, 0.0) > 0, func.coalesce(TimeLog.hours, 0.0)),
                else_=func.coalesce(TimeLog.duration_minutes, 0.0) / 60.0,
            )
            qc_tl_avg = (
                db.query(func.avg(timelog_hours_expr))
                .join(User, TimeLog.user_id == User.id)
                .filter(
                    TimeLog.work_order_id.in_(wo_ids),
                    User.role == UserRole.QC_REVIEWER,
                )
                .scalar()
            )
            if qc_tl_avg and float(qc_tl_avg) > 0:
                avg_time_in_qc = round(float(qc_tl_avg), 2)
            else:
                # Tertiary: average elapsed hours between submission and QC decision in AuditEvent
                qc_events = (
                    db.query(AuditEvent)
                    .filter(
                        AuditEvent.entity_id.in_(wo_ids),
                        AuditEvent.action.in_(
                            (
                                "SUBMITTED_TO_QC",
                                "INTERNAL_QC_SUBMITTED",
                                "QC_APPROVED",
                                "QC_AUTOMATION_REJECTED",
                                "QC_REJECTED",
                            )
                        ),
                    )
                    .order_by(AuditEvent.created_at.asc())
                    .all()
                )
                submit_times: Dict[str, Any] = {}
                durations_hours: List[float] = []
                for ev in qc_events:
                    eid = str(ev.entity_id)
                    if ev.action in ("SUBMITTED_TO_QC", "INTERNAL_QC_SUBMITTED"):
                        submit_times[eid] = ev.created_at
                    elif eid in submit_times and ev.created_at and submit_times[eid]:
                        delta = (ev.created_at - submit_times[eid]).total_seconds() / 3600.0
                        if delta >= 0:
                            durations_hours.append(delta)
                if durations_hours:
                    avg_time_in_qc = round(sum(durations_hours) / len(durations_hours), 2)

    return {
        "total_work_orders": total_wos,
        "rejected_work_orders": len(rejected_wo_ids),
        "rejection_rate": rejection_rate,
        "top_failed_rules": top_failed_rules,
        "avg_time_in_qc": avg_time_in_qc,
    }


# ══════════════════════════════════════════════════════════════════════════════
# PHASE 9.2: EMPLOYEE KPI ENGINE & ERROR TRACKING
# ══════════════════════════════════════════════════════════════════════════════

def _compute_user_kpi(db: Session, user: User) -> Dict[str, Any]:
    uid = str(user.id)

    # 1. Attendance / Login Streak (consecutive calendar days with a DailyLog check-in)
    log_dates = sorted(
        {
            row[0]
            for row in db.query(DailyLog.date)
            .filter(DailyLog.user_id == uid)
            .all()
            if row[0] is not None
        },
        reverse=True,
    )
    login_streak = 0
    if log_dates:
        cursor = date.today()
        if log_dates[0] == cursor - timedelta(days=1):
            cursor = cursor - timedelta(days=1)
        for d in log_dates:
            if d == cursor:
                login_streak += 1
                cursor -= timedelta(days=1)
            else:
                break

    # 2. Assigned Work Orders & Quality (Error Rate)
    wos = (
        db.query(WorkOrder)
        .filter(
            or_(
                WorkOrder.assigned_engineer_id == uid,
                WorkOrder.engineer_id == uid,
                WorkOrder.assigned_to == uid,
            )
        )
        .all()
    )
    total_assigned = len(wos)
    wo_ids = [w.id for w in wos]

    completed_wos = [
        w
        for w in wos
        if (w.eng_status or "") in ("Completed", "Approved", "Ready for QC")
        or (w.status or "") in ("Completed", "Approved", "Verified_Completed", "Ready for QC")
    ]
    bd_completed = (
        db.query(func.count(WorkOrderBreakdown.id))
        .filter(
            WorkOrderBreakdown.assigned_engineer_id == uid,
            WorkOrderBreakdown.status.in_(("Completed", "Done", "Approved")),
        )
        .scalar()
        or 0
    )
    tasks_completed = len(completed_wos) + int(bd_completed)

    rejected_wo_count = sum(
        1 for w in wos if (w.qc_status or "") == "Rejected" or (w.status or "") == "Rejected"
    )
    stored_errors = int(getattr(user, "error_count", 0) or 0)
    effective_rejections = max(rejected_wo_count, stored_errors)
    error_rate = (
        round((effective_rejections / total_assigned) * 100.0, 1)
        if total_assigned > 0
        else (min(100.0, float(effective_rejections) * 20.0) if effective_rejections > 0 else 0.0)
    )

    # 3. Efficiency (Avg completion time vs Estimated hours)
    est_list: List[float] = []
    act_list: List[float] = []
    for w in wos:
        est = float(w.eng_estimated_hours or 0.0) + float(w.qc_estimated_hours or 0.0)
        if est <= 0:
            est = float(w.estimated_hours or 0.0)
        act = float(w.eng_actual_hours or w.actual_hours or 0.0)
        if est > 0:
            est_list.append(est)
        if act > 0:
            act_list.append(act)

    if not act_list:
        tl_hours = (
            db.query(func.coalesce(func.sum(TimeLog.hours), 0.0))
            .filter(TimeLog.user_id == uid)
            .scalar()
            or 0.0
        )
        if float(tl_hours) > 0 and total_assigned > 0:
            act_list.append(float(tl_hours) / total_assigned)

    avg_completion_time = round(sum(act_list) / len(act_list), 2) if act_list else 0.0
    avg_estimated_time = round(sum(est_list) / len(est_list), 2) if est_list else 0.0

    # 4. Specific QC Rule Failures for Drill-Down Modal
    rule_counter: Counter[str] = Counter()
    if wo_ids:
        inspections = (
            db.query(AIDrawingInspection)
            .filter(AIDrawingInspection.work_order_id.in_(wo_ids))
            .all()
        )
        for insp in inspections:
            if insp.missing_annotations_json:
                try:
                    parsed = json.loads(insp.missing_annotations_json)
                    if isinstance(parsed, list):
                        for item in parsed:
                            if isinstance(item, dict):
                                _, label = _normalize_rule_label(
                                    item.get("rule_id") or item.get("condition_id"),
                                    item.get("condition") or item.get("message"),
                                )
                                rule_counter[label] += 1
                except Exception:
                    pass

    failed_rules = [
        {"rule_name": label, "count": cnt}
        for label, cnt in rule_counter.most_common(10)
    ]

    # 5. Composite KPI Score (40% Quality, 40% Efficiency, 20% Attendance)
    quality_score = max(0.0, 100.0 - error_rate)
    if avg_completion_time > 0 and avg_estimated_time > 0:
        efficiency_score = min(100.0, (avg_estimated_time / avg_completion_time) * 100.0)
    elif tasks_completed > 0:
        efficiency_score = 88.0
    else:
        efficiency_score = 75.0
    attendance_score = min(100.0, 50.0 + login_streak * 10.0) if login_streak > 0 else 50.0

    kpi_score = round(
        (0.40 * quality_score) + (0.40 * efficiency_score) + (0.20 * attendance_score),
        1,
    )

    return {
        "user_id": uid,
        "name": user.name or user.email,
        "email": user.email,
        "role": getattr(user.role, "value", str(user.role)),
        "login_streak": login_streak,
        "avg_completion_time": avg_completion_time,
        "avg_estimated_time": avg_estimated_time,
        "error_count": effective_rejections,
        "error_rate": error_rate,
        "tasks_completed": tasks_completed,
        "total_work_orders": total_assigned,
        "kpi_score": kpi_score,
        "failed_rules": failed_rules,
    }


@router.get("/employee-kpi/{user_id}")
def get_employee_kpi(
    user_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role(["admin", "product_engineer"])),
) -> Dict[str, Any]:
    target = db.get(User, user_id)
    if not target:
        raise HTTPException(status_code=404, detail="Employee not found.")
    if (
        current_user.organization_id
        and target.organization_id
        and target.organization_id != current_user.organization_id
    ):
        raise HTTPException(status_code=403, detail="Cross-tenant employee access denied.")
    return _compute_user_kpi(db, target)


@router.get("/all-employees-kpi")
def get_all_employees_kpi(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role(["admin", "product_engineer"])),
) -> Dict[str, Any]:
    internal_roles = (
        UserRole.ENGINEER,
        UserRole.QC_REVIEWER,
        UserRole.PRODUCT_ENGINEER,
        UserRole.TEAM_LEAD,
        UserRole.PROJECT_MANAGER,
    )
    q = db.query(User).filter(User.role.in_(internal_roles), User.is_active.is_(True))
    if current_user.organization_id:
        q = q.filter(User.organization_id == current_user.organization_id)
    users = q.all()

    rows = [_compute_user_kpi(db, u) for u in users]
    rows.sort(key=lambda r: (r["kpi_score"], r["tasks_completed"]), reverse=True)

    # Assign MVP badge to top performer & Needs Training badge if error_rate > 20%
    for idx, row in enumerate(rows):
        badges: List[str] = []
        if idx == 0 and (row["tasks_completed"] > 0 or row["kpi_score"] >= 75.0):
            badges.append("MVP")
        if row["error_rate"] > 20.0:
            badges.append("Needs Training")
        row["badges"] = badges

    return {"employees": rows, "total": len(rows)}

