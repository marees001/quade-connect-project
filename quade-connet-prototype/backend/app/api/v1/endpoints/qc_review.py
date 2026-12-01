from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.api.v1.endpoints.admin_work_orders import (
    WO_MANAGER_ROLES,
    _load_users_map,
    serialize_work_order,
)
from app.api.v1.endpoints.auth import get_current_user
from app.core.database import get_db
from app.core.permissions import record_audit
from app.dependencies.auth import _normalize_role
from app.models.employee import EmployeeEnrollment, LearningCourse
from app.models.operations import (
    Drawing,
    QCChecklistCategory,
    QCChecklistItem,
    QCReviewResponse,
    WorkOrder,
    WorkOrderBreakdown,
)
from app.models.project import Project, ProjectMember
from app.models.user import User
from app.services.notifications import create_notification, notify_engineer_rejected
from app.services.qc_checklist_seed import seed_101_checklist

router = APIRouter()

QC_ALLOWED_ROLES = {"qc", "qc_reviewer", "admin", "product_engineer", "team_lead", "pm", "project_manager"}


class QCDecisionPayload(BaseModel):
    reason: Optional[str] = None
    notes: Optional[str] = None
    sheet_id: Optional[str] = None
    checklist_passed: Optional[bool] = True
    training_course_id: Optional[str] = None


def _require_qc_or_manager(user: User) -> str:
    role_str = _normalize_role(user.role)
    if role_str not in QC_ALLOWED_ROLES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="QC Review Center is restricted to QC Reviewers, Product Engineers, and Admins.",
        )
    return role_str


def _can_qc_act_on_wo(db: Session, user: User, wo: WorkOrder) -> bool:
    role_str = _normalize_role(user.role)
    if role_str in WO_MANAGER_ROLES:
        return True
    if wo.qc_id == user.id:
        return True
    member = (
        db.query(ProjectMember)
        .filter(
            ProjectMember.project_id == wo.project_id,
            ProjectMember.user_id == user.id,
            ProjectMember.is_active.is_(True),
        )
        .first()
    )
    return member is not None


@router.get("/qc/pending-reviews")
async def list_qc_pending_reviews(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Return all Work Orders with status 'Ready for QC' (scoped to assigned projects/WOs for QC role)."""
    role_str = _require_qc_or_manager(current_user)

    query = db.query(WorkOrder).filter(
        WorkOrder.status.in_(["Ready for QC", "ready_for_qc", "QC_Review", "QC"])
    )

    if role_str in {"qc", "qc_reviewer"}:
        assigned_project_ids = [
            r[0]
            for r in db.query(ProjectMember.project_id)
            .filter(
                ProjectMember.user_id == current_user.id,
                ProjectMember.is_active.is_(True),
            )
            .all()
        ]
        if assigned_project_ids:
            query = query.filter(
                or_(
                    WorkOrder.qc_id == current_user.id,
                    WorkOrder.project_id.in_(assigned_project_ids),
                )
            )
        else:
            query = query.filter(
                or_(
                    WorkOrder.qc_id == current_user.id,
                    WorkOrder.qc_id.is_(None),
                )
            )

    rows = query.order_by(WorkOrder.updated_at.desc()).all()
    proj_ids = {w.project_id for w in rows if w.project_id}
    projects_map = (
        {p.id: p for p in db.query(Project).filter(Project.id.in_(list(proj_ids))).all()}
        if proj_ids
        else {}
    )
    users_map = _load_users_map(db, rows)

    items: List[Dict[str, Any]] = [
        serialize_work_order(wo, [], users_map, projects_map.get(wo.project_id))
        for wo in rows
    ]
    return items


@router.post("/qc/work-orders/{work_order_id}/approve")
async def qc_approve_work_order(
    work_order_id: str,
    payload: Optional[QCDecisionPayload] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _require_qc_or_manager(current_user)
    wo = db.query(WorkOrder).filter(WorkOrder.id == work_order_id).first()
    if not wo:
        raise HTTPException(status_code=404, detail="Work order not found")

    if not _can_qc_act_on_wo(db, current_user, wo):
        raise HTTPException(status_code=403, detail="You are not assigned as QC for this work order.")

    notes = (payload.reason or payload.notes if payload else "") or "Approved"
    wo.qc_status = "Approved"
    wo.status = "Completed"
    wo.stage = "Completed"
    wo.qc_notes = notes.strip()
    if not wo.qc_id:
        wo.qc_id = current_user.id
    if not wo.assigned_qc_id:
        wo.assigned_qc_id = current_user.id

    qc_breakdowns = (
        db.query(WorkOrderBreakdown)
        .filter(
            WorkOrderBreakdown.work_order_id == wo.id,
            WorkOrderBreakdown.category == "qc",
        )
        .all()
    )
    now_utc = datetime.now(timezone.utc)
    for b in qc_breakdowns:
        b.status = "Approved"
        b.completed_at = b.completed_at or now_utc
        b.assigned_qc_id = b.assigned_qc_id or current_user.id

    drawing = (
        db.query(Drawing)
        .filter(Drawing.project_id == wo.project_id, Drawing.work_order_id == wo.id)
        .first()
    )
    if drawing:
        drawing.status = "APPROVED"

    eng_id = wo.assigned_engineer_id or wo.engineer_id or wo.assigned_to
    if eng_id:
        await create_notification(
            db,
            user_id=eng_id,
            type="QC_APPROVED",
            title=f"QC Approved: {wo.code or wo.wo_number} ({wo.room_name or wo.title})",
            message=f"{current_user.name} approved your drawing on {wo.code or wo.wo_number}. Notes: {wo.qc_notes}",
            entity_type="work_order",
            entity_id=wo.id,
            action_url=f"/projects/{wo.project_id}/work-orders/{wo.id}",
        )

    record_audit(
        db,
        current_user,
        action="work_order.qc_approved",
        entity_type="work_order",
        entity_id=wo.id,
        project_id=wo.project_id,
        detail={"qc_notes": wo.qc_notes},
    )
    db.commit()
    db.refresh(wo)
    all_breakdowns = (
        db.query(WorkOrderBreakdown)
        .filter(WorkOrderBreakdown.work_order_id == wo.id)
        .order_by(WorkOrderBreakdown.sequence_order.asc())
        .all()
    )
    project = db.get(Project, wo.project_id)
    users_map = _load_users_map(db, [wo])
    return serialize_work_order(wo, [], users_map, project, all_breakdowns)


@router.post("/qc/work-orders/{work_order_id}/reject")
async def qc_reject_work_order(
    work_order_id: str,
    payload: QCDecisionPayload,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _require_qc_or_manager(current_user)
    wo = db.query(WorkOrder).filter(WorkOrder.id == work_order_id).first()
    if not wo:
        raise HTTPException(status_code=404, detail="Work order not found")

    if not _can_qc_act_on_wo(db, current_user, wo):
        raise HTTPException(status_code=403, detail="You are not assigned as QC for this work order.")

    reason = (payload.reason or payload.notes or "").strip()
    if not reason:
        raise HTTPException(
            status_code=400,
            detail="Rejection reason is required when rejecting a work order.",
        )

    if payload.sheet_id and payload.sheet_id.strip():
        wo.sheet_id = payload.sheet_id.strip()

    # Action 1: Mark QC Rejected and send Engineering status back to In Progress
    wo.qc_status = "Rejected"
    wo.eng_status = "In Progress"
    wo.status = "Rejected"
    wo.stage = "Rejected"
    wo.qc_notes = reason
    if not wo.qc_id:
        wo.qc_id = current_user.id
    if not wo.assigned_qc_id:
        wo.assigned_qc_id = current_user.id

    # Action 2: Save rejection reason to work_order_breakdowns (QC rows)
    qc_breakdowns = (
        db.query(WorkOrderBreakdown)
        .filter(
            WorkOrderBreakdown.work_order_id == wo.id,
            WorkOrderBreakdown.category == "qc",
        )
        .all()
    )
    for b in qc_breakdowns:
        b.status = "Rejected"
        b.comments = reason
        b.assigned_qc_id = b.assigned_qc_id or current_user.id

    drawing = (
        db.query(Drawing)
        .filter(Drawing.project_id == wo.project_id, Drawing.work_order_id == wo.id)
        .first()
    )
    if drawing:
        drawing.status = "REJECTED"

    # Action 3: Notify the assigned Engineer (and enroll in training course if selected)
    project = db.get(Project, wo.project_id)
    eng_id = wo.assigned_engineer_id or wo.engineer_id or wo.assigned_to
    assigned_course_title: Optional[str] = None
    if payload.training_course_id and eng_id:
        course = db.get(LearningCourse, payload.training_course_id)
        if course:
            assigned_course_title = course.title
            enr = (
                db.query(EmployeeEnrollment)
                .filter(
                    EmployeeEnrollment.user_id == eng_id,
                    EmployeeEnrollment.course_id == course.id,
                )
                .first()
            )
            if not enr:
                db.add(
                    EmployeeEnrollment(
                        user_id=eng_id,
                        course_id=course.id,
                        work_order_id=wo.id,
                        assigned_by=current_user.id,
                        status="Assigned",
                        progress=0,
                    )
                )
            else:
                enr.work_order_id = wo.id
                enr.assigned_by = current_user.id
                enr.status = "Assigned"

            await create_notification(
                db,
                user_id=eng_id,
                type="TRAINING_ASSIGNED",
                title=f"Training Assigned for {wo.code or wo.wo_number}: {course.title}",
                message=f"{current_user.name} linked training module '{course.title}' to help fix {wo.code or wo.wo_number}.",
                entity_type="learning_course",
                entity_id=course.id,
                action_url="/dashboard/employee?tab=learning",
            )

    notif_reason = (
        f"{reason} (Assigned Training: {assigned_course_title})"
        if assigned_course_title
        else reason
    )
    await notify_engineer_rejected(
        db,
        wo,
        project,
        notif_reason,
        reviewer=current_user,
        engineer_id=eng_id,
        sheet_id=payload.sheet_id or wo.sheet_id,
    )

    record_audit(
        db,
        current_user,
        action="work_order.qc_rejected",
        entity_type="work_order",
        entity_id=wo.id,
        project_id=wo.project_id,
        detail={"qc_notes": wo.qc_notes, "sheet_id": wo.sheet_id},
    )
    db.commit()
    db.refresh(wo)
    all_breakdowns = (
        db.query(WorkOrderBreakdown)
        .filter(WorkOrderBreakdown.work_order_id == wo.id)
        .order_by(WorkOrderBreakdown.sequence_order.asc())
        .all()
    )
    project = db.get(Project, wo.project_id)
    users_map = _load_users_map(db, [wo])
    return serialize_work_order(wo, [], users_map, project, all_breakdowns)


class QCChecklistItemResponseInput(BaseModel):
    checklist_item_id: str
    status: str  # 'Pass' | 'Fail' | 'N/A'
    notes: Optional[str] = None


class QCSubmitReviewPayload(BaseModel):
    responses: List[QCChecklistItemResponseInput]
    overall_status: str  # 'Approved' | 'Rejected'
    general_notes: Optional[str] = None
    training_course_id: Optional[str] = None


@router.get("/qc/checklist")
async def get_qc_101_checklist(
    work_order_id: Optional[str] = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Return the full nested 101 Checklist (Categories -> Items), plus saved responses if work_order_id is passed."""
    categories = seed_101_checklist(db)
    saved_map: Dict[str, Dict[str, Any]] = {}
    if work_order_id:
        existing_rows = (
            db.query(QCReviewResponse)
            .filter(QCReviewResponse.work_order_id == work_order_id)
            .order_by(QCReviewResponse.created_at.asc())
            .all()
        )
        for row in existing_rows:
            saved_map[row.checklist_item_id] = {
                "id": row.id,
                "checklist_item_id": row.checklist_item_id,
                "status": row.status,
                "notes": row.notes or "",
                "reviewed_by": row.reviewed_by,
                "created_at": row.created_at.isoformat() if row.created_at else None,
            }

    nested: List[Dict[str, Any]] = []
    for cat in categories:
        cat_items = (
            db.query(QCChecklistItem)
            .filter(QCChecklistItem.category_id == cat.id)
            .order_by(QCChecklistItem.display_order.asc())
            .all()
        )
        nested.append(
            {
                "id": cat.id,
                "name": cat.name,
                "display_order": cat.display_order,
                "items": [
                    {
                        "id": it.id,
                        "category_id": it.category_id,
                        "item_text": it.item_text,
                        "display_order": it.display_order,
                        "saved_response": saved_map.get(it.id),
                    }
                    for it in cat_items
                ],
            }
        )

    return {
        "categories": nested,
        "total_categories": len(nested),
        "total_items": sum(len(c["items"]) for c in nested),
        "responses": list(saved_map.values()),
    }


@router.post("/qc/work-orders/{work_order_id}/submit-review")
async def submit_qc_101_review(
    work_order_id: str,
    payload: QCSubmitReviewPayload,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Save 101 Checklist responses and either Approve or Reject the Work Order (triggering Engineer notification)."""
    _require_qc_or_manager(current_user)
    wo = db.query(WorkOrder).filter(WorkOrder.id == work_order_id).first()
    if not wo:
        raise HTTPException(status_code=404, detail="Work order not found")

    if not _can_qc_act_on_wo(db, current_user, wo):
        raise HTTPException(status_code=403, detail="You are not assigned as QC for this work order.")

    overall = (payload.overall_status or "").strip()
    if overall not in {"Approved", "Rejected"}:
        raise HTTPException(
            status_code=400,
            detail="overall_status must be 'Approved' or 'Rejected'.",
        )

    failed_items: List[QCChecklistItemResponseInput] = []
    valid_statuses = {"Pass", "Fail", "N/A"}
    for r in payload.responses:
        st = (r.status or "").strip()
        if st not in valid_statuses:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid checklist status '{r.status}'. Must be Pass, Fail, or N/A.",
            )
        if st == "Fail":
            failed_items.append(r)

    if overall == "Rejected" and len(failed_items) == 0:
        raise HTTPException(
            status_code=400,
            detail="At least one 101 Checklist item must be marked 'Fail' when rejecting a Work Order.",
        )
    if overall == "Approved" and len(failed_items) > 0:
        raise HTTPException(
            status_code=400,
            detail="Cannot approve a Work Order while 101 Checklist items are marked 'Fail'.",
        )

    # Persist latest 101 checklist review responses for this Work Order
    db.query(QCReviewResponse).filter(QCReviewResponse.work_order_id == wo.id).delete()
    now_utc = datetime.now(timezone.utc)
    for r in payload.responses:
        db.add(
            QCReviewResponse(
                work_order_id=wo.id,
                checklist_item_id=r.checklist_item_id,
                status=r.status.strip(),
                notes=(r.notes or "").strip() or None,
                reviewed_by=current_user.id,
                created_at=now_utc,
            )
        )

    general_notes = (payload.general_notes or "").strip()
    qc_breakdowns = (
        db.query(WorkOrderBreakdown)
        .filter(
            WorkOrderBreakdown.work_order_id == wo.id,
            WorkOrderBreakdown.category == "qc",
        )
        .all()
    )
    drawing = (
        db.query(Drawing)
        .filter(Drawing.project_id == wo.project_id, Drawing.work_order_id == wo.id)
        .first()
    )
    project = db.get(Project, wo.project_id)
    eng_id = wo.assigned_engineer_id or wo.engineer_id or wo.assigned_to

    if overall == "Rejected":
        fail_notes = [f.notes.strip() for f in failed_items if (f.notes or "").strip()]
        compiled_reason = general_notes or "; ".join(fail_notes) or f"{len(failed_items)} 101 Checklist item(s) failed."
        wo.qc_status = "Rejected"
        wo.eng_status = "In Progress"
        wo.status = "Rejected"
        wo.stage = "Rejected"
        wo.qc_notes = compiled_reason
        if not wo.qc_id:
            wo.qc_id = current_user.id
        if not wo.assigned_qc_id:
            wo.assigned_qc_id = current_user.id
        for b in qc_breakdowns:
            b.status = "Rejected"
            b.comments = compiled_reason
            b.assigned_qc_id = b.assigned_qc_id or current_user.id
        if drawing:
            drawing.status = "REJECTED"

        assigned_course_title: Optional[str] = None
        if payload.training_course_id and eng_id:
            course = db.get(LearningCourse, payload.training_course_id)
            if course:
                assigned_course_title = course.title
                enr = (
                    db.query(EmployeeEnrollment)
                    .filter(
                        EmployeeEnrollment.user_id == eng_id,
                        EmployeeEnrollment.course_id == course.id,
                    )
                    .first()
                )
                if not enr:
                    db.add(
                        EmployeeEnrollment(
                            user_id=eng_id,
                            course_id=course.id,
                            work_order_id=wo.id,
                            assigned_by=current_user.id,
                            status="Assigned",
                            progress=0,
                        )
                    )
                else:
                    enr.work_order_id = wo.id
                    enr.assigned_by = current_user.id
                    enr.status = "Assigned"

                await create_notification(
                    db,
                    user_id=eng_id,
                    type="TRAINING_ASSIGNED",
                    title=f"Training Assigned for {wo.code or wo.wo_number}: {course.title}",
                    message=f"{current_user.name} linked training module '{course.title}' to your 101 QC review.",
                    entity_type="learning_course",
                    entity_id=course.id,
                    action_url="/dashboard/employee?tab=learning",
                )

        notif_reason = (
            f"{compiled_reason} (Assigned Training: {assigned_course_title})"
            if assigned_course_title
            else compiled_reason
        )
        await notify_engineer_rejected(
            db,
            wo,
            project,
            notif_reason,
            reviewer=current_user,
            engineer_id=eng_id,
            sheet_id=wo.sheet_id,
        )
    else:
        wo.qc_status = "Approved"
        wo.status = "Completed"
        wo.stage = "Completed"
        wo.qc_notes = general_notes or "Approved via 101 QC Checklist"
        if not wo.qc_id:
            wo.qc_id = current_user.id
        if not wo.assigned_qc_id:
            wo.assigned_qc_id = current_user.id
        for b in qc_breakdowns:
            b.status = "Approved"
            b.completed_at = b.completed_at or now_utc
            b.assigned_qc_id = b.assigned_qc_id or current_user.id
        if drawing:
            drawing.status = "APPROVED"
        if eng_id:
            await create_notification(
                db,
                user_id=eng_id,
                type="QC_APPROVED",
                title=f"QC 101 Approved: {wo.code or wo.wo_number}",
                message=f"{current_user.name} approved {wo.code or wo.wo_number} via the 101 Checklist.",
                entity_type="work_order",
                entity_id=wo.id,
                action_url=f"/projects/{wo.project_id}/work-orders/{wo.id}",
            )

    record_audit(
        db,
        current_user,
        action=f"work_order.qc_101_{overall.lower()}",
        entity_type="work_order",
        entity_id=wo.id,
        project_id=wo.project_id,
        detail={
            "overall_status": overall,
            "failed_count": len(failed_items),
            "responses_count": len(payload.responses),
            "general_notes": general_notes,
        },
    )
    db.commit()
    db.refresh(wo)
    all_breakdowns = (
        db.query(WorkOrderBreakdown)
        .filter(WorkOrderBreakdown.work_order_id == wo.id)
        .order_by(WorkOrderBreakdown.sequence_order.asc())
        .all()
    )
    users_map = _load_users_map(db, [wo])
    return {
        "status": "success",
        "overall_status": overall,
        "saved_responses_count": len(payload.responses),
        "failed_count": len(failed_items),
        "work_order": serialize_work_order(wo, [], users_map, project, all_breakdowns),
    }
