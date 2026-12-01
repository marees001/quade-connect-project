from datetime import date, datetime, timezone
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.v1.endpoints.auth import get_current_user
from app.core.database import get_db
from app.core.permissions import (
    can_view_finance,
    get_project_or_404,
    is_client,
    record_audit,
    visible_projects_query,
)
from app.models.document import Document
from app.models.operations import Drawing, DrawingRevision, RateHistory, TimeLog, WorkOrder
from app.models.project import AuditEvent, Customer, CustomerUser, Project, ProjectStatus
from app.models.user import User, UserRole

router = APIRouter()


class WorkOrderCreate(BaseModel):
    wo_number: Optional[str] = Field(default=None, max_length=50)
    scope: str = Field(..., min_length=1)
    stage: str = Field(default="Draft", max_length=50)
    budget_hours: float = Field(default=0.0, ge=0.0)
    actual_hours: float = Field(default=0.0, ge=0.0)
    target_date: Optional[date] = None
    assigned_lead: Optional[str] = Field(default=None, max_length=120)
    drawing_ref: Optional[str] = Field(default=None, max_length=120)


class WorkOrderUpdate(BaseModel):
    scope: Optional[str] = Field(default=None, min_length=1)
    stage: Optional[str] = Field(default=None, max_length=50)
    budget_hours: Optional[float] = Field(default=None, ge=0.0)
    actual_hours: Optional[float] = Field(default=None, ge=0.0)
    target_date: Optional[date] = None
    assigned_lead: Optional[str] = Field(default=None, max_length=120)
    drawing_ref: Optional[str] = Field(default=None, max_length=120)


class DrawingCreate(BaseModel):
    drawing_number: str = Field(..., min_length=1, max_length=80)
    title: str = Field(..., min_length=1, max_length=255)
    version_set: str = Field(default="REV 00", max_length=120)
    tags: Optional[str] = Field(default=None, max_length=255)
    elevation_title: Optional[str] = Field(default=None, max_length=255)
    modules_desc: Optional[str] = None
    work_order_id: Optional[str] = None
    status: str = Field(default="DRAFT", max_length=40)


class DrawingUpdate(BaseModel):
    drawing_number: Optional[str] = Field(default=None, min_length=1, max_length=80)
    title: Optional[str] = Field(default=None, min_length=1, max_length=255)
    version_set: Optional[str] = Field(default=None, max_length=120)
    tags: Optional[str] = Field(default=None, max_length=255)
    elevation_title: Optional[str] = Field(default=None, max_length=255)
    modules_desc: Optional[str] = None
    status: Optional[str] = Field(default=None, max_length=40)
    current_revision: Optional[str] = Field(default=None, max_length=30)


class PayRateCreate(BaseModel):
    role_name: str = Field(..., min_length=1, max_length=120)
    hourly_rate: float = Field(..., gt=0.0)
    budget_hours: float = Field(default=0.0, ge=0.0)
    currency: str = Field(default="USD", max_length=10)
    effective_from: Optional[date] = None


def _serialize_wo(wo: WorkOrder) -> dict:
    return {
        "id": wo.id,
        "project_id": wo.project_id,
        "wo_number": wo.wo_number,
        "scope": wo.scope,
        "stage": wo.stage,
        "budget_hours": wo.budget_hours,
        "actual_hours": wo.actual_hours,
        "target_date": wo.target_date.isoformat() if wo.target_date else None,
        "assigned_to": wo.assigned_to,
        "assigned_lead": wo.assigned_lead,
        "drawing_ref": wo.drawing_ref,
        "created_at": wo.created_at.isoformat() if wo.created_at else None,
        "updated_at": wo.updated_at.isoformat() if wo.updated_at else None,
    }


def _serialize_drawing(db: Session, dwg: Drawing, wo_number: Optional[str] = None) -> dict:
    if wo_number is None and dwg.work_order_id:
        wo_number = db.query(WorkOrder.wo_number).filter(WorkOrder.id == dwg.work_order_id).scalar()
    revs = (
        db.query(DrawingRevision)
        .filter(DrawingRevision.drawing_id == dwg.id)
        .order_by(DrawingRevision.created_at.desc())
        .all()
    )
    return {
        "id": dwg.id,
        "project_id": dwg.project_id,
        "work_order_id": dwg.work_order_id,
        "wo_number": wo_number,
        "drawing_number": dwg.drawing_number,
        "title": dwg.title,
        "version_set": dwg.version_set,
        "tags": dwg.tags,
        "elevation_title": dwg.elevation_title,
        "modules_desc": dwg.modules_desc,
        "status": dwg.status,
        "current_revision": dwg.current_revision,
        "created_at": dwg.created_at.isoformat() if dwg.created_at else None,
        "updated_at": dwg.updated_at.isoformat() if dwg.updated_at else None,
        "revisions": [
            {
                "id": r.id,
                "revision_code": r.revision_code,
                "document_id": r.document_id,
                "notes": r.notes,
                "status": r.status,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in revs
        ],
    }


@router.get("/dashboard/overview")
def get_dashboard_overview(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Aggregated Phase 1 workspace metrics scoped strictly by caller's role & permissions."""
    projects = visible_projects_query(db, user).all()
    visible_ids = [p.id for p in projects]

    projects_by_status: dict[str, int] = {}
    for p in projects:
        key = p.status.value
        projects_by_status[key] = projects_by_status.get(key, 0) + 1

    active_projects = sum(1 for p in projects if p.status != ProjectStatus.ARCHIVED)

    if is_client(user):
        customer_ids = [r[0] for r in db.query(CustomerUser.customer_id).filter(CustomerUser.user_id == user.id)]
        total_customers = len(set(customer_ids))
    else:
        total_customers = db.query(func.count(Customer.id)).scalar() or 0

    if visible_ids:
        doc_q = db.query(func.count(Document.id)).filter(Document.project_id.in_(visible_ids))
        if is_client(user):
            doc_q = doc_q.filter(Document.is_client_visible.is_(True))
        total_documents = doc_q.scalar() or 0

        total_work_orders = (
            db.query(func.count(WorkOrder.id)).filter(WorkOrder.project_id.in_(visible_ids)).scalar() or 0
        )
        total_drawings = (
            db.query(func.count(Drawing.id)).filter(Drawing.project_id.in_(visible_ids)).scalar() or 0
        )
        total_hours_logged = float(
            db.query(func.coalesce(func.sum(TimeLog.hours), 0.0))
            .filter(TimeLog.project_id.in_(visible_ids))
            .scalar()
            or 0.0
        )
        wo_budget_hours = float(
            db.query(func.coalesce(func.sum(WorkOrder.budget_hours), 0.0))
            .filter(WorkOrder.project_id.in_(visible_ids))
            .scalar()
            or 0.0
        )
        wo_actual_hours = float(
            db.query(func.coalesce(func.sum(WorkOrder.actual_hours), 0.0))
            .filter(WorkOrder.project_id.in_(visible_ids))
            .scalar()
            or 0.0
        )
    else:
        total_documents = 0
        total_work_orders = 0
        total_drawings = 0
        total_hours_logged = 0.0
        wo_budget_hours = 0.0
        wo_actual_hours = 0.0

    recent_activity = []
    if not is_client(user):
        act_q = db.query(AuditEvent)
        if user.role not in {UserRole.ADMIN, UserRole.OPERATIONS_HEAD, UserRole.FINANCE}:
            if visible_ids:
                act_q = act_q.filter(AuditEvent.project_id.in_(visible_ids))
            else:
                act_q = act_q.filter(AuditEvent.id == "__none__")
        rows = act_q.order_by(AuditEvent.created_at.desc()).limit(15).all()
        recent_activity = [
            {
                "id": r.id,
                "action": r.action,
                "entity_type": r.entity_type,
                "entity_id": r.entity_id,
                "project_id": r.project_id,
                "actor_id": r.actor_id,
                "detail": r.detail,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in rows
        ]

    payload = {
        "total_projects": len(projects),
        "active_projects": active_projects,
        "projects_by_status": projects_by_status,
        "total_customers": total_customers,
        "total_documents": total_documents,
        "total_work_orders": total_work_orders,
        "total_drawings": total_drawings,
        "total_hours_logged": total_hours_logged or wo_actual_hours,
        "total_budget_hours": wo_budget_hours,
        "recent_activity": recent_activity,
    }
    if can_view_finance(user):
        payload["total_contract_value"] = sum(float(p.contract_value or 0.0) for p in projects)
        payload["total_budget"] = sum(float(p.budget or 0.0) for p in projects)

    return payload


# Work orders endpoints moved to app/api/v1/endpoints/admin_work_orders.py



# ---------------------------------------------------------------- shop drawings
@router.get("/projects/{project_id}/drawings")
def list_project_drawings(
    project_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    project = get_project_or_404(db, user, project_id)
    drawings = (
        db.query(Drawing)
        .filter(Drawing.project_id == project.id)
        .order_by(Drawing.drawing_number.asc())
        .all()
    )
    wo_ids = {d.work_order_id for d in drawings if d.work_order_id}
    wo_map = (
        {w.id: w.wo_number for w in db.query(WorkOrder).filter(WorkOrder.id.in_(wo_ids)).all()}
        if wo_ids
        else {}
    )
    return [_serialize_drawing(db, d, wo_map.get(d.work_order_id)) for d in drawings]


@router.post("/projects/{project_id}/drawings", status_code=status.HTTP_201_CREATED)
def create_project_drawing(
    project_id: str,
    req: DrawingCreate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if is_client(user):
        raise HTTPException(status_code=403, detail="Insufficient permissions")
    project = get_project_or_404(db, user, project_id)

    dwg = Drawing(
        project_id=project.id,
        work_order_id=req.work_order_id,
        drawing_number=req.drawing_number.strip(),
        title=req.title.strip(),
        version_set=req.version_set.strip() or "REV 00",
        tags=req.tags,
        elevation_title=req.elevation_title or f"{req.title.strip()} · ELEVATION",
        modules_desc=req.modules_desc,
        status=req.status.strip() or "DRAFT",
        current_revision="REV00",
        created_by=user.id,
    )
    db.add(dwg)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Drawing number already exists in this project")

    db.add(
        DrawingRevision(
            drawing_id=dwg.id,
            revision_code="REV00",
            notes="Initial drawing created",
            status=dwg.status,
            created_by=user.id,
        )
    )
    record_audit(
        db,
        user,
        action="drawing.created",
        entity_type="drawing",
        entity_id=dwg.id,
        project_id=project.id,
        detail={"drawing_number": dwg.drawing_number},
    )
    db.commit()
    db.refresh(dwg)
    return _serialize_drawing(db, dwg)


@router.patch("/drawings/{drawing_id}")
def update_drawing(
    drawing_id: str,
    req: DrawingUpdate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if is_client(user):
        raise HTTPException(status_code=403, detail="Insufficient permissions")
    dwg = db.query(Drawing).filter(Drawing.id == drawing_id).first()
    if not dwg:
        raise HTTPException(status_code=404, detail="Drawing not found")
    get_project_or_404(db, user, dwg.project_id)

    changes = req.model_dump(exclude_unset=True)
    for field, value in changes.items():
        setattr(dwg, field, value.strip() if isinstance(value, str) else value)

    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Duplicate drawing_number in project")

    record_audit(
        db,
        user,
        action="drawing.updated",
        entity_type="drawing",
        entity_id=dwg.id,
        project_id=dwg.project_id,
        detail={"fields": sorted(changes.keys())},
    )
    db.commit()
    db.refresh(dwg)
    return _serialize_drawing(db, dwg)


# ----------------------------------------------------------- pay plan (finance)
@router.get("/reports/pay-plan")
def get_pay_plan_report(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Restricted financial rate plan and planned labor hours report (ADMIN / FINANCE only)."""
    if not can_view_finance(user):
        raise HTTPException(status_code=403, detail="Finance permission required")

    rows = (
        db.query(RateHistory)
        .order_by(RateHistory.effective_from.desc(), RateHistory.role_name.asc())
        .all()
    )
    rates = []
    total_hours = 0.0
    total_planned = 0.0
    for r in rows:
        planned = round(float(r.hourly_rate) * float(r.budget_hours or 0.0), 2)
        total_hours += float(r.budget_hours or 0.0)
        total_planned += planned
        rates.append(
            {
                "id": r.id,
                "role_name": r.role_name,
                "hourly_rate": float(r.hourly_rate),
                "budget_hours": float(r.budget_hours or 0.0),
                "planned_labor": planned,
                "currency": r.currency,
                "effective_from": r.effective_from.isoformat() if r.effective_from else None,
            }
        )

    return {
        "rates": rates,
        "total_budget_hours": round(total_hours, 2),
        "total_planned_labor": round(total_planned, 2),
    }


@router.post("/reports/pay-plan", status_code=status.HTTP_201_CREATED)
def create_pay_plan_rate(
    req: PayRateCreate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Create a trade labor rate entry (ADMIN / FINANCE only)."""
    if not can_view_finance(user):
        raise HTTPException(status_code=403, detail="Finance permission required")

    rate = RateHistory(
        role_name=req.role_name.strip(),
        hourly_rate=req.hourly_rate,
        budget_hours=req.budget_hours,
        currency=req.currency.strip().upper() or "USD",
        effective_from=req.effective_from or datetime.now(timezone.utc).date(),
        created_by=user.id,
    )
    db.add(rate)
    db.flush()
    record_audit(
        db,
        user,
        action="rate.created",
        entity_type="rate_history",
        entity_id=rate.id,
        detail={"role_name": rate.role_name, "hourly_rate": rate.hourly_rate},
    )
    db.commit()
    db.refresh(rate)
    return {
        "id": rate.id,
        "role_name": rate.role_name,
        "hourly_rate": float(rate.hourly_rate),
        "budget_hours": float(rate.budget_hours or 0.0),
        "planned_labor": round(float(rate.hourly_rate) * float(rate.budget_hours or 0.0), 2),
        "currency": rate.currency,
        "effective_from": rate.effective_from.isoformat(),
    }
