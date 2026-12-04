import os
import re
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import FileResponse, RedirectResponse
from pydantic import BaseModel
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.api.v1.endpoints.admin_work_orders import (
    WO_MANAGER_ROLES,
    _extract_uploaded_bytes,
    _load_users_map,
    serialize_work_order,
)
from app.api.v1.endpoints.auth import get_current_user
from app.api.v1.endpoints.tasks import serialize_task
from app.core.database import get_db
from app.core.permissions import record_audit
from app.dependencies.auth import _normalize_role
from app.models.document import Document, DocumentVersion, UploadStatus
from app.models.operations import Drawing, DrawingRevision, TimeLog, WorkOrder, WorkOrderDocument
from app.models.project import Project
from app.models.task import Task
from app.models.user import User
from app.services import s3_presign
from app.services.notifications import create_notification

router = APIRouter()

import tempfile as _tempfile
ALLOWED_DRAWING_EXTENSIONS = {".pdf", ".dwg", ".dxf", ".png", ".jpg", ".jpeg"}
LOCAL_DRAWING_DIR = (
    os.path.join(_tempfile.gettempdir(), "cloud_storage", "drawings")
    if os.getenv("VERCEL")
    else os.path.abspath(
        os.path.join(os.path.dirname(__file__), "..", "..", "..", "..", "cloud_storage", "drawings")
    )
)


class WorkOrderStatusPayload(BaseModel):
    status: str
    notes: Optional[str] = None


class TimerStartPayload(BaseModel):
    work_order_id: str
    notes: Optional[str] = None


class TimerStopPayload(BaseModel):
    notes: Optional[str] = None


def _normalize_kanban_bucket(raw_status: Optional[str]) -> str:
    s = (raw_status or "To Do").strip().lower()
    if s in {"in progress", "in_progress", "engineering"}:
        return "In Progress"
    if s in {"ready for qc", "ready_for_qc", "qc_review", "qc"}:
        return "Ready for QC"
    if s in {"rejected", "qc_rejected"}:
        return "Rejected"
    if s in {"qc approved", "qc_approved", "done", "completed", "approved"}:
        return "QC Approved"
    return "To Do"


def _can_engineer_access_wo(user: User, wo: WorkOrder) -> bool:
    role_str = _normalize_role(user.role)
    if role_str in WO_MANAGER_ROLES:
        return True
    return wo.engineer_id == user.id or wo.assigned_to == user.id


@router.get("/engineer/my-tasks")
async def get_engineer_my_tasks(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    role_str = _normalize_role(current_user.role)
    if role_str == "client":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Engineer task dashboard is restricted to internal team members.",
        )

    tasks = (
        db.query(Task)
        .filter(Task.assigned_user_id == current_user.id)
        .order_by(Task.due_date.asc().nullslast(), Task.created_at.desc())
        .all()
    )

    project_ids = {t.project_id for t in tasks if t.project_id}
    wo_ids = {t.work_order_id for t in tasks if t.work_order_id}

    projects_map = (
        {p.id: p for p in db.query(Project).filter(Project.id.in_(project_ids)).all()}
        if project_ids
        else {}
    )
    wos_map = (
        {w.id: w for w in db.query(WorkOrder).filter(WorkOrder.id.in_(wo_ids)).all()}
        if wo_ids
        else {}
    )

    grouped: Dict[str, List[Dict[str, Any]]] = {
        "Todo": [],
        "In Progress": [],
        "Done": [],
    }
    flat_list: List[Dict[str, Any]] = []

    for t in tasks:
        proj = projects_map.get(t.project_id)
        wo = wos_map.get(t.work_order_id)
        item = serialize_task(t, current_user, proj, wo)
        flat_list.append(item)

        status_key = (t.status or "Todo").strip()
        if status_key in grouped:
            grouped[status_key].append(item)
        elif status_key.lower() in {"in_progress", "in progress"}:
            grouped["In Progress"].append(item)
        elif status_key.lower() in {"done", "completed"}:
            grouped["Done"].append(item)
        else:
            grouped["Todo"].append(item)

    return {
        "Todo": grouped["Todo"],
        "In Progress": grouped["In Progress"],
        "Done": grouped["Done"],
        "tasks": flat_list,
        "total": len(flat_list),
    }


@router.get("/engineer/my-work-orders")
async def get_engineer_my_work_orders(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Return Work Orders assigned to the current Engineer (or all for Admin/PE/TL), grouped by Kanban column."""
    role_str = _normalize_role(current_user.role)
    if role_str not in {"engineer", "admin", "product_engineer", "team_lead", "pm", "project_manager"}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Engineer workspace is restricted to Engineers, Product Engineers, and Admins.",
        )

    query = db.query(WorkOrder)
    if role_str == "engineer":
        query = query.filter(
            or_(
                WorkOrder.engineer_id == current_user.id,
                WorkOrder.assigned_to == current_user.id,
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

    grouped: Dict[str, List[Dict[str, Any]]] = {
        "To Do": [],
        "In Progress": [],
        "Ready for QC": [],
        "Rejected": [],
        "QC Approved": [],
    }
    flat_items: List[Dict[str, Any]] = []

    for wo in rows:
        item = serialize_work_order(wo, [], users_map, projects_map.get(wo.project_id))
        bucket = _normalize_kanban_bucket(wo.status)
        item["kanban_column"] = bucket
        grouped.setdefault(bucket, []).append(item)
        flat_items.append(item)

    return {
        "To Do": grouped["To Do"],
        "In Progress": grouped["In Progress"],
        "Ready for QC": grouped["Ready for QC"],
        "Rejected": grouped["Rejected"],
        "QC Approved": grouped["QC Approved"],
        "items": flat_items,
        "total": len(flat_items),
    }


@router.get("/engineer/work-orders")
async def get_engineer_active_work_orders(
    include_all: bool = False,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Phase 5: Returns Work Orders assigned to `current_user` that are `In Progress` or `Rejected`
    (or all assigned Work Orders when `include_all=true`).
    """
    role_str = _normalize_role(current_user.role)
    if role_str == "client":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Engineer work orders are restricted to internal team members.",
        )

    query = db.query(WorkOrder)
    if role_str == "engineer":
        query = query.filter(
            or_(
                WorkOrder.engineer_id == current_user.id,
                WorkOrder.assigned_engineer_id == current_user.id,
                WorkOrder.assigned_to == current_user.id,
            )
        )

    rows = query.order_by(WorkOrder.updated_at.desc()).all()
    if not include_all:
        filtered = []
        for wo in rows:
            st = (wo.status or "").strip().lower()
            qc_st = (wo.qc_status or "").strip().lower()
            if st in {"in progress", "in_progress", "rejected", "qc_rejected"} or qc_st in {"rejected", "qc_rejected"}:
                filtered.append(wo)
        rows = filtered

    proj_ids = {w.project_id for w in rows if w.project_id}
    projects_map = (
        {p.id: p for p in db.query(Project).filter(Project.id.in_(list(proj_ids))).all()}
        if proj_ids
        else {}
    )
    users_map = _load_users_map(db, rows)
    items = [serialize_work_order(wo, [], users_map, projects_map.get(wo.project_id)) for wo in rows]
    return {"items": items, "total": len(items)}


@router.get("/work-orders/{work_order_id}/details")
async def get_work_order_full_details(
    work_order_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Phase 5: Returns full Work Order Info, WBS Breakdowns (auto-seeded if empty),
    Required Sheets, Uploaded Files (WorkOrderDocument + ProjectDocument), Time Logs,
    Active Timer, and 7-Item Internal QC summary.
    """
    from app.api.v1.endpoints.internal_qc import _load_or_build_internal_qc, ENGINEER_INTERNAL_QC_ITEMS
    from app.models.operations import ProjectDocument, WorkOrderBreakdown

    wo = db.get(WorkOrder, work_order_id)
    if not wo:
        raise HTTPException(status_code=404, detail="Work order not found.")
    if _normalize_role(current_user.role) == "client":
        raise HTTPException(status_code=403, detail="Clients cannot access internal work order details.")

    # Ensure WBS micro-tasks exist for Tab 2: Engineering Steps (WBS)
    breakdowns = (
        db.query(WorkOrderBreakdown)
        .filter(WorkOrderBreakdown.work_order_id == wo.id)
        .order_by(WorkOrderBreakdown.sequence_order.asc())
        .all()
    )
    if not breakdowns:
        base_est = float(wo.eng_estimated_hours or wo.estimated_hours or wo.estimated_engineer_hours or 6.0)
        defaults = [
            ("Study & Architectural Review", "engineering", round(base_est * 0.2, 2), 1),
            ("3D Millwork Modeling", "engineering", round(base_est * 0.4, 2), 2),
            ("2D Elevation & Shop Drawings", "engineering", round(base_est * 0.4, 2), 3),
        ]
        for task_name, cat, hrs, seq in defaults:
            bd = WorkOrderBreakdown(
                work_order_id=wo.id,
                task_name=task_name,
                category=cat,
                estimated_hours=max(hrs, 0.5),
                actual_hours=0.0,
                status="Pending",
                assigned_engineer_id=wo.engineer_id or wo.assigned_engineer_id,
                sequence_order=seq,
            )
            db.add(bd)
        db.commit()
        breakdowns = (
            db.query(WorkOrderBreakdown)
            .filter(WorkOrderBreakdown.work_order_id == wo.id)
            .order_by(WorkOrderBreakdown.sequence_order.asc())
            .all()
        )

    # Uploaded files (both WorkOrderDocument and ProjectDocument under project_files/{sheet_id}/)
    wo_docs = (
        db.query(WorkOrderDocument)
        .filter(WorkOrderDocument.work_order_id == wo.id)
        .order_by(WorkOrderDocument.created_at.desc())
        .all()
    )
    sheet_ref = (wo.sheet_id or wo.arch_plan_ref or "A-101").strip()
    proj_docs = (
        db.query(ProjectDocument)
        .filter(
            ProjectDocument.project_id == wo.project_id,
            ProjectDocument.folder_type == "project_files",
        )
        .order_by(ProjectDocument.created_at.desc())
        .all()
    )
    matching_proj_docs = [
        pd for pd in proj_docs
        if (pd.sheet_id or "").strip().lower() == sheet_ref.lower() or not pd.sheet_id
    ]

    uploaded_files: List[Dict[str, Any]] = []
    seen_keys = set()
    for pd in matching_proj_docs:
        if pd.s3_key:
            seen_keys.add(pd.s3_key)
        uploaded_files.append(
            {
                "id": pd.id,
                "source": "project_document",
                "file_name": pd.file_name,
                "sheet_id": pd.sheet_id or sheet_ref,
                "s3_key": pd.s3_key,
                "mime_type": "application/pdf" if (pd.file_name or "").lower().endswith(".pdf") else "application/octet-stream",
                "version_label": "Shop Drawing",
                "view_url": f"/api/v1/projects/{wo.project_id}/files/{pd.id}/content?disposition=inline",
                "download_url": f"/api/v1/projects/{wo.project_id}/files/{pd.id}/content?disposition=attachment",
                "created_at": pd.created_at.isoformat() if pd.created_at else None,
            }
        )
    for wd in wo_docs:
        if wd.s3_key and wd.s3_key in seen_keys:
            continue
        if wd.s3_key:
            seen_keys.add(wd.s3_key)
        uploaded_files.append(
            {
                "id": wd.id,
                "source": "work_order_document",
                "file_name": wd.file_name,
                "sheet_id": sheet_ref,
                "s3_key": wd.s3_key,
                "mime_type": wd.mime_type or "application/pdf",
                "version_label": wd.version_label or "Rev 01",
                "view_url": f"/api/v1/work-orders/{wo.id}/drawing-file?doc_id={wd.id}&disposition=inline",
                "download_url": f"/api/v1/work-orders/{wo.id}/drawing-file?doc_id={wd.id}&disposition=attachment",
                "created_at": wd.created_at.isoformat() if wd.created_at else None,
            }
        )

    # Required sheets list (Tab 3: Sheets)
    is_approved = (wo.qc_status or "").lower() in {"approved", "qc approved"} or (wo.status or "").lower() in {"approved", "qc approved"}
    required_sheet_ids = [sheet_ref]
    if wo.arch_elevation_ref and wo.arch_elevation_ref.strip() and wo.arch_elevation_ref.strip() not in required_sheet_ids:
        required_sheet_ids.append(wo.arch_elevation_ref.strip())

    sheets = []
    for sid in required_sheet_ids:
        sid_files = [f for f in uploaded_files if (f.get("sheet_id") or "").lower() == sid.lower()]
        sheet_status = "Approved" if (is_approved and sid_files) else ("Uploaded" if sid_files else "Pending Upload")
        sheets.append(
            {
                "sheet_id": sid,
                "title": f"{wo.room_name or wo.scope or 'Millwork'} — Sheet {sid}",
                "status": sheet_status,
                "file_count": len(sid_files),
                "latest_file": sid_files[0] if sid_files else None,
            }
        )

    # Time logs & active timer
    time_logs = (
        db.query(TimeLog)
        .filter(TimeLog.work_order_id == wo.id)
        .order_by(TimeLog.created_at.desc())
        .limit(50)
        .all()
    )
    now = datetime.now(timezone.utc)
    active_timer = None
    serialized_logs = []
    for lg in time_logs:
        started = lg.start_time or lg.started_at
        if started and started.tzinfo is None:
            started = started.replace(tzinfo=timezone.utc)
        running = bool(lg.is_running or (started and not (lg.end_time or lg.ended_at)))
        elapsed_sec = int(max((now - started).total_seconds(), 0)) if (running and started) else 0
        entry = {
            "id": lg.id,
            "work_order_id": lg.work_order_id,
            "breakdown_id": lg.breakdown_id,
            "user_id": lg.user_id,
            "start_time": started.isoformat() if started else None,
            "end_time": (lg.end_time or lg.ended_at).isoformat() if (lg.end_time or lg.ended_at) else None,
            "duration_minutes": lg.duration_minutes,
            "hours": float(lg.hours or 0.0),
            "is_running": running,
            "elapsed_seconds": elapsed_sec,
            "notes": lg.notes or "",
        }
        serialized_logs.append(entry)
        if running and lg.user_id == current_user.id and active_timer is None:
            active_timer = entry

    # Internal QC 7-item summary
    iqc_items = _load_or_build_internal_qc(db, wo.id)
    passed_count = sum(1 for i in iqc_items if i["status"] == "Pass")
    failed_count = sum(1 for i in iqc_items if i["status"] == "Fail")
    all_7_pass = passed_count == len(ENGINEER_INTERNAL_QC_ITEMS)

    project = db.get(Project, wo.project_id)
    users_map = _load_users_map(db, [wo])

    # Phase 6: Latest QC Rejection Feedback, Failed Rules & AI Redline Explanation
    from app.models.employee import AIDrawingInspection
    import json as _json

    latest_rej = (
        db.query(AIDrawingInspection)
        .filter(
            AIDrawingInspection.work_order_id == wo.id,
            AIDrawingInspection.model_id == "QC-Rejection-Redlines",
        )
        .order_by(AIDrawingInspection.created_at.desc())
        .first()
    )
    qc_feedback_payload: Dict[str, Any] = {
        "is_rejected": (wo.qc_status or "").lower() == "rejected" or (wo.status or "").lower() == "rejected",
        "redline_notes": wo.qc_notes or "",
        "ai_explanation": "",
        "failed_rules": [],
        "rejected_by": None,
        "rejected_at": None,
    }
    if latest_rej and latest_rej.qc_101_precheck_json:
        try:
            parsed_fb = _json.loads(latest_rej.qc_101_precheck_json)
            qc_feedback_payload["redline_notes"] = parsed_fb.get("redline_notes") or wo.qc_notes or ""
            qc_feedback_payload["ai_explanation"] = parsed_fb.get("ai_explanation") or ""
            qc_feedback_payload["failed_rules"] = parsed_fb.get("failed_rules") or []
            qc_feedback_payload["rejected_by"] = parsed_fb.get("rejected_by")
            qc_feedback_payload["rejected_at"] = parsed_fb.get("rejected_at")
        except Exception:
            pass

    return {
        "work_order": serialize_work_order(wo, [], users_map, project, breakdowns),
        "project": {
            "id": project.id if project else wo.project_id,
            "project_number": project.project_number if project else "",
            "name": project.name if project else "",
            "site_location": project.site_location if project else "",
        },
        "breakdowns": [
            {
                "id": b.id,
                "work_order_id": b.work_order_id,
                "task_name": b.task_name,
                "task_type": (b.category or "engineering").title(),
                "estimated_hours": float(b.estimated_hours or 0.0),
                "actual_hours": float(b.actual_hours or 0.0),
                "status": b.status,
                "assigned_user_id": b.assigned_engineer_id,
                "sequence_order": b.sequence_order,
            }
            for b in breakdowns
        ],
        "sheets": sheets,
        "uploaded_files": uploaded_files,
        "time_logs": serialized_logs,
        "active_timer": active_timer,
        "internal_qc": {
            "items": iqc_items,
            "total_items": len(iqc_items),
            "passed_items": passed_count,
            "failed_items": failed_count,
            "all_passed": all_7_pass,
            "can_submit_to_qc": all_7_pass and len(uploaded_files) > 0,
        },
        "qc_feedback": qc_feedback_payload,
    }


@router.patch("/engineer/work-orders/{work_order_id}/status")
async def update_engineer_work_order_status(
    work_order_id: str,
    payload: WorkOrderStatusPayload,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    wo = db.query(WorkOrder).filter(WorkOrder.id == work_order_id).first()
    if not wo:
        raise HTTPException(status_code=404, detail="Work order not found")

    if not _can_engineer_access_wo(current_user, wo):
        raise HTTPException(
            status_code=403,
            detail="You can only update work orders assigned to you.",
        )

    new_status = (payload.status or "").strip()
    if not new_status:
        raise HTTPException(status_code=400, detail="Status is required.")

    wo.status = new_status
    wo.stage = new_status
    if payload.notes:
        wo.description = payload.notes.strip()

    project = db.get(Project, wo.project_id)
    if _normalize_kanban_bucket(new_status) == "Ready for QC" and wo.qc_id:
        await create_notification(
            db,
            user_id=wo.qc_id,
            type="qc_review_ready",
            title=f"Ready for QC: {wo.wo_number} ({wo.room_name or wo.title})",
            message=f"{current_user.name} submitted {wo.wo_number} for QC review.",
            entity_type="work_order",
            entity_id=wo.id,
            action_url="/dashboard/qc",
        )

    record_audit(
        db,
        current_user,
        action="work_order.engineer_status_updated",
        entity_type="work_order",
        entity_id=wo.id,
        project_id=wo.project_id,
        detail={"status": wo.status},
    )
    db.commit()
    db.refresh(wo)
    users_map = _load_users_map(db, [wo])
    return serialize_work_order(wo, [], users_map, project)


@router.post("/engineer/work-orders/{work_order_id}/upload-drawing")
async def upload_engineer_work_order_drawing(
    work_order_id: str,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Upload a PDF/CAD/image drawing for a Work Order, link Document + Drawing, and set status to 'Ready for QC'."""
    wo = db.query(WorkOrder).filter(WorkOrder.id == work_order_id).first()
    if not wo:
        raise HTTPException(status_code=404, detail="Work order not found")

    if not _can_engineer_access_wo(current_user, wo):
        raise HTTPException(
            status_code=403,
            detail="You can only upload drawings for work orders assigned to you.",
        )

    raw_body = await request.body()
    default_name = request.headers.get("X-File-Name") or "drawing.pdf"
    raw_name, content = _extract_uploaded_bytes(
        raw_body, request.headers.get("content-type", ""), default_name
    )
    safe_name = s3_presign.sanitize_filename(raw_name)
    _, ext = os.path.splitext(safe_name.lower())
    if ext not in ALLOWED_DRAWING_EXTENSIONS:
        raise HTTPException(
            status_code=415,
            detail=f"Unsupported drawing extension '{ext}'. Allowed: PDF, DWG, DXF, PNG, JPG.",
        )

    size_bytes = len(content)
    if size_bytes <= 0:
        raise HTTPException(status_code=400, detail="Uploaded drawing file is empty.")

    mime_type = (
        "application/pdf"
        if ext == ".pdf"
        else ("image/png" if ext == ".png" else ("image/jpeg" if ext in {".jpg", ".jpeg"} else "application/acad"))
    )

    project = db.get(Project, wo.project_id)
    proj_num_clean = re.sub(r"[^A-Za-z0-9._-]+", "_", (project.project_number if project else "PRJ")).strip("_")
    proj_name_clean = re.sub(r"[^A-Za-z0-9._-]+", "_", (project.name if project else "Project")).strip("_")
    # Required S3 Path Format: projects/{project_number}_{project_name}/drafting/{work_order_id}/{filename}
    object_key = f"projects/{proj_num_clean}_{proj_name_clean}/drafting/{wo.id}/{safe_name}"

    os.makedirs(LOCAL_DRAWING_DIR, exist_ok=True)
    wo_folder = os.path.join(LOCAL_DRAWING_DIR, wo.id)
    os.makedirs(wo_folder, exist_ok=True)
    disk_path = os.path.join(wo_folder, safe_name)
    with open(disk_path, "wb") as fh:
        fh.write(content)

    doc_id = str(uuid.uuid4())
    bucket_name = os.getenv("S3_BUCKET") or "quade-local-drawings"

    # Best-effort S3 upload if credentials are configured
    try:
        s3_client, s3_bucket = s3_presign._get_s3_client()
        s3_client.put_object(
            Bucket=s3_bucket,
            Key=object_key,
            Body=content,
            ContentType=mime_type,
        )
        bucket_name = s3_bucket
    except Exception:
        pass

    now = datetime.now(timezone.utc)
    wo_doc = WorkOrderDocument(
        work_order_id=wo.id,
        file_name=safe_name,
        s3_key=object_key,
        file_size=size_bytes,
        mime_type=mime_type,
        uploaded_by=current_user.id,
        created_at=now,
    )
    db.add(wo_doc)

    doc = Document(
        id=doc_id,
        project_id=wo.project_id,
        category="SHOP_DRAWING",
        title=f"{wo.wo_number} - {wo.room_name or wo.title}",
        file_name=safe_name,
        current_version=1,
        is_client_visible=True,
        created_by=current_user.id,
    )
    db.add(doc)
    db.flush()

    doc_ver = DocumentVersion(
        document_id=doc.id,
        version_number=1,
        bucket=bucket_name,
        object_key=object_key,
        mime_type=mime_type,
        size_bytes=size_bytes,
        upload_status=UploadStatus.UPLOADED,
        uploaded_by=current_user.id,
        completed_at=now,
    )
    db.add(doc_ver)

    drawing = (
        db.query(Drawing)
        .filter(Drawing.project_id == wo.project_id, Drawing.work_order_id == wo.id)
        .first()
    )
    if not drawing:
        drawing = Drawing(
            project_id=wo.project_id,
            work_order_id=wo.id,
            drawing_number=f"DWG-{wo.wo_number}",
            title=wo.room_name or wo.title or wo.wo_number,
            version_set="REV 01",
            status="READY_FOR_QC",
            current_revision="REV01",
            created_by=current_user.id,
        )
        db.add(drawing)
        db.flush()
    else:
        drawing.status = "READY_FOR_QC"

    db.add(
        DrawingRevision(
            drawing_id=drawing.id,
            revision_code=drawing.current_revision,
            document_id=doc.id,
            notes=f"Uploaded by {current_user.name}",
            status="READY_FOR_QC",
            created_by=current_user.id,
        )
    )

    wo.drawing_document_id = doc.id
    wo.drawing_file_name = safe_name
    wo.drawing_mime_type = mime_type
    wo.drawing_size_bytes = size_bytes
    wo.drawing_storage_path = disk_path
    wo.drawing_uploaded_at = now
    wo.drawing_ref = safe_name
    wo.status = "Ready for QC"
    wo.stage = "Ready for QC"

    if wo.qc_id:
        await create_notification(
            db,
            user_id=wo.qc_id,
            type="qc_drawing_uploaded",
            title=f"Drawing uploaded for QC: {wo.wo_number}",
            message=f"{current_user.name} uploaded '{safe_name}' for {wo.room_name or wo.title}.",
            entity_type="work_order",
            entity_id=wo.id,
            action_url="/dashboard/qc",
        )

    record_audit(
        db,
        current_user,
        action="work_order.drawing_uploaded",
        entity_type="work_order",
        entity_id=wo.id,
        project_id=wo.project_id,
        detail={"file_name": safe_name, "document_id": doc.id, "s3_key": object_key, "size_bytes": size_bytes},
    )
    db.commit()
    db.refresh(wo)
    users_map = _load_users_map(db, [wo])
    serialized = serialize_work_order(wo, [], users_map, project)
    serialized["s3_key"] = object_key
    serialized["work_order_document_id"] = wo_doc.id
    return serialized


@router.get("/engineer/work-orders/{work_order_id}/drawings")
async def list_engineer_work_order_drawings(
    work_order_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Return list of drawings from work_order_documents with S3 presigned view URLs and local fallback URLs."""
    wo = db.query(WorkOrder).filter(WorkOrder.id == work_order_id).first()
    if not wo:
        raise HTTPException(status_code=404, detail="Work order not found")

    rows = (
        db.query(WorkOrderDocument)
        .filter(WorkOrderDocument.work_order_id == wo.id)
        .order_by(WorkOrderDocument.created_at.desc())
        .all()
    )

    uploader_ids = {r.uploaded_by for r in rows if r.uploaded_by}
    uploaders = (
        {u.id: u for u in db.query(User).filter(User.id.in_(list(uploader_ids))).all()}
        if uploader_ids
        else {}
    )

    result: List[Dict[str, Any]] = []
    for idx, doc in enumerate(rows):
        local_url = f"/api/v1/work-orders/{wo.id}/drawing-file?doc_id={doc.id}&disposition=inline"
        presigned_url = local_url
        try:
            url, _ = s3_presign.create_presigned_download_url(
                object_key=doc.s3_key,
                file_name=doc.file_name,
                mime_type=doc.mime_type,
                disposition="inline",
            )
            if url:
                presigned_url = url
        except Exception:
            pass

        uploader = uploaders.get(doc.uploaded_by)
        result.append(
            {
                "id": doc.id,
                "work_order_id": doc.work_order_id,
                "file_name": doc.file_name,
                "s3_key": doc.s3_key,
                "file_size": int(doc.file_size or 0),
                "mime_type": doc.mime_type,
                "uploaded_by": doc.uploaded_by,
                "uploaded_by_name": uploader.name if uploader else "Engineer",
                "version_label": f"90 IFP (Rev {len(rows) - idx:02d})",
                "created_at": doc.created_at.isoformat() if doc.created_at else None,
                "view_url": local_url,
                "presigned_url": presigned_url,
            }
        )

    # Fallback if a legacy drawing was attached on WorkOrder before work_order_documents existed
    if not result and wo.drawing_file_name:
        local_url = f"/api/v1/work-orders/{wo.id}/drawing-file?disposition=inline"
        result.append(
            {
                "id": wo.drawing_document_id or wo.id,
                "work_order_id": wo.id,
                "file_name": wo.drawing_file_name,
                "s3_key": f"projects/{wo.project_id}/drafting/{wo.id}/{wo.drawing_file_name}",
                "file_size": int(wo.drawing_size_bytes or 0),
                "mime_type": wo.drawing_mime_type or "application/pdf",
                "uploaded_by": wo.engineer_id,
                "uploaded_by_name": wo.assigned_lead or "Engineer",
                "version_label": "90 IFP (Rev 01)",
                "created_at": (
                    wo.drawing_uploaded_at.isoformat() if wo.drawing_uploaded_at else None
                ),
                "view_url": local_url,
                "presigned_url": local_url,
            }
        )

    return result


@router.get("/work-orders/{work_order_id}/drawing-file")
async def serve_work_order_drawing_file(
    work_order_id: str,
    doc_id: Optional[str] = None,
    disposition: str = "inline",
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Serve the uploaded drawing file directly (local storage) or redirect to S3 presigned URL."""
    wo = db.query(WorkOrder).filter(WorkOrder.id == work_order_id).first()
    if not wo:
        raise HTTPException(status_code=404, detail="Work order not found.")

    target_file_name = wo.drawing_file_name
    target_mime = wo.drawing_mime_type or "application/pdf"
    if doc_id:
        wo_doc = (
            db.query(WorkOrderDocument)
            .filter(
                WorkOrderDocument.id == doc_id,
                WorkOrderDocument.work_order_id == wo.id,
            )
            .first()
        )
        if wo_doc:
            target_file_name = wo_doc.file_name
            target_mime = wo_doc.mime_type or target_mime
            candidate_disk = os.path.join(LOCAL_DRAWING_DIR, wo.id, wo_doc.file_name)
            if os.path.isfile(candidate_disk):
                headers = {
                    "Content-Disposition": f'{disposition}; filename="{wo_doc.file_name}"'
                }
                return FileResponse(
                    path=candidate_disk,
                    media_type=target_mime,
                    filename=wo_doc.file_name if disposition == "attachment" else None,
                    headers=headers,
                )

    if not target_file_name:
        raise HTTPException(status_code=404, detail="No drawing uploaded for this work order.")

    if wo.drawing_storage_path and os.path.isfile(wo.drawing_storage_path):
        headers = {
            "Content-Disposition": f'{disposition}; filename="{target_file_name}"'
        }
        return FileResponse(
            path=wo.drawing_storage_path,
            media_type=target_mime,
            filename=target_file_name if disposition == "attachment" else None,
            headers=headers,
        )

    if wo.drawing_document_id:
        ver = (
            db.query(DocumentVersion)
            .filter(DocumentVersion.document_id == wo.drawing_document_id)
            .order_by(DocumentVersion.version_number.desc())
            .first()
        )
        if ver:
            url, _ = s3_presign.create_presigned_download_url(
                object_key=ver.object_key,
                file_name=wo.drawing_file_name,
                mime_type=ver.mime_type,
                bucket=ver.bucket,
                disposition=disposition,
            )
            return RedirectResponse(url=url)

    raise HTTPException(status_code=404, detail="Drawing file not found on storage.")


# ---------------------------------------------------------------------------
# Persistent Work Order Timer Endpoints (survives page refresh)
# ---------------------------------------------------------------------------
def _serialize_timer(log: TimeLog, wo: Optional[WorkOrder] = None) -> Dict[str, Any]:
    now = datetime.now(timezone.utc)
    started = log.started_at
    if started and started.tzinfo is None:
        started = started.replace(tzinfo=timezone.utc)
    elapsed_seconds = (
        max(int((now - started).total_seconds()), 0)
        if (log.is_running and started)
        else int(round(float(log.hours or 0.0) * 3600))
    )
    return {
        "id": log.id,
        "project_id": log.project_id,
        "work_order_id": log.work_order_id,
        "breakdown_id": getattr(log, "breakdown_id", None),
        "wo_number": wo.wo_number if wo else None,
        "room_name": (wo.room_name or wo.title) if wo else None,
        "user_id": log.user_id,
        "is_running": bool(log.is_running),
        "started_at": started.isoformat() if started else None,
        "ended_at": log.ended_at.isoformat() if log.ended_at else None,
        "hours": float(log.hours or 0.0),
        "elapsed_seconds": elapsed_seconds,
        "notes": log.notes or "",
    }


def _stop_running_log(db: Session, log: TimeLog) -> float:
    now = datetime.now(timezone.utc)
    started = log.started_at or now
    if started.tzinfo is None:
        started = started.replace(tzinfo=timezone.utc)
    elapsed_hours = max((now - started).total_seconds() / 3600.0, 0.01)
    rounded_hours = round(elapsed_hours, 2)
    log.ended_at = now
    log.hours = rounded_hours
    log.is_running = False
    db.flush()

    if log.work_order_id:
        total_hours = (
            db.query(func.sum(TimeLog.hours))
            .filter(
                TimeLog.work_order_id == log.work_order_id,
                TimeLog.is_running.is_(False),
            )
            .scalar()
            or 0.0
        )
        wo = db.get(WorkOrder, log.work_order_id)
        if wo:
            wo.actual_hours = round(float(total_hours), 2)
    return rounded_hours


@router.get("/engineer/timer/active")
async def get_active_timer(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    running = (
        db.query(TimeLog)
        .filter(TimeLog.user_id == current_user.id, TimeLog.is_running.is_(True))
        .order_by(TimeLog.created_at.desc())
        .first()
    )
    if not running:
        return {"active": None}
    wo = db.get(WorkOrder, running.work_order_id) if running.work_order_id else None
    return {"active": _serialize_timer(running, wo)}


@router.post("/engineer/timer/start")
async def start_work_order_timer(
    payload: TimerStartPayload,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    wo = db.get(WorkOrder, payload.work_order_id)
    if not wo:
        raise HTTPException(status_code=404, detail="Work order not found.")

    if not _can_engineer_access_wo(current_user, wo):
        raise HTTPException(status_code=403, detail="Cannot start timer on an unassigned work order.")

    # Auto-stop any existing running timer for this user (only one active timer at a time)
    existing_running = (
        db.query(TimeLog)
        .filter(TimeLog.user_id == current_user.id, TimeLog.is_running.is_(True))
        .all()
    )
    for r in existing_running:
        _stop_running_log(db, r)

    now = datetime.now(timezone.utc)
    if _normalize_kanban_bucket(wo.status) == "To Do":
        wo.status = "In Progress"
        wo.stage = "In Progress"

    new_log = TimeLog(
        project_id=wo.project_id,
        work_order_id=wo.id,
        user_id=current_user.id,
        hours=0.0,
        work_date=now.date(),
        notes=payload.notes or f"Timer session on {wo.wo_number}",
        started_at=now,
        is_running=True,
    )
    db.add(new_log)
    db.commit()
    db.refresh(new_log)
    return {"active": _serialize_timer(new_log, wo)}


@router.post("/engineer/timer/stop")
async def stop_work_order_timer(
    payload: Optional[TimerStopPayload] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    running = (
        db.query(TimeLog)
        .filter(TimeLog.user_id == current_user.id, TimeLog.is_running.is_(True))
        .order_by(TimeLog.created_at.desc())
        .first()
    )
    if not running:
        raise HTTPException(status_code=400, detail="No running timer found.")

    if payload and payload.notes:
        running.notes = payload.notes.strip()

    _stop_running_log(db, running)
    db.commit()
    db.refresh(running)
    wo = db.get(WorkOrder, running.work_order_id) if running.work_order_id else None
    return {
        "stopped": _serialize_timer(running, wo),
        "work_order_actual_hours": float(wo.actual_hours or 0.0) if wo else 0.0,
    }
