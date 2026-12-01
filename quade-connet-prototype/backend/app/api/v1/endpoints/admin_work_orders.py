import csv
import io
import json
import os
import zipfile
import xml.etree.ElementTree as ET
from datetime import date, datetime, timezone
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.v1.endpoints.auth import get_current_user
from app.core.database import get_db
from app.core.permissions import record_audit
from app.dependencies.auth import _normalize_role, require_project_access
from app.models.operations import TimeLog, WorkOrder, WorkOrderBreakdown
from app.models.project import Project, ProjectMember
from app.models.task import Task
from app.models.user import User
from app.services.estimation_engine import (
    ESTIMATION_RULE_VERSION,
    PRODUCT_TYPE_RULES,
    calculate_estimate,
    normalize_work_type,
    serialize_snapshot,
)
from app.services.notifications import create_notification, notify_engineer_rejected

router = APIRouter()

WO_MANAGER_ROLES = {"admin", "product_engineer", "team_lead", "pm", "project_manager"}

# Editable per-work-type rate table (hours per elevation)
WORK_TYPE_HOUR_RATES: Dict[str, float] = {
    "New Drawing": 4.0,
    "Shop Drawing": 4.0,
    "Revision": 2.0,
    "Redline": 1.5,
    "CNC Cut List": 3.0,
    "As-Built": 2.5,
    "Submittal": 3.5,
}
QC_HOURS_RATIO = 0.25


def calculate_suggested_hours(elevation_count: int, work_type: Optional[str]) -> Dict[str, float]:
    elev = max(int(elevation_count or 1), 1)
    wtype = (work_type or "New Drawing").strip()
    rate = WORK_TYPE_HOUR_RATES.get(wtype)
    if rate is None:
        for k, v in WORK_TYPE_HOUR_RATES.items():
            if k.lower() == wtype.lower():
                rate = v
                break
    if rate is None:
        rate = 4.0
    eng_hours = round(elev * rate, 2)
    qc_hours = round(eng_hours * QC_HOURS_RATIO, 2)
    return {
        "rate_per_elevation": rate,
        "estimated_engineer_hours": eng_hours,
        "estimated_qc_hours": qc_hours,
    }


def _can_manage_work_orders(user: User, project: Project, db: Session) -> bool:
    role_str = _normalize_role(user.role)
    if role_str in WO_MANAGER_ROLES:
        return True
    if getattr(project, "manager_id", None) == user.id:
        return True
    pm_membership = (
        db.query(ProjectMember)
        .filter(
            ProjectMember.project_id == project.id,
            ProjectMember.user_id == user.id,
            ProjectMember.is_active.is_(True),
        )
        .first()
    )
    if pm_membership and _normalize_role(pm_membership.project_role) in {"manager", "pm", "project_manager"}:
        return True
    return False


class WorkOrderCreatePayload(BaseModel):
    code: Optional[str] = None
    title: Optional[str] = None
    description: Optional[str] = None
    due_date: Optional[str] = None
    owner_id: Optional[str] = None
    status: Optional[str] = None
    sheet_id: Optional[str] = None
    assigned_engineer_id: Optional[str] = None
    assigned_2d_engineer_id: Optional[str] = None
    assigned_qc_id: Optional[str] = None
    estimated_hours: Optional[float] = None
    # Millwork WBS Master Fields
    rfi_ref: Optional[str] = None
    arch_plan_ref: Optional[str] = None
    arch_elevation_ref: Optional[str] = None
    mod_number: Optional[str] = None
    room_name: Optional[str] = None
    room_number: Optional[str] = None
    elevation_count: Optional[int] = 1
    quantity: Optional[int] = 1
    level: Optional[str] = None
    work_type: Optional[str] = None
    product_type: Optional[str] = None
    is_mockup: Optional[bool] = False
    remarks: Optional[str] = None
    similar_elevation_ref: Optional[str] = None
    engineer_id: Optional[str] = None
    qc_id: Optional[str] = None
    eng_planned_date: Optional[str] = None
    qc_planned_date: Optional[str] = None
    eng_estimated_hours: Optional[float] = None
    qc_estimated_hours: Optional[float] = None
    estimated_engineer_hours: Optional[float] = None
    estimated_qc_hours: Optional[float] = None
    priority: Optional[str] = "MEDIUM"
    eng_status: Optional[str] = None
    qc_status: Optional[str] = None
    # Legacy fields for backward compatibility
    wo_number: Optional[str] = None
    scope: Optional[str] = None
    stage: Optional[str] = None
    budget_hours: float = 0.0
    actual_hours: float = 0.0
    target_date: Optional[str] = None
    assigned_lead: Optional[str] = None
    drawing_ref: Optional[str] = None


class ManualWorkOrderPayload(BaseModel):
    code: Optional[str] = None
    room_name: str
    room_number: Optional[str] = None
    mod_number: Optional[str] = None
    rfi_ref: Optional[str] = None
    arch_plan_ref: Optional[str] = None
    arch_elevation_ref: Optional[str] = None
    similar_elevation_ref: Optional[str] = None
    elevation_count: int = 1
    quantity: Optional[int] = None
    level: Optional[str] = None
    work_type: str = "3D & 2D"
    product_type: str = "Casework"
    is_mockup: bool = False
    remarks: Optional[str] = None
    priority: Optional[str] = "MEDIUM"
    sheet_id: Optional[str] = None
    assigned_engineer_id: Optional[str] = None
    assigned_2d_engineer_id: Optional[str] = None
    assigned_qc_id: Optional[str] = None
    engineer_id: Optional[str] = None
    qc_id: Optional[str] = None
    eng_planned_date: Optional[str] = None
    qc_planned_date: Optional[str] = None
    estimated_hours: Optional[float] = None
    eng_estimated_hours: Optional[float] = None
    qc_estimated_hours: Optional[float] = None
    estimated_engineer_hours: Optional[float] = None
    estimated_qc_hours: Optional[float] = None
    due_date: Optional[str] = None
    description: Optional[str] = None


class BulkManualWorkOrderPayload(BaseModel):
    items: List[ManualWorkOrderPayload]


class WorkOrderUpdatePayload(BaseModel):
    code: Optional[str] = None
    title: Optional[str] = None
    description: Optional[str] = None
    status: Optional[str] = None
    due_date: Optional[str] = None
    owner_id: Optional[str] = None
    sheet_id: Optional[str] = None
    assigned_engineer_id: Optional[str] = None
    assigned_2d_engineer_id: Optional[str] = None
    assigned_qc_id: Optional[str] = None
    estimated_hours: Optional[float] = None
    rfi_ref: Optional[str] = None
    arch_plan_ref: Optional[str] = None
    arch_elevation_ref: Optional[str] = None
    mod_number: Optional[str] = None
    room_name: Optional[str] = None
    room_number: Optional[str] = None
    elevation_count: Optional[int] = None
    quantity: Optional[int] = None
    level: Optional[str] = None
    work_type: Optional[str] = None
    product_type: Optional[str] = None
    is_mockup: Optional[bool] = None
    remarks: Optional[str] = None
    similar_elevation_ref: Optional[str] = None
    priority: Optional[str] = None
    engineer_id: Optional[str] = None
    qc_id: Optional[str] = None
    eng_planned_date: Optional[str] = None
    qc_planned_date: Optional[str] = None
    eng_estimated_hours: Optional[float] = None
    qc_estimated_hours: Optional[float] = None
    estimated_engineer_hours: Optional[float] = None
    estimated_qc_hours: Optional[float] = None
    eng_status: Optional[str] = None
    qc_status: Optional[str] = None
    qc_notes: Optional[str] = None
    # Legacy fields for backward compatibility
    scope: Optional[str] = None
    stage: Optional[str] = None
    budget_hours: Optional[float] = None
    actual_hours: Optional[float] = None
    target_date: Optional[str] = None
    assigned_lead: Optional[str] = None
    drawing_ref: Optional[str] = None


def _parse_date(val: Optional[str]) -> Optional[date]:
    if not val:
        return None
    raw = str(val).strip()
    if not raw:
        return None
    try:
        return date.fromisoformat(raw[:10])
    except ValueError:
        return None


def serialize_breakdown(
    b: WorkOrderBreakdown,
    users_by_id: Optional[Dict[str, User]] = None,
) -> Dict[str, Any]:
    eng_user = users_by_id.get(b.assigned_engineer_id) if (users_by_id and b.assigned_engineer_id) else None
    qc_user = users_by_id.get(b.assigned_qc_id) if (users_by_id and b.assigned_qc_id) else None
    return {
        "id": b.id,
        "work_order_id": b.work_order_id,
        "category": b.category or "engineering",
        "task_name": b.task_name,
        "assigned_engineer_id": b.assigned_engineer_id,
        "assigned_engineer_name": eng_user.name if eng_user else None,
        "assigned_qc_id": b.assigned_qc_id,
        "assigned_qc_name": qc_user.name if qc_user else None,
        "estimated_hours": float(b.estimated_hours or 0.0),
        "actual_hours": float(b.actual_hours or 0.0),
        "planned_date": (
            b.planned_date.isoformat()
            if isinstance(b.planned_date, (date, datetime))
            else (str(b.planned_date) if b.planned_date else None)
        ),
        "completed_at": b.completed_at.isoformat() if b.completed_at else None,
        "status": b.status or "Pending",
        "comments": b.comments or "",
        "sequence_order": int(b.sequence_order or 1),
    }


def _generate_wbs_breakdowns_for_wo(
    db: Session,
    wo: WorkOrder,
    breakdown_specs: List[Dict[str, Any]],
) -> List[WorkOrderBreakdown]:
    """Persist work_order_breakdowns rows from calculate_estimate() breakdown_specs."""
    eng_id = wo.assigned_engineer_id or wo.engineer_id or wo.assigned_to
    eng_2d_id = wo.assigned_2d_engineer_id or eng_id
    qc_id = wo.assigned_qc_id or wo.qc_id

    created: List[WorkOrderBreakdown] = []
    for spec in breakdown_specs:
        cat = spec["category"]
        tname = spec["task_name"]
        is_2d_task = any(
            k in tname.lower()
            for k in ("2d", "plan", "section", "detail", "elevation", "finish", "dimension", "text")
        )
        b_row = WorkOrderBreakdown(
            work_order_id=wo.id,
            category=cat,
            task_name=tname,
            assigned_engineer_id=(eng_2d_id if is_2d_task else eng_id) if cat == "engineering" else None,
            assigned_qc_id=qc_id if cat == "qc" else None,
            estimated_hours=float(spec["estimated_hours"]),
            actual_hours=0.0,
            planned_date=wo.eng_planned_date if cat == "engineering" else wo.qc_planned_date,
            status="Pending",
            sequence_order=int(spec.get("sequence_order", 1)),
        )
        db.add(b_row)
        created.append(b_row)
    db.flush()
    return created


def serialize_work_order(
    wo: WorkOrder,
    tasks: Optional[List[Task]] = None,
    users_by_id: Optional[Dict[str, User]] = None,
    project: Optional[Project] = None,
    breakdowns: Optional[List[WorkOrderBreakdown]] = None,
) -> Dict[str, Any]:
    task_list = tasks if tasks is not None else list(getattr(wo, "tasks", []) or [])
    b_list = breakdowns if breakdowns is not None else []

    total_tasks = len(task_list)
    completed_tasks = sum(
        1 for t in task_list if str(t.status or "").strip().lower() in {"done", "completed"}
    )
    total_breakdowns = len(b_list)
    completed_breakdowns = sum(
        1
        for b in b_list
        if str(b.status or "").strip().lower() in {"done", "completed", "approved", "submitted"}
    )
    if total_tasks > 0:
        progress_percent = round((completed_tasks / total_tasks) * 100)
    elif total_breakdowns > 0:
        progress_percent = round((completed_breakdowns / total_breakdowns) * 100)
    else:
        progress_percent = 0

    title = wo.title or wo.room_name or wo.scope or ""
    scope = wo.scope or wo.title or wo.room_name or ""
    status_val = wo.status or wo.stage or "Pending"
    due_val = wo.due_date or wo.target_date
    due_str = (
        due_val.isoformat()
        if isinstance(due_val, (date, datetime))
        else (str(due_val) if due_val else None)
    )
    target_val = wo.target_date or wo.due_date
    target_str = (
        target_val.isoformat()
        if isinstance(target_val, (date, datetime))
        else (str(target_val) if target_val else None)
    )
    eng_plan_str = (
        wo.eng_planned_date.isoformat()
        if isinstance(wo.eng_planned_date, (date, datetime))
        else (str(wo.eng_planned_date) if wo.eng_planned_date else due_str)
    )
    qc_plan_str = (
        wo.qc_planned_date.isoformat()
        if isinstance(wo.qc_planned_date, (date, datetime))
        else (str(wo.qc_planned_date) if wo.qc_planned_date else due_str)
    )

    eng_id = wo.assigned_engineer_id or wo.engineer_id or wo.assigned_to
    eng_2d_id = wo.assigned_2d_engineer_id or eng_id
    qc_id = wo.assigned_qc_id or wo.qc_id
    eng_user = users_by_id.get(eng_id) if (users_by_id and eng_id) else None
    eng_2d_user = users_by_id.get(eng_2d_id) if (users_by_id and eng_2d_id) else None
    qc_user = users_by_id.get(qc_id) if (users_by_id and qc_id) else None

    est_eng = float(
        wo.eng_estimated_hours
        or wo.estimated_hours
        or wo.estimated_engineer_hours
        or wo.budget_hours
        or 0.0
    )
    est_qc = float(
        wo.qc_estimated_hours
        or wo.estimated_qc_hours
        or round(est_eng * QC_HOURS_RATIO, 2)
    )
    act_eng = float(wo.eng_actual_hours or wo.actual_hours or 0.0)
    act_qc = float(wo.qc_actual_hours or 0.0)
    total_act = round(act_eng + act_qc, 2) if (wo.eng_actual_hours or wo.qc_actual_hours) else float(wo.actual_hours or 0.0)

    wo_code = wo.code or wo.wo_number
    sheet_val = wo.sheet_id or wo.drawing_ref or "A-101"

    parsed_snapshot = None
    if wo.estimation_snapshot:
        try:
            parsed_snapshot = json.loads(wo.estimation_snapshot)
        except Exception:
            parsed_snapshot = None

    serialized_breakdowns = [serialize_breakdown(b, users_by_id) for b in b_list]
    eng_breakdowns = [b for b in serialized_breakdowns if b["category"] == "engineering"]
    qc_breakdowns = [b for b in serialized_breakdowns if b["category"] == "qc"]

    return {
        "id": wo.id,
        "project_id": wo.project_id,
        "project_name": project.name if project else None,
        "project_number": project.project_number if project else None,
        "code": wo_code,
        "work_order_number": wo.wo_number,
        "wo_number": wo.wo_number,
        "title": title,
        "scope": scope,
        "description": wo.description or title,
        "sheet_id": sheet_val,
        "status": status_val,
        "stage": wo.stage or status_val,
        "eng_status": wo.eng_status or ("Submitted" if status_val == "Ready for QC" else status_val),
        "qc_status": wo.qc_status or ("Approved" if status_val in {"Approved", "QC Approved"} else ("Rejected" if status_val == "Rejected" else "Pending")),
        "priority": wo.priority or "MEDIUM",
        "due_date": due_str,
        "target_date": target_str,
        "eng_planned_date": eng_plan_str,
        "qc_planned_date": qc_plan_str,
        "owner_id": wo.owner_id,
        "rfi_ref": wo.rfi_ref or "",
        "arch_plan_ref": wo.arch_plan_ref or "",
        "arch_elevation_ref": wo.arch_elevation_ref or "",
        "mod_number": wo.mod_number or f"MOD-{wo.level or 'L1'}",
        "room_name": wo.room_name or title,
        "room_number": wo.room_number or "",
        "elevation_count": int(wo.elevation_count or 1),
        "quantity": int(wo.quantity or wo.elevation_count or 1),
        "level": wo.level or "L1",
        "work_type": wo.work_type or "3D & 2D",
        "product_type": wo.product_type or "Casework",
        "is_mockup": bool(wo.is_mockup),
        "remarks": wo.remarks or "",
        "similar_elevation_ref": wo.similar_elevation_ref or "",
        "assigned_engineer_id": eng_id,
        "engineer_id": eng_id,
        "engineer_name": eng_user.name if eng_user else (wo.assigned_lead or None),
        "engineer_email": eng_user.email if eng_user else None,
        "assigned_2d_engineer_id": eng_2d_id,
        "assigned_2d_engineer_name": eng_2d_user.name if eng_2d_user else None,
        "assigned_qc_id": qc_id,
        "qc_id": qc_id,
        "qc_name": qc_user.name if qc_user else None,
        "qc_email": qc_user.email if qc_user else None,
        "estimated_hours": est_eng,
        "eng_estimated_hours": est_eng,
        "qc_estimated_hours": est_qc,
        "estimated_engineer_hours": est_eng,
        "estimated_qc_hours": est_qc,
        "eng_actual_hours": act_eng,
        "qc_actual_hours": act_qc,
        "budget_hours": float(wo.budget_hours or est_eng),
        "actual_hours": total_act,
        "assigned_lead": wo.assigned_lead or (eng_user.name if eng_user else None),
        "drawing_ref": wo.drawing_ref or wo.drawing_file_name,
        "drawing_document_id": wo.drawing_document_id,
        "drawing_file_name": wo.drawing_file_name,
        "drawing_mime_type": wo.drawing_mime_type,
        "drawing_size_bytes": wo.drawing_size_bytes,
        "drawing_uploaded_at": (
            wo.drawing_uploaded_at.isoformat() if wo.drawing_uploaded_at else None
        ),
        "qc_notes": wo.qc_notes or "",
        "estimation_snapshot": parsed_snapshot,
        "breakdowns": serialized_breakdowns,
        "engineering_breakdowns": eng_breakdowns,
        "qc_breakdowns": qc_breakdowns,
        "created_by": wo.created_by,
        "updated_by": wo.updated_by,
        "total_tasks": total_tasks,
        "completed_tasks": completed_tasks,
        "total_breakdowns": total_breakdowns,
        "completed_breakdowns": completed_breakdowns,
        "progress_percent": progress_percent,
        "created_at": wo.created_at.isoformat() if wo.created_at else None,
        "updated_at": wo.updated_at.isoformat() if wo.updated_at else None,
    }


def _next_wo_number(db: Session, project: Project) -> str:
    count = (
        db.query(func.count(WorkOrder.id))
        .filter(WorkOrder.project_id == project.id)
        .scalar()
        or 0
    )
    proj_num = project.project_number or project.id[:6].upper()
    candidate = f"WO-{proj_num}-{count + 1:02d}"
    seq = count + 1
    while db.query(WorkOrder.id).filter(WorkOrder.wo_number == candidate).first() is not None:
        seq += 1
        candidate = f"WO-{proj_num}-{seq:02d}"
    return candidate


def _load_users_map(db: Session, rows: List[WorkOrder]) -> Dict[str, User]:
    uids = set()
    for w in rows:
        for attr in ("assigned_engineer_id", "assigned_2d_engineer_id", "assigned_qc_id", "engineer_id", "assigned_to", "qc_id"):
            val = getattr(w, attr, None)
            if val:
                uids.add(val)
    if not uids:
        return {}
    return {u.id: u for u in db.query(User).filter(User.id.in_(list(uids))).all()}


@router.get("/work-orders/hour-rates")
async def get_work_order_hour_rates():
    return {
        "work_type_rates": WORK_TYPE_HOUR_RATES,
        "product_type_rules": PRODUCT_TYPE_RULES,
        "rule_version": ESTIMATION_RULE_VERSION,
        "qc_hours_ratio": QC_HOURS_RATIO,
    }


@router.get("/work-orders/estimate-preview")
async def preview_millwork_estimate(
    product_type: str = Query(default="Casework"),
    quantity: int = Query(default=1, ge=1),
    work_type: str = Query(default="3D & 2D"),
    is_mockup: bool = Query(default=False),
    similar_elevation_ref: Optional[str] = Query(default=None),
):
    """Calculate live Millwork Engineering & QC hours and WBS breakdown tasks from workbook rules."""
    eng_hrs, qc_hrs, specs, snapshot = calculate_estimate(
        product_type=product_type,
        quantity=quantity,
        work_type=work_type,
        is_mockup=is_mockup,
        similar_elevation_ref=similar_elevation_ref,
    )
    eng_bds = [s for s in specs if s["category"] == "engineering"]
    qc_bds = [s for s in specs if s["category"] == "qc"]
    return {
        "eng_estimated_hours": eng_hrs,
        "qc_estimated_hours": qc_hrs,
        "engineering_hours": eng_hrs,
        "qc_hours": qc_hrs,
        "total_estimated_hours": round(eng_hrs + qc_hrs, 2),
        "breakdowns": specs,
        "engineering_breakdowns": eng_bds,
        "qc_breakdowns": qc_bds,
        "snapshot": snapshot,
    }


@router.get("/projects/{project_id}/work-orders")
async def list_project_work_orders(
    project_id: str,
    project: Project = Depends(require_project_access),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = (
        db.query(WorkOrder)
        .filter(WorkOrder.project_id == project.id)
        .order_by(WorkOrder.wo_number.asc())
        .all()
    )
    role_str = _normalize_role(current_user.role)
    if role_str == "engineer":
        has_any_assigned = any(
            (w.assigned_engineer_id or w.assigned_2d_engineer_id or w.engineer_id or w.assigned_to)
            for w in rows
        )
        if has_any_assigned:
            rows = [
                w
                for w in rows
                if (w.assigned_engineer_id == current_user.id)
                or (w.assigned_2d_engineer_id == current_user.id)
                or (w.engineer_id == current_user.id)
                or (w.assigned_to == current_user.id)
            ]
    wo_ids = [w.id for w in rows]
    tasks_by_wo: Dict[str, List[Task]] = {wid: [] for wid in wo_ids}
    breakdowns_by_wo: Dict[str, List[WorkOrderBreakdown]] = {wid: [] for wid in wo_ids}
    if wo_ids:
        all_tasks = (
            db.query(Task)
            .filter(Task.work_order_id.in_(wo_ids))
            .order_by(Task.created_at.asc())
            .all()
        )
        for t in all_tasks:
            tasks_by_wo.setdefault(t.work_order_id, []).append(t)

        all_breakdowns = (
            db.query(WorkOrderBreakdown)
            .filter(WorkOrderBreakdown.work_order_id.in_(wo_ids))
            .order_by(WorkOrderBreakdown.sequence_order.asc(), WorkOrderBreakdown.created_at.asc())
            .all()
        )
        for b in all_breakdowns:
            breakdowns_by_wo.setdefault(b.work_order_id, []).append(b)

    users_map = _load_users_map(db, rows)
    return [
        serialize_work_order(
            wo,
            tasks_by_wo.get(wo.id, []),
            users_map,
            project,
            breakdowns_by_wo.get(wo.id, []),
        )
        for wo in rows
    ]


@router.post("/projects/{project_id}/work-orders", status_code=status.HTTP_201_CREATED)
async def create_project_work_order(
    project_id: str,
    req: WorkOrderCreatePayload,
    project: Project = Depends(require_project_access),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not _can_manage_work_orders(current_user, project, db):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only Admin, Product Engineer, Team Lead, or PM can create work orders.",
        )

    raw_title = (
        req.title or req.description or req.room_name or req.scope or req.code or ""
    ).strip()
    if not raw_title:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Work order title or description is required.",
        )

    wo_number = (req.code or req.wo_number or "").strip() or _next_wo_number(db, project)
    initial_status = (req.status or req.stage or "Draft").strip() or "Draft"
    parsed_due = _parse_date(req.due_date or req.target_date)
    eng_plan = _parse_date(req.eng_planned_date) or parsed_due
    qc_plan = _parse_date(req.qc_planned_date) or parsed_due

    qty = max(int(req.quantity or req.elevation_count or 1), 1)
    wtype = (req.work_type or "3D & 2D").strip()
    ptype = (req.product_type or "Casework").strip()
    is_mock = bool(req.is_mockup)

    calc_eng, calc_qc, breakdown_specs, snapshot = calculate_estimate(
        product_type=ptype,
        quantity=qty,
        work_type=wtype,
        is_mockup=is_mock,
        similar_elevation_ref=req.similar_elevation_ref,
    )

    est_eng = (
        float(req.eng_estimated_hours)
        if req.eng_estimated_hours is not None
        else (
            float(req.estimated_hours)
            if req.estimated_hours is not None
            else (
                float(req.estimated_engineer_hours)
                if req.estimated_engineer_hours is not None
                else (float(req.budget_hours) if req.budget_hours > 0 else calc_eng)
            )
        )
    )
    est_qc = (
        float(req.qc_estimated_hours)
        if req.qc_estimated_hours is not None
        else (
            float(req.estimated_qc_hours)
            if req.estimated_qc_hours is not None
            else calc_qc
        )
    )
    resolved_eng_id = (req.assigned_engineer_id or req.engineer_id or "").strip() or None
    resolved_2d_id = (req.assigned_2d_engineer_id or "").strip() or resolved_eng_id
    resolved_qc_id = (req.assigned_qc_id or req.qc_id or "").strip() or None
    sheet_val = (req.sheet_id or req.drawing_ref or "A-101").strip()

    wo = WorkOrder(
        project_id=project.id,
        wo_number=wo_number,
        code=req.code.strip() if req.code else wo_number,
        title=raw_title,
        scope=raw_title,
        description=(req.description or raw_title).strip() or None,
        sheet_id=sheet_val,
        status=initial_status,
        stage=initial_status,
        eng_status=(req.eng_status or ("In Progress" if initial_status == "In Progress" else "Pending")).strip(),
        qc_status=(req.qc_status or "Pending").strip(),
        priority=(req.priority or "MEDIUM").strip().upper(),
        due_date=parsed_due,
        target_date=parsed_due,
        eng_planned_date=eng_plan,
        qc_planned_date=qc_plan,
        owner_id=req.owner_id or current_user.id,
        rfi_ref=(req.rfi_ref or "").strip() or None,
        arch_plan_ref=(req.arch_plan_ref or "").strip() or None,
        arch_elevation_ref=(req.arch_elevation_ref or "").strip() or None,
        mod_number=(req.mod_number or "").strip() or None,
        room_name=(req.room_name or raw_title).strip(),
        room_number=(req.room_number or "").strip() or None,
        elevation_count=qty,
        quantity=qty,
        level=(req.level or "L1").strip(),
        work_type=wtype,
        product_type=ptype,
        is_mockup=is_mock,
        remarks=(req.remarks or "").strip() or None,
        similar_elevation_ref=(req.similar_elevation_ref or "").strip() or None,
        assigned_engineer_id=resolved_eng_id,
        assigned_2d_engineer_id=resolved_2d_id,
        assigned_qc_id=resolved_qc_id,
        engineer_id=resolved_eng_id,
        assigned_to=resolved_eng_id,
        qc_id=resolved_qc_id,
        estimated_hours=est_eng,
        eng_estimated_hours=est_eng,
        qc_estimated_hours=est_qc,
        estimated_engineer_hours=est_eng,
        estimated_qc_hours=est_qc,
        budget_hours=req.budget_hours if req.budget_hours > 0 else est_eng,
        actual_hours=req.actual_hours,
        eng_actual_hours=req.actual_hours,
        qc_actual_hours=0.0,
        assigned_lead=req.assigned_lead,
        drawing_ref=req.drawing_ref or sheet_val,
        estimation_snapshot=serialize_snapshot(snapshot),
        created_by=current_user.id,
        updated_by=current_user.id,
    )
    db.add(wo)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Work order number already exists",
        )

    b_rows = _generate_wbs_breakdowns_for_wo(db, wo, breakdown_specs)

    record_audit(
        db,
        current_user,
        action="work_order.created",
        entity_type="work_order",
        entity_id=wo.id,
        project_id=project.id,
        detail={"wo_number": wo.wo_number, "title": wo.title, "breakdowns": len(b_rows)},
    )
    db.commit()
    db.refresh(wo)
    users_map = _load_users_map(db, [wo])
    return serialize_work_order(wo, [], users_map, project, b_rows)


@router.post("/projects/{project_id}/work-orders/manual", status_code=status.HTTP_201_CREATED)
async def create_manual_work_order(
    project_id: str,
    req: ManualWorkOrderPayload,
    project: Project = Depends(require_project_access),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Product Engineer manual Work Order creation with auto-calculated hours and lifecycle status."""
    if not _can_manage_work_orders(current_user, project, db):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only Admin, Product Engineer, Team Lead, or PM can create manual work orders.",
        )

    room_name = (req.room_name or "").strip()
    if not room_name:
        raise HTTPException(status_code=400, detail="room_name is required.")

    elev_count = max(int(req.quantity or req.elevation_count or 1), 1)
    work_type = (req.work_type or "3D & 2D").strip()
    product_type = (req.product_type or "Casework").strip()
    level = (req.level or "L1").strip()
    is_mock = bool(req.is_mockup)

    calc_eng, calc_qc, breakdown_specs, snapshot = calculate_estimate(
        product_type=product_type,
        quantity=elev_count,
        work_type=work_type,
        is_mockup=is_mock,
        similar_elevation_ref=req.similar_elevation_ref,
    )
    est_eng_hours = (
        float(req.eng_estimated_hours)
        if req.eng_estimated_hours is not None and req.eng_estimated_hours > 0
        else (
            float(req.estimated_engineer_hours)
            if req.estimated_engineer_hours is not None and req.estimated_engineer_hours > 0
            else calc_eng
        )
    )
    has_manual_eng_override = (
        req.estimated_engineer_hours is not None
        and req.estimated_engineer_hours > 0
        and req.eng_estimated_hours is None
    )
    est_qc_hours = (
        float(req.qc_estimated_hours)
        if req.qc_estimated_hours is not None and req.qc_estimated_hours > 0
        else (
            float(req.estimated_qc_hours)
            if req.estimated_qc_hours is not None and req.estimated_qc_hours > 0
            else (round(est_eng_hours * QC_HOURS_RATIO, 2) if has_manual_eng_override else calc_qc)
        )
    )

    eng_id = (req.assigned_engineer_id or req.engineer_id or "").strip() or None
    eng_2d_id = (req.assigned_2d_engineer_id or "").strip() or eng_id
    qc_id = (req.assigned_qc_id or req.qc_id or "").strip() or None

    eng_user = db.get(User, eng_id) if eng_id else None
    qc_user = db.get(User, qc_id) if qc_id else None

    initial_status = "Assigned" if eng_id else "Pending"
    wo_number = (req.code or "").strip() or _next_wo_number(db, project)
    title = f"{room_name} — {product_type} ({work_type})"
    parsed_due = _parse_date(req.due_date)
    eng_plan = _parse_date(req.eng_planned_date) or parsed_due
    qc_plan = _parse_date(req.qc_planned_date) or parsed_due
    sheet_val = (req.sheet_id or req.arch_elevation_ref or "A-101").strip()

    wo = WorkOrder(
        project_id=project.id,
        wo_number=wo_number,
        code=wo_number,
        title=title,
        scope=title,
        description=(req.description or "").strip() or f"{room_name} · {elev_count} elev · {level}",
        sheet_id=sheet_val,
        status=initial_status,
        stage=initial_status,
        eng_status="Pending",
        qc_status="Pending",
        priority=(req.priority or "MEDIUM").strip().upper(),
        due_date=parsed_due,
        target_date=parsed_due,
        eng_planned_date=eng_plan,
        qc_planned_date=qc_plan,
        owner_id=current_user.id,
        rfi_ref=(req.rfi_ref or "").strip() or None,
        arch_plan_ref=(req.arch_plan_ref or "").strip() or None,
        arch_elevation_ref=(req.arch_elevation_ref or "").strip() or None,
        mod_number=(req.mod_number or f"MOD-{level}").strip(),
        room_name=room_name,
        room_number=(req.room_number or "").strip() or None,
        elevation_count=elev_count,
        quantity=elev_count,
        level=level,
        work_type=work_type,
        product_type=product_type,
        is_mockup=is_mock,
        remarks=(req.remarks or "").strip() or None,
        similar_elevation_ref=(req.similar_elevation_ref or "").strip() or None,
        assigned_engineer_id=eng_id,
        assigned_2d_engineer_id=eng_2d_id,
        assigned_qc_id=qc_id,
        engineer_id=eng_id,
        assigned_to=eng_id,
        assigned_lead=eng_user.name if eng_user else None,
        qc_id=qc_id,
        estimated_hours=est_eng_hours,
        eng_estimated_hours=est_eng_hours,
        qc_estimated_hours=est_qc_hours,
        estimated_engineer_hours=est_eng_hours,
        estimated_qc_hours=est_qc_hours,
        budget_hours=est_eng_hours,
        actual_hours=0.0,
        eng_actual_hours=0.0,
        qc_actual_hours=0.0,
        drawing_ref=sheet_val,
        estimation_snapshot=serialize_snapshot(snapshot),
        created_by=current_user.id,
        updated_by=current_user.id,
    )
    db.add(wo)
    db.flush()

    b_rows = _generate_wbs_breakdowns_for_wo(db, wo, breakdown_specs)

    if eng_id:
        await create_notification(
            db,
            user_id=eng_id,
            type="work_order_assigned",
            title=f"Work Order assigned: {wo.wo_number} ({room_name})",
            message=f"You have been assigned to {room_name} ({work_type} · {product_type}) on {project.name}.",
            entity_type="work_order",
            entity_id=wo.id,
            action_url="/dashboard/engineer",
        )
    if qc_id:
        await create_notification(
            db,
            user_id=qc_id,
            type="work_order_qc_assigned",
            title=f"QC Reviewer assigned: {wo.wo_number} ({room_name})",
            message=f"You are the designated QC reviewer for {room_name} on {project.name}.",
            entity_type="work_order",
            entity_id=wo.id,
            action_url="/dashboard/qc",
        )

    record_audit(
        db,
        current_user,
        action="work_order.manual_created",
        entity_type="work_order",
        entity_id=wo.id,
        project_id=project.id,
        detail={
            "wo_number": wo.wo_number,
            "room_name": room_name,
            "work_type": work_type,
            "product_type": product_type,
            "engineer_id": eng_id,
            "qc_id": qc_id,
            "estimated_engineer_hours": est_eng_hours,
        },
    )
    db.commit()
    db.refresh(wo)
    users_map = {u.id: u for u in [eng_user, qc_user] if u is not None}
    return serialize_work_order(wo, [], users_map, project, b_rows)


def _parse_xlsx_rows(raw_bytes: bytes) -> List[List[str]]:
    """Lightweight stdlib parser for .xlsx worksheet 1 (no external C/openpyxl dependency required)."""
    with zipfile.ZipFile(io.BytesIO(raw_bytes)) as zf:
        shared_strings: List[str] = []
        if "xl/sharedStrings.xml" in zf.namelist():
            ss_root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
            for si in ss_root.findall(".//{http://schemas.openxmlformats.org/spreadsheetml/2006/main}si"):
                texts = [
                    t.text or ""
                    for t in si.findall(".//{http://schemas.openxmlformats.org/spreadsheetml/2006/main}t")
                ]
                shared_strings.append("".join(texts))

        sheet_name = "xl/worksheets/sheet1.xml"
        if sheet_name not in zf.namelist():
            sheets = [n for n in zf.namelist() if n.startswith("xl/worksheets/sheet") and n.endswith(".xml")]
            if not sheets:
                return []
            sheet_name = sorted(sheets)[0]

        sheet_root = ET.fromstring(zf.read(sheet_name))
        ns = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
        parsed_rows: List[List[str]] = []
        for row_el in sheet_root.findall(f".//{ns}row"):
            cells: List[str] = []
            for c_el in row_el.findall(f"{ns}c"):
                c_type = c_el.attrib.get("t", "")
                v_el = c_el.find(f"{ns}v")
                is_el = c_el.find(f".//{ns}t")
                val = ""
                if c_type == "s" and v_el is not None and v_el.text is not None:
                    idx = int(v_el.text)
                    val = shared_strings[idx] if 0 <= idx < len(shared_strings) else ""
                elif c_type == "inlineStr" and is_el is not None:
                    val = is_el.text or ""
                elif v_el is not None and v_el.text is not None:
                    val = v_el.text
                cells.append(str(val).strip())
            if any(cells):
                parsed_rows.append(cells)
        return parsed_rows


def _xml_escape(text: str) -> str:
    return (
        str(text or "")
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def _col_letter(idx: int) -> str:
    """Convert 1-based column index to Excel column letter (1 -> A, 2 -> B, ...)."""
    out = ""
    n = idx
    while n > 0:
        n, rem = divmod(n - 1, 26)
        out = chr(65 + rem) + out
    return out


def _build_xlsx_bytes(headers: List[str], rows: List[List[Any]]) -> bytes:
    """Generate a valid .xlsx workbook using openpyxl if installed, or pure stdlib OOXML ZIP."""
    try:
        import openpyxl  # type: ignore

        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "WorkOrdersTemplate"
        ws.append(headers)
        for row in rows:
            ws.append(row)
        out = io.BytesIO()
        wb.save(out)
        return out.getvalue()
    except ImportError:
        pass

    # Pure-Python valid OOXML (.xlsx) workbook
    all_rows = [headers] + rows
    sheet_rows_xml: List[str] = []
    for r_idx, row in enumerate(all_rows, start=1):
        cells_xml: List[str] = []
        for c_idx, val in enumerate(row, start=1):
            ref = f"{_col_letter(c_idx)}{r_idx}"
            if isinstance(val, bool):
                cells_xml.append(f'<c r="{ref}" t="inlineStr"><is><t>{"TRUE" if val else "FALSE"}</t></is></c>')
            elif isinstance(val, (int, float)):
                cells_xml.append(f'<c r="{ref}"><v>{val}</v></c>')
            else:
                cells_xml.append(f'<c r="{ref}" t="inlineStr"><is><t>{_xml_escape(str(val))}</t></is></c>')
        sheet_rows_xml.append(f'<row r="{r_idx}">{"".join(cells_xml)}</row>')

    sheet_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f'<sheetData>{"".join(sheet_rows_xml)}</sheetData>'
        '</worksheet>'
    )
    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
        '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        '</Types>'
    )
    root_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
        '</Relationships>'
    )
    workbook_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        '<sheets><sheet name="WorkOrdersTemplate" sheetId="1" r:id="rId1"/></sheets>'
        '</workbook>'
    )
    wb_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
        '</Relationships>'
    )

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types)
        zf.writestr("_rels/.rels", root_rels)
        zf.writestr("xl/workbook.xml", workbook_xml)
        zf.writestr("xl/_rels/workbook.xml.rels", wb_rels)
        zf.writestr("xl/worksheets/sheet1.xml", sheet_xml)
    return buf.getvalue()


@router.get("/work-orders/template")
async def download_work_orders_xlsx_template():
    """Phase 4.5: Return a downloadable .xlsx Excel template for Work Order auto-generation."""
    headers = [
        "Room Name",
        "Work Type",
        "Product Type",
        "Quantity",
        "Is Mockup",
        "RFI Ref",
        "Arch Ref",
    ]
    sample_rows = [
        ["Main Lobby Reception", "3D & 2D", "Reception Desk", 2, "TRUE", "RFI-001", "A-101"],
        ["Executive Boardroom", "3D", "Wall Panelling", 4, "FALSE", "RFI-002", "A-201"],
        ["Breakroom Pantry", "2D", "Casework", 6, "FALSE", "", "A-301"],
    ]
    xlsx_bytes = _build_xlsx_bytes(headers, sample_rows)
    return Response(
        content=xlsx_bytes,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": 'attachment; filename="quade_work_orders_template.xlsx"'
        },
    )


@router.get("/work-orders/excel-template")
async def download_work_orders_excel_template():
    """Return a downloadable CSV template compatible with Excel for bulk Work Order import."""
    headers = [
        "Room Name",
        "Elevations",
        "Level",
        "Work Type",
        "Product Type",
        "Engineer Email",
        "QC Email",
        "Est. Hours",
    ]
    sample_rows = [
        ["Main Lobby Reception", "3", "L1", "New Drawing", "Reception Desk", "", "", "12"],
        ["Executive Boardroom", "2", "L4", "Shop Drawing", "Wall Panelling", "", "", "8"],
        ["Breakroom Pantry", "4", "L2", "Revision", "Base & Upper Cabinets", "", "", "8"],
    ]
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(headers)
    writer.writerows(sample_rows)
    return Response(
        content=buf.getvalue(),
        media_type="text/csv",
        headers={
            "Content-Disposition": 'attachment; filename="quade_work_orders_template.csv"'
        },
    )


def _extract_uploaded_bytes(raw_body: bytes, content_type: str, default_name: str) -> tuple[str, bytes]:
    """Extract (filename, file_bytes) from either raw body or multipart/form-data without requiring python-multipart."""
    ct = (content_type or "").lower()
    if "multipart/form-data" in ct and "boundary=" in ct:
        boundary = ct.split("boundary=", 1)[1].split(";", 1)[0].strip().strip('"')
        delim = f"--{boundary}".encode("latin-1")
        for part in raw_body.split(delim):
            if b"Content-Disposition" not in part:
                continue
            header_end = part.find(b"\r\n\r\n")
            if header_end == -1:
                continue
            header_text = part[:header_end].decode("utf-8", errors="replace")
            payload = part[header_end + 4 :]
            if payload.endswith(b"\r\n"):
                payload = payload[:-2]
            fname = default_name
            if 'filename="' in header_text:
                fname = header_text.split('filename="', 1)[1].split('"', 1)[0] or default_name
            return fname, payload
    return default_name, raw_body


@router.post("/projects/{project_id}/work-orders/import-preview")
async def preview_work_orders_import(
    project_id: str,
    request: Request,
    project: Project = Depends(require_project_access),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Parse an uploaded .csv or .xlsx file and return a validated preview table with row errors."""
    if not _can_manage_work_orders(current_user, project, db):
        raise HTTPException(status_code=403, detail="Insufficient permissions to import work orders.")

    raw_body = await request.body()
    header_fname = request.headers.get("X-File-Name") or "import.csv"
    parsed_filename, raw_bytes = _extract_uploaded_bytes(
        raw_body, request.headers.get("content-type", ""), header_fname
    )
    fname = parsed_filename.lower()

    rows: List[List[str]] = []
    if fname.endswith(".xlsx"):
        try:
            rows = _parse_xlsx_rows(raw_bytes)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Invalid .xlsx file: {exc}")
    else:
        text = raw_bytes.decode("utf-8-sig", errors="replace")
        reader = csv.reader(io.StringIO(text))
        rows = [ [str(c).strip() for c in r] for r in reader if any(str(c).strip() for c in r) ]

    if len(rows) < 2:
        raise HTTPException(status_code=400, detail="File contains no data rows under the header.")

    all_users = db.query(User).filter(User.is_active.is_(True)).all()
    user_by_email = {u.email.lower(): u for u in all_users}
    user_by_name = {u.name.lower(): u for u in all_users}

    def _resolve_user(token: str) -> Optional[User]:
        t = (token or "").strip().lower()
        if not t:
            return None
        return user_by_email.get(t) or user_by_name.get(t)

    preview_rows: List[Dict[str, Any]] = []
    for idx, r in enumerate(rows[1:], start=2):
        padded = r + [""] * max(0, 8 - len(r))
        room_name, elev_raw, level, work_type, product_type, eng_tok, qc_tok, hours_raw = padded[:8]
        errors: List[str] = []

        if not room_name:
            errors.append("Room Name is required")

        try:
            elev_count = max(int(float(elev_raw or "1")), 1)
        except ValueError:
            elev_count = 1
            errors.append(f"Invalid Elevations '{elev_raw}'")

        wtype = work_type or "New Drawing"
        ptype = product_type or "Casework"
        lvl = level or "L1"

        calc = calculate_suggested_hours(elev_count, wtype)
        if hours_raw:
            try:
                est_hours = float(hours_raw)
                if est_hours <= 0:
                    est_hours = calc["estimated_engineer_hours"]
            except ValueError:
                est_hours = calc["estimated_engineer_hours"]
                errors.append(f"Invalid Est. Hours '{hours_raw}'")
        else:
            est_hours = calc["estimated_engineer_hours"]

        eng_user = _resolve_user(eng_tok)
        if eng_tok and not eng_user:
            errors.append(f"Engineer '{eng_tok}' not found")

        qc_user = _resolve_user(qc_tok)
        if qc_tok and not qc_user:
            errors.append(f"QC '{qc_tok}' not found")

        preview_rows.append(
            {
                "row_number": idx,
                "room_name": room_name,
                "elevation_count": elev_count,
                "level": lvl,
                "work_type": wtype,
                "product_type": ptype,
                "engineer_id": eng_user.id if eng_user else None,
                "engineer_name": eng_user.name if eng_user else None,
                "qc_id": qc_user.id if qc_user else None,
                "qc_name": qc_user.name if qc_user else None,
                "estimated_engineer_hours": est_hours,
                "estimated_qc_hours": round(est_hours * QC_HOURS_RATIO, 2),
                "errors": errors,
                "valid": len(errors) == 0,
            }
        )

    return {
        "file_name": parsed_filename,
        "total_rows": len(preview_rows),
        "valid_rows": sum(1 for r in preview_rows if r["valid"]),
        "invalid_rows": sum(1 for r in preview_rows if not r["valid"]),
        "rows": preview_rows,
    }


@router.post("/projects/{project_id}/work-orders/bulk-confirm", status_code=status.HTTP_201_CREATED)
async def confirm_bulk_work_orders(
    project_id: str,
    payload: BulkManualWorkOrderPayload,
    project: Project = Depends(require_project_access),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Create multiple Work Orders from confirmed Excel/CSV preview rows."""
    if not _can_manage_work_orders(current_user, project, db):
        raise HTTPException(status_code=403, detail="Insufficient permissions to import work orders.")

    created_items: List[Dict[str, Any]] = []
    for item in payload.items:
        if not (item.room_name or "").strip():
            continue
        res = await create_manual_work_order(project_id, item, project, current_user, db)
        created_items.append(res)

    return {
        "status": "success",
        "created_count": len(created_items),
        "items": created_items,
    }


def _parse_bool_cell(val: Any) -> bool:
    s = str(val or "").strip().lower()
    return s in {"true", "1", "yes", "y", "mockup"}


@router.post("/projects/{project_id}/work-orders/import", status_code=status.HTTP_201_CREATED)
async def import_work_orders_from_excel(
    project_id: str,
    request: Request,
    project: Project = Depends(require_project_access),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Phase 4.5: Parse uploaded .xlsx or .csv Excel template, validate rows, call the Estimation Engine,
    and auto-generate WorkOrder + WorkOrderBreakdown records.
    """
    if not _can_manage_work_orders(current_user, project, db):
        raise HTTPException(status_code=403, detail="Insufficient permissions to import work orders.")

    raw_body = await request.body()
    header_fname = request.headers.get("X-File-Name") or "work_orders.xlsx"
    parsed_filename, raw_bytes = _extract_uploaded_bytes(
        raw_body, request.headers.get("content-type", ""), header_fname
    )
    if not raw_bytes:
        raise HTTPException(status_code=400, detail="Uploaded Excel file is empty.")

    fname = parsed_filename.lower()
    rows: List[List[str]] = []
    if fname.endswith(".xlsx") or raw_bytes[:2] == b"PK":
        try:
            try:
                import pandas as pd  # type: ignore

                df = pd.read_excel(io.BytesIO(raw_bytes)).fillna("")
                rows = [list(df.columns)] + [[str(v).strip() for v in r] for r in df.values.tolist()]
            except ImportError:
                rows = _parse_xlsx_rows(raw_bytes)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Invalid .xlsx file: {exc}")
    else:
        text = raw_bytes.decode("utf-8-sig", errors="replace")
        reader = csv.reader(io.StringIO(text))
        rows = [[str(c).strip() for c in r] for r in reader if any(str(c).strip() for c in r)]

    if len(rows) < 2:
        raise HTTPException(status_code=400, detail="Excel file contains no data rows under the header.")

    # Locate the real header row (supports both simple 7-column template & multi-section QUADE WBS workbooks)
    header_row_idx = 0
    for r_i, r in enumerate(rows):
        lowered_cells = {str(c).strip().lower() for c in r if str(c).strip()}
        if "room name" in lowered_cells:
            header_row_idx = r_i
            break
        if "arch ref/name" in lowered_cells and header_row_idx == 0:
            header_row_idx = r_i

    header_map = {str(h).strip().lower(): idx for idx, h in enumerate(rows[header_row_idx]) if str(h).strip()}
    data_rows = rows[header_row_idx + 1 :]

    all_users = db.query(User).filter(User.is_active.is_(True)).all()
    user_by_email = {u.email.lower(): u for u in all_users}
    user_by_name = {u.name.lower(): u for u in all_users}

    def _resolve_user(token: str) -> Optional[User]:
        t = (token or "").strip().lower()
        if not t:
            return None
        if t in user_by_email:
            return user_by_email[t]
        if t in user_by_name:
            return user_by_name[t]
        for uname, uobj in user_by_name.items():
            if t in uname or uname.split()[0] == t:
                return uobj
        return None

    def _get_col(row: List[str], names: List[str], fallback_idx: Optional[int] = None) -> str:
        for nm in names:
            if nm in header_map and header_map[nm] < len(row):
                return str(row[header_map[nm]]).strip()
        if fallback_idx is not None and fallback_idx < len(row):
            return str(row[fallback_idx]).strip()
        return ""

    validated_payloads: List[ManualWorkOrderPayload] = []
    validation_errors: List[str] = []

    for row_num, r in enumerate(data_rows, start=header_row_idx + 2):
        non_empty = [str(c).strip() for c in r if str(c).strip()]
        if not non_empty:
            continue
        # Stop if a subsequent summary/productivity section begins inside a multi-section workbook
        first_cell = str(r[0]).strip().lower() if r else ""
        if first_cell in {"badge", "total", "elevation creation - 2d dimensioning"}:
            break

        room_name = _get_col(r, ["room name", "room", "room_name", "arch ref/name"], 0)
        if not room_name or room_name.lower() in {"total", "na", "n/a"}:
            continue

        work_type_raw = _get_col(r, ["work type", "work_type"], 1) or "3D & 2D"
        product_type = (
            _get_col(r, ["product & elevation type", "product type", "product_type"], 2)
            or "Casework"
        )
        qty_raw = _get_col(r, ["elevation count", "quantity", "qty", "elevations"], 3) or "1"
        mockup_raw = _get_col(r, ["is mockup", "is_mockup", "mockup"], 4)
        rfi_ref = _get_col(r, ["rfi ref", "rfi_ref", "rfi"], 5)
        arch_plan_ref = _get_col(r, ["arch. plan ref.", "arch plan ref", "arch ref", "arch_ref", "sheet id"], 6)
        arch_elev_ref = _get_col(r, ["arch. elevation ref.", "arch elevation ref"], None)
        mod_num = _get_col(r, ["mod #", "mod", "mod_number"], None)
        room_num = _get_col(r, ["room #", "room number", "room_number"], None)
        level = _get_col(r, ["level", "floor"], None) or "L1"
        remark = _get_col(r, ["remark", "remarks", "notes"], None)
        similar_ref = _get_col(r, ["similar type elevation", "similar_elevation_ref"], None)
        eng_token = _get_col(r, ["engineer", "engineer email"], None)
        qc_token = _get_col(r, ["qc engineer", "qc-engineer", "qc email"], None)

        try:
            qty = max(int(float(qty_raw)), 1)
        except ValueError:
            qty = 1

        canonical_work_type = normalize_work_type(work_type_raw)
        is_mockup = _parse_bool_cell(mockup_raw)
        eng_user = _resolve_user(eng_token)
        qc_user = _resolve_user(qc_token)

        validated_payloads.append(
            ManualWorkOrderPayload(
                room_name=room_name,
                room_number=room_num or None,
                mod_number=mod_num or None,
                work_type=canonical_work_type,
                product_type=product_type,
                quantity=qty,
                elevation_count=qty,
                is_mockup=is_mockup,
                rfi_ref=rfi_ref or None,
                arch_plan_ref=arch_plan_ref or None,
                arch_elevation_ref=arch_elev_ref or None,
                similar_elevation_ref=similar_ref or None,
                remarks=remark or None,
                sheet_id=arch_plan_ref or "A-101",
                level=level,
                assigned_engineer_id=eng_user.id if eng_user else None,
                engineer_id=eng_user.id if eng_user else None,
                assigned_qc_id=qc_user.id if qc_user else None,
                qc_id=qc_user.id if qc_user else None,
            )
        )

    if validation_errors and not validated_payloads:
        raise HTTPException(status_code=400, detail="; ".join(validation_errors))

    from app.models.client_portal import ProjectRoom

    created_items: List[Dict[str, Any]] = []
    for item in validated_payloads:
        res = await create_manual_work_order(project_id, item, project, current_user, db)
        created_items.append(res)
        # Keep ProjectRoom scope synchronized with imported Rooms & Elevations
        existing_room = (
            db.query(ProjectRoom)
            .filter(
                ProjectRoom.project_id == project.id,
                ProjectRoom.room_name == item.room_name,
                ProjectRoom.room_number == (item.room_number or item.room_name[:20]),
            )
            .first()
        )
        if not existing_room:
            db.add(
                ProjectRoom(
                    project_id=project.id,
                    room_name=item.room_name,
                    room_number=item.room_number or item.room_name[:20],
                    level=item.level or "L1",
                    elevation_count=item.elevation_count or 1,
                    arch_plan_ref=item.arch_plan_ref or "A-101",
                    arch_elevation_ref=item.arch_elevation_ref or "A-201",
                    work_type=item.work_type,
                    product_type=item.product_type,
                    mockup_required=bool(item.is_mockup),
                    mockup_status="Pending" if item.is_mockup else "N/A",
                    remark_rcp=item.remarks or "",
                    status="In Progress",
                )
            )
    db.commit()

    return {
        "status": "success",
        "file_name": parsed_filename,
        "created_count": len(created_items),
        "warnings": validation_errors,
        "items": created_items,
    }


@router.get("/projects/{project_id}/work-orders/export")
async def export_project_work_orders_xlsx(
    project_id: str,
    project: Project = Depends(require_project_access),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Export all project Work Orders (with Rooms, Elevations, Mod #, Level, Arch Refs, Engineers & Hours) as .xlsx."""
    wos = (
        db.query(WorkOrder)
        .filter(WorkOrder.project_id == project.id)
        .order_by(WorkOrder.created_at.asc())
        .all()
    )
    users_map = _load_users_map(db, wos)

    headers = [
        "WO Code",
        "Room Name",
        "Elevation Count",
        "Mod #",
        "Level",
        "Room #",
        "Arch. Plan Ref.",
        "Arch. Elevation Ref.",
        "Work Type",
        "Product Type",
        "Is Mockup",
        "Remark",
        "RFI Ref",
        "Engineer",
        "QC Engineer",
        "Est. Eng Hours",
        "Est. QC Hours",
        "Actual Hours",
        "Eng Status",
        "QC Status",
        "Status",
    ]
    export_rows: List[List[Any]] = []
    for wo in wos:
        eng_id = wo.assigned_engineer_id or wo.engineer_id or wo.assigned_to
        qc_id = wo.assigned_qc_id or wo.qc_id
        eng_name = users_map[eng_id].name if (eng_id and eng_id in users_map) else (wo.assigned_lead or "")
        qc_name = users_map[qc_id].name if (qc_id and qc_id in users_map) else ""
        export_rows.append([
            wo.code or wo.wo_number,
            wo.room_name or wo.title or wo.description or "",
            wo.elevation_count or wo.quantity or 1,
            wo.mod_number or "",
            wo.level or "L1",
            wo.room_number or "",
            wo.arch_plan_ref or wo.sheet_id or "",
            wo.arch_elevation_ref or "",
            wo.work_type or "3D & 2D",
            wo.product_type or "Casework",
            "TRUE" if wo.is_mockup else "FALSE",
            wo.remarks or "",
            wo.rfi_ref or "",
            eng_name,
            qc_name,
            round(float(wo.eng_estimated_hours or wo.estimated_hours or 0.0), 2),
            round(float(wo.qc_estimated_hours or wo.estimated_qc_hours or 0.0), 2),
            round(float(wo.actual_hours or 0.0), 2),
            wo.eng_status or "Pending",
            wo.qc_status or "Pending",
            wo.status or "Pending",
        ])

    xlsx_bytes = _build_xlsx_bytes(headers, export_rows)
    safe_proj = (project.project_number or project.id[:8]).replace(" ", "_")
    return Response(
        content=xlsx_bytes,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": f'attachment; filename="quade_work_orders_{safe_proj}.xlsx"'
        },
    )


@router.patch("/work-orders/{work_order_id}")
async def update_work_order(
    work_order_id: str,
    req: WorkOrderUpdatePayload,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    wo = db.query(WorkOrder).filter(WorkOrder.id == work_order_id).first()
    if not wo:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Work order not found")

    project = await require_project_access(wo.project_id, current_user, db)
    if not _can_manage_work_orders(current_user, project, db):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only Admin, Product Engineer, Team Lead, or PM can update work orders.",
        )

    changes = req.model_dump(exclude_unset=True)
    if "title" in changes and changes["title"] is not None:
        clean_title = changes["title"].strip()
        wo.title = clean_title
        wo.scope = clean_title
    elif "scope" in changes and changes["scope"] is not None:
        clean_scope = changes["scope"].strip()
        wo.scope = clean_scope
        wo.title = clean_scope

    if "room_name" in changes and changes["room_name"] is not None:
        wo.room_name = changes["room_name"].strip()
        if not wo.title:
            wo.title = wo.room_name
            wo.scope = wo.room_name

    if "description" in changes:
        wo.description = (changes["description"] or "").strip() or None

    if "engineer_id" in changes or "assigned_engineer_id" in changes:
        raw_eng = (
            changes.get("assigned_engineer_id")
            if "assigned_engineer_id" in changes
            else changes.get("engineer_id")
        )
        eng_id = (raw_eng or "").strip() or None
        wo.assigned_engineer_id = eng_id
        wo.engineer_id = eng_id
        wo.assigned_to = eng_id
        eng_user = db.get(User, eng_id) if eng_id else None
        wo.assigned_lead = eng_user.name if eng_user else None
        if eng_id and (wo.status or "").lower() in {"pending", "draft"}:
            wo.status = "Assigned"
            wo.stage = "Assigned"
        elif not eng_id and (wo.status or "").lower() in {"assigned", "to do", "todo"}:
            wo.status = "Pending"
            wo.stage = "Pending"

    if "code" in changes and changes["code"] is not None:
        clean_code = changes["code"].strip()
        if clean_code:
            wo.code = clean_code

    if "sheet_id" in changes and changes["sheet_id"] is not None:
        wo.sheet_id = changes["sheet_id"].strip()

    if "estimated_hours" in changes and changes["estimated_hours"] is not None:
        hrs_val = float(changes["estimated_hours"])
        wo.estimated_hours = hrs_val
        wo.estimated_engineer_hours = hrs_val
        wo.budget_hours = hrs_val

    if "qc_id" in changes:
        wo.qc_id = (changes["qc_id"] or "").strip() or None

    if "status" in changes and changes["status"] is not None:
        clean_status = changes["status"].strip()
        wo.status = clean_status
        wo.stage = clean_status
    elif "stage" in changes and changes["stage"] is not None:
        clean_stage = changes["stage"].strip()
        wo.stage = clean_stage
        wo.status = clean_stage

    if "due_date" in changes:
        parsed_d = _parse_date(changes["due_date"])
        wo.due_date = parsed_d
        wo.target_date = parsed_d
    elif "target_date" in changes:
        parsed_d = _parse_date(changes["target_date"])
        wo.target_date = parsed_d
        wo.due_date = parsed_d

    if "estimated_engineer_hours" in changes and changes["estimated_engineer_hours"] is not None:
        wo.estimated_engineer_hours = float(changes["estimated_engineer_hours"])
        wo.budget_hours = float(changes["estimated_engineer_hours"])
        if "estimated_qc_hours" not in changes:
            wo.estimated_qc_hours = round(wo.estimated_engineer_hours * QC_HOURS_RATIO, 2)

    if "estimated_qc_hours" in changes and changes["estimated_qc_hours"] is not None:
        wo.estimated_qc_hours = float(changes["estimated_qc_hours"])

    for field in (
        "owner_id",
        "budget_hours",
        "actual_hours",
        "assigned_lead",
        "drawing_ref",
        "elevation_count",
        "level",
        "work_type",
        "product_type",
        "qc_notes",
    ):
        if field in changes and changes[field] is not None:
            val = changes[field]
            setattr(wo, field, val.strip() if isinstance(val, str) else val)

    record_audit(
        db,
        current_user,
        action="work_order.updated",
        entity_type="work_order",
        entity_id=wo.id,
        project_id=wo.project_id,
        detail={"fields": sorted(changes.keys())},
    )
    db.commit()
    db.refresh(wo)
    tasks = db.query(Task).filter(Task.work_order_id == wo.id).all()
    b_rows = (
        db.query(WorkOrderBreakdown)
        .filter(WorkOrderBreakdown.work_order_id == wo.id)
        .order_by(WorkOrderBreakdown.sequence_order.asc())
        .all()
    )
    users_map = _load_users_map(db, [wo])
    return serialize_work_order(wo, tasks, users_map, project, b_rows)


# ---------------------------------------------------------------------------
# Millwork WBS Breakdown Endpoints & Breakdown-Level Timers
# ---------------------------------------------------------------------------
class BreakdownUpdatePayload(BaseModel):
    status: Optional[str] = None
    assigned_engineer_id: Optional[str] = None
    assigned_qc_id: Optional[str] = None
    comments: Optional[str] = None
    estimated_hours: Optional[float] = None


class BreakdownQCDecisionPayload(BaseModel):
    decision: str  # 'Approved' | 'Rejected'
    comments: Optional[str] = None


def _recompute_wo_rollup_from_breakdowns(db: Session, wo: WorkOrder) -> List[WorkOrderBreakdown]:
    """Roll up engineering & QC actual hours and statuses separately from work_order_breakdowns."""
    rows = (
        db.query(WorkOrderBreakdown)
        .filter(WorkOrderBreakdown.work_order_id == wo.id)
        .order_by(WorkOrderBreakdown.sequence_order.asc())
        .all()
    )
    eng_rows = [b for b in rows if b.category == "engineering"]
    qc_rows = [b for b in rows if b.category == "qc"]

    eng_act = round(sum(float(b.actual_hours or 0.0) for b in eng_rows), 2)
    qc_act = round(sum(float(b.actual_hours or 0.0) for b in qc_rows), 2)
    wo.eng_actual_hours = eng_act
    wo.qc_actual_hours = qc_act
    wo.actual_hours = round(eng_act + qc_act, 2)

    if eng_rows:
        eng_statuses = {str(b.status or "Pending").strip().lower() for b in eng_rows}
        if all(s in {"done", "completed", "submitted"} for s in eng_statuses):
            wo.eng_status = "Submitted"
            # Completing Engineering does NOT auto-complete QC
            if (wo.qc_status or "Pending").lower() not in {"approved"}:
                wo.status = "Ready for QC"
                wo.stage = "Ready for QC"
        elif any(s in {"in progress", "in_progress", "done", "completed", "submitted"} for s in eng_statuses):
            wo.eng_status = "In Progress"
            if (wo.status or "").lower() in {"pending", "draft", "assigned"}:
                wo.status = "In Progress"
                wo.stage = "In Progress"
    return rows


@router.get("/work-orders/{work_order_id}/breakdowns")
async def list_work_order_breakdowns(
    work_order_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    wo = db.get(WorkOrder, work_order_id)
    if not wo:
        raise HTTPException(status_code=404, detail="Work order not found")

    rows = (
        db.query(WorkOrderBreakdown)
        .filter(WorkOrderBreakdown.work_order_id == wo.id)
        .order_by(WorkOrderBreakdown.sequence_order.asc())
        .all()
    )
    if not rows:
        # Auto-seed WBS breakdowns for legacy Work Orders created prior to migration 0009
        eng_hrs, qc_hrs, specs, snapshot = calculate_estimate(
            product_type=wo.product_type or "Casework",
            quantity=wo.quantity or wo.elevation_count or 1,
            work_type=wo.work_type or "3D & 2D",
            is_mockup=bool(wo.is_mockup),
            similar_elevation_ref=wo.similar_elevation_ref,
        )
        if not wo.eng_estimated_hours:
            wo.eng_estimated_hours = wo.estimated_hours or eng_hrs
        if not wo.qc_estimated_hours:
            wo.qc_estimated_hours = wo.estimated_qc_hours or qc_hrs
        if not wo.estimation_snapshot:
            wo.estimation_snapshot = serialize_snapshot(snapshot)
        rows = _generate_wbs_breakdowns_for_wo(db, wo, specs)
        db.commit()

    users_map = _load_users_map(db, [wo])
    return [serialize_breakdown(b, users_map) for b in rows]


@router.patch("/breakdowns/{breakdown_id}")
async def update_work_order_breakdown(
    breakdown_id: str,
    payload: BreakdownUpdatePayload,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    b = db.get(WorkOrderBreakdown, breakdown_id)
    if not b:
        raise HTTPException(status_code=404, detail="Breakdown item not found")

    wo = db.get(WorkOrder, b.work_order_id)
    if not wo:
        raise HTTPException(status_code=404, detail="Parent work order not found")

    changes = payload.model_dump(exclude_unset=True)
    if "status" in changes and changes["status"] is not None:
        b.status = changes["status"].strip()
        if b.status.lower() in {"done", "completed", "submitted", "approved"}:
            b.completed_at = datetime.now(timezone.utc)
    if "assigned_engineer_id" in changes:
        b.assigned_engineer_id = (changes["assigned_engineer_id"] or "").strip() or None
    if "assigned_qc_id" in changes:
        b.assigned_qc_id = (changes["assigned_qc_id"] or "").strip() or None
    if "comments" in changes and changes["comments"] is not None:
        b.comments = changes["comments"].strip()
    if "estimated_hours" in changes and changes["estimated_hours"] is not None:
        b.estimated_hours = float(changes["estimated_hours"])

    _recompute_wo_rollup_from_breakdowns(db, wo)
    db.commit()
    db.refresh(b)
    users_map = _load_users_map(db, [wo])
    return serialize_breakdown(b, users_map)


@router.post("/breakdowns/{breakdown_id}/timer/start")
async def start_breakdown_timer(
    breakdown_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Start a timer on a specific WBS breakdown micro-task (e.g. '3D Creation')."""
    b = db.get(WorkOrderBreakdown, breakdown_id)
    if not b:
        raise HTTPException(status_code=404, detail="Breakdown task not found")

    wo = db.get(WorkOrder, b.work_order_id)
    if not wo:
        raise HTTPException(status_code=404, detail="Work order not found")

    # Auto-stop any existing running timer for this user
    running_logs = (
        db.query(TimeLog)
        .filter(
            TimeLog.user_id == current_user.id,
            (TimeLog.is_running.is_(True)) | (TimeLog.start_time.isnot(None) & TimeLog.end_time.is_(None)),
        )
        .all()
    )
    now = datetime.now(timezone.utc)
    for r in running_logs:
        started = r.start_time or r.started_at or now
        if started.tzinfo is None:
            started = started.replace(tzinfo=timezone.utc)
        mins = max((now - started).total_seconds() / 60.0, 0.1)
        r.end_time = now
        r.ended_at = now
        r.duration_minutes = round(mins, 2)
        r.hours = max(round(mins / 60.0, 2), 0.01)
        r.is_running = False
        if r.breakdown_id:
            prev_b = db.get(WorkOrderBreakdown, r.breakdown_id)
            if prev_b:
                prev_b.actual_hours = round(float(prev_b.actual_hours or 0.0) + r.hours, 2)

    b.status = "In Progress"
    if b.category == "engineering":
        wo.eng_status = "In Progress"
        if (wo.status or "").lower() in {"pending", "draft", "assigned"}:
            wo.status = "In Progress"
            wo.stage = "In Progress"

    log = TimeLog(
        project_id=wo.project_id,
        work_order_id=wo.id,
        breakdown_id=b.id,
        user_id=current_user.id,
        hours=0.0,
        work_date=now.date(),
        start_time=now,
        started_at=now,
        is_running=True,
        notes=f"WBS Timer: {b.task_name} ({wo.code or wo.wo_number})",
    )
    db.add(log)
    db.commit()
    db.refresh(log)

    return {
        "id": log.id,
        "work_order_id": wo.id,
        "breakdown_id": b.id,
        "task_name": b.task_name,
        "category": b.category,
        "start_time": now.isoformat(),
        "is_running": True,
    }


@router.post("/breakdowns/{breakdown_id}/timer/stop")
async def stop_breakdown_timer(
    breakdown_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Stop active timer on a WBS breakdown task, update breakdown.actual_hours, and roll up to WorkOrder."""
    b = db.get(WorkOrderBreakdown, breakdown_id)
    if not b:
        raise HTTPException(status_code=404, detail="Breakdown task not found")

    wo = db.get(WorkOrder, b.work_order_id)
    if not wo:
        raise HTTPException(status_code=404, detail="Work order not found")

    active_log = (
        db.query(TimeLog)
        .filter(
            TimeLog.breakdown_id == b.id,
            TimeLog.user_id == current_user.id,
            (TimeLog.is_running.is_(True)) | (TimeLog.start_time.isnot(None) & TimeLog.end_time.is_(None)),
        )
        .order_by(TimeLog.created_at.desc())
        .first()
    )
    if not active_log:
        raise HTTPException(status_code=400, detail="No running timer found for this breakdown task.")

    now = datetime.now(timezone.utc)
    started = active_log.start_time or active_log.started_at or now
    if started.tzinfo is None:
        started = started.replace(tzinfo=timezone.utc)

    elapsed_seconds = max((now - started).total_seconds(), 0.6)
    duration_minutes = round(elapsed_seconds / 60.0, 2)
    session_hours = max(round(duration_minutes / 60.0, 2), 0.01)

    active_log.end_time = now
    active_log.ended_at = now
    active_log.duration_minutes = duration_minutes
    active_log.hours = session_hours
    active_log.is_running = False
    db.flush()

    total_b_mins = (
        db.query(func.sum(TimeLog.duration_minutes))
        .filter(
            TimeLog.breakdown_id == b.id,
            TimeLog.is_running.is_(False),
        )
        .scalar()
        or 0.0
    )
    b.actual_hours = max(round(float(total_b_mins) / 60.0, 2), session_hours)
    db.flush()

    all_rows = _recompute_wo_rollup_from_breakdowns(db, wo)
    db.commit()
    db.refresh(b)
    db.refresh(wo)
    project = db.get(Project, wo.project_id)
    users_map = _load_users_map(db, [wo])

    return {
        "stopped_timer_id": active_log.id,
        "breakdown_id": b.id,
        "task_name": b.task_name,
        "duration_minutes": duration_minutes,
        "breakdown_actual_hours": float(b.actual_hours),
        "eng_actual_hours": float(wo.eng_actual_hours or 0.0),
        "qc_actual_hours": float(wo.qc_actual_hours or 0.0),
        "actual_hours": float(wo.actual_hours or 0.0),
        "work_order_actual_hours": float(wo.actual_hours or 0.0),
        "work_order": serialize_work_order(wo, [], users_map, project, all_rows),
    }


@router.post("/breakdowns/{breakdown_id}/qc-decision")
async def submit_breakdown_qc_decision(
    breakdown_id: str,
    payload: BreakdownQCDecisionPayload,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    b = db.get(WorkOrderBreakdown, breakdown_id)
    if not b:
        raise HTTPException(status_code=404, detail="Breakdown task not found")

    wo = db.get(WorkOrder, b.work_order_id)
    if not wo:
        raise HTTPException(status_code=404, detail="Work order not found")

    decision = (payload.decision or "").strip()
    if decision not in {"Approved", "Rejected"}:
        raise HTTPException(status_code=400, detail="decision must be 'Approved' or 'Rejected'")

    b.status = decision
    b.assigned_qc_id = b.assigned_qc_id or current_user.id
    if payload.comments:
        b.comments = payload.comments.strip()
    if decision == "Approved":
        b.completed_at = datetime.now(timezone.utc)

    db.flush()
    all_rows = (
        db.query(WorkOrderBreakdown)
        .filter(WorkOrderBreakdown.work_order_id == wo.id)
        .order_by(WorkOrderBreakdown.sequence_order.asc())
        .all()
    )
    qc_rows = [r for r in all_rows if r.category == "qc"]
    project = db.get(Project, wo.project_id)

    if decision == "Rejected":
        wo.qc_status = "Rejected"
        wo.status = "Rejected"
        wo.stage = "Rejected"
        if payload.comments:
            wo.qc_notes = payload.comments.strip()
        await notify_engineer_rejected(
            db, wo, project, payload.comments or f"QC task '{b.task_name}' rejected", reviewer=current_user
        )
    elif qc_rows and all((r.status or "").lower() == "approved" for r in qc_rows):
        wo.qc_status = "Approved"
        wo.status = "Approved"
        wo.stage = "Approved"

    db.commit()
    db.refresh(wo)
    users_map = _load_users_map(db, [wo])
    return serialize_work_order(wo, [], users_map, project, all_rows)
