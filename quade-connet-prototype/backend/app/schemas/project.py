from datetime import date, datetime
from typing import Optional
from pydantic import BaseModel, ConfigDict, Field
from app.models.project import ProjectStatus, ProjectPriority, ProjectRole


class CustomerCreate(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    email: Optional[str] = None
    phone: Optional[str] = None
    billing_address: Optional[str] = None


class CustomerResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    name: str
    customer_code: str
    email: Optional[str] = None
    phone: Optional[str] = None
    billing_address: Optional[str] = None
    status: str
    created_at: Optional[datetime] = None


class CustomerUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=255)
    email: Optional[str] = None
    phone: Optional[str] = None
    billing_address: Optional[str] = None
    status: Optional[str] = None


class ProjectCreate(BaseModel):
    customer_id: str
    name: str = Field(min_length=1, max_length=255)
    description: Optional[str] = None
    project_type: Optional[str] = None
    site_location: Optional[str] = None
    priority: ProjectPriority = ProjectPriority.MEDIUM
    manager_id: Optional[str] = None
    start_date: Optional[date] = None
    due_date: Optional[date] = None
    contract_value: Optional[float] = None
    budget: Optional[float] = None


class ProjectUpdate(BaseModel):
    version: int  # required: optimistic concurrency
    name: Optional[str] = Field(default=None, min_length=1, max_length=255)
    description: Optional[str] = None
    project_type: Optional[str] = None
    site_location: Optional[str] = None
    priority: Optional[ProjectPriority] = None
    manager_id: Optional[str] = None
    start_date: Optional[date] = None
    due_date: Optional[date] = None
    contract_value: Optional[float] = None
    budget: Optional[float] = None


class ProjectTransition(BaseModel):
    to_status: ProjectStatus
    version: int


class MemberAdd(BaseModel):
    user_id: str
    project_role: ProjectRole = ProjectRole.VIEWER


class ClientShareRequest(BaseModel):
    customer_id: str


class ClientUserLink(BaseModel):
    user_id: str


class ArchiveRequest(BaseModel):
    version: Optional[int] = None

