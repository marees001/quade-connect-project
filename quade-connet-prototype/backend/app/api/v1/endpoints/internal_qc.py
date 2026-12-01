"""Engineer Internal QC (7-Item Pre-Submission Checklist) & Direct Submit-to-QC Workflow."""

from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.v1.endpoints.admin_work_orders import _load_users_map, serialize_work_order
from app.api.v1.endpoints.auth import get_current_user
from app.core.database import get_db
from app.core.permissions import record_audit
from app.dependencies.auth import _normalize_role
from app.models.operations import (
    InternalQCResult,
    ProjectDocument,
    WorkOrder,
    WorkOrderBreakdown,
    WorkOrderDocument,
)
from app.models.project import Project, ProjectMember
from app.models.user import User
from app.services.notifications import create_notification

router = APIRouter()

ENGINEER_INTERNAL_QC_ITEMS = [
    ("completeness", "Completeness — All required elevations, plans, sections & details included"),
    ("dimensions", "Dimensions — Overall length, depth, height, V.I.F. & scribe tolerances shown"),
    ("notes", "Notes — Fabrication notes, AWI grade, hardware schedule & RFI clarifications"),
    ("material", "Material — Finish tags (PL/WD/SS/MT) and veneer grain direction arrows"),
    ("equipment", "Equipment — Appliance / MEP clearances & cutout dimensions verified"),
    ("graphics", "Graphics — Title block, drawing scale, line weights & section bubbles clean"),
    ("revision", "Revision — Correct revision code, sheet ID & S3 file naming verified"),
]


class InternalQCItemInput(BaseModel):
    item_key: str
    status: str  # 'Pass' | 'Fail' | 'N/A' | 'Pending'
    comment: Optional[str] = None
    evidence: Optional[str] = None


class InternalQCSavePayload(BaseModel):
    items: List[InternalQCItemInput]


class SubmitToQCPayload(BaseModel):
    revision_label: Optional[str] = None
    submission_notes: Optional[str] = None


def _load_or_build_internal_qc(db: Session, work_order_id: str) -> List[Dict[str, Any]]:
    rows = (
        db.query(InternalQCResult)
        .filter(InternalQCResult.work_order_id == work_order_id)
        .all()
    )
    by_key = {r.item_key: r for r in rows}
    items: List[Dict[str, Any]] = []
    for key, label in ENGINEER_INTERNAL_QC_ITEMS:
        r = by_key.get(key)
        items.append(
            {
                "id": r.id if r else None,
                "item_key": key,
                "item_label": r.item_label if r else label,
                "status": r.status if r else "Pending",
                "comment": r.comment if r else "",
                "evidence": r.evidence if r else "",
                "checked_by": r.checked_by if r else None,
                "updated_at": r.updated_at.isoformat() if (r and r.updated_at) else None,
            }
        )
    return items


@router.get("/work-orders/{work_order_id}/internal-qc")
async def get_work_order_internal_qc(
    work_order_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Return the 7-item Engineer Internal QC checklist for a Work Order."""
    wo = db.get(WorkOrder, work_order_id)
    if not wo:
        raise HTTPException(status_code=404, detail="Work order not found.")

    items = _load_or_build_internal_qc(db, wo.id)
    passed_or_na = sum(1 for i in items if i["status"] in {"Pass", "N/A"})
    failed_count = sum(1 for i in items if i["status"] == "Fail")
    pending_count = sum(1 for i in items if i["status"] not in {"Pass", "Fail", "N/A"})
    is_ready = failed_count == 0 and pending_count == 0 and len(items) == len(ENGINEER_INTERNAL_QC_ITEMS)

    return {
        "work_order_id": wo.id,
        "work_order_code": wo.code or wo.wo_number,
        "items": items,
        "total_items": len(items),
        "completed_items": passed_or_na,
        "failed_items": failed_count,
        "pending_items": pending_count,
        "is_ready_for_qc_submission": is_ready,
    }


@router.post("/work-orders/{work_order_id}/internal-qc")
async def save_work_order_internal_qc(
    work_order_id: str,
    payload: InternalQCSavePayload,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Save Engineer Internal QC checklist items (requires comment on any Fail)."""
    wo = db.get(WorkOrder, work_order_id)
    if not wo:
        raise HTTPException(status_code=404, detail="Work order not found.")

    if _normalize_role(current_user.role) == "client":
        raise HTTPException(status_code=403, detail="Clients cannot access Internal QC.")

    label_map = dict(ENGINEER_INTERNAL_QC_ITEMS)
    valid_statuses = {"Pass", "Fail", "N/A", "Pending"}

    for item in payload.items:
        st = (item.status or "Pending").strip()
        if st not in valid_statuses:
            raise HTTPException(status_code=400, detail=f"Invalid status '{item.status}'.")
        comment_clean = (item.comment or "").strip()

        existing = (
            db.query(InternalQCResult)
            .filter(
                InternalQCResult.work_order_id == wo.id,
                InternalQCResult.item_key == item.item_key,
            )
            .first()
        )
        if existing:
            existing.status = st
            existing.comment = comment_clean or None
            existing.evidence = (item.evidence or "").strip() or None
            existing.checked_by = current_user.id
        else:
            db.add(
                InternalQCResult(
                    work_order_id=wo.id,
                    item_key=item.item_key,
                    item_label=label_map.get(item.item_key, item.item_key.title()),
                    status=st,
                    comment=comment_clean or None,
                    evidence=(item.evidence or "").strip() or None,
                    checked_by=current_user.id,
                )
            )

    db.commit()
    return await get_work_order_internal_qc(work_order_id, current_user, db)


@router.post("/work-orders/{work_order_id}/submit-to-qc")
async def submit_work_order_to_qc(
    work_order_id: str,
    payload: Optional[SubmitToQCPayload] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Validate Internal QC & uploaded drawing, then transition Work Order to Ready for QC and notify QC team."""
    wo = db.get(WorkOrder, work_order_id)
    if not wo:
        raise HTTPException(status_code=404, detail="Work order not found.")

    if _normalize_role(current_user.role) == "client":
        raise HTTPException(status_code=403, detail="Clients cannot submit Work Orders to QC.")

    # 1. Validate ALL 7 required Internal QC checklist items are marked 'Pass'
    items = _load_or_build_internal_qc(db, wo.id)
    not_passed = [f"{i['item_key']} ({i['status']})" for i in items if i["status"] != "Pass"]
    if not_passed:
        raise HTTPException(
            status_code=400,
            detail=f"All 7 Internal QC items must be marked Pass before submitting to QC. Remaining: {', '.join(not_passed)}.",
        )

    # 2. Validate drawing file exists (WorkOrderDocument or ProjectDocument under project_files/)
    doc_count = (
        db.query(WorkOrderDocument)
        .filter(WorkOrderDocument.work_order_id == wo.id)
        .count()
    )
    proj_doc_count = (
        db.query(ProjectDocument)
        .filter(
            ProjectDocument.project_id == wo.project_id,
            ProjectDocument.folder_type == "project_files",
        )
        .count()
    )
    total_drawings = doc_count + proj_doc_count
    if total_drawings == 0 and not wo.drawing_file_name:
        raise HTTPException(
            status_code=400,
            detail="Upload at least one shop drawing PDF before submitting to QC.",
        )

    # 3. Transition status to Ready for QC
    wo.eng_status = "Submitted"
    wo.status = "Ready for QC"
    wo.stage = "Ready for QC"
    wo.qc_status = "Pending"
    if payload and payload.submission_notes:
        wo.remarks = (payload.submission_notes or "").strip()

    # 4. Record audit event
    record_audit(
        db,
        current_user,
        action="work_order.submitted_to_qc",
        entity_type="work_order",
        entity_id=wo.id,
        project_id=wo.project_id,
        detail={
            "revision_label": payload.revision_label if payload else None,
            "submission_notes": payload.submission_notes if payload else None,
            "drawing_count": doc_count,
        },
    )

    # 5. Notify QC team
    qc_recipients = set()
    if wo.assigned_qc_id:
        qc_recipients.add(wo.assigned_qc_id)
    if wo.qc_id:
        qc_recipients.add(wo.qc_id)
    members = (
        db.query(ProjectMember)
        .filter(
            ProjectMember.project_id == wo.project_id,
            ProjectMember.is_active.is_(True),
        )
        .all()
    )
    for m in members:
        if "qc" in (m.project_role or "").lower():
            qc_recipients.add(m.user_id)

    wo_code = wo.code or wo.wo_number
    for q_uid in qc_recipients:
        await create_notification(
            db,
            user_id=q_uid,
            type="READY_FOR_QC",
            title=f"Ready for Formal 101 QC: {wo_code}",
            message=f"{current_user.name} completed Internal QC and submitted {wo_code} for Formal 101 QC review.",
            entity_type="work_order",
            entity_id=wo.id,
            action_url=f"/projects/{wo.project_id}/work-orders/{wo.id}?tab=qc",
        )

    db.commit()
    db.refresh(wo)
    all_bds = (
        db.query(WorkOrderBreakdown)
        .filter(WorkOrderBreakdown.work_order_id == wo.id)
        .order_by(WorkOrderBreakdown.sequence_order.asc())
        .all()
    )
    project = db.get(Project, wo.project_id)
    users_map = _load_users_map(db, [wo])
    return {
        "status": "submitted_to_qc",
        "work_order": serialize_work_order(wo, [], users_map, project, all_bds),
    }
