from datetime import datetime
from typing import Dict, List, Optional
from pydantic import BaseModel, ConfigDict, Field
from app.models.document import UploadStatus


class DocumentUploadInitRequest(BaseModel):
    project_id: Optional[str] = None
    document_id: Optional[str] = None
    file_name: str = Field(..., min_length=1, max_length=255)
    title: Optional[str] = Field(default=None, max_length=255)
    category: str = Field(default="GENERAL", max_length=120)
    mime_type: str = Field(default="application/pdf", max_length=150)
    size_bytes: int = Field(..., gt=0)
    is_client_visible: bool = True


class DocumentUploadInitResponse(BaseModel):
    document_id: str
    version_id: str
    project_id: str
    version_number: int
    file_name: str
    mime_type: str
    upload_url: str
    upload_method: str = "PUT"
    required_headers: Dict[str, str]
    expires_in_seconds: int


class DocumentUploadCompleteRequest(BaseModel):
    version_id: Optional[str] = None
    size_bytes: Optional[int] = Field(default=None, ge=0)
    sha256_checksum: Optional[str] = Field(default=None, max_length=128)


class DocumentVersionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    version_number: int
    mime_type: str
    size_bytes: int
    sha256_checksum: Optional[str] = None
    upload_status: UploadStatus
    uploaded_by: str
    created_at: datetime
    completed_at: Optional[datetime] = None


class DocumentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    project_id: str
    category: str
    title: str
    file_name: str
    current_version: int
    is_client_visible: bool
    created_by: str
    created_at: datetime
    updated_at: datetime
    latest_version: Optional[DocumentVersionResponse] = None
    versions: List[DocumentVersionResponse] = []


class DocumentDownloadUrlResponse(BaseModel):
    document_id: str
    version_id: str
    version_number: int
    file_name: str
    mime_type: str
    size_bytes: int
    download_url: str
    disposition: str
    expires_in_seconds: int
