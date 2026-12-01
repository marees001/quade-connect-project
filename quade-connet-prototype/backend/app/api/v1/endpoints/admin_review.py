from datetime import datetime, timezone
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.permissions import can_view_finance, record_audit, strip_financial_fields
from app.dependencies.auth import require_approver
from app.models.document import Document, UploadStatus
from app.models.project import Customer, Project, ProjectStatus
from app.models.project_review import ProjectReview
from app.models.user import User
from app.services.project_workflow import apply_transition
from app.services.notifications import (
    notify_client_approved,
    notify_client_info_requested,
    notify_client_rejected,
)

router = APIRouter(prefix="/admin/projects", tags=["admin-review"])


# ==========================================
# Pydantic Payloads
# ==========================================
class ApprovalPayload(BaseModel):
    notes: Optional[str] = None


class RejectPayload(BaseModel):
    reason: str = Field(..., min_length=1)


class InfoPayload(BaseModel):
    notes: str = Field(..., min_length=1)


def _serialize_review_project(p: Project, user: User, db: Optional[Session] = None) -> dict:
    customer_name = None
    client_name = None
    client_email = None
    docs_serialized = None
    if db is not None:
        if p.customer_id:
            cust = db.get(Customer, p.customer_id)
            if cust:
                customer_name = cust.name
        if p.created_by:
            creator = db.get(User, p.created_by)
            if creator:
                client_name = creator.name
                client_email = creator.email
        docs = db.execute(select(Document).where(Document.project_id == p.id)).scalars().all()
        docs_serialized = [_serialize_review_document(d) for d in docs]

    data = {
        "id": p.id,
        "project_number": p.project_number,
        "customer_id": p.customer_id,
        "customer_name": customer_name,
        "client_name": client_name,
        "client_email": client_email,
        "name": p.name,
        "description": p.description,
        "project_type": p.project_type,
        "site_location": p.site_location,
        "status": p.status.value if hasattr(p.status, "value") else str(p.status),
        "priority": p.priority.value if hasattr(p.priority, "value") else str(p.priority),
        "review_status": p.review_status,
        "workflow_state": p.workflow_state,
        "reviewed_by": p.reviewed_by,
        "reviewed_at": p.reviewed_at.isoformat() if p.reviewed_at else None,
        "rejection_reason": p.rejection_reason,
        "info_request_notes": p.info_request_notes,
        "submitted_at": p.submitted_at.isoformat() if p.submitted_at else None,
        "approved_at": p.approved_at.isoformat() if p.approved_at else None,
        "started_at": p.started_at.isoformat() if p.started_at else None,
        "version": p.version,
        "created_by": p.created_by,
        "created_at": p.created_at.isoformat() if p.created_at else None,
    }
    if docs_serialized is not None:
        data["documents"] = docs_serialized
    if can_view_finance(user):
        data["contract_value"] = p.contract_value
        data["budget"] = p.budget
    return strip_financial_fields(data, user)


def _serialize_review_document(doc: Document) -> dict:
    versions = sorted(doc.versions or [], key=lambda v: v.version_number, reverse=True)
    uploaded = [v for v in versions if v.upload_status == UploadStatus.UPLOADED]
    latest = uploaded[0] if uploaded else (versions[0] if versions else None)
    return {
        "id": doc.id,
        "project_id": doc.project_id,
        "category": doc.category,
        "title": doc.title,
        "file_name": doc.file_name,
        "current_version": doc.current_version,
        "is_client_visible": doc.is_client_visible,
        "upload_status": latest.upload_status.value if latest else None,
        "size_bytes": latest.size_bytes if latest else 0,
        "mime_type": latest.mime_type if latest else None,
        "created_at": doc.created_at.isoformat() if doc.created_at else None,
    }


def _serialize_review(r: ProjectReview) -> dict:
    return {
        "id": r.id,
        "project_id": r.project_id,
        "reviewer_id": r.reviewer_id,
        "action": r.action,
        "notes": r.notes,
        "created_at": r.created_at.isoformat() if r.created_at else None,
    }


# ==========================================
# GET Pending Queue
# ==========================================
@router.get("/pending")
async def list_pending(
    current_user: User = Depends(require_approver),
    db: Session = Depends(get_db),
):
    """Return all projects waiting for review. Approvers only."""
    result = db.execute(
        select(Project)
        .where(
            Project.review_status == "pending",
            Project.status != ProjectStatus.ARCHIVED,
        )
        .order_by(Project.submitted_at.desc(), Project.created_at.desc())
    )
    return [_serialize_review_project(p, current_user, db) for p in result.scalars().all()]


# ==========================================
# GET Review Detail (with files + history)
# ==========================================
@router.get("/{project_id}/review")
async def get_review(
    project_id: str,
    current_user: User = Depends(require_approver),
    db: Session = Depends(get_db),
):
    project = db.get(Project, project_id)
    if not project:
        raise HTTPException(404, "Project not found")

    docs = db.execute(
        select(Document).where(Document.project_id == project_id)
    ).scalars().all()
    reviews = db.execute(
        select(ProjectReview)
        .where(ProjectReview.project_id == project_id)
        .order_by(ProjectReview.created_at.desc())
    ).scalars().all()

    return {
        "project": _serialize_review_project(project, current_user, db),
        "documents": [_serialize_review_document(d) for d in docs],
        "reviews": [_serialize_review(r) for r in reviews],
    }


# ==========================================
# POST Approve
# ==========================================
@router.post("/{project_id}/approve")
async def approve(
    project_id: str,
    payload: Optional[ApprovalPayload] = None,
    current_user: User = Depends(require_approver),
    db: Session = Depends(get_db),
):
    req = payload or ApprovalPayload()
    project = db.get(Project, project_id)
    if not project:
        raise HTTPException(404, "Project not found")

    apply_transition(project, "approve", current_user)  # 400 unless pending_review
    now = datetime.now(timezone.utc)
    project.reviewed_by = current_user.id
    project.reviewed_at = now

    db.add(
        ProjectReview(
            project_id=project_id,
            reviewer_id=current_user.id,
            action="approve",
            notes=req.notes,
        )
    )
    record_audit(
        db,
        current_user,
        action="project.review_approved",
        entity_type="project",
        entity_id=project.id,
        project_id=project.id,
        detail={"notes": req.notes},
    )
    db.commit()
    await notify_client_approved(project, db, current_user)
    return {
        "status": "success",
        "project_id": project_id,
        "review_status": project.review_status,
        "workflow_state": project.workflow_state,
        "project_status": project.status.value,
    }


# ==========================================
# POST Reject
# ==========================================
@router.post("/{project_id}/reject")
async def reject(
    project_id: str,
    payload: RejectPayload,
    current_user: User = Depends(require_approver),
    db: Session = Depends(get_db),
):
    project = db.get(Project, project_id)
    if not project:
        raise HTTPException(404, "Project not found")

    reason = payload.reason.strip()
    if not reason:
        raise HTTPException(422, "Rejection reason is required")

    apply_transition(project, "reject", current_user)
    now = datetime.now(timezone.utc)
    project.rejection_reason = reason
    project.reviewed_by = current_user.id
    project.reviewed_at = now

    db.add(
        ProjectReview(
            project_id=project_id,
            reviewer_id=current_user.id,
            action="reject",
            notes=reason,
        )
    )
    record_audit(
        db,
        current_user,
        action="project.review_rejected",
        entity_type="project",
        entity_id=project.id,
        project_id=project.id,
        detail={"reason": reason},
    )
    db.commit()
    await notify_client_rejected(project, db, reason, current_user)
    return {
        "status": "success",
        "project_id": project_id,
        "review_status": project.review_status,
        "workflow_state": project.workflow_state,
    }


# ==========================================
# POST Request Info
# ==========================================
@router.post("/{project_id}/request-info")
async def request_info(
    project_id: str,
    payload: InfoPayload,
    current_user: User = Depends(require_approver),
    db: Session = Depends(get_db),
):
    project = db.get(Project, project_id)
    if not project:
        raise HTTPException(404, "Project not found")

    notes = payload.notes.strip()
    if not notes:
        raise HTTPException(422, "Info request notes are required")

    apply_transition(project, "request_info", current_user)
    now = datetime.now(timezone.utc)
    project.info_request_notes = notes
    project.reviewed_by = current_user.id
    project.reviewed_at = now

    db.add(
        ProjectReview(
            project_id=project_id,
            reviewer_id=current_user.id,
            action="request_info",
            notes=notes,
        )
    )
    record_audit(
        db,
        current_user,
        action="project.review_info_requested",
        entity_type="project",
        entity_id=project.id,
        project_id=project.id,
        detail={"notes": notes},
    )
    db.commit()
    await notify_client_info_requested(project, db, notes)
    return {
        "status": "success",
        "project_id": project_id,
        "review_status": project.review_status,
        "workflow_state": project.workflow_state,
    }
