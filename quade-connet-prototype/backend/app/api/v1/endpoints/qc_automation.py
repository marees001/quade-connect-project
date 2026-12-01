"""
S3-Backed Automated Drawing Quality Review (QC Automation) API.

Ported from karnesh-CSE/drawing-quality-review (R1-R6 + B1 Material/Hardware rules,
ReportLab PDF/CSV/JSON exports) and upgraded for QUADE CONNECT:
- Stores uploaded PDFs and generated audit reports in AWS S3 (via s3_service.py),
  with graceful local temp processing.
- Runs directly against any Work Order's uploaded S3/vault shop drawing OR standalone PDF upload.
- Persists Work Order inspection results in PostgreSQL (`ai_drawing_inspections`).
"""

import json
import os
import tempfile
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.v1.endpoints.auth import get_current_user
from app.api.v1.endpoints.chat import manager as ws_manager
from app.core.config import settings
from app.core.database import get_db
from app.core.permissions import record_audit
from app.dependencies.auth import _normalize_role
from app.models.employee import AIDrawingInspection, AIGatewayLog
from app.models.operations import ProjectDocument, WorkOrder, WorkOrderDocument
from app.models.project import Project
from app.models.user import User
from app.services.ai_gateway_service import process_chat as _call_configured_llm
from app.services.notifications import create_notification
from app.services.qc_automation.models import QualityReport
from app.services.qc_automation.pipeline import ReviewPipeline
from app.services.qc_automation.reporting import ReportExporter
from app.services.s3_service import generate_presigned_download_url, get_s3_client

router = APIRouter(prefix="/qc-automation", tags=["QC Automation (S3 + R1-R6/B1)"])

ALLOWED_QC_AUTOMATION_ROLES = {
    "qc",
    "qc_reviewer",
    "admin",
    "product_engineer",
    "team_lead",
    "pm",
    "project_manager",
    "operations_head",
}

_PIPELINE = ReviewPipeline()
# In-memory cache for fast PDF/CSV/JSON report export (backed by S3 & AIDrawingInspection)
_REPORT_CACHE: Dict[str, Dict[str, Any]] = {}


def _require_qc_automation_access(user: User) -> None:
    if _normalize_role(user.role) not in ALLOWED_QC_AUTOMATION_ROLES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="QC Automation is restricted to QC Reviewers, Product Engineers, Team Leads, and Admins.",
        )


def _upload_bytes_to_s3(s3_key: str, data: bytes, content_type: str) -> Dict[str, Any]:
    """Upload bytes to AWS S3 if credentials are configured; return storage metadata + presigned URL."""
    bucket = getattr(settings, "AWS_S3_BUCKET", "") or os.getenv("AWS_S3_BUCKET", "quade-dev-files")
    has_creds = bool(
        (getattr(settings, "AWS_ACCESS_KEY_ID", None) or os.getenv("AWS_ACCESS_KEY_ID"))
        and (getattr(settings, "AWS_SECRET_ACCESS_KEY", None) or os.getenv("AWS_SECRET_ACCESS_KEY"))
    )
    uploaded_to_s3 = False
    if has_creds:
        try:
            client = get_s3_client()
            client.put_object(
                Bucket=bucket,
                Key=s3_key,
                Body=data,
                ContentType=content_type,
            )
            uploaded_to_s3 = True
        except Exception:
            uploaded_to_s3 = False

    presigned_url = ""
    try:
        presigned_url = str(generate_presigned_download_url(s3_key))
    except Exception:
        presigned_url = ""

    return {
        "s3_bucket": bucket,
        "s3_key": s3_key,
        "stored_in_s3": uploaded_to_s3,
        "presigned_url": presigned_url,
    }


def _download_from_s3_or_local(s3_key: str, fallback_paths: Optional[List[str]] = None) -> Optional[bytes]:
    """Try reading drawing bytes from S3 first, then fall back to local vault storage."""
    bucket = getattr(settings, "AWS_S3_BUCKET", "") or os.getenv("AWS_S3_BUCKET", "quade-dev-files")
    has_creds = bool(
        (getattr(settings, "AWS_ACCESS_KEY_ID", None) or os.getenv("AWS_ACCESS_KEY_ID"))
        and (getattr(settings, "AWS_SECRET_ACCESS_KEY", None) or os.getenv("AWS_SECRET_ACCESS_KEY"))
    )
    if has_creds and s3_key:
        try:
            client = get_s3_client()
            resp = client.get_object(Bucket=bucket, Key=s3_key)
            raw = resp["Body"].read()
            if raw:
                return raw
        except Exception:
            pass

    for path in fallback_paths or []:
        if path and os.path.exists(path):
            with open(path, "rb") as f:
                return f.read()
    return None


def _compute_readiness_score(report: QualityReport) -> int:
    total = int(report.condition_summary.get("total_conditions", 0))
    passed = int(report.condition_summary.get("true_count", 0))
    if total <= 0:
        return 100 if report.overall_status == "PASS" else 50
    return max(0, min(100, round((passed * 100) / total)))


def _run_pipeline_on_pdf_bytes(
    *,
    pdf_bytes: bytes,
    filename: str,
    current_user: User,
    db: Session,
    work_order: Optional[WorkOrder] = None,
    existing_s3_key: Optional[str] = None,
    drawing_doc_id: Optional[str] = None,
) -> Dict[str, Any]:
    report_id = str(uuid.uuid4())
    safe_name = os.path.basename(filename or "drawing_package.pdf")
    if not safe_name.lower().endswith(".pdf"):
        safe_name = f"{safe_name}.pdf"

    # 1. Run R1-R6 + B1 pipeline against a temp file
    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp:
            tmp.write(pdf_bytes)
            tmp_path = tmp.name

        report = _PIPELINE.process_pdf(tmp_path)
        report.report_id = report_id
        report.file = safe_name
    finally:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.unlink(tmp_path)
            except Exception:
                pass

    # 2. Store source PDF & JSON report in S3
    scope_prefix = f"work_orders/{work_order.id}" if work_order else "standalone"
    source_s3_key = existing_s3_key or f"qc_automation/{scope_prefix}/{report_id}/source/{safe_name}"
    source_storage = (
        {
            "s3_bucket": getattr(settings, "AWS_S3_BUCKET", "quade-dev-files"),
            "s3_key": existing_s3_key,
            "stored_in_s3": True,
            "presigned_url": str(generate_presigned_download_url(existing_s3_key)),
        }
        if existing_s3_key
        else _upload_bytes_to_s3(source_s3_key, pdf_bytes, "application/pdf")
    )

    json_str = ReportExporter.to_json(report)
    report_s3_key = f"qc_automation/{scope_prefix}/{report_id}/report.json"
    report_storage = _upload_bytes_to_s3(report_s3_key, json_str.encode("utf-8"), "application/json")

    readiness_score = _compute_readiness_score(report)
    report_dict = report.model_dump()

    # 3. Persist to PostgreSQL AIDrawingInspection when linked to a Work Order
    inspection_id = None
    if work_order is not None:
        first_tb = report.pages[0].title_block if report.pages else None
        sheet_title = (
            (first_tb.room_name.value if (first_tb and first_tb.room_name and first_tb.room_name.value) else None)
            or (first_tb.project_name.value if (first_tb and first_tb.project_name and first_tb.project_name.value) else None)
            or work_order.room_name
            or safe_name
        )
        failed_msgs = [
            f"[{c.condition_id}] {c.condition_name}: {c.message}"
            for c in report.all_conditions
            if c.result == "FALSE"
        ]
        b1_check = next((c for c in report.document_checks if c.rule_id == "B1"), None)
        insp = AIDrawingInspection(
            work_order_id=work_order.id,
            drawing_document_id=drawing_doc_id,
            model_id="QUADE-QC-Automation-R1-R6-B1",
            sheet_title_detected=str(sheet_title)[:255],
            dimensions_extracted_json=json.dumps({"pages": report.summary.get("total_pages", 0)}),
            materials_detected_json=json.dumps(b1_check.details if (b1_check and b1_check.details) else {}),
            missing_annotations_json=json.dumps(failed_msgs[:50]),
            qc_101_precheck_json=json_str,
            readiness_score=readiness_score,
            is_preliminary=True,
            engineer_verified=False,
        )
        db.add(insp)
        record_audit(
            db,
            current_user,
            action="qc_automation.analyzed_work_order",
            entity_type="work_order",
            entity_id=work_order.id,
            project_id=work_order.project_id,
            detail={
                "report_id": report_id,
                "overall_status": report.overall_status,
                "readiness_score": readiness_score,
                "s3_key": source_storage["s3_key"],
            },
        )
        db.commit()
        db.refresh(insp)
        inspection_id = insp.id

    record = {
        "report_id": report_id,
        "inspection_id": inspection_id,
        "work_order_id": work_order.id if work_order else None,
        "work_order_code": (work_order.code or work_order.wo_number) if work_order else None,
        "project_id": work_order.project_id if work_order else None,
        "file_name": safe_name,
        "overall_status": report.overall_status,
        "readiness_score": readiness_score,
        "source_storage": source_storage,
        "report_storage": report_storage,
        "created_by": current_user.name or current_user.email,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "report_obj": report,
        "pdf_bytes": pdf_bytes,
        "report": report_dict,
    }
    _REPORT_CACHE[report_id] = record

    return {k: v for k, v in record.items() if k not in ("report_obj", "pdf_bytes")}


@router.post("/analyze")
async def analyze_uploaded_drawing_pdf(
    file: UploadFile = File(...),
    work_order_id: Optional[str] = Form(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Upload a PDF drawing set to S3 and run automated R1-R6 + B1 QC rules."""
    _require_qc_automation_access(current_user)
    if not file.filename or not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Only PDF drawing packages (.pdf) are supported.")

    pdf_bytes = await file.read()
    if not pdf_bytes:
        raise HTTPException(status_code=400, detail="Uploaded PDF file is empty.")

    wo = db.get(WorkOrder, work_order_id) if work_order_id else None
    if work_order_id and not wo:
        raise HTTPException(status_code=404, detail="Work order not found.")

    return _run_pipeline_on_pdf_bytes(
        pdf_bytes=pdf_bytes,
        filename=file.filename,
        current_user=current_user,
        db=db,
        work_order=wo,
    )


@router.post("/work-orders/{work_order_id}/run")
async def run_qc_automation_for_work_order(
    work_order_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Fetch the latest shop drawing PDF for a Work Order from S3/vault and run automated QC (R1-R6 + B1)."""
    _require_qc_automation_access(current_user)
    wo = db.get(WorkOrder, work_order_id)
    if not wo:
        raise HTTPException(status_code=404, detail="Work order not found.")

    # Locate candidate PDF drawings from WorkOrderDocument and ProjectDocument (prefer matching sheet_id & .pdf)
    wo_docs = (
        db.query(WorkOrderDocument)
        .filter(WorkOrderDocument.work_order_id == wo.id)
        .order_by(WorkOrderDocument.created_at.desc())
        .all()
    )
    proj_docs = (
        db.query(ProjectDocument)
        .filter(
            ProjectDocument.project_id == wo.project_id,
            ProjectDocument.folder_type == "project_files",
        )
        .order_by(ProjectDocument.created_at.desc())
        .all()
    )

    wo_sheet = (wo.sheet_id or wo.arch_plan_ref or "").strip().lower()
    if wo_sheet:
        proj_docs.sort(
            key=lambda d: (
                0 if (d.sheet_id or "").strip().lower() == wo_sheet else 1,
                0 if (d.file_name or "").lower().endswith(".pdf") else 1,
            )
        )

    backend_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", ".."))
    unified_root = os.path.join(backend_root, "cloud_storage", "unified_s3")
    drawings_root = os.path.join(backend_root, "cloud_storage", "drawings")

    candidates: List[tuple[str, str, Optional[str], List[str]]] = []
    for wd in wo_docs:
        sk = wd.s3_key or ""
        fn = wd.file_name or "drawing.pdf"
        candidates.append((
            sk,
            fn,
            wd.id,
            [
                os.path.join(drawings_root, f"{wd.id}_{fn}"),
                os.path.join(drawings_root, os.path.basename(sk)) if sk else "",
                os.path.join(drawings_root, fn),
                os.path.join(unified_root, wo.project_id, wd.id, fn),
                os.path.join(backend_root, "cloud_storage", sk) if sk else "",
            ],
        ))
    for pd in proj_docs:
        sk = pd.s3_key or ""
        fn = pd.file_name or "drawing.pdf"
        candidates.append((
            sk,
            fn,
            pd.id,
            [
                os.path.join(unified_root, wo.project_id, pd.id, fn),
                os.path.join(backend_root, "cloud_storage", "workspace_files", pd.id, fn),
                os.path.join(drawings_root, fn),
                os.path.join(backend_root, "cloud_storage", sk) if sk else "",
            ],
        ))

    if not candidates:
        raise HTTPException(
            status_code=400,
            detail="No shop drawing PDF is uploaded for this Work Order yet. Upload a PDF first or use Upload & Analyze.",
        )

    pdf_bytes = None
    s3_key = ""
    file_name = ""
    doc_id = None
    for cand_s3, cand_name, cand_id, cand_paths in candidates:
        raw = _download_from_s3_or_local(cand_s3, cand_paths)
        if raw:
            pdf_bytes = raw
            s3_key = cand_s3
            file_name = cand_name
            doc_id = cand_id
            break

    # Final fallback: search cloud_storage recursively for the exact filename if moved
    if not pdf_bytes:
        cloud_dir = os.path.join(backend_root, "cloud_storage")
        target_names = {c[1].lower(): c for c in candidates if c[1]}
        if os.path.isdir(cloud_dir):
            for root_dir, _, files_in_dir in os.walk(cloud_dir):
                for fname_on_disk in files_in_dir:
                    low = fname_on_disk.lower()
                    for t_low, cand in target_names.items():
                        if low == t_low or low.endswith(f"_{t_low}"):
                            full_p = os.path.join(root_dir, fname_on_disk)
                            try:
                                with open(full_p, "rb") as fh:
                                    pdf_bytes = fh.read()
                                s3_key, file_name, doc_id = cand[0], cand[1], cand[2]
                                break
                            except Exception:
                                pass
                    if pdf_bytes:
                        break
                if pdf_bytes:
                    break

    if not pdf_bytes:
        first_name = candidates[0][1]
        raise HTTPException(
            status_code=404,
            detail=f"Could not retrieve PDF bytes for '{first_name}' from S3 or local storage. Upload the PDF directly to analyze.",
        )

    return _run_pipeline_on_pdf_bytes(
        pdf_bytes=pdf_bytes,
        filename=file_name,
        current_user=current_user,
        db=db,
        work_order=wo,
        existing_s3_key=s3_key,
        drawing_doc_id=doc_id,
    )


@router.get("/reports")
async def list_qc_automation_reports(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """List recent automated QC reports (from cache + persisted AIDrawingInspection records)."""
    _require_qc_automation_access(current_user)
    items: List[Dict[str, Any]] = []
    seen = set()

    for rec in sorted(_REPORT_CACHE.values(), key=lambda r: r.get("created_at") or "", reverse=True):
        seen.add(rec["report_id"])
        items.append(
            {
                "report_id": rec["report_id"],
                "work_order_id": rec["work_order_id"],
                "work_order_code": rec["work_order_code"],
                "file_name": rec["file_name"],
                "overall_status": rec["overall_status"],
                "readiness_score": rec["readiness_score"],
                "total_pages": rec["report"]["summary"].get("total_pages", 0),
                "true_count": rec["report"]["condition_summary"].get("true_count", 0),
                "false_count": rec["report"]["condition_summary"].get("false_count", 0),
                "stored_in_s3": rec["source_storage"].get("stored_in_s3", False),
                "s3_key": rec["source_storage"].get("s3_key", ""),
                "created_by": rec["created_by"],
                "created_at": rec["created_at"],
            }
        )

    # Include persisted DB inspections not in memory cache
    db_rows = (
        db.query(AIDrawingInspection)
        .filter(AIDrawingInspection.model_id == "QUADE-QC-Automation-R1-R6-B1")
        .order_by(AIDrawingInspection.created_at.desc())
        .limit(25)
        .all()
    )
    for row in db_rows:
        try:
            parsed = json.loads(row.qc_101_precheck_json or "{}")
            rid = parsed.get("report_id") or row.id
            if rid in seen:
                continue
            seen.add(rid)
            wo = db.get(WorkOrder, row.work_order_id)
            items.append(
                {
                    "report_id": rid,
                    "work_order_id": row.work_order_id,
                    "work_order_code": (wo.code or wo.wo_number) if wo else None,
                    "file_name": parsed.get("file") or row.sheet_title_detected or "Drawing.pdf",
                    "overall_status": parsed.get("overall_status", "REVIEW"),
                    "readiness_score": row.readiness_score,
                    "total_pages": parsed.get("summary", {}).get("total_pages", 0),
                    "true_count": parsed.get("condition_summary", {}).get("true_count", 0),
                    "false_count": parsed.get("condition_summary", {}).get("false_count", 0),
                    "stored_in_s3": True,
                    "s3_key": "",
                    "created_by": "QC Automation",
                    "created_at": row.created_at.isoformat() if row.created_at else None,
                }
            )
        except Exception:
            continue

    return {"items": items, "total": len(items)}


def _get_cached_or_db_report(report_id: str, db: Session) -> QualityReport:
    rec = _REPORT_CACHE.get(report_id)
    if rec and rec.get("report_obj"):
        return rec["report_obj"]
    # Try DB fallback
    rows = (
        db.query(AIDrawingInspection)
        .filter(AIDrawingInspection.model_id == "QUADE-QC-Automation-R1-R6-B1")
        .order_by(AIDrawingInspection.created_at.desc())
        .limit(50)
        .all()
    )
    for r in rows:
        if r.id == report_id or (r.qc_101_precheck_json and report_id in r.qc_101_precheck_json):
            return QualityReport.model_validate_json(r.qc_101_precheck_json)
    raise HTTPException(status_code=404, detail="QC Automation report not found.")


@router.get("/reports/{report_id}")
async def get_qc_automation_report(
    report_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _require_qc_automation_access(current_user)
    rec = _REPORT_CACHE.get(report_id)
    if rec:
        return {k: v for k, v in rec.items() if k not in ("report_obj", "pdf_bytes")}
    report = _get_cached_or_db_report(report_id, db)
    return {
        "report_id": report_id,
        "file_name": report.file,
        "overall_status": report.overall_status,
        "readiness_score": _compute_readiness_score(report),
        "report": report.model_dump(),
    }


@router.get("/reports/{report_id}/source-pdf")
async def stream_qc_automation_source_pdf(
    report_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Stream the source PDF bytes for 1:1 full-screen PDF.js + SVG bounding-box inspection."""
    _require_qc_automation_access(current_user)
    rec = _REPORT_CACHE.get(report_id)
    pdf_bytes = rec.get("pdf_bytes") if rec else None
    file_name = (rec.get("file_name") if rec else None) or f"drawing_{report_id[:8]}.pdf"

    if not pdf_bytes and rec:
        s3_key = (rec.get("source_storage") or {}).get("s3_key", "")
        if s3_key:
            pdf_bytes = _download_from_s3_or_local(s3_key)

    if not pdf_bytes:
        raise HTTPException(status_code=404, detail="Source PDF bytes are not cached for this report. Re-run automated QC on the Work Order.")

    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{file_name}"'},
    )


@router.get("/reports/{report_id}/page/{page_num}")
async def render_qc_automation_page_png(
    report_id: str,
    page_num: int,
    dpi: int = 150,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Render a high-resolution PNG of the requested PDF page using PyMuPDF (fitz) for 1:1 SVG overlay inspection."""
    _require_qc_automation_access(current_user)
    rec = _REPORT_CACHE.get(report_id)
    pdf_bytes = rec.get("pdf_bytes") if rec else None

    if not pdf_bytes and rec:
        s3_key = (rec.get("source_storage") or {}).get("s3_key", "")
        if s3_key:
            pdf_bytes = _download_from_s3_or_local(s3_key)

    if not pdf_bytes:
        raise HTTPException(status_code=404, detail="Source PDF not found for this report.")

    try:
        import fitz

        doc = fitz.open(stream=pdf_bytes, filetype="pdf")
        if page_num < 1 or page_num > len(doc):
            doc.close()
            raise HTTPException(status_code=400, detail=f"Page {page_num} out of range (1..{len(doc)}).")
        page = doc[page_num - 1]
        zoom = max(1.0, min(3.0, dpi / 72.0))
        pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
        png_bytes = pix.tobytes("png")
        doc.close()
        return Response(
            content=png_bytes,
            media_type="image/png",
            headers={"Cache-Control": "private, max-age=300"},
        )
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Failed to render PDF page image: {exc}")


@router.get("/work-orders/{work_order_id}/latest")
async def get_or_run_latest_qc_for_work_order(
    work_order_id: str,
    auto_run: bool = True,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Fetch the latest automated QC test result for a Work Order (or auto-run from S3/vault if requested)."""
    _require_qc_automation_access(current_user)
    # Check memory cache first (has source PDF bytes ready for instant full-screen overlay viewer)
    matching = [
        rec for rec in _REPORT_CACHE.values()
        if rec.get("work_order_id") == work_order_id
    ]
    if matching:
        matching.sort(key=lambda r: r.get("created_at") or "", reverse=True)
        latest = matching[0]
        return {k: v for k, v in latest.items() if k not in ("report_obj", "pdf_bytes")}

    if auto_run:
        return await run_qc_automation_for_work_order(work_order_id, current_user, db)

    raise HTTPException(status_code=404, detail="No automated QC report found for this work order.")


@router.get("/reports/{report_id}/pdf")
async def download_qc_automation_pdf(
    report_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Generate and download formatted ReportLab PDF Audit Report."""
    _require_qc_automation_access(current_user)
    report = _get_cached_or_db_report(report_id, db)
    pdf_fn = getattr(ReportExporter, "to_pdf", None) or getattr(ReportExporter, "to_pdf_bytes", None)
    if not pdf_fn:
        raise HTTPException(status_code=500, detail="PDF export method unavailable.")
    pdf_bytes = pdf_fn(report)
    fname = f"QUADE_QC_Audit_{report_id[:8]}.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )


@router.get("/reports/{report_id}/csv")
async def download_qc_automation_csv(
    report_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Download CSV findings spreadsheet for the automated QC run."""
    _require_qc_automation_access(current_user)
    report = _get_cached_or_db_report(report_id, db)
    csv_text = ReportExporter.to_csv(report)
    fname = f"QUADE_QC_Audit_{report_id[:8]}.csv"
    return Response(
        content=csv_text.encode("utf-8"),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )


# ---------------------------------------------------------------------------
# PHASE 6: AI Redline Explanations (Llama 3.3) & QC Rejection Loop
# ---------------------------------------------------------------------------

class FailedRuleItem(BaseModel):
    rule_id: str
    condition: str = ""
    condition_id: Optional[str] = None
    bounding_box: Optional[List[float]] = None
    actual_value: Optional[str] = ""
    expected_value: Optional[str] = ""
    page_number: Optional[int] = None
    message: Optional[str] = ""


class AIExplainPayload(BaseModel):
    failed_rules: List[FailedRuleItem] = Field(default_factory=list)


class QCAutomationRejectPayload(BaseModel):
    failed_rules: List[FailedRuleItem] = Field(default_factory=list)
    redline_notes: str = ""
    ai_explanation: Optional[str] = None


def _build_structured_fallback_explanation(wo_code: str, failed_rules: List[FailedRuleItem]) -> str:
    if not failed_rules:
        return (
            f"Hello — please review the QC redline notes on Work Order {wo_code}, "
            "update the affected sheets, re-verify all 7 Internal QC items, and resubmit for Formal QC."
        )
    lines = [
        f"Hello — Work Order {wo_code} needs a few quick updates before we can approve it for release. "
        "Please address each failed automated QC check below in order:"
    ]
    for idx, rule in enumerate(failed_rules[:15], start=1):
        loc = f" (Sheet/Page {rule.page_number})" if rule.page_number else ""
        cond_label = rule.condition or rule.condition_id or rule.rule_id
        detail = f"Expected '{rule.expected_value}', found '{rule.actual_value or 'Missing'}'." if (rule.expected_value or rule.actual_value) else (rule.message or "Please correct this item.")
        lines.append(f"{idx}. **{rule.rule_id} — {cond_label}**{loc}: {detail}")
    lines.append(
        "\nOnce these corrections are applied in CAD/PDF, please re-upload the revised sheet, "
        "confirm all 7 Internal QC checks pass, and click **Resubmit to QC**."
    )
    return "\n".join(lines)


@router.post("/work-orders/{work_order_id}/ai-explain")
async def generate_ai_redline_explanation(
    work_order_id: str,
    payload: AIExplainPayload,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Phase 6: Uses ai_gateway_service (Llama 3.3 / Groq / OpenAI / Ollama) to generate
    polite, clear, step-by-step fix instructions for the Engineer from failed automated QC rules.
    """
    _require_qc_automation_access(current_user)
    wo = db.get(WorkOrder, work_order_id)
    if not wo:
        raise HTTPException(status_code=404, detail="Work order not found.")

    wo_code = wo.code or wo.wo_number
    serialized_rules = [r.model_dump() for r in payload.failed_rules]

    system_prompt = (
        "You are an expert millwork QC manager at QUADE CONNECT. "
        "Write a polite, clear, concise, step-by-step instruction on how the Engineer should fix "
        "the specific automated drawing QC failures. Reference the exact rule IDs, sheet/page numbers, "
        "expected vs. actual values, and actionable CAD/title-block corrections."
    )
    user_question = (
        f"An Engineer's drawing for Work Order {wo_code} (Room: {wo.room_name or wo.scope}) "
        f"just failed these automated checks:\n{json.dumps(serialized_rules, indent=2)}\n\n"
        "Write a polite, clear, step-by-step instruction on how the Engineer should fix these specific issues."
    )

    answer, provider_label, is_live, model_name = await _call_configured_llm(
        system_prompt=system_prompt,
        question=user_question,
        is_technical=True,
    )

    if not is_live:
        answer = _build_structured_fallback_explanation(wo_code, payload.failed_rules)
        provider_label = "fallback_structured"

    # Audit LLM usage in AIGatewayLog
    try:
        db.add(
            AIGatewayLog(
                user_id=current_user.id,
                user_role=_normalize_role(current_user.role),
                request_category="qc_redline_explain",
                model_id=model_name or "meta-llama/Llama-3.3-70B-Instruct",
                project_id=wo.project_id,
                work_order_id=wo.id,
                prompt_summary=f"AI Redline Explain for {wo_code} ({len(serialized_rules)} failed rules)",
                response_summary=answer[:1000],
                status="success" if is_live else "fallback",
            )
        )
        db.commit()
    except Exception:
        db.rollback()

    return {
        "work_order_id": wo.id,
        "work_order_code": wo_code,
        "explanation": answer,
        "provider": provider_label,
        "model_id": model_name,
        "is_live_llm": is_live,
        "failed_rules_count": len(serialized_rules),
    }


@router.post("/work-orders/{work_order_id}/reject")
async def reject_work_order_from_qc_automation(
    work_order_id: str,
    payload: QCAutomationRejectPayload,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Phase 6: Full QC Rejection & Notification Loop:
    1. Set Work Order eng_status = 'In Progress', qc_status = 'Rejected', status = 'Rejected'.
    2. Persist failed_rules, redline_notes, and ai_explanation for the Engineer's QC Feedback tab.
    3. Record AuditEvent.
    4. Create Notification for the assigned Engineer.
    5. Broadcast real-time WebSocket event to the Engineer's channel.
    """
    _require_qc_automation_access(current_user)
    wo = db.get(WorkOrder, work_order_id)
    if not wo:
        raise HTTPException(status_code=404, detail="Work order not found.")

    wo_code = wo.code or wo.wo_number
    notes_clean = (payload.redline_notes or "").strip()
    if not notes_clean and payload.failed_rules:
        notes_clean = f"Drawing failed {len(payload.failed_rules)} automated QC rule(s). Please review redlines and resubmit."
    if not notes_clean:
        raise HTTPException(status_code=400, detail="redline_notes or failed_rules are required to reject a Work Order.")

    # Action 1: Update Work Order statuses + Phase 9.2 increment engineer error_count
    wo.eng_status = "In Progress"
    wo.qc_status = "Rejected"
    wo.status = "Rejected"
    wo.stage = "Rejected"
    wo.qc_notes = notes_clean
    wo.updated_by = current_user.id

    eng_uid = wo.assigned_engineer_id or wo.engineer_id or wo.assigned_to
    if eng_uid:
        eng_user = db.get(User, eng_uid)
        if eng_user is not None:
            eng_user.error_count = int(getattr(eng_user, "error_count", 0) or 0) + 1

    serialized_rules = [r.model_dump() for r in payload.failed_rules]
    feedback_blob = {
        "failed_rules": serialized_rules,
        "redline_notes": notes_clean,
        "ai_explanation": (payload.ai_explanation or "").strip(),
        "rejected_by": current_user.name or current_user.email,
        "rejected_at": datetime.now(timezone.utc).isoformat(),
    }

    # Persist structured feedback in AIDrawingInspection so EngineerWorkOrderDetail displays it reliably
    db.add(
        AIDrawingInspection(
            work_order_id=wo.id,
            model_id="QC-Rejection-Redlines",
            sheet_title_detected=f"Rejected: {wo_code}",
            missing_annotations_json=json.dumps(serialized_rules),
            qc_101_precheck_json=json.dumps(feedback_blob),
            readiness_score=0,
            is_preliminary=False,
            engineer_verified=False,
            verified_by=current_user.id,
        )
    )

    # Action 2: AuditEvent
    record_audit(
        db,
        current_user,
        action="qc_automation.work_order_rejected",
        entity_type="work_order",
        entity_id=wo.id,
        project_id=wo.project_id,
        detail={
            "wo_code": wo_code,
            "failed_rules_count": len(serialized_rules),
            "redline_notes": notes_clean[:500],
        },
    )

    # Action 3: Notification for assigned Engineer
    engineer_id = wo.assigned_engineer_id or wo.engineer_id or wo.assigned_to
    if engineer_id:
        await create_notification(
            db,
            user_id=engineer_id,
            type="QC_REJECTED",
            title=f"Drawing Rejected by QC: {wo_code}",
            message="Drawing Rejected by QC. Click to view redlines.",
            entity_type="work_order",
            entity_id=wo.id,
            action_url=f"/engineer/work-orders/{wo.id}?tab=qc-feedback",
        )

    db.commit()
    db.refresh(wo)

    # Action 4: Real-time WebSocket broadcast to Engineer's channel
    ws_delivered = False
    if engineer_id:
        try:
            await ws_manager.broadcast(
                f"user_{engineer_id}",
                {
                    "type": "QC_REJECTED",
                    "work_order_id": wo.id,
                    "work_order_code": wo_code,
                    "title": f"Drawing Rejected by QC: {wo_code}",
                    "message": "Drawing Rejected by QC. Click to view redlines.",
                    "action_url": f"/engineer/work-orders/{wo.id}?tab=qc-feedback",
                    "failed_rules_count": len(serialized_rules),
                },
            )
            ws_delivered = True
        except Exception:
            ws_delivered = False

    return {
        "success": True,
        "work_order_id": wo.id,
        "work_order_code": wo_code,
        "eng_status": wo.eng_status,
        "qc_status": wo.qc_status,
        "status": wo.status,
        "notified_engineer_id": engineer_id,
        "ws_broadcast": ws_delivered,
        "message": "Work Order rejected and Engineer notified.",
    }
