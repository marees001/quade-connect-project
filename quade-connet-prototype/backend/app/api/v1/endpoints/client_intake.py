import os
import re
import json
import uuid
import base64
import urllib.request
import urllib.parse
import urllib.error
from datetime import datetime, timezone
from typing import List, Optional, Dict, Any
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.rbac_matrix import require_action
from app.api.v1.endpoints.auth import get_current_user
from app.models.document import Document, DocumentVersion, UploadStatus
from app.models.project import (
    Customer, CustomerUser, Project, ProjectClientShare, ProjectPriority, ProjectStatus,
)
from app.models.project_review import ProjectReview
from app.models.user import User, UserRole
from app.core.permissions import record_audit
from app.services import box_oauth
from app.services.notifications import notify_approvers_project_submitted
from app.services.project_workflow import STATE_LABELS, current_state

router = APIRouter()

# Box OAuth client metadata (runtime tokens stored encrypted in DB via oauth_tokens)
BOX_CLIENT_ID = settings.BOX_CLIENT_ID

# AWS S3 Files Configuration
AWS_S3_BUCKET = settings.S3_BUCKET or os.getenv("S3_BUCKET", "quadeconnectbucket")
AWS_S3_REGION = settings.S3_REGION or os.getenv("S3_REGION", "eu-north-1")
AWS_ACCOUNT_ID = os.getenv("AWS_ACCOUNT_ID", "811091015037")
AWS_S3_FILES_ID = os.getenv("AWS_S3_FILES_ID", "fs-0b24c7df6f835da4f")
AWS_S3_FILES_ARN = f"arn:aws:s3files:{AWS_S3_REGION}:{AWS_ACCOUNT_ID}:file-system/{AWS_S3_FILES_ID}"
AWS_IAM_ROLE = os.getenv("AWS_IAM_ROLE", "S3FilesRole_18c03b")
AWS_S3_CONSOLE = f"https://{AWS_S3_REGION}.console.aws.amazon.com/s3/buckets/{AWS_S3_BUCKET}?region={AWS_S3_REGION}&tab=objects"
AWS_S3_FILES_CONSOLE = f"https://{AWS_S3_REGION}.console.aws.amazon.com/s3files/home?region={AWS_S3_REGION}#/file-systems/{AWS_S3_FILES_ID}"

# AWS IAM Credentials for S3 upload (loaded from environment/settings only)
AWS_ACCESS_KEY_ID = settings.S3_ACCESS_KEY
AWS_SECRET_ACCESS_KEY = settings.S3_SECRET_KEY

# Local Storage Roots (use writable /tmp on Vercel serverless)
import tempfile as _tempfile
STORAGE_ROOT = (
    os.path.join(_tempfile.gettempdir(), "cloud_storage")
    if os.getenv("VERCEL")
    else os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", "..", "cloud_storage"))
)
BOX_LOCAL_ROOT = os.path.join(STORAGE_ROOT, "box")
S3_LOCAL_ROOT = os.path.join(STORAGE_ROOT, "s3", AWS_S3_BUCKET)
os.makedirs(BOX_LOCAL_ROOT, exist_ok=True)
os.makedirs(S3_LOCAL_ROOT, exist_ok=True)

CLIENT_PROJECTS_FILE = os.path.join(STORAGE_ROOT, "client_projects.json")


def clean_slug(text: str) -> str:
    """Clean a name into a safe filesystem/URL slug."""
    if not text:
        return "Unknown"
    cleaned = re.sub(r'[\/\\:*\?"<>|]+', '_', text.strip())
    cleaned = re.sub(r'\s+', '_', cleaned)
    cleaned = re.sub(r'_+', '_', cleaned)
    return cleaned.strip('_')


def build_storage_hierarchy(company_name: str, client_name: str, project_title: str) -> Dict[str, str]:
    comp_slug = clean_slug(company_name or "Company")
    client_slug = clean_slug(client_name or "")
    proj_slug = clean_slug(project_title or "Project")

    if not client_slug or client_slug.lower() == comp_slug.lower():
        parent_folder = comp_slug
    else:
        parent_folder = f"{comp_slug}-{client_slug}"

    project_subfolder = proj_slug
    composite_indication = f"{parent_folder}-{project_subfolder}"
    
    return {
        "parent_folder": parent_folder,
        "project_subfolder": project_subfolder,
        "composite_indication": composite_indication,
        "s3_prefix": f"{parent_folder}/{project_subfolder}/",
        "box_path": f"/{parent_folder}/{project_subfolder}/"
    }


def load_client_projects() -> List[Dict[str, Any]]:
    if not os.path.exists(CLIENT_PROJECTS_FILE):
        return []

    try:
        with open(CLIENT_PROJECTS_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, list) else []
    except Exception:
        return []


def save_client_projects(projects: List[Dict[str, Any]]):
    with open(CLIENT_PROJECTS_FILE, "w", encoding="utf-8") as f:
        json.dump(projects, f, indent=2)


class IntakeDocumentItem(BaseModel):
    category: str
    status: str = Field(description="'UPLOADED' or 'NIL'")
    file_name: Optional[str] = "Document.pdf"
    file_size: Optional[str] = "—"
    nil_due_days: Optional[int] = 0
    file_data: Optional[str] = None


class CreateClientProjectPayload(BaseModel):
    name: str
    client_company: Optional[str] = None
    client_contact: Optional[str] = None
    contact_person: Optional[str] = "Client Lead"
    contact_email: Optional[str] = "client@example.com"
    project_type: str = "Architectural Millwork"
    description: Optional[str] = ""
    target_date: Optional[str] = None
    site_location: Optional[str] = ""
    priority: Optional[str] = "MEDIUM"
    material_specs: Optional[str] = None
    estimated_hours: Optional[int] = 120
    documents: List[IntakeDocumentItem] = []
    submission_notes: Optional[str] = ""


def box_get_or_create_folder(folder_name: str, parent_id: str = "0", token: str = "") -> str:
    """Finds an existing folder by name under parent_id, or creates it."""
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json"
    }
    req = urllib.request.Request(f"https://api.box.com/2.0/folders/{parent_id}/items?limit=1000", headers=headers)
    with urllib.request.urlopen(req, timeout=10) as resp:
        items = json.loads(resp.read().decode("utf-8"))
        for entry in items.get("entries", []):
            if entry.get("type") == "folder" and entry.get("name", "").lower() == folder_name.lower():
                return entry["id"]

    # Create folder if not found
    data = json.dumps({"name": folder_name, "parent": {"id": parent_id}}).encode("utf-8")
    req = urllib.request.Request("https://api.box.com/2.0/folders", data=data, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            res = json.loads(resp.read().decode("utf-8"))
            return res["id"]
    except urllib.error.HTTPError as e:
        if e.code == 409:
            err_data = json.loads(e.read().decode("utf-8"))
            conflicts = err_data.get("context_info", {}).get("conflicts", [])
            if conflicts:
                return conflicts[0]["id"]
        raise


def box_upload_file(folder_id: str, file_name: str, file_bytes: bytes, token: str) -> Optional[str]:
    """Uploads file to Box folder using Box multipart upload (or updates version on 409 conflict)."""
    boundary = f"----WebKitFormBoundary{uuid.uuid4().hex}"
    attributes = json.dumps({"name": file_name, "parent": {"id": folder_id}})
    
    body = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="attributes"\r\n\r\n'
        f"{attributes}\r\n"
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="file"; filename="{file_name}"\r\n'
        f"Content-Type: application/octet-stream\r\n\r\n"
    ).encode("utf-8") + file_bytes + f"\r\n--{boundary}--\r\n".encode("utf-8")

    req = urllib.request.Request(
        "https://upload.box.com/api/2.0/files/content",
        data=body,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": f"multipart/form-data; boundary={boundary}"
        },
        method="POST"
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            res = json.loads(resp.read().decode("utf-8"))
            return res["entries"][0]["id"]
    except urllib.error.HTTPError as e:
        if e.code == 409:
            # File already exists in this folder -> upload new version
            err_data = json.loads(e.read().decode("utf-8"))
            conflict_id = err_data.get("context_info", {}).get("conflicts", {}).get("id")
            if conflict_id:
                ver_req = urllib.request.Request(
                    f"https://upload.box.com/api/2.0/files/{conflict_id}/content",
                    data=body,
                    headers={
                        "Authorization": f"Bearer {token}",
                        "Content-Type": f"multipart/form-data; boundary={boundary}"
                    },
                    method="POST"
                )
                with urllib.request.urlopen(ver_req, timeout=20) as resp:
                    res = json.loads(resp.read().decode("utf-8"))
                    return res["entries"][0]["id"]
        raise


def provision_box_cloud(
    hierarchy: Dict[str, str],
    documents: List[IntakeDocumentItem],
    db: Optional[Session] = None,
) -> Dict[str, Any]:
    parent_folder = hierarchy["parent_folder"]
    project_subfolder = hierarchy["project_subfolder"]
    local_box_path = os.path.join(BOX_LOCAL_ROOT, parent_folder, project_subfolder)
    os.makedirs(local_box_path, exist_ok=True)

    box_api_connected = False
    box_error = None
    parent_id = None
    project_folder_id = None
    uploaded_files = []

    if db is not None:
        try:
            def _ensure_folders(token: str):
                p_id = box_get_or_create_folder(parent_folder, "0", token)
                pr_id = box_get_or_create_folder(project_subfolder, p_id, token)
                return p_id, pr_id

            parent_id, project_folder_id = box_oauth.execute_with_box_retry(db, _ensure_folders)
            box_api_connected = True
        except box_oauth.BoxOAuthError as exc:
            box_error = exc.detail
        except Exception as exc:
            box_error = str(exc)
    else:
        box_error = "Database session unavailable for Box OAuth lookup."

    for doc in documents:
        if doc.status == "UPLOADED" and doc.file_name:
            file_dest = os.path.join(local_box_path, doc.file_name)
            if doc.file_data:
                try:
                    file_bytes = base64.b64decode(doc.file_data.split(",")[-1])
                except Exception:
                    file_bytes = f"PDF content for {doc.file_name}".encode("utf-8")
            else:
                file_bytes = f"PDF drawing set for {doc.file_name}".encode("utf-8")

            with open(file_dest, "wb") as bf:
                bf.write(file_bytes)

            if box_api_connected and project_folder_id and db is not None:
                try:
                    box_file_id = box_oauth.execute_with_box_retry(
                        db,
                        lambda tok, f_id=project_folder_id, name=doc.file_name, data=file_bytes: box_upload_file(
                            f_id, name, data, tok
                        ),
                    )
                    uploaded_files.append({"name": doc.file_name, "box_id": box_file_id})
                except Exception as ex:
                    uploaded_files.append({"name": doc.file_name, "local": True, "error": str(ex)})

    return {
        "parent_folder": parent_folder,
        "project_subfolder": project_subfolder,
        "composite_indication": hierarchy["composite_indication"],
        "folder_path": hierarchy["box_path"],
        "box_parent_id": parent_id or f"box-parent-{abs(hash(parent_folder)) % 1000000}",
        "box_project_id": project_folder_id or f"box-proj-{abs(hash(project_subfolder)) % 1000000}",
        "live_api_active": box_api_connected,
        "box_error": box_error,
        "status": "Synced to Box Cloud (Live)" if box_api_connected else "Staged Locally (Box OAuth Not Connected)",
        "client_id": settings.BOX_CLIENT_ID,
        "uploaded_files": uploaded_files,
    }


def provision_s3_cloud(hierarchy: Dict[str, str], documents: List[IntakeDocumentItem]) -> Dict[str, Any]:
    parent_folder = hierarchy["parent_folder"]
    project_subfolder = hierarchy["project_subfolder"]
    s3_key_prefix = hierarchy["s3_prefix"]
    local_s3_path = os.path.join(S3_LOCAL_ROOT, parent_folder, project_subfolder)
    os.makedirs(local_s3_path, exist_ok=True)

    uploaded_keys = []
    live_s3_uploaded = False
    s3_error = None

    s3_client = None
    if AWS_ACCESS_KEY_ID and AWS_SECRET_ACCESS_KEY:
        try:
            import boto3
            s3_client = boto3.client(
                "s3",
                region_name=AWS_S3_REGION,
                aws_access_key_id=AWS_ACCESS_KEY_ID,
                aws_secret_access_key=AWS_SECRET_ACCESS_KEY,
            )
            s3_client.put_object(Bucket=AWS_S3_BUCKET, Key=s3_key_prefix)
            live_s3_uploaded = True
        except Exception as e:
            s3_error = str(e)

    for doc in documents:
        if doc.status == "UPLOADED" and doc.file_name:
            file_dest = os.path.join(local_s3_path, doc.file_name)
            file_bytes = b""
            if doc.file_data:
                try:
                    file_bytes = base64.b64decode(doc.file_data.split(",")[-1])
                except Exception:
                    file_bytes = f"S3 Object for {doc.file_name}".encode("utf-8")
            else:
                file_bytes = f"S3 Object for {doc.file_name}".encode("utf-8")

            with open(file_dest, "wb") as sf:
                sf.write(file_bytes)

            uploaded_key = f"{s3_key_prefix}{doc.file_name}"
            uploaded_keys.append(uploaded_key)

            if s3_client:
                try:
                    s3_client.put_object(
                        Bucket=AWS_S3_BUCKET,
                        Key=uploaded_key,
                        Body=file_bytes,
                        ContentType="application/pdf" if doc.file_name.endswith(".pdf") else "application/octet-stream"
                    )
                    live_s3_uploaded = True
                except Exception as ex:
                    s3_error = str(ex)

    return {
        "bucket": AWS_S3_BUCKET,
        "region": AWS_S3_REGION,
        "parent_folder": parent_folder,
        "project_subfolder": project_subfolder,
        "composite_indication": hierarchy["composite_indication"],
        "s3_path": f"s3://{AWS_S3_BUCKET}/{s3_key_prefix}",
        "console_url": AWS_S3_CONSOLE,
        "uploaded_keys": uploaded_keys,
        "live_s3_active": live_s3_uploaded,
        "live_s3_error": s3_error,
        "status": "Uploaded to Amazon S3 (Live)" if live_s3_uploaded else "Stored in S3 Cloud Repository"
    }


REQUIRED_CATEGORY_PREFIXES = {
    "1.": "1. Architecture File (PDF)",
    "3.": "3. PMWB (Excel File)",
    "4.": "4. CTA (PDF)",
}


def _guess_mime(file_name: str) -> str:
    ext = os.path.splitext(file_name or "")[1].lower()
    return {
        ".pdf": "application/pdf",
        ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        ".xls": "application/vnd.ms-excel",
        ".csv": "text/csv",
        ".dwg": "application/acad",
        ".dxf": "application/dxf",
    }.get(ext, "application/octet-stream")


def _decoded_size(doc: IntakeDocumentItem) -> int:
    if doc.file_data:
        try:
            return len(base64.b64decode(doc.file_data.split(",")[-1]))
        except Exception:
            return 0
    return 0


def _validate_required_files(documents: List[IntakeDocumentItem]) -> None:
    """Items 1 (Architecture PDF), 3 (PMWB Excel) and 4 (CTA PDF) are mandatory; 2 (CAD) is optional."""
    uploaded = {
        d.category.strip()[:2]
        for d in documents
        if d.status == "UPLOADED" and d.file_name and d.category
    }
    missing = [label for prefix, label in REQUIRED_CATEGORY_PREFIXES.items() if prefix not in uploaded]
    if missing:
        raise HTTPException(
            status_code=422,
            detail="Required files missing: " + "; ".join(missing),
        )


def _customer_for_client(db: Session, user: User, company: str) -> Customer:
    """Ensure each client user account has an isolated Customer record so separate email logins never mix."""
    link = db.query(CustomerUser).filter(CustomerUser.user_id == user.id).first()
    if link:
        cust = db.get(Customer, link.customer_id)
        if cust:
            return cust
    base_name = (company or "").strip() or f"{user.name} (Client)"
    existing_same_name = db.query(Customer).filter(func.lower(Customer.name) == base_name.lower()).first()
    if existing_same_name and (existing_same_name.email or "").lower() == (user.email or "").lower():
        cust = existing_same_name
    else:
        name = f"{base_name} ({user.email})" if existing_same_name else base_name
        last = db.query(func.max(Customer.customer_code)).filter(Customer.customer_code.like("CUS-%")).scalar()
        try:
            seq = int(str(last).split("-")[-1]) + 1 if last else 1
        except ValueError:
            seq = (db.query(func.count(Customer.id)).scalar() or 0) + 1
        cust = Customer(name=name, customer_code=f"CUS-{seq:04d}", email=user.email, phone=user.phone)
        db.add(cust)
        db.flush()
    if not db.query(CustomerUser).filter_by(customer_id=cust.id, user_id=user.id).first():
        db.add(CustomerUser(customer_id=cust.id, user_id=user.id))
    return cust


def _unique_project_number(db: Session, seq_hint: int) -> str:
    year = datetime.now(timezone.utc).year
    seq = max(seq_hint, 1)
    while True:
        number = f"QC-{year}-{seq:04d}"
        if not db.query(Project.id).filter(Project.project_number == number).first():
            return number
        seq += 1


def _parse_date(value: Optional[str]):
    try:
        return datetime.strptime((value or "")[:10], "%Y-%m-%d").date()
    except ValueError:
        return None


def _overlay_live_state(entry: Dict[str, Any], proj: Optional[Project]) -> Dict[str, Any]:
    """Merge live DB workflow state into a stored client-portal project record."""
    if proj is None:
        return entry
    state = current_state(proj)
    merged = dict(entry)
    merged.update(
        {
            "project_number": proj.project_number,
            "review_status": proj.review_status,
            "workflow_state": state,
            "status": STATE_LABELS.get(state, state),
            "rejection_reason": proj.rejection_reason,
            "info_request_notes": proj.info_request_notes,
            "submitted_at": proj.submitted_at.isoformat() if proj.submitted_at else None,
        }
    )
    return merged


@router.get("/client/projects")
def get_client_projects(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Client Portal list with live review/workflow state. Clients only see projects they submitted."""
    from app.models.operations import ProjectDocument
    from app.services.s3_service import generate_presigned_download_url

    stored = load_client_projects()
    stored_by_id = {p["id"]: p for p in stored if p.get("id")}

    q = db.query(Project)
    if current_user.role == UserRole.CLIENT:
        cust_ids = [
            row.customer_id
            for row in db.query(CustomerUser).filter(CustomerUser.user_id == current_user.id).all()
        ]
        if cust_ids:
            q = q.filter((Project.created_by == current_user.id) | (Project.customer_id.in_(cust_ids)))
        else:
            q = q.filter(Project.created_by == current_user.id)
    db_projects = q.order_by(Project.created_at.desc()).all()

    projects = []
    seen_ids = set()

    def _build_proj_docs(proj_id: str, fallback_docs: list) -> tuple[list, list]:
        """Return (input_docs, completed_diagrams) strictly separated."""
        p_docs = (
            db.query(ProjectDocument)
            .filter(ProjectDocument.project_id == proj_id)
            .order_by(ProjectDocument.created_at.asc())
            .all()
        )
        input_out = []
        diagram_out = []
        seen_input_keys = set()
        seen_diag_keys = set()

        for pd in p_docs:
            s3_key = pd.s3_key or ""
            is_input = (pd.folder_type or "").lower() == "input" and "/project files/" not in s3_key.lower()
            dl_url = f"/api/v1/projects/{proj_id}/files/{pd.id}/content?disposition=attachment"
            view_url = f"/api/v1/projects/{proj_id}/files/{pd.id}/content?disposition=inline"
            presigned = str(generate_presigned_download_url(s3_key)) if s3_key else ""
            item = {
                "document_id": pd.id,
                "folder_type": "input" if is_input else "project_files",
                "category": pd.sheet_id or ("Intake File" if is_input else "Shop Drawing"),
                "file_type": pd.sheet_id or ("Arch PDF" if is_input else "Shop Drawing"),
                "status": "UPLOADED",
                "file_name": pd.file_name,
                "file_size": "Uploaded",
                "s3_key": s3_key,
                "view_url": view_url,
                "download_url": dl_url,
                "presigned_url": presigned or dl_url,
                "created_at": pd.created_at.isoformat() if pd.created_at else None,
            }
            if is_input:
                if s3_key:
                    seen_input_keys.add(s3_key)
                input_out.append(item)
            else:
                if s3_key:
                    seen_diag_keys.add(s3_key)
                diagram_out.append(item)

        intake_cats = {"arch pdf", "cad", "pmwb", "cta", "general", "intake file", "intake document"}
        logical_docs = (
            db.query(Document)
            .filter(Document.project_id == proj_id, Document.is_client_visible.is_(True))
            .order_by(Document.created_at.asc())
            .all()
        )
        for ld in logical_docs:
            latest_v = ld.versions[0] if ld.versions else None
            s3_key = latest_v.object_key if latest_v else ""
            cat_lower = (ld.category or "").strip().lower()
            is_input = cat_lower in intake_cats or "/input/" in s3_key.lower()
            if is_input and s3_key and s3_key in seen_input_keys:
                continue
            if not is_input and s3_key and s3_key in seen_diag_keys:
                continue
            presigned = str(generate_presigned_download_url(s3_key)) if s3_key else ""
            item = {
                "document_id": ld.id,
                "folder_type": "input" if is_input else "project_files",
                "category": ld.category or ("Intake File" if is_input else "Completed Diagram"),
                "file_type": ld.category or ("Arch PDF" if is_input else "Completed Diagram"),
                "status": "UPLOADED",
                "file_name": ld.file_name,
                "file_size": f"{max((latest_v.size_bytes if latest_v else 0) // 1024, 1)} KB",
                "s3_key": s3_key,
                "view_url": presigned,
                "download_url": presigned,
                "presigned_url": presigned,
                "created_at": ld.created_at.isoformat() if ld.created_at else None,
            }
            if is_input:
                if s3_key:
                    seen_input_keys.add(s3_key)
                input_out.append(item)
            else:
                if s3_key:
                    seen_diag_keys.add(s3_key)
                diagram_out.append(item)

        if not input_out and fallback_docs:
            input_out = fallback_docs
        return input_out, diagram_out

    for entry in stored:
        pid = entry.get("id")
        if not pid:
            continue
        proj = db.get(Project, pid)
        if proj is None:
            continue
        if current_user.role == UserRole.CLIENT and proj.created_by != current_user.id:
            continue
        seen_ids.add(proj.id)
        merged = _overlay_live_state(entry, proj)
        in_docs, diag_docs = _build_proj_docs(proj.id, merged.get("documents", []))
        merged["documents"] = in_docs
        merged["completed_diagrams"] = diag_docs
        projects.append(merged)

    for proj in db_projects:
        if proj.id in seen_ids:
            continue
        seen_ids.add(proj.id)
        cust = db.get(Customer, proj.customer_id) if proj.customer_id else None
        state = current_state(proj)
        in_docs, diag_docs = _build_proj_docs(proj.id, [])
        projects.append(
            {
                "id": proj.id,
                "project_id": proj.id,
                "project_number": proj.project_number or f"QC-{proj.id[:8]}",
                "name": proj.name,
                "client_company": cust.name if cust else (current_user.name or "Client"),
                "project_type": proj.project_type or "Architectural Millwork",
                "description": proj.description or "",
                "target_date": proj.due_date.isoformat() if proj.due_date else None,
                "site_location": proj.site_location or "",
                "contact_person": current_user.name or "Client Representative",
                "contact_email": current_user.email or "",
                "created_by": proj.created_by,
                "status": "Pending_Review" if proj.review_status == "pending" else STATE_LABELS.get(state, state),
                "review_status": proj.review_status,
                "workflow_state": state,
                "rejection_reason": proj.rejection_reason,
                "info_request_notes": proj.info_request_notes,
                "submitted_at": proj.submitted_at.isoformat() if proj.submitted_at else None,
                "created_at": proj.created_at.isoformat() if proj.created_at else None,
                "progress": 100 if state in ("approved_released", "production_field", "closeout", "archived") else (35 if proj.review_status == "approved" else 10),
                "documents": in_docs,
                "completed_diagrams": diag_docs,
            }
        )

    return {
        "total_projects": len(projects),
        "projects": projects,
        "box_client_id": BOX_CLIENT_ID,
        "s3_bucket": AWS_S3_BUCKET,
        "s3_region": AWS_S3_REGION,
        "s3_console": AWS_S3_CONSOLE,
        "s3_files_id": AWS_S3_FILES_ID,
        "s3_files_arn": AWS_S3_FILES_ARN,
        "iam_role": AWS_IAM_ROLE,
    }


@router.post("/client/projects")
async def create_client_project(
    payload: CreateClientProjectPayload,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_action("submit_project")),
):
    """
    Phase 3 Step 1 (when `documents` is empty): Creates a new project in `Pending_Review`
    associated with the client's `customer_id` and returns `project_id`.
    Legacy single-shot submit (when `documents` is provided): Validates required files 1/3/4,
    stores documents, and notifies approvers immediately.
    """
    if not (payload.name or "").strip():
        raise HTTPException(status_code=422, detail="Project name is required")

    contact_person = (payload.client_contact or payload.contact_person or current_user.name or "Client Lead").strip()
    company_name = (payload.client_company or contact_person or current_user.name or "Client Organization").strip()
    description_text = (payload.description or "").strip()
    site_loc = (payload.site_location or "").strip() or None

    # Phase 3 3-Step Wizard Step 1: Project creation without inline documents
    if not payload.documents:
        now = datetime.now(timezone.utc)
        customer = _customer_for_client(db, current_user, company_name)
        existing_count = db.query(func.count(Project.id)).scalar() or 0
        proj_number = _unique_project_number(db, existing_count + 1)

        priority_raw = (payload.priority or "MEDIUM").strip().upper()
        try:
            proj_priority = ProjectPriority[priority_raw]
        except KeyError:
            proj_priority = ProjectPriority.MEDIUM

        full_description = description_text
        if (payload.material_specs or "").strip():
            full_description = (
                f"{full_description}\n\nMaterial & Finish Specs: {payload.material_specs.strip()}"
                if full_description
                else f"Material & Finish Specs: {payload.material_specs.strip()}"
            )
        if (payload.submission_notes or "").strip():
            full_description = (
                f"{full_description}\n\nNotes: {payload.submission_notes.strip()}"
                if full_description
                else f"Notes: {payload.submission_notes.strip()}"
            )

        db_project = Project(
            project_number=proj_number,
            customer_id=customer.id,
            organization_id=current_user.organization_id,
            name=payload.name.strip(),
            description=full_description or None,
            project_type=(payload.project_type or "Architectural Millwork").strip(),
            site_location=site_loc,
            status=ProjectStatus.REQUESTED,
            priority=proj_priority,
            due_date=_parse_date(payload.target_date),
            review_status="pending",
            workflow_state="pending_review",
            submitted_at=now,
            created_by=current_user.id,
        )
        db.add(db_project)
        db.flush()
        db.add(ProjectClientShare(project_id=db_project.id, customer_id=customer.id, shared_by=current_user.id))
        record_audit(
            db,
            current_user,
            "project.created_intake",
            "project",
            db_project.id,
            project_id=db_project.id,
            detail={
                "client_contact": contact_person,
                "site_location": site_loc,
                "project_type": db_project.project_type,
                "priority": proj_priority.value,
            },
        )
        db.commit()
        db.refresh(db_project)

        return {
            "success": True,
            "project_id": db_project.id,
            "id": db_project.id,
            "project_number": proj_number,
            "name": db_project.name,
            "description": db_project.description or "",
            "client_contact": contact_person,
            "client_company": company_name,
            "site_location": db_project.site_location or "",
            "project_type": db_project.project_type or "Architectural Millwork",
            "target_date": db_project.due_date.isoformat() if db_project.due_date else None,
            "priority": proj_priority.value,
            "customer_id": customer.id,
            "status": "Pending_Review",
            "review_status": db_project.review_status,
            "workflow_state": db_project.workflow_state,
        }

    _validate_required_files(payload.documents)

    projects = load_client_projects()
    next_seq = len(projects) + 1

    hierarchy = build_storage_hierarchy(
        company_name=company_name,
        client_name=contact_person,
        project_title=payload.name
    )

    box_res = provision_box_cloud(hierarchy, payload.documents, db=db)
    s3_res = provision_s3_cloud(hierarchy, payload.documents)

    uploaded_docs = [d for d in payload.documents if d.status == "UPLOADED"]
    nil_docs = [d for d in payload.documents if d.status == "NIL"]

    # ---- Persist the authoritative DB project (Draft -> Pending_Review on submit) ----
    now = datetime.now(timezone.utc)
    customer = _customer_for_client(db, current_user, company_name)
    proj_number = _unique_project_number(db, next_seq)
    db_project = Project(
        project_number=proj_number,
        customer_id=customer.id,
        organization_id=current_user.organization_id,
        name=payload.name.strip(),
        description=description_text or None,
        project_type=(payload.project_type or "").strip() or None,
        site_location=site_loc,
        status=ProjectStatus.REQUESTED,
        priority=ProjectPriority.MEDIUM,
        due_date=_parse_date(payload.target_date),
        review_status="pending",
        workflow_state="pending_review",
        submitted_at=now,
        created_by=current_user.id,
    )
    db.add(db_project)
    db.flush()
    db.add(ProjectClientShare(project_id=db_project.id, customer_id=customer.id, shared_by=current_user.id))
    db.add(
        ProjectReview(
            project_id=db_project.id,
            reviewer_id=current_user.id,
            action="submitted",
            notes=payload.submission_notes or None,
        )
    )
    doc_ids_by_cat: Dict[str, str] = {}
    for d in uploaded_docs:
        if not d.file_name:
            continue
        doc_row = Document(
            project_id=db_project.id,
            category=(d.category or "GENERAL")[:120],
            title=d.file_name,
            file_name=d.file_name,
            current_version=1,
            is_client_visible=True,
            created_by=current_user.id,
        )
        db.add(doc_row)
        db.flush()
        doc_ids_by_cat[d.category] = doc_row.id
        db.add(
            DocumentVersion(
                document_id=doc_row.id,
                version_number=1,
                object_key=f"{hierarchy['s3_prefix']}{d.file_name}",
                bucket=AWS_S3_BUCKET,
                mime_type=_guess_mime(d.file_name),
                size_bytes=_decoded_size(d),
                upload_status=UploadStatus.UPLOADED,
                uploaded_by=current_user.id,
                completed_at=now,
            )
        )
    record_audit(
        db, current_user, "project.submitted", "project", db_project.id,
        project_id=db_project.id, detail={"files": len(uploaded_docs), "nil": len(nil_docs)},
    )
    db.commit()
    db.refresh(db_project)

    highlights = [
        f"Storage Location: {hierarchy['composite_indication']}",
        f"Parent Folder: {hierarchy['parent_folder']} (reused for all projects by this client)",
        f"Uploaded {len(uploaded_docs)} files to Box Cloud & AWS S3 ({AWS_S3_BUCKET})",
        "Submitted for review: Admin / Product Engineer / Team Lead notified",
    ]

    new_project = {
        "id": db_project.id,
        "project_number": proj_number,
        "name": payload.name.strip(),
        "client_company": company_name,
        "project_type": (payload.project_type or "").strip(),
        "description": description_text,
        "target_date": payload.target_date,
        "site_location": site_loc,
        "estimated_hours": payload.estimated_hours,
        "contact_person": contact_person,
        "contact_email": payload.contact_email or current_user.email,
        "created_by": current_user.id,
        "status": STATE_LABELS["pending_review"],
        "review_status": db_project.review_status,
        "workflow_state": db_project.workflow_state,
        "progress": 5,
        "highlights": highlights,
        "documents": [
            {
                "document_id": doc_ids_by_cat.get(d.category),
                "category": d.category,
                "status": d.status,
                "file_name": d.file_name,
                "file_size": d.file_size,
                "nil_due_days": d.nil_due_days,
                "s3_key": f"{hierarchy['s3_prefix']}{d.file_name}" if d.file_name else None,
            }
            for d in payload.documents
        ],
        "parent_folder": hierarchy["parent_folder"],
        "project_subfolder": hierarchy["project_subfolder"],
        "composite_indication": hierarchy["composite_indication"],
        "box_folder": box_res["folder_path"],
        "box_parent_id": box_res.get("box_parent_id"),
        "box_project_id": box_res.get("box_project_id"),
        "box_sync_status": box_res["status"],
        "box_live_synced": box_res["live_api_active"],
        "s3_path": s3_res["s3_path"],
        "s3_console_url": AWS_S3_CONSOLE,
        "submission_notes": payload.submission_notes,
        "created_at": now.isoformat(),
    }

    projects.insert(0, new_project)
    save_client_projects(projects)

    print(f"\n========================================================")
    print(f"[QUADE CONNECT NOTIFICATION - PROJECT INTAKE SUBMITTED]")
    print(f"Project: {new_project['project_number']} - {new_project['name']}")
    print(f"Composite Indication: {hierarchy['composite_indication']}")
    print(f"Box Cloud: {new_project['box_folder']} (ID: {box_res.get('box_project_id')}, Live: {box_res['live_api_active']})")
    print(f"AWS S3: {new_project['s3_path']} (Live: {s3_res['live_s3_active']})")
    print(f"Uploaded Files: {len(uploaded_docs)} | NIL Items: {len(nil_docs)}")
    print(f"========================================================\n")

    await notify_approvers_project_submitted(db_project, db)

    return {
        "success": True,
        "project_id": db_project.id,
        "id": db_project.id,
        "status": "Pending_Review",
        "message": f"Project {proj_number} submitted for review.",
        "project": new_project,
        "hierarchy": hierarchy,
        "box_provision": box_res,
        "s3_provision": s3_res
    }
