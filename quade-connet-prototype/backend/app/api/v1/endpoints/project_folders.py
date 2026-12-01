"""S3 Folder Management & Presigned Upload APIs backed by ProjectFolder metadata."""

import re
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.v1.endpoints.auth import get_current_user
from app.core.database import get_db
from app.core.permissions import record_audit
from app.dependencies.auth import _normalize_role, require_project_access
from app.models.operations import ProjectFolder
from app.models.project import Customer, Project
from app.models.user import User
from app.services.s3_presign import S3PresignError, create_presigned_upload_url

router = APIRouter()

DEFAULT_PROJECT_FOLDERS = [
    "01_CLIENT_INPUT",
    "02_ARCHITECTURAL",
    "03_ENGINEERING",
    "04_INTERNAL_QC",
    "05_FORMAL_QC",
    "06_APPROVED",
    "07_CLIENT_SUBMITTAL",
]

FOLDER_EDIT_ROLES = {"admin", "product_engineer", "team_lead", "pm", "project_manager", "engineer", "qc", "qc_reviewer"}


def _slugify(raw: str, fallback: str = "item") -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", (raw or "").strip())
    cleaned = cleaned.strip("._-/")
    return cleaned or fallback


def _project_root_prefix(db: Session, project: Project) -> str:
    customer = db.get(Customer, project.customer_id) if project.customer_id else None
    client_slug = _slugify(customer.name if customer else "Client", "Client")
    proj_slug = _slugify(project.name or project.project_number or "Project", "Project")
    return f"{client_slug}-{proj_slug}"


def _serialize_folder(f: ProjectFolder) -> Dict[str, Any]:
    return {
        "id": f.id,
        "project_id": f.project_id,
        "name": f.name,
        "parent_id": f.parent_id,
        "s3_prefix": f.s3_prefix,
        "created_by": f.created_by,
        "created_at": f.created_at.isoformat() if f.created_at else None,
        "updated_at": f.updated_at.isoformat() if f.updated_at else None,
    }


def _ensure_default_folders(db: Session, project: Project, user_id: str) -> List[ProjectFolder]:
    existing = (
        db.query(ProjectFolder)
        .filter(
            ProjectFolder.project_id == project.id,
            ProjectFolder.is_deleted.is_(False),
        )
        .order_by(ProjectFolder.s3_prefix.asc())
        .all()
    )
    if existing:
        return existing

    root = _project_root_prefix(db, project)
    created: List[ProjectFolder] = []
    for name in DEFAULT_PROJECT_FOLDERS:
        folder = ProjectFolder(
            project_id=project.id,
            name=name,
            parent_id=None,
            s3_prefix=f"{root}/{name}/",
            is_deleted=False,
            created_by=user_id,
        )
        db.add(folder)
        created.append(folder)
    db.commit()
    return (
        db.query(ProjectFolder)
        .filter(
            ProjectFolder.project_id == project.id,
            ProjectFolder.is_deleted.is_(False),
        )
        .order_by(ProjectFolder.s3_prefix.asc())
        .all()
    )


class FolderCreatePayload(BaseModel):
    name: str
    parent_id: Optional[str] = None


class FolderUpdatePayload(BaseModel):
    name: Optional[str] = None
    parent_id: Optional[str] = None


class FolderUploadUrlPayload(BaseModel):
    file_name: str
    content_type: str = "application/pdf"


@router.get("/projects/{project_id}/folders")
async def list_project_folders(
    project_id: str,
    project: Project = Depends(require_project_access),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """List database-backed S3 folders for a project (clients only see 01_CLIENT_INPUT and 07_CLIENT_SUBMITTAL)."""
    folders = _ensure_default_folders(db, project, current_user.id)
    role_str = _normalize_role(current_user.role)
    if role_str == "client":
        folders = [
            f
            for f in folders
            if f.name in {"01_CLIENT_INPUT", "07_CLIENT_SUBMITTAL"}
            or f.s3_prefix.endswith("/01_CLIENT_INPUT/")
            or f.s3_prefix.endswith("/07_CLIENT_SUBMITTAL/")
        ]
    return [_serialize_folder(f) for f in folders]


@router.post("/projects/{project_id}/folders", status_code=status.HTTP_201_CREATED)
async def create_project_folder(
    project_id: str,
    payload: FolderCreatePayload,
    project: Project = Depends(require_project_access),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Create a new S3-backed folder generating prefix {client}-{project}/{folder_name}/."""
    role_str = _normalize_role(current_user.role)
    if role_str not in FOLDER_EDIT_ROLES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Clients cannot create internal engineering folders.",
        )

    raw_name = (payload.name or "").strip()
    if not raw_name or ".." in raw_name or "/" in raw_name or "\\" in raw_name:
        raise HTTPException(status_code=400, detail="Invalid folder name.")

    folder_slug = _slugify(raw_name, "folder")
    if payload.parent_id:
        parent = (
            db.query(ProjectFolder)
            .filter(
                ProjectFolder.id == payload.parent_id,
                ProjectFolder.project_id == project.id,
                ProjectFolder.is_deleted.is_(False),
            )
            .first()
        )
        if not parent:
            raise HTTPException(status_code=404, detail="Parent folder not found.")
        prefix = f"{parent.s3_prefix.rstrip('/')}/{folder_slug}/"
    else:
        root = _project_root_prefix(db, project)
        prefix = f"{root}/{folder_slug}/"

    dup = (
        db.query(ProjectFolder)
        .filter(
            ProjectFolder.project_id == project.id,
            ProjectFolder.s3_prefix == prefix,
            ProjectFolder.is_deleted.is_(False),
        )
        .first()
    )
    if dup:
        raise HTTPException(status_code=409, detail="A folder with this path already exists.")

    folder = ProjectFolder(
        project_id=project.id,
        name=raw_name,
        parent_id=payload.parent_id,
        s3_prefix=prefix,
        is_deleted=False,
        created_by=current_user.id,
    )
    db.add(folder)
    db.flush()

    record_audit(
        db,
        current_user,
        action="project_folder.created",
        entity_type="project_folder",
        entity_id=folder.id,
        project_id=project.id,
        detail={"name": folder.name, "s3_prefix": folder.s3_prefix},
    )
    db.commit()
    db.refresh(folder)
    return _serialize_folder(folder)


@router.patch("/projects/{project_id}/folders/{folder_id}")
async def update_project_folder(
    project_id: str,
    folder_id: str,
    payload: FolderUpdatePayload,
    project: Project = Depends(require_project_access),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Rename or move a project folder and update its S3 prefix."""
    if _normalize_role(current_user.role) not in FOLDER_EDIT_ROLES:
        raise HTTPException(status_code=403, detail="Not authorized to modify folders.")

    folder = (
        db.query(ProjectFolder)
        .filter(
            ProjectFolder.id == folder_id,
            ProjectFolder.project_id == project.id,
            ProjectFolder.is_deleted.is_(False),
        )
        .first()
    )
    if not folder:
        raise HTTPException(status_code=404, detail="Folder not found.")

    if payload.name is not None:
        new_name = payload.name.strip()
        if not new_name or ".." in new_name or "/" in new_name or "\\" in new_name:
            raise HTTPException(status_code=400, detail="Invalid folder name.")
        folder.name = new_name
        slug = _slugify(new_name, "folder")
        if folder.parent_id:
            parent = db.get(ProjectFolder, folder.parent_id)
            base = parent.s3_prefix.rstrip("/") if parent else _project_root_prefix(db, project)
        else:
            base = _project_root_prefix(db, project)
        folder.s3_prefix = f"{base}/{slug}/"

    record_audit(
        db,
        current_user,
        action="project_folder.updated",
        entity_type="project_folder",
        entity_id=folder.id,
        project_id=project.id,
        detail={"name": folder.name, "s3_prefix": folder.s3_prefix},
    )
    db.commit()
    db.refresh(folder)
    return _serialize_folder(folder)


@router.delete("/projects/{project_id}/folders/{folder_id}")
async def delete_project_folder(
    project_id: str,
    folder_id: str,
    project: Project = Depends(require_project_access),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Soft-delete a project folder."""
    if _normalize_role(current_user.role) not in FOLDER_EDIT_ROLES:
        raise HTTPException(status_code=403, detail="Not authorized to delete folders.")

    folder = (
        db.query(ProjectFolder)
        .filter(
            ProjectFolder.id == folder_id,
            ProjectFolder.project_id == project.id,
            ProjectFolder.is_deleted.is_(False),
        )
        .first()
    )
    if not folder:
        raise HTTPException(status_code=404, detail="Folder not found.")

    folder.is_deleted = True
    record_audit(
        db,
        current_user,
        action="project_folder.deleted",
        entity_type="project_folder",
        entity_id=folder.id,
        project_id=project.id,
        detail={"name": folder.name, "s3_prefix": folder.s3_prefix},
    )
    db.commit()
    return {"status": "deleted", "folder_id": folder.id}


@router.post("/projects/{project_id}/folders/{folder_id}/upload-url")
async def generate_folder_presigned_upload_url(
    project_id: str,
    folder_id: str,
    payload: FolderUploadUrlPayload,
    project: Project = Depends(require_project_access),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Generate a presigned S3 PUT URL directly under the folder's s3_prefix."""
    folder = (
        db.query(ProjectFolder)
        .filter(
            ProjectFolder.id == folder_id,
            ProjectFolder.project_id == project.id,
            ProjectFolder.is_deleted.is_(False),
        )
        .first()
    )
    if not folder:
        raise HTTPException(status_code=404, detail="Folder not found.")

    safe_file = _slugify(payload.file_name, "document.pdf")
    s3_key = f"{folder.s3_prefix.rstrip('/')}/{safe_file}"
    try:
        upload_url, _bucket, ttl = create_presigned_upload_url(
            s3_key,
            content_type=payload.content_type or "application/pdf",
        )
        storage_mode = "s3"
    except S3PresignError:
        upload_url = f"/api/v1/projects/{project.id}/documents/local-upload?s3_key={s3_key}"
        ttl = 900
        storage_mode = "local"
    return {
        "folder_id": folder.id,
        "s3_prefix": folder.s3_prefix,
        "s3_key": s3_key,
        "upload_url": upload_url,
        "storage_mode": storage_mode,
        "method": "PUT",
        "expires_in_seconds": ttl,
    }
