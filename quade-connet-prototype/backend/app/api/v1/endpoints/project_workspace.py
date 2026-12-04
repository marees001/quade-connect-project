"""Unified Project Workspace endpoints:
- Strict S3 Folder Upload & Grouped Files:
    Client Inputs     -> {client_name}-{project_name}/input/{filename}
    Engineer Drawings -> {client_name}-{project_name}/project files/{sheet_id}/{filename}
- Work Order Timer Start/Stop:
    POST /api/v1/work-orders/{id}/timer/start
    POST /api/v1/work-orders/{id}/timer/stop
- Universal Project Notes Upsert:
    GET  /api/v1/projects/{id}/notes
    POST /api/v1/projects/{id}/notes
"""
import os
import re
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import FileResponse, RedirectResponse
from pydantic import BaseModel
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.api.v1.endpoints.admin_work_orders import WO_MANAGER_ROLES
from app.api.v1.endpoints.auth import get_current_user
from app.core.database import get_db
from app.core.permissions import (
    client_customer_ids,
    is_client,
    record_audit,
    visible_projects_query,
)
from app.dependencies.auth import _normalize_role
from app.models.document import Document, DocumentVersion, UploadStatus
from app.models.operations import (
    ProjectDocument,
    ProjectNote,
    TimeLog,
    WorkOrder,
    WorkOrderDocument,
)
from app.models.project import Customer, Project, ProjectClientShare, ProjectMember
from app.models.user import User
from app.services import s3_presign

router = APIRouter()

import tempfile as _tempfile
UNIFIED_STORAGE_ROOT = (
    os.path.join(_tempfile.gettempdir(), "cloud_storage", "unified_s3")
    if os.getenv("VERCEL")
    else os.path.abspath(
        os.path.join(os.path.dirname(__file__), "..", "..", "..", "..", "cloud_storage", "unified_s3")
    )
)
os.makedirs(UNIFIED_STORAGE_ROOT, exist_ok=True)


def _check_project_workspace_access(db: Session, user: User, project_id: str) -> Project:
    """Validate that the authenticated user (Admin, PE, Engineer, QC, or Client) has access to the project."""
    project = db.get(Project, project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    role_str = _normalize_role(user.role)
    if role_str in {"admin", "product_engineer", "team_lead", "finance"}:
        return project

    if is_client(user):
        if project.created_by == user.id:
            return project
        cust_ids = client_customer_ids(db, user)
        if cust_ids and project.customer_id in cust_ids:
            shared = (
                db.query(ProjectClientShare)
                .filter(
                    ProjectClientShare.project_id == project.id,
                    ProjectClientShare.customer_id.in_(cust_ids),
                )
                .first()
            )
            if shared:
                return project
        raise HTTPException(status_code=403, detail="You do not have access to this project.")

    if project.manager_id == user.id:
        return project

    member = (
        db.query(ProjectMember)
        .filter(
            ProjectMember.project_id == project.id,
            ProjectMember.user_id == user.id,
            ProjectMember.is_active.is_(True),
        )
        .first()
    )
    if member:
        return project

    # Also check if Engineer or QC is directly assigned to a WorkOrder on this project
    assigned_wo = (
        db.query(WorkOrder.id)
        .filter(
            WorkOrder.project_id == project.id,
            (WorkOrder.assigned_engineer_id == user.id)
            | (WorkOrder.engineer_id == user.id)
            | (WorkOrder.assigned_to == user.id)
            | (WorkOrder.qc_id == user.id),
        )
        .first()
    )
    if assigned_wo:
        return project

    visible = visible_projects_query(db, user).filter(Project.id == project_id).first()
    if visible:
        return project

    raise HTTPException(status_code=403, detail="You do not have access to this project.")


def _sanitize_segment(raw: str, fallback: str) -> str:
    val = (raw or "").strip()
    if ".." in val or "/" in val or "\\" in val:
        raise HTTPException(status_code=400, detail="Invalid path segment (path traversal rejected).")
    cleaned = re.sub(r"[^A-Za-z0-9._ -]+", "_", val).strip(" ._")
    cleaned = re.sub(r"\s+", "_", cleaned)
    return cleaned or fallback


def _resolve_client_and_project_slug(db: Session, project: Project) -> tuple[str, str]:
    client_name = "Client"
    if project.customer_id:
        cust = db.get(Customer, project.customer_id)
        if cust and cust.name:
            client_name = cust.name
    elif project.created_by:
        creator = db.get(User, project.created_by)
        if creator and creator.name:
            client_name = creator.name
    c_slug = _sanitize_segment(client_name, "Client")
    p_slug = _sanitize_segment(project.name or project.project_number or "Project", "Project")
    return c_slug, p_slug


def _parse_multipart_upload(
    raw_body: bytes, content_type: str, default_name: str
) -> tuple[str, bytes, Dict[str, str]]:
    """Extract (filename, file_bytes, form_fields) from multipart/form-data or raw body."""
    ct = (content_type or "").lower()
    fields: Dict[str, str] = {}
    file_name = default_name
    file_bytes = raw_body

    if "multipart/form-data" in ct and "boundary=" in ct:
        boundary = ct.split("boundary=", 1)[1].split(";", 1)[0].strip().strip('"')
        delim = f"--{boundary}".encode("latin-1")
        found_file = False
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

            if 'filename="' in header_text:
                extracted_name = header_text.split('filename="', 1)[1].split('"', 1)[0]
                if extracted_name and (".." in extracted_name or "/" in extracted_name or "\\" in extracted_name):
                    raise HTTPException(status_code=400, detail="Path traversal in filename is not allowed.")
                file_name = extracted_name or default_name
                file_bytes = payload
                found_file = True
            elif 'name="' in header_text:
                field_name = header_text.split('name="', 1)[1].split('"', 1)[0]
                fields[field_name] = payload.decode("utf-8", errors="replace").strip()
        if not found_file:
            file_bytes = b""

    if ".." in (file_name or "") or "/" in (file_name or "") or "\\" in (file_name or ""):
        raise HTTPException(status_code=400, detail="Path traversal in filename is not allowed.")

    return file_name, file_bytes, fields


# ---------------------------------------------------------------------------
# PHASE 4: Strict S3 Folder Structure & File Upload / List APIs
# ---------------------------------------------------------------------------
@router.post("/projects/{project_id}/files/upload", status_code=status.HTTP_201_CREATED)
async def upload_project_workspace_file(
    project_id: str,
    request: Request,
    sheet_id: Optional[str] = Query(default=None),
    folder_type: Optional[str] = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Upload a file enforcing strict S3 folder structure:
    - Client: {client_name}-{project_name}/input/{filename}
    - Engineer / PE / Admin: {client_name}-{project_name}/project files/{sheet_id}/{filename}
    """
    project = _check_project_workspace_access(db, current_user, project_id)
    role_str = _normalize_role(current_user.role)

    if role_str in {"qc", "qc_reviewer"}:
        raise HTTPException(
            status_code=403,
            detail="QC users cannot upload or edit engineering files.",
        )

    raw_body = await request.body()
    header_fname = request.headers.get("X-File-Name") or "upload.pdf"
    if ".." in header_fname or "/" in header_fname or "\\" in header_fname:
        raise HTTPException(status_code=400, detail="Invalid filename.")

    raw_fname, file_bytes, form_fields = _parse_multipart_upload(
        raw_body, request.headers.get("content-type", ""), header_fname
    )
    if not file_bytes:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")

    safe_file_name = s3_presign. validate_upload_request(
        file_name=raw_fname,
        mime_type="application/octet-stream",
        size_bytes=len(file_bytes),
    )

    resolved_sheet_id = (
        sheet_id
        or form_fields.get("sheet_id")
        or request.headers.get("X-Sheet-Id")
        or ""
    ).strip()

    client_slug, project_slug = _resolve_client_and_project_slug(db, project)
    root_prefix = f"{client_slug}-{project_slug}"

    if role_str == "client":
        resolved_folder = "input"
        clean_sheet = None
        s3_key = f"{root_prefix}/input/{safe_file_name}"
    else:
        # Engineer, Product Engineer, Team Lead, PM, or Admin
        if role_str == "engineer":
            # Verify Engineer is assigned to the project or at least one work order on the project
            has_assignment = (
                db.query(WorkOrder.id)
                .filter(
                    WorkOrder.project_id == project.id,
                    (WorkOrder.assigned_engineer_id == current_user.id)
                    | (WorkOrder.engineer_id == current_user.id)
                    | (WorkOrder.assigned_to == current_user.id),
                )
                .first()
                is not None
            ) or (
                db.query(ProjectMember.id)
                .filter(
                    ProjectMember.project_id == project.id,
                    ProjectMember.user_id == current_user.id,
                    ProjectMember.is_active.is_(True),
                )
                .first()
                is not None
            )
            if not has_assignment:
                raise HTTPException(
                    status_code=403,
                    detail="Engineer is not assigned to this project.",
                )

        if folder_type == "input" and role_str in {"admin"} and not resolved_sheet_id:
            resolved_folder = "input"
            clean_sheet = None
            s3_key = f"{root_prefix}/input/{safe_file_name}"
        else:
            if not resolved_sheet_id:
                raise HTTPException(
                    status_code=400,
                    detail="sheet_id is required when uploading to project files.",
                )
            clean_sheet = _sanitize_segment(resolved_sheet_id, "")
            if not clean_sheet:
                raise HTTPException(status_code=400, detail="Valid sheet_id is required.")
            resolved_folder = "project_files"
            s3_key = f"{root_prefix}/project files/{clean_sheet}/{safe_file_name}"

    # Persist bytes to local mirror (never overwrites previous revision records)
    doc_id = str(uuid.uuid4())
    local_dir = os.path.join(UNIFIED_STORAGE_ROOT, project.id, doc_id)
    os.makedirs(local_dir, exist_ok=True)
    local_path = os.path.join(local_dir, safe_file_name)
    with open(local_path, "wb") as fh:
        fh.write(file_bytes)

    # Best-effort upload to configured S3 bucket
    try:
        s3_client, s3_bucket = s3_presign._get_s3_client()
        s3_client.put_object(
            Bucket=s3_bucket,
            Key=s3_key,
            Body=file_bytes,
        )
    except Exception:
        pass

    pdoc = ProjectDocument(
        id=doc_id,
        project_id=project.id,
        folder_type=resolved_folder,
        sheet_id=clean_sheet,
        file_name=safe_file_name,
        s3_key=s3_key,
        uploaded_by=current_user.id,
    )
    db.add(pdoc)

    # If this is a shop drawing (project_files/{sheet_id}), also link to any matching WorkOrder by sheet_id
    if resolved_folder == "project_files" and clean_sheet:
        matching_wos = (
            db.query(WorkOrder)
            .filter(
                WorkOrder.project_id == project.id,
                (WorkOrder.sheet_id == clean_sheet) | (WorkOrder.drawing_ref == clean_sheet),
            )
            .all()
        )
        now = datetime.now(timezone.utc)
        for wo in matching_wos:
            wo.drawing_file_name = safe_file_name
            wo.drawing_storage_path = local_path
            wo.drawing_uploaded_at = now
            wo.sheet_id = clean_sheet
            if (wo.status or "").lower() in {"in progress", "in_progress", "assigned", "rejected", "to do", "todo"}:
                wo.status = "Ready for QC"
                wo.stage = "Ready for QC"
            db.add(
                WorkOrderDocument(
                    work_order_id=wo.id,
                    file_name=safe_file_name,
                    s3_key=s3_key,
                    file_size=len(file_bytes),
                    mime_type="application/pdf" if safe_file_name.lower().endswith(".pdf") else "application/octet-stream",
                    uploaded_by=current_user.id,
                    created_at=now,
                )
            )

    record_audit(
        db,
        current_user,
        action="project_document.uploaded",
        entity_type="project_document",
        entity_id=pdoc.id,
        project_id=project.id,
        detail={
            "folder_type": resolved_folder,
            "sheet_id": clean_sheet,
            "file_name": safe_file_name,
            "s3_key": s3_key,
        },
    )
    db.commit()
    db.refresh(pdoc)

    return {
        "id": pdoc.id,
        "project_id": pdoc.project_id,
        "folder_type": pdoc.folder_type,
        "sheet_id": pdoc.sheet_id,
        "file_name": pdoc.file_name,
        "s3_key": pdoc.s3_key,
        "uploaded_by": pdoc.uploaded_by,
        "uploaded_by_name": current_user.name,
        "created_at": pdoc.created_at.isoformat() if pdoc.created_at else None,
        "view_url": f"/api/v1/projects/{project.id}/files/{pdoc.id}/content?disposition=inline",
        "download_url": f"/api/v1/projects/{project.id}/files/{pdoc.id}/content?disposition=attachment",
    }


@router.get("/projects/{project_id}/files")
async def list_project_workspace_files(
    project_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Return project files grouped by folder_type ('input' and 'project_files' grouped by sheet_id).
    Clients ONLY see 'input/'.
    """
    project = _check_project_workspace_access(db, current_user, project_id)
    role_str = _normalize_role(current_user.role)

    rows = (
        db.query(ProjectDocument)
        .filter(ProjectDocument.project_id == project.id)
        .order_by(ProjectDocument.created_at.asc())
        .all()
    )

    user_ids = {r.uploaded_by for r in rows if r.uploaded_by}
    users_map = (
        {u.id: u for u in db.query(User).filter(User.id.in_(list(user_ids))).all()}
        if user_ids
        else {}
    )

    # Also pull any legacy intake Document rows into 'input' if project_documents has none yet
    input_files: List[Dict[str, Any]] = []
    project_files_by_sheet: Dict[str, List[Dict[str, Any]]] = {}

    for r in rows:
        uploader = users_map.get(r.uploaded_by)
        item = {
            "id": r.id,
            "project_id": r.project_id,
            "folder_type": r.folder_type,
            "sheet_id": r.sheet_id,
            "file_name": r.file_name,
            "s3_key": r.s3_key,
            "uploaded_by": r.uploaded_by,
            "uploaded_by_name": uploader.name if uploader else "Team Member",
            "created_at": r.created_at.isoformat() if r.created_at else None,
            "view_url": f"/api/v1/projects/{project.id}/files/{r.id}/content?disposition=inline",
            "download_url": f"/api/v1/projects/{project.id}/files/{r.id}/content?disposition=attachment",
        }
        if r.folder_type == "input":
            input_files.append(item)
        elif r.folder_type == "project_files" and role_str != "client":
            sheet_key = r.sheet_id or "A-101"
            project_files_by_sheet.setdefault(sheet_key, []).append(item)

    # Enrich each sheet's revision list with revision numbers and is_latest indicator
    for sheet_key, sheet_items in project_files_by_sheet.items():
        total_revs = len(sheet_items)
        for idx, entry in enumerate(sheet_items):
            rev_num = idx + 1
            entry["revision_number"] = rev_num
            entry["revision_label"] = f"Revision {rev_num:02d}"
            entry["is_latest"] = rev_num == total_revs

    # Fallback: include client intake Document records in input_files if not already mirrored
    if not input_files:
        client_slug, project_slug = _resolve_client_and_project_slug(db, project)
        legacy_docs = (
            db.query(Document)
            .filter(
                Document.project_id == project.id,
                Document.category != "SHOP_DRAWING",
            )
            .order_by(Document.created_at.asc())
            .all()
        )
        for d in legacy_docs:
            input_files.append(
                {
                    "id": d.id,
                    "project_id": d.project_id,
                    "folder_type": "input",
                    "sheet_id": None,
                    "file_name": d.file_name,
                    "s3_key": f"{client_slug}-{project_slug}/input/{d.file_name}",
                    "uploaded_by": d.created_by,
                    "uploaded_by_name": "Client",
                    "created_at": d.created_at.isoformat() if d.created_at else None,
                    "view_url": f"/api/v1/documents/{d.id}/download-url?disposition=inline",
                    "download_url": f"/api/v1/documents/{d.id}/download-url?disposition=attachment",
                }
            )

    if role_str == "client":
        return {
            "input": input_files,
        }

    return {
        "input": input_files,
        "project_files": project_files_by_sheet,
    }


@router.get("/projects/{project_id}/files/{doc_id}/content")
async def get_project_workspace_file_content(
    project_id: str,
    doc_id: str,
    disposition: str = Query(default="inline"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    project = _check_project_workspace_access(db, current_user, project_id)
    pdoc = (
        db.query(ProjectDocument)
        .filter(
            ProjectDocument.id == doc_id,
            ProjectDocument.project_id == project.id,
        )
        .first()
    )
    if not pdoc:
        raise HTTPException(status_code=404, detail="File not found.")

    if is_client(current_user) and pdoc.folder_type != "input":
        raise HTTPException(status_code=403, detail="Clients cannot access internal engineering files.")

    local_path = os.path.join(UNIFIED_STORAGE_ROOT, project.id, pdoc.id, pdoc.file_name)
    mime = "application/pdf" if pdoc.file_name.lower().endswith(".pdf") else "application/octet-stream"
    if os.path.isfile(local_path):
        return FileResponse(
            path=local_path,
            media_type=mime,
            filename=pdoc.file_name if disposition == "attachment" else None,
            headers={"Content-Disposition": f'{disposition}; filename="{pdoc.file_name}"'},
        )

    try:
        url, _ = s3_presign.create_presigned_download_url(
            object_key=pdoc.s3_key,
            file_name=pdoc.file_name,
            mime_type=mime,
            disposition=disposition,
        )
        return RedirectResponse(url=url)
    except Exception:
        raise HTTPException(status_code=404, detail="File content not available on storage.")


class MoveProjectFilePayload(BaseModel):
    target_folder_type: str  # 'input' | 'project_files'
    target_sheet_id: Optional[str] = None
    folder_id: Optional[str] = None


@router.patch("/projects/{project_id}/files/{doc_id}/move")
async def move_project_workspace_file(
    project_id: str,
    doc_id: str,
    payload: MoveProjectFilePayload,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Phase 4.5: Drag-and-drop move a document between folders (e.g. input/ -> project_files/A101/)."""
    from app.models.operations import ProjectFolder

    project = _check_project_workspace_access(db, current_user, project_id)
    role_str = _normalize_role(current_user.role)
    if role_str in {"client", "qc", "qc_reviewer"}:
        raise HTTPException(status_code=403, detail="You do not have permission to move project files.")

    pdoc = (
        db.query(ProjectDocument)
        .filter(ProjectDocument.id == doc_id, ProjectDocument.project_id == project.id)
        .first()
    )
    if not pdoc:
        raise HTTPException(status_code=404, detail="File not found.")

    client_slug, project_slug = _resolve_client_and_project_slug(db, project)
    root_prefix = f"{client_slug}-{project_slug}"
    old_key = pdoc.s3_key

    target_folder_type = (payload.target_folder_type or "").strip().lower()
    if payload.folder_id:
        folder = (
            db.query(ProjectFolder)
            .filter(
                ProjectFolder.id == payload.folder_id,
                ProjectFolder.project_id == project.id,
                ProjectFolder.is_deleted.is_(False),
            )
            .first()
        )
        if not folder:
            raise HTTPException(status_code=404, detail="Target folder not found.")
        pdoc.folder_type = "input" if folder.name == "01_CLIENT_INPUT" else "project_files"
        pdoc.sheet_id = None if pdoc.folder_type == "input" else folder.name
        pdoc.s3_key = f"{folder.s3_prefix.rstrip('/')}/{pdoc.file_name}"
    elif target_folder_type == "input":
        pdoc.folder_type = "input"
        pdoc.sheet_id = None
        pdoc.s3_key = f"{root_prefix}/input/{pdoc.file_name}"
    elif target_folder_type == "project_files":
        clean_sheet = _sanitize_segment(payload.target_sheet_id or "A-101", "A-101")
        pdoc.folder_type = "project_files"
        pdoc.sheet_id = clean_sheet
        pdoc.s3_key = f"{root_prefix}/project files/{clean_sheet}/{pdoc.file_name}"
    else:
        raise HTTPException(status_code=400, detail="target_folder_type must be 'input' or 'project_files'.")

    record_audit(
        db,
        current_user,
        action="project_document.moved",
        entity_type="project_document",
        entity_id=pdoc.id,
        project_id=project.id,
        detail={
            "old_s3_key": old_key,
            "new_s3_key": pdoc.s3_key,
            "folder_type": pdoc.folder_type,
            "sheet_id": pdoc.sheet_id,
            "folder_id": payload.folder_id,
        },
    )
    db.commit()
    db.refresh(pdoc)
    return {
        "id": pdoc.id,
        "project_id": pdoc.project_id,
        "folder_type": pdoc.folder_type,
        "sheet_id": pdoc.sheet_id,
        "file_name": pdoc.file_name,
        "s3_key": pdoc.s3_key,
        "view_url": f"/api/v1/projects/{project.id}/files/{pdoc.id}/content?disposition=inline",
        "download_url": f"/api/v1/projects/{project.id}/files/{pdoc.id}/content?disposition=attachment",
    }


# ---------------------------------------------------------------------------
# PHASE 5: Work Order Timer Start / Stop (/work-orders/{id}/timer/start & /stop)
# ---------------------------------------------------------------------------
def _can_user_run_wo_timer(user: User, wo: WorkOrder) -> bool:
    role_str = _normalize_role(user.role)
    if role_str in WO_MANAGER_ROLES:
        return True
    if role_str != "engineer":
        return False
    return (
        wo.assigned_engineer_id == user.id
        or wo.engineer_id == user.id
        or wo.assigned_to == user.id
    )


class WorkOrderTimerStartPayload(BaseModel):
    breakdown_id: Optional[str] = None
    notes: Optional[str] = None


@router.post("/work-orders/{work_order_id}/timer/start")
async def start_work_order_timer_by_id(
    work_order_id: str,
    payload: Optional[WorkOrderTimerStartPayload] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    from app.models.operations import WorkOrderBreakdown

    wo = db.get(WorkOrder, work_order_id)
    if not wo:
        raise HTTPException(status_code=404, detail="Work order not found.")

    if not _can_user_run_wo_timer(current_user, wo):
        raise HTTPException(
            status_code=403,
            detail="You are not authorized to start a timer on this work order.",
        )

    # Prevent multiple active timers for the same user or duplicate active timer on the same work order
    active_for_user = (
        db.query(TimeLog)
        .filter(
            TimeLog.user_id == current_user.id,
            (TimeLog.is_running.is_(True)) | (TimeLog.start_time.isnot(None) & TimeLog.end_time.is_(None)),
        )
        .first()
    )
    if active_for_user:
        raise HTTPException(
            status_code=400,
            detail="You already have an active timer running. Stop the current timer before starting a new one.",
        )

    breakdown_id = payload.breakdown_id if payload else None
    bd_obj = None
    if breakdown_id:
        bd_obj = (
            db.query(WorkOrderBreakdown)
            .filter(
                WorkOrderBreakdown.id == breakdown_id,
                WorkOrderBreakdown.work_order_id == wo.id,
            )
            .first()
        )
        if not bd_obj:
            raise HTTPException(status_code=404, detail="WBS breakdown task not found for this work order.")
        bd_obj.status = "In Progress"

    now = datetime.now(timezone.utc)
    if (wo.status or "").lower() in {"pending", "draft", "assigned", "to do", "todo"}:
        wo.status = "In Progress"
        wo.stage = "In Progress"

    log = TimeLog(
        project_id=wo.project_id,
        work_order_id=wo.id,
        breakdown_id=bd_obj.id if bd_obj else None,
        user_id=current_user.id,
        hours=0.0,
        work_date=now.date(),
        start_time=now,
        end_time=None,
        duration_minutes=None,
        started_at=now,
        ended_at=None,
        is_running=True,
        notes=(payload.notes if (payload and payload.notes) else None)
        or (f"WBS step: {bd_obj.task_name}" if bd_obj else f"Work order timer on {wo.code or wo.wo_number}"),
    )
    db.add(log)
    db.commit()
    db.refresh(log)

    return {
        "id": log.id,
        "work_order_id": log.work_order_id,
        "breakdown_id": log.breakdown_id,
        "user_id": log.user_id,
        "start_time": log.start_time.isoformat() if log.start_time else now.isoformat(),
        "end_time": None,
        "duration_minutes": None,
        "is_running": True,
    }


@router.post("/work-orders/{work_order_id}/timer/stop")
async def stop_work_order_timer_by_id(
    work_order_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    from app.models.operations import WorkOrderBreakdown

    wo = db.get(WorkOrder, work_order_id)
    if not wo:
        raise HTTPException(status_code=404, detail="Work order not found.")

    active_log = (
        db.query(TimeLog)
        .filter(
            TimeLog.work_order_id == wo.id,
            TimeLog.user_id == current_user.id,
            (TimeLog.is_running.is_(True)) | (TimeLog.start_time.isnot(None) & TimeLog.end_time.is_(None)),
        )
        .order_by(TimeLog.created_at.desc())
        .first()
    )
    if not active_log:
        raise HTTPException(
            status_code=400,
            detail="No active timer found for this work order.",
        )

    now = datetime.now(timezone.utc)
    started = active_log.start_time or active_log.started_at or now
    if started.tzinfo is None:
        started = started.replace(tzinfo=timezone.utc)

    elapsed_seconds = max((now - started).total_seconds(), 0.6)
    duration_minutes = round(elapsed_seconds / 60.0, 4)
    hours_this_session = round(duration_minutes / 60.0, 4)

    active_log.end_time = now
    active_log.ended_at = now
    active_log.duration_minutes = round(duration_minutes, 2)
    active_log.hours = max(round(hours_this_session, 2), 0.01)
    active_log.is_running = False
    db.flush()

    if active_log.breakdown_id:
        bd = db.get(WorkOrderBreakdown, active_log.breakdown_id)
        if bd:
            bd_logs = (
                db.query(TimeLog)
                .filter(
                    TimeLog.breakdown_id == bd.id,
                    TimeLog.is_running.is_(False),
                )
                .all()
            )
            bd_mins = sum(
                float(l.duration_minutes if l.duration_minutes is not None else (float(l.hours or 0.0) * 60.0))
                for l in bd_logs
            )
            bd.actual_hours = max(round(bd_mins / 60.0, 2), 0.01)

    all_completed_logs = (
        db.query(TimeLog)
        .filter(
            TimeLog.work_order_id == wo.id,
            TimeLog.is_running.is_(False),
        )
        .all()
    )
    total_minutes = sum(
        float(l.duration_minutes if l.duration_minutes is not None else (float(l.hours or 0.0) * 60.0))
        for l in all_completed_logs
    )
    wo.actual_hours = max(round(total_minutes / 60.0, 2), 0.01)
    wo.eng_actual_hours = wo.actual_hours

    db.commit()
    db.refresh(active_log)
    db.refresh(wo)

    return {
        "id": active_log.id,
        "work_order_id": wo.id,
        "breakdown_id": active_log.breakdown_id,
        "start_time": started.isoformat(),
        "end_time": now.isoformat(),
        "duration_minutes": active_log.duration_minutes,
        "actual_hours": float(wo.actual_hours),
        "is_running": False,
    }


# ---------------------------------------------------------------------------
# PHASE 7: Universal Project Notes API (Read / Write for ALL project roles)
# ---------------------------------------------------------------------------
class ProjectNoteUpsertPayload(BaseModel):
    content: str


@router.get("/projects/{project_id}/notes")
async def get_project_notes(
    project_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    project = _check_project_workspace_access(db, current_user, project_id)
    note = db.query(ProjectNote).filter(ProjectNote.project_id == project.id).first()
    if not note:
        return {
            "project_id": project.id,
            "content": "",
            "updated_by": None,
            "updated_by_name": None,
            "updated_at": None,
        }
    updater = db.get(User, note.updated_by) if note.updated_by else None
    return {
        "id": note.id,
        "project_id": project.id,
        "content": note.content or "",
        "updated_by": note.updated_by,
        "updated_by_name": updater.name if updater else None,
        "updated_at": note.updated_at.isoformat() if note.updated_at else None,
    }


@router.post("/projects/{project_id}/notes")
async def upsert_project_notes(
    project_id: str,
    payload: ProjectNoteUpsertPayload,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    project = _check_project_workspace_access(db, current_user, project_id)
    now = datetime.now(timezone.utc)
    note = db.query(ProjectNote).filter(ProjectNote.project_id == project.id).first()
    if not note:
        note = ProjectNote(
            project_id=project.id,
            content=payload.content or "",
            updated_by=current_user.id,
            updated_at=now,
        )
        db.add(note)
    else:
        note.content = payload.content or ""
        note.updated_by = current_user.id
        note.updated_at = now

    record_audit(
        db,
        current_user,
        action="project_notes.updated",
        entity_type="project_note",
        entity_id=project.id,
        project_id=project.id,
        detail={"updated_by": current_user.id, "length": len(payload.content or "")},
    )
    db.commit()
    db.refresh(note)

    return {
        "id": note.id,
        "project_id": project.id,
        "content": note.content,
        "updated_by": note.updated_by,
        "updated_by_name": current_user.name,
        "updated_at": note.updated_at.isoformat() if note.updated_at else now.isoformat(),
    }


# ---------------------------------------------------------------------------
# Phase 4.5: Sticky Notes Board API (JSON-backed inside ProjectNote)
# ---------------------------------------------------------------------------
import json as _json


class StickyNoteCreatePayload(BaseModel):
    content: str
    color: str = "yellow"  # 'yellow' | 'pink' | 'blue'


def _load_sticky_notes_list(note: Optional[ProjectNote], db: Session) -> List[Dict[str, Any]]:
    if not note or not (note.content or "").strip():
        return []
    raw = note.content.strip()
    try:
        parsed = _json.loads(raw)
        if isinstance(parsed, dict) and isinstance(parsed.get("sticky_notes"), list):
            return parsed["sticky_notes"]
    except Exception:
        pass
    # Legacy plain-text ProjectNote -> surface as first sticky note
    author = db.get(User, note.updated_by) if note.updated_by else None
    return [
        {
            "id": note.id,
            "content": raw,
            "color": "yellow",
            "author_id": note.updated_by,
            "author_name": author.name if author else "Team Member",
            "created_at": note.updated_at.isoformat() if note.updated_at else datetime.now(timezone.utc).isoformat(),
        }
    ]


@router.get("/projects/{project_id}/sticky-notes")
async def list_project_sticky_notes(
    project_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    project = _check_project_workspace_access(db, current_user, project_id)
    note = db.query(ProjectNote).filter(ProjectNote.project_id == project.id).first()
    return {"project_id": project.id, "notes": _load_sticky_notes_list(note, db)}


@router.post("/projects/{project_id}/sticky-notes", status_code=status.HTTP_201_CREATED)
async def create_project_sticky_note(
    project_id: str,
    payload: StickyNoteCreatePayload,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    project = _check_project_workspace_access(db, current_user, project_id)
    text = (payload.content or "").strip()
    if not text:
        raise HTTPException(status_code=422, detail="Note content cannot be empty.")

    color = (payload.color or "yellow").strip().lower()
    if color not in {"yellow", "pink", "blue"}:
        color = "yellow"

    now = datetime.now(timezone.utc)
    note = db.query(ProjectNote).filter(ProjectNote.project_id == project.id).first()
    items = _load_sticky_notes_list(note, db)
    new_item = {
        "id": str(uuid.uuid4()),
        "content": text,
        "color": color,
        "author_id": current_user.id,
        "author_name": current_user.name or current_user.email,
        "created_at": now.isoformat(),
    }
    items.insert(0, new_item)
    serialized = _json.dumps({"sticky_notes": items})

    if not note:
        note = ProjectNote(
            project_id=project.id,
            content=serialized,
            updated_by=current_user.id,
            updated_at=now,
        )
        db.add(note)
    else:
        note.content = serialized
        note.updated_by = current_user.id
        note.updated_at = now

    db.commit()
    return new_item


@router.delete("/projects/{project_id}/sticky-notes/{sticky_id}")
async def delete_project_sticky_note(
    project_id: str,
    sticky_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    project = _check_project_workspace_access(db, current_user, project_id)
    note = db.query(ProjectNote).filter(ProjectNote.project_id == project.id).first()
    items = _load_sticky_notes_list(note, db)
    target = next((n for n in items if n.get("id") == sticky_id), None)
    if not target:
        raise HTTPException(status_code=404, detail="Sticky note not found.")

    role_str = _normalize_role(current_user.role)
    if target.get("author_id") != current_user.id and role_str != "admin":
        raise HTTPException(status_code=403, detail="Only the note author or an Admin can delete this sticky note.")

    remaining = [n for n in items if n.get("id") != sticky_id]
    if note:
        note.content = _json.dumps({"sticky_notes": remaining})
        note.updated_by = current_user.id
        note.updated_at = datetime.now(timezone.utc)
        db.commit()
    return {"status": "deleted", "id": sticky_id}


# ---------------------------------------------------------------------------
# Client Submittal Flow: Admin / Product Engineer / Team Lead verifies all
# processes & submits final diagram(s) to the Client Portal
# ---------------------------------------------------------------------------
class SubmitToClientPayload(BaseModel):
    diagram_doc_ids: Optional[List[str]] = None
    notes: Optional[str] = ""
    force: bool = False


@router.post("/projects/{project_id}/submit-to-client")
async def submit_project_diagram_to_client(
    project_id: str,
    payload: Optional[SubmitToClientPayload] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Allow Admin, Product Engineer, or Team Lead to verify that all project processes
    (Work Orders, QC, Shop Drawings) are complete and submit the final diagram(s) to the Client.
    Published diagrams automatically appear in the Client Portal's 'Returned by Product Engineering' section.
    """
    from app.models.notification import Notification
    from app.models.project_review import ProjectReview

    project = _check_project_workspace_access(db, current_user, project_id)
    role_str = _normalize_role(current_user.role)
    if role_str not in {"admin", "product_engineer", "team_lead", "pm", "project_manager"}:
        raise HTTPException(
            status_code=403,
            detail="Only Admin, Product Engineer, or Team Lead can submit completed diagrams to the client.",
        )

    req = payload or SubmitToClientPayload()
    wos = db.query(WorkOrder).filter(WorkOrder.project_id == project.id).all()
    total_wos = len(wos)
    approved_wos = len(
        [
            w
            for w in wos
            if (w.qc_status or "").lower() == "approved"
            or (w.status or "").lower() in {"approved", "qc approved", "done", "completed"}
        ]
    )
    if total_wos > 0 and approved_wos < total_wos and not req.force:
        raise HTTPException(
            status_code=400,
            detail=(
                f"{total_wos - approved_wos} of {total_wos} work order(s) are not QC Approved yet. "
                "Complete QC approval or enable override to submit to client."
            ),
        )

    # Collect engineering diagrams in project_files/ to return to the client
    q_docs = db.query(ProjectDocument).filter(
        ProjectDocument.project_id == project.id,
        ProjectDocument.folder_type == "project_files",
    )
    if req.diagram_doc_ids:
        q_docs = q_docs.filter(ProjectDocument.id.in_(req.diagram_doc_ids))
    diagrams = q_docs.order_by(ProjectDocument.created_at.desc()).all()

    now = datetime.now(timezone.utc)
    published_names: List[str] = []
    for d in diagrams:
        published_names.append(d.file_name)
        existing = (
            db.query(Document)
            .filter(
                Document.project_id == project.id,
                Document.file_name == d.file_name,
                Document.category == (d.sheet_id or "Final Submittal Diagram"),
            )
            .first()
        )
        if not existing:
            doc_row = Document(
                project_id=project.id,
                category=(d.sheet_id or "Final Submittal Diagram")[:120],
                title=d.file_name,
                file_name=d.file_name,
                current_version=1,
                is_client_visible=True,
                created_by=current_user.id,
            )
            db.add(doc_row)
            db.flush()
            db.add(
                DocumentVersion(
                    document_id=doc_row.id,
                    version_number=1,
                    object_key=d.s3_key,
                    bucket="quade-dev-files",
                    mime_type="application/pdf" if d.file_name.lower().endswith(".pdf") else "application/octet-stream",
                    size_bytes=1024,
                    upload_status=UploadStatus.UPLOADED,
                    uploaded_by=current_user.id,
                    completed_at=now,
                )
            )
        else:
            existing.is_client_visible = True

    project.review_status = "approved"
    project.workflow_state = "client_review"
    project.reviewed_by = current_user.id
    project.reviewed_at = now

    summary_note = (req.notes or "").strip() or (
        f"Submitted {len(published_names)} final diagram(s) to client for verification "
        f"({approved_wos}/{total_wos} work orders QC approved)."
    )
    db.add(
        ProjectReview(
            project_id=project.id,
            reviewer_id=current_user.id,
            action="submitted_to_client",
            notes=summary_note,
        )
    )
    if project.created_by:
        db.add(
            Notification(
                user_id=project.created_by,
                type="project_submitted_to_client",
                title=f"Final Diagrams Submitted: {project.name}",
                message=summary_note,
                entity_type="project",
                entity_id=project.id,
                action_url=f"/dashboard/client?project={project.id}",
            )
        )

    record_audit(
        db,
        current_user,
        action="project.submitted_to_client",
        entity_type="project",
        entity_id=project.id,
        project_id=project.id,
        detail={
            "published_diagrams": published_names,
            "approved_work_orders": approved_wos,
            "total_work_orders": total_wos,
            "notes": summary_note,
        },
    )
    db.commit()

    return {
        "success": True,
        "project_id": project.id,
        "workflow_state": project.workflow_state,
        "approved_work_orders": approved_wos,
        "total_work_orders": total_wos,
        "published_count": len(published_names),
        "published_diagrams": published_names,
        "message": summary_note,
    }
