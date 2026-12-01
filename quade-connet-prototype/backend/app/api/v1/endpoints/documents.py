from datetime import datetime, timezone
from typing import List, Optional
import uuid
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.api.v1.endpoints.auth import get_current_user
from app.core.database import get_db
from app.core.permissions import (
    can_manage_project,
    get_project_or_404,
    is_client,
    record_audit,
)
from app.models.document import Document, DocumentVersion, UploadStatus
from app.models.user import User
from app.schemas.document import (
    DocumentDownloadUrlResponse,
    DocumentResponse,
    DocumentUploadCompleteRequest,
    DocumentUploadInitRequest,
    DocumentUploadInitResponse,
    DocumentVersionResponse,
)
from app.services import s3_presign

router = APIRouter()


def _serialize_document(doc: Document) -> DocumentResponse:
    versions = sorted(doc.versions or [], key=lambda v: v.version_number, reverse=True)
    uploaded_versions = [v for v in versions if v.upload_status == UploadStatus.UPLOADED]
    latest = uploaded_versions[0] if uploaded_versions else (versions[0] if versions else None)
    return DocumentResponse(
        id=doc.id,
        project_id=doc.project_id,
        category=doc.category,
        title=doc.title,
        file_name=doc.file_name,
        current_version=doc.current_version,
        is_client_visible=doc.is_client_visible,
        created_by=doc.created_by,
        created_at=doc.created_at,
        updated_at=doc.updated_at,
        latest_version=DocumentVersionResponse.model_validate(latest) if latest else None,
        versions=[DocumentVersionResponse.model_validate(v) for v in versions],
    )


def _get_document_with_access(
    db: Session,
    current_user: User,
    document_id: str,
) -> tuple[Document, object]:
    doc = db.query(Document).filter(Document.id == document_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")
    project = get_project_or_404(db, current_user, doc.project_id)
    if is_client(current_user) and not doc.is_client_visible:
        raise HTTPException(status_code=404, detail="Document not found")
    return doc, project


def _handle_upload_init(
    db: Session,
    current_user: User,
    project_id: str,
    payload: DocumentUploadInitRequest,
) -> DocumentUploadInitResponse:
    project = get_project_or_404(db, current_user, project_id)

    try:
        safe_name = s3_presign.validate_upload_request(
            file_name=payload.file_name,
            mime_type=payload.mime_type,
            size_bytes=payload.size_bytes,
        )
    except s3_presign.S3PresignError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail)

    if payload.document_id:
        doc = db.query(Document).filter(Document.id == payload.document_id).first()
        if not doc or doc.project_id != project.id:
            raise HTTPException(status_code=404, detail="Target document not found in this project")
        max_ver = (
            db.query(func.max(DocumentVersion.version_number))
            .filter(DocumentVersion.document_id == doc.id)
            .scalar()
        ) or 0
        next_version = int(max_ver) + 1
    else:
        doc_id = str(uuid.uuid4())
        next_version = 1
        doc = Document(
            id=doc_id,
            project_id=project.id,
            category=payload.category.strip() or "GENERAL",
            title=(payload.title or safe_name).strip(),
            file_name=safe_name,
            current_version=1,
            is_client_visible=True if is_client(current_user) else payload.is_client_visible,
            created_by=current_user.id,
        )
        db.add(doc)
        db.flush()

    object_key = s3_presign.build_object_key(
        project_id=project.id,
        document_id=doc.id,
        version_number=next_version,
        safe_file_name=safe_name,
    )

    try:
        upload_url, bucket, ttl = s3_presign.create_presigned_upload_url(
            object_key=object_key,
            content_type=payload.mime_type,
        )
    except s3_presign.S3PresignError as exc:
        db.rollback()
        raise HTTPException(status_code=exc.status_code, detail=exc.detail)

    version = DocumentVersion(
        id=str(uuid.uuid4()),
        document_id=doc.id,
        version_number=next_version,
        object_key=object_key,
        bucket=bucket,
        mime_type=payload.mime_type,
        size_bytes=payload.size_bytes,
        upload_status=UploadStatus.PENDING,
        uploaded_by=current_user.id,
    )
    db.add(version)

    record_audit(
        db,
        current_user,
        action="document.upload_initiated",
        entity_type="document",
        entity_id=doc.id,
        project_id=project.id,
        detail={
            "file_name": safe_name,
            "version_number": next_version,
            "size_bytes": payload.size_bytes,
            "mime_type": payload.mime_type,
        },
    )
    db.commit()

    return DocumentUploadInitResponse(
        document_id=doc.id,
        version_id=version.id,
        project_id=project.id,
        version_number=next_version,
        file_name=safe_name,
        mime_type=payload.mime_type,
        upload_url=upload_url,
        upload_method="PUT",
        required_headers={"Content-Type": payload.mime_type},
        expires_in_seconds=ttl,
    )


@router.post(
    "/documents/upload-init",
    response_model=DocumentUploadInitResponse,
    status_code=status.HTTP_201_CREATED,
)
def init_document_upload(
    payload: DocumentUploadInitRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Initialize direct-to-S3 document upload and issue a short-lived presigned PUT URL."""
    if not payload.project_id:
        raise HTTPException(status_code=422, detail="project_id is required")
    return _handle_upload_init(db, current_user, payload.project_id, payload)


@router.post(
    "/projects/{project_id}/documents/upload-init",
    response_model=DocumentUploadInitResponse,
    status_code=status.HTTP_201_CREATED,
)
def init_project_document_upload(
    project_id: str,
    payload: DocumentUploadInitRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Master-spec alias for initiating a project document presigned S3 upload."""
    return _handle_upload_init(db, current_user, project_id, payload)


@router.post("/documents/{document_id}/upload-complete", response_model=DocumentResponse)
def complete_document_upload(
    document_id: str,
    payload: Optional[DocumentUploadCompleteRequest] = None,
    verify_s3: bool = Query(default=False),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Mark a presigned direct-to-S3 upload completed and activate its document version."""
    doc, project = _get_document_with_access(db, current_user, document_id)

    req = payload or DocumentUploadCompleteRequest()
    query = db.query(DocumentVersion).filter(DocumentVersion.document_id == doc.id)
    if req.version_id:
        version = query.filter(DocumentVersion.id == req.version_id).first()
    else:
        version = query.order_by(DocumentVersion.version_number.desc()).first()

    if not version:
        raise HTTPException(status_code=404, detail="Document version not found")

    if version.uploaded_by != current_user.id and not can_manage_project(db, current_user, project):
        raise HTTPException(status_code=403, detail="Not permitted to complete this upload")

    verified_size = None
    if verify_s3:
        try:
            verified_size = s3_presign.verify_object_in_s3(version.bucket, version.object_key)
        except s3_presign.S3PresignError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail)

    version.upload_status = UploadStatus.UPLOADED
    if verified_size is not None:
        version.size_bytes = verified_size
    elif req.size_bytes is not None:
        version.size_bytes = req.size_bytes
    if req.sha256_checksum:
        version.sha256_checksum = req.sha256_checksum.strip()
    version.completed_at = datetime.now(timezone.utc)

    doc.current_version = version.version_number

    record_audit(
        db,
        current_user,
        action="document.uploaded",
        entity_type="document",
        entity_id=doc.id,
        project_id=doc.project_id,
        detail={
            "version_id": version.id,
            "version_number": version.version_number,
            "size_bytes": version.size_bytes,
            "sha256_checksum": version.sha256_checksum,
        },
    )
    db.commit()
    db.refresh(doc)
    return _serialize_document(doc)


@router.get("/projects/{project_id}/documents", response_model=List[DocumentResponse])
def list_project_documents(
    project_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """List documents registered for a project (filtered to visible items for clients)."""
    get_project_or_404(db, current_user, project_id)
    query = db.query(Document).filter(Document.project_id == project_id)
    if is_client(current_user):
        query = query.filter(Document.is_client_visible.is_(True))
    docs = query.order_by(Document.created_at.desc()).all()
    return [_serialize_document(doc) for doc in docs]


@router.get("/documents/{document_id}", response_model=DocumentResponse)
def get_document_metadata(
    document_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Retrieve document metadata and version history without leaking internal S3 object keys."""
    doc, _ = _get_document_with_access(db, current_user, document_id)
    return _serialize_document(doc)


@router.get("/documents/{document_id}/download-url", response_model=DocumentDownloadUrlResponse)
def get_document_download_url(
    document_id: str,
    version: Optional[int] = Query(default=None, ge=1),
    disposition: str = Query(default="inline"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Issue a short-lived S3 presigned GET URL (default 300s) for direct browser download/view."""
    doc, _ = _get_document_with_access(db, current_user, document_id)

    ver_query = db.query(DocumentVersion).filter(
        DocumentVersion.document_id == doc.id,
        DocumentVersion.upload_status == UploadStatus.UPLOADED,
    )
    if version is not None:
        target_ver = ver_query.filter(DocumentVersion.version_number == version).first()
    else:
        target_ver = ver_query.order_by(DocumentVersion.version_number.desc()).first()

    if not target_ver:
        raise HTTPException(
            status_code=409,
            detail="Document has no completed S3 upload version available for download.",
        )

    try:
        download_url, ttl = s3_presign.create_presigned_download_url(
            object_key=target_ver.object_key,
            file_name=doc.file_name,
            mime_type=target_ver.mime_type,
            bucket=target_ver.bucket,
            disposition=disposition,
        )
    except s3_presign.S3PresignError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail)

    record_audit(
        db,
        current_user,
        action="document.download_url_issued",
        entity_type="document",
        entity_id=doc.id,
        project_id=doc.project_id,
        detail={
            "version_number": target_ver.version_number,
            "disposition": disposition,
            "expires_in_seconds": ttl,
        },
    )
    db.commit()

    return DocumentDownloadUrlResponse(
        document_id=doc.id,
        version_id=target_ver.id,
        version_number=target_ver.version_number,
        file_name=doc.file_name,
        mime_type=target_ver.mime_type,
        size_bytes=target_ver.size_bytes,
        download_url=download_url,
        disposition=disposition,
        expires_in_seconds=ttl,
    )
