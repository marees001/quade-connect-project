import json
import os
import re
import uuid
from datetime import date, datetime, timezone
from typing import List, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.endpoints.auth import get_current_user
from app.core.config import settings
from app.core.database import get_db
from app.models.client_portal import ProjectBlock, ProjectRFI, ProjectRoom
from app.models.document import Document, DocumentVersion, UploadStatus
from app.models.project import (
    Customer,
    CustomerUser,
    Project,
    ProjectClientShare,
    ProjectPriority,
    ProjectStatus,
)
from app.models.project_workflow_ext import (
    ProjectApprovalHistory,
    ProjectEstimation,
    ProjectMilestone,
    ProjectUpdate,
)
from app.models.user import User, UserRole
from app.services.notifications import notify_approvers_project_submitted

router = APIRouter(prefix="/workflow-ext", tags=["Project Workflow Extension"])

import tempfile as _tempfile
S3_BUCKET_NAME = settings.S3_BUCKET or os.getenv("S3_BUCKET", "quadeconnectbucket")
STORAGE_ROOT = (
    os.path.join(_tempfile.gettempdir(), "cloud_storage", "s3", S3_BUCKET_NAME)
    if os.getenv("VERCEL")
    else os.path.abspath(
        os.path.join(os.path.dirname(__file__), "..", "..", "..", "..", "cloud_storage", "s3", S3_BUCKET_NAME)
    )
)
os.makedirs(STORAGE_ROOT, exist_ok=True)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _is_admin(user: User) -> bool:
    return user.role == UserRole.ADMIN


def _is_internal(user: User) -> bool:
    return user.role in (
        UserRole.ADMIN,
        UserRole.PROJECT_MANAGER,
        UserRole.PRODUCT_ENGINEER,
        UserRole.TEAM_LEAD,
        UserRole.ENGINEER,
        UserRole.QC_REVIEWER,
        UserRole.FIELD,
        UserRole.OPERATIONS_HEAD,
    )


def _client_owns_project(db: Session, user: User, project: Project) -> bool:
    if project.created_by == user.id:
        return True
    cust_ids = db.execute(
        select(CustomerUser.customer_id).where(CustomerUser.user_id == user.id)
    ).scalars().all()
    if project.customer_id in cust_ids:
        return True
    if cust_ids:
        share = db.execute(
            select(ProjectClientShare).where(
                ProjectClientShare.project_id == project.id,
                ProjectClientShare.customer_id.in_(cust_ids),
            )
        ).scalar_one_or_none()
        if share:
            return True
    customer = db.get(Customer, project.customer_id) if project.customer_id else None
    if customer and customer.email and customer.email.lower() == (user.email or "").lower():
        return True
    return False


def _ensure_project_access(db: Session, user: User, project: Project, require_internal: bool = False) -> None:
    if _is_admin(user):
        return
    if _is_internal(user):
        return
    if require_internal:
        raise HTTPException(status_code=403, detail="Internal team or Admin access required")
    if not _client_owns_project(db, user, project):
        raise HTTPException(status_code=403, detail="You do not have permission to access this project")


def _record_history(
    db: Session,
    project_id: str,
    entity_type: str,
    action: str,
    actor_id: Optional[str],
    entity_id: Optional[str] = None,
    notes: Optional[str] = None,
) -> None:
    hist = ProjectApprovalHistory(
        project_id=project_id,
        entity_type=entity_type,
        entity_id=entity_id,
        action=action,
        actor_id=actor_id,
        notes=notes,
    )
    db.add(hist)


# ==========================================
# 1. Client Project Submission
# ==========================================
@router.post("/client/submit-project")
async def client_submit_project(
    name: str = Form(...),
    description: str = Form(""),
    project_type: str = Form("Architectural Millwork"),
    site_location: str = Form(""),
    start_date: Optional[str] = Form(None),
    due_date: Optional[str] = Form(None),
    requirements: str = Form(""),
    files: List[UploadFile] = File(default=[]),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Client submits a new project request with optional drawings/documents.
    Automatically creates a Project with status REQUESTED / New Request in the Admin Dashboard.
    """
    cu = db.execute(select(CustomerUser).where(CustomerUser.user_id == current_user.id)).scalars().first()
    if cu:
        customer = db.get(Customer, cu.customer_id)
    else:
        cust_code = f"CUST-{str(uuid.uuid4())[:6].upper()}"
        customer = Customer(
            name=current_user.name or current_user.email.split("@")[0],
            customer_code=cust_code,
            email=current_user.email,
            status="ACTIVE",
        )
        db.add(customer)
        db.flush()
        db.add(CustomerUser(customer_id=customer.id, user_id=current_user.id))

    parsed_start = date.fromisoformat(start_date) if start_date else None
    parsed_due = date.fromisoformat(due_date) if due_date else None

    proj_num = f"QC-{datetime.now().year}-{str(uuid.uuid4())[:4].upper()}"
    full_desc = description.strip()
    if requirements.strip():
        full_desc = f"{full_desc}\n\nRequirements:\n{requirements.strip()}".strip()

    project = Project(
        project_number=proj_num,
        customer_id=customer.id,
        name=name.strip(),
        description=full_desc,
        project_type=project_type.strip(),
        site_location=site_location.strip(),
        status=ProjectStatus.REQUESTED,
        priority=ProjectPriority.MEDIUM,
        start_date=parsed_start,
        due_date=parsed_due,
        progress=0.0,
        review_status="pending",
        workflow_state="pending_review",
        submitted_at=_now(),
        created_by=current_user.id,
    )
    db.add(project)
    db.flush()

    db.add(ProjectClientShare(project_id=project.id, customer_id=customer.id, shared_by=current_user.id))

    uploaded_docs = []
    proj_dir = os.path.join(STORAGE_ROOT, project.project_number)
    os.makedirs(proj_dir, exist_ok=True)

    for f in files:
        if not f.filename:
            continue
        safe_name = re.sub(r"[^a-zA-Z0-9._-]", "_", f.filename)
        unique_name = f"{uuid.uuid4().hex[:8]}_{safe_name}"
        file_path = os.path.join(proj_dir, unique_name)
        content = await f.read()
        with open(file_path, "wb") as out:
            out.write(content)

        object_key = file_path
        bucket_name = S3_BUCKET_NAME
        try:
            from app.services import s3_presign

            s3_client, resolved_bucket = s3_presign._get_s3_client()
            s3_key = f"projects/{project.id}/intake/{unique_name}"
            s3_client.put_object(
                Bucket=resolved_bucket,
                Key=s3_key,
                Body=content,
                ContentType=f.content_type or "application/octet-stream",
            )
            object_key = s3_key
            bucket_name = resolved_bucket
        except Exception:
            pass

        doc = Document(
            project_id=project.id,
            category="Client Submission",
            title=f.filename,
            file_name=f.filename,
            is_client_visible=True,
            created_by=current_user.id,
        )
        db.add(doc)
        db.flush()

        ver = DocumentVersion(
            document_id=doc.id,
            version_number=1,
            object_key=object_key,
            bucket=bucket_name,
            mime_type=f.content_type or "application/octet-stream",
            size_bytes=len(content),
            upload_status=UploadStatus.UPLOADED,
            uploaded_by=current_user.id,
            completed_at=_now(),
        )
        db.add(ver)
        uploaded_docs.append({"id": doc.id, "title": doc.title, "size": len(content)})

    _record_history(
        db,
        project_id=project.id,
        entity_type="project",
        entity_id=project.id,
        action="submitted",
        actor_id=current_user.id,
        notes=f"Client submitted project {project.project_number}",
    )

    try:
        notify_approvers_project_submitted(db, project, current_user)
    except Exception:
        pass

    db.commit()
    db.refresh(project)

    return {
        "id": project.id,
        "project_number": project.project_number,
        "name": project.name,
        "status": "New Request",
        "review_status": project.review_status,
        "documents": uploaded_docs,
        "message": f"Project {project.project_number} submitted successfully and sent to Admin Dashboard.",
    }


# ==========================================
# 2. Client Portal Published Project View
# ==========================================
@router.get("/client/projects")
def list_client_projects(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if _is_admin(current_user):
        projects = db.execute(select(Project).order_by(Project.created_at.desc())).scalars().all()
    else:
        cust_ids = db.execute(
            select(CustomerUser.customer_id).where(CustomerUser.user_id == current_user.id)
        ).scalars().all()
        shared_ids = (
            db.execute(
                select(ProjectClientShare.project_id).where(ProjectClientShare.customer_id.in_(cust_ids))
            ).scalars().all()
            if cust_ids
            else []
        )
        projects = db.execute(
            select(Project).where(
                (Project.created_by == current_user.id)
                | (Project.id.in_(shared_ids) if shared_ids else False)
                | (Project.customer_id.in_(cust_ids) if cust_ids else False)
            ).order_by(Project.created_at.desc())
        ).scalars().all()

    result = []
    for p in projects:
        mgr_name = None
        if p.manager_id:
            mgr = db.get(User, p.manager_id)
            mgr_name = mgr.name if mgr else None
        result.append({
            "id": p.id,
            "project_number": p.project_number,
            "name": p.name,
            "description": p.description,
            "project_type": p.project_type,
            "site_location": p.site_location,
            "status": "New Request" if p.review_status == "pending" else (p.status.value if hasattr(p.status, "value") else str(p.status)),
            "review_status": p.review_status,
            "workflow_state": p.workflow_state,
            "progress": p.progress,
            "manager_name": mgr_name,
            "start_date": p.start_date.isoformat() if p.start_date else None,
            "due_date": p.due_date.isoformat() if p.due_date else None,
            "submitted_at": p.submitted_at.isoformat() if p.submitted_at else None,
            "approved_at": p.approved_at.isoformat() if p.approved_at else None,
        })
    return result


@router.get("/client/projects/{project_id}")
def get_client_published_project(
    project_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    project = db.get(Project, project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    _ensure_project_access(db, current_user, project, require_internal=False)

    mgr_name = None
    if project.manager_id:
        mgr = db.get(User, project.manager_id)
        mgr_name = mgr.name if mgr else None

    est = db.execute(select(ProjectEstimation).where(ProjectEstimation.project_id == project.id)).scalar_one_or_none()
    published_estimation = None
    if est and est.published_snapshot:
        try:
            published_estimation = json.loads(est.published_snapshot)
        except Exception:
            published_estimation = None

    milestones = db.execute(
        select(ProjectMilestone)
        .where(ProjectMilestone.project_id == project.id, ProjectMilestone.is_client_visible.is_(True))
        .order_by(ProjectMilestone.start_date.asc())
    ).scalars().all()
    published_milestones = []
    for m in milestones:
        if m.published_snapshot:
            try:
                published_milestones.append(json.loads(m.published_snapshot))
                continue
            except Exception:
                pass
        published_milestones.append({
            "id": m.id,
            "title": m.title,
            "description": m.description,
            "phase": m.phase,
            "start_date": m.start_date.isoformat() if m.start_date else None,
            "end_date": m.end_date.isoformat() if m.end_date else None,
            "progress": m.progress,
            "status": m.status,
        })

    updates = db.execute(
        select(ProjectUpdate)
        .where(ProjectUpdate.project_id == project.id, ProjectUpdate.publish_status == "Published")
        .order_by(ProjectUpdate.published_at.desc())
    ).scalars().all()

    docs = db.execute(select(Document).where(Document.project_id == project.id)).scalars().all()
    doc_list = []
    for d in docs:
        vers = sorted(d.versions or [], key=lambda v: v.version_number, reverse=True)
        latest = vers[0] if vers else None
        doc_list.append({
            "id": d.id,
            "title": d.title,
            "category": d.category,
            "file_name": d.file_name or d.title,
            "file_size": latest.size_bytes if latest else 0,
            "created_at": d.created_at.isoformat() if d.created_at else None,
        })

    rooms = db.execute(select(ProjectRoom).where(ProjectRoom.project_id == project.id)).scalars().all()
    blocks = db.execute(select(ProjectBlock).where(ProjectBlock.project_id == project.id)).scalars().all()
    rfis = db.execute(select(ProjectRFI).where(ProjectRFI.project_id == project.id)).scalars().all()

    return {
        "overview": {
            "id": project.id,
            "project_number": project.project_number,
            "name": project.name,
            "description": project.description,
            "project_type": project.project_type,
            "site_location": project.site_location,
            "manager_name": mgr_name or "Pending Assignment",
            "status": "New Request" if project.review_status == "pending" else (project.status.value if hasattr(project.status, "value") else str(project.status)),
            "review_status": project.review_status,
            "progress": project.progress,
            "start_date": project.start_date.isoformat() if project.start_date else None,
            "due_date": project.due_date.isoformat() if project.due_date else None,
        },
        "estimation": published_estimation,
        "milestones": published_milestones,
        "updates": [
            {
                "id": u.id,
                "title": u.title,
                "content": u.content,
                "update_type": u.update_type,
                "published_at": u.published_at.isoformat() if u.published_at else None,
            }
            for u in updates
        ],
        "documents": doc_list,
        "rooms": [
            {
                "id": r.id,
                "room_name": r.room_name,
                "room_number": r.room_number,
                "level": r.level,
                "work_type": r.work_type,
                "product_type": r.product_type,
                "status": r.status,
            }
            for r in rooms
        ],
        "blocks": [
            {
                "id": b.id,
                "arch_ref_name": b.arch_ref_name,
                "product_type": b.product_type,
                "quantity": b.quantity,
                "quantity_unit": b.quantity_unit,
                "status": b.status,
            }
            for b in blocks
        ],
        "rfis": [
            {
                "id": r.id,
                "rfi_number": r.rfi_number,
                "affected_room_elevation": r.affected_room_elevation,
                "change_type": r.change_type,
                "remark": r.remark,
                "status": r.status,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in rfis
        ],
    }


# ==========================================
# 3. Internal Estimation & Planning
# ==========================================
class EstimationPayload(BaseModel):
    material_cost: float = 0.0
    material_notes: Optional[str] = None
    total_quantity: float = 0.0
    quantity_summary: Optional[str] = None
    labour_hours: float = 0.0
    labour_cost: float = 0.0
    total_estimated_cost: Optional[float] = None
    estimated_duration_days: int = 30
    internal_notes: Optional[str] = None
    client_notes: Optional[str] = None
    publish_status: Optional[str] = "Draft"


@router.get("/projects/{project_id}/estimation")
def get_project_estimation(
    project_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    project = db.get(Project, project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    _ensure_project_access(db, current_user, project, require_internal=True)

    est = db.execute(select(ProjectEstimation).where(ProjectEstimation.project_id == project_id)).scalar_one_or_none()
    if not est:
        return {
            "project_id": project_id,
            "material_cost": 0.0,
            "material_notes": "",
            "total_quantity": 0.0,
            "quantity_summary": "",
            "labour_hours": 0.0,
            "labour_cost": 0.0,
            "total_estimated_cost": 0.0,
            "estimated_duration_days": 30,
            "internal_notes": "",
            "client_notes": "",
            "publish_status": "Draft",
            "has_published_snapshot": False,
        }
    return {
        "id": est.id,
        "project_id": est.project_id,
        "material_cost": est.material_cost,
        "material_notes": est.material_notes,
        "total_quantity": est.total_quantity,
        "quantity_summary": est.quantity_summary,
        "labour_hours": est.labour_hours,
        "labour_cost": est.labour_cost,
        "total_estimated_cost": est.total_estimated_cost,
        "estimated_duration_days": est.estimated_duration_days,
        "internal_notes": est.internal_notes,
        "client_notes": est.client_notes,
        "publish_status": est.publish_status,
        "has_published_snapshot": bool(est.published_snapshot),
        "published_at": est.published_at.isoformat() if est.published_at else None,
    }


@router.put("/projects/{project_id}/estimation")
def upsert_project_estimation(
    project_id: str,
    payload: EstimationPayload,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    project = db.get(Project, project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    _ensure_project_access(db, current_user, project, require_internal=True)

    est = db.execute(select(ProjectEstimation).where(ProjectEstimation.project_id == project_id)).scalar_one_or_none()
    total_cost = payload.total_estimated_cost
    if total_cost is None:
        total_cost = (payload.material_cost or 0.0) + (payload.labour_cost or 0.0)

    if not est:
        est = ProjectEstimation(project_id=project_id)
        db.add(est)

    est.material_cost = payload.material_cost
    est.material_notes = payload.material_notes
    est.total_quantity = payload.total_quantity
    est.quantity_summary = payload.quantity_summary
    est.labour_hours = payload.labour_hours
    est.labour_cost = payload.labour_cost
    est.total_estimated_cost = total_cost
    est.estimated_duration_days = payload.estimated_duration_days
    est.internal_notes = payload.internal_notes
    est.client_notes = payload.client_notes
    est.updated_by = current_user.id

    if payload.publish_status in ("Draft", "In Review"):
        est.publish_status = payload.publish_status

    db.commit()
    db.refresh(est)
    return {"message": "Estimation saved", "publish_status": est.publish_status, "total_estimated_cost": est.total_estimated_cost}


class MilestonePayload(BaseModel):
    title: str = Field(..., min_length=1)
    description: Optional[str] = None
    phase: str = "Planning"
    assigned_to: Optional[str] = None
    start_date: Optional[date] = None
    end_date: Optional[date] = None
    progress: float = 0.0
    status: str = "Pending"


@router.get("/projects/{project_id}/milestones")
def list_milestones(
    project_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    project = db.get(Project, project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    _ensure_project_access(db, current_user, project, require_internal=True)

    rows = db.execute(
        select(ProjectMilestone).where(ProjectMilestone.project_id == project_id).order_by(ProjectMilestone.start_date.asc())
    ).scalars().all()
    return [
        {
            "id": m.id,
            "project_id": m.project_id,
            "title": m.title,
            "description": m.description,
            "phase": m.phase,
            "assigned_to": m.assigned_to,
            "start_date": m.start_date.isoformat() if m.start_date else None,
            "end_date": m.end_date.isoformat() if m.end_date else None,
            "progress": m.progress,
            "status": m.status,
            "publish_status": m.publish_status,
            "is_client_visible": m.is_client_visible,
        }
        for m in rows
    ]


@router.post("/projects/{project_id}/milestones")
def create_milestone(
    project_id: str,
    payload: MilestonePayload,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    project = db.get(Project, project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    _ensure_project_access(db, current_user, project, require_internal=True)

    m = ProjectMilestone(
        project_id=project_id,
        title=payload.title,
        description=payload.description,
        phase=payload.phase,
        assigned_to=payload.assigned_to,
        start_date=payload.start_date,
        end_date=payload.end_date,
        progress=payload.progress,
        status=payload.status,
        publish_status="Draft",
        is_client_visible=False,
    )
    db.add(m)
    db.commit()
    db.refresh(m)
    return {"id": m.id, "title": m.title, "publish_status": m.publish_status}


@router.put("/projects/{project_id}/milestones/{milestone_id}")
def update_milestone(
    project_id: str,
    milestone_id: str,
    payload: MilestonePayload,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    project = db.get(Project, project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    _ensure_project_access(db, current_user, project, require_internal=True)

    m = db.get(ProjectMilestone, milestone_id)
    if not m or m.project_id != project_id:
        raise HTTPException(status_code=404, detail="Milestone not found")

    m.title = payload.title
    m.description = payload.description
    m.phase = payload.phase
    m.assigned_to = payload.assigned_to
    m.start_date = payload.start_date
    m.end_date = payload.end_date
    m.progress = payload.progress
    m.status = payload.status
    if m.publish_status == "Published":
        m.publish_status = "In Review"

    all_m = db.execute(select(ProjectMilestone).where(ProjectMilestone.project_id == project_id)).scalars().all()
    if all_m:
        project.progress = round(sum(x.progress for x in all_m) / len(all_m), 1)

    db.commit()
    return {"id": m.id, "progress": m.progress, "project_progress": project.progress, "publish_status": m.publish_status}


# ==========================================
# 4. Admin Publish & Approval System
# ==========================================
class PublishPayload(BaseModel):
    sections: List[str] = Field(default_factory=lambda: ["all"])
    notes: Optional[str] = None


@router.post("/admin/projects/{project_id}/publish")
def admin_publish_to_client(
    project_id: str,
    payload: PublishPayload,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not _is_admin(current_user):
        raise HTTPException(status_code=403, detail="Only Admin can publish to Client Portal")

    project = db.get(Project, project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    sections = set(payload.sections or ["all"])
    publish_all = "all" in sections

    if publish_all or "estimation" in sections:
        est = db.execute(select(ProjectEstimation).where(ProjectEstimation.project_id == project_id)).scalar_one_or_none()
        if est:
            snapshot = {
                "material_cost": est.material_cost,
                "total_quantity": est.total_quantity,
                "quantity_summary": est.quantity_summary,
                "labour_hours": est.labour_hours,
                "labour_cost": est.labour_cost,
                "total_estimated_cost": est.total_estimated_cost,
                "estimated_duration_days": est.estimated_duration_days,
                "client_notes": est.client_notes,
                "published_at": _now().isoformat(),
            }
            est.published_snapshot = json.dumps(snapshot)
            est.publish_status = "Published"
            est.approved_by = current_user.id
            est.published_at = _now()

    if publish_all or "milestones" in sections:
        milestones = db.execute(select(ProjectMilestone).where(ProjectMilestone.project_id == project_id)).scalars().all()
        for m in milestones:
            snap = {
                "id": m.id,
                "title": m.title,
                "description": m.description,
                "phase": m.phase,
                "start_date": m.start_date.isoformat() if m.start_date else None,
                "end_date": m.end_date.isoformat() if m.end_date else None,
                "progress": m.progress,
                "status": m.status,
            }
            m.published_snapshot = json.dumps(snap)
            m.publish_status = "Published"
            m.is_client_visible = True

    _record_history(
        db,
        project_id=project_id,
        entity_type="project",
        entity_id=project_id,
        action="published",
        actor_id=current_user.id,
        notes=payload.notes or f"Published sections: {', '.join(sections)}",
    )
    db.commit()
    return {"message": "Approved details published to Client Portal", "sections": list(sections)}


class UpdatePostPayload(BaseModel):
    title: str = Field(..., min_length=1)
    content: str = Field(..., min_length=1)
    update_type: str = "Progress"


@router.post("/projects/{project_id}/updates")
def post_project_update(
    project_id: str,
    payload: UpdatePostPayload,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not _is_internal(current_user):
        raise HTTPException(status_code=403, detail="Only Admin or Internal Team can post updates")
    project = db.get(Project, project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    upd = ProjectUpdate(
        project_id=project_id,
        title=payload.title,
        content=payload.content,
        update_type=payload.update_type,
        author_id=current_user.id,
        publish_status="Published" if _is_admin(current_user) else "Draft",
    )
    db.add(upd)
    db.commit()
    db.refresh(upd)
    return {"id": upd.id, "publish_status": upd.publish_status}


@router.get("/projects/{project_id}/approval-history")
def get_approval_history(
    project_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    project = db.get(Project, project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    _ensure_project_access(db, current_user, project, require_internal=True)

    rows = db.execute(
        select(ProjectApprovalHistory)
        .where(ProjectApprovalHistory.project_id == project_id)
        .order_by(ProjectApprovalHistory.created_at.desc())
    ).scalars().all()
    return [
        {
            "id": r.id,
            "entity_type": r.entity_type,
            "action": r.action,
            "notes": r.notes,
            "created_at": r.created_at.isoformat() if r.created_at else None,
        }
        for r in rows
    ]
