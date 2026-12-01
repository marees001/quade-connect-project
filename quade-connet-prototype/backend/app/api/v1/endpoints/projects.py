from datetime import datetime, timezone
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import or_, func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.permissions import (
    can_create_project, can_view_finance, get_project_or_404, is_client,
    record_audit, require_roles, strip_financial_fields, visible_projects_query,
)
from app.models.user import User, UserRole
from app.models.project import (
    Customer, Project, ProjectMember, CustomerUser, ProjectClientShare, AuditEvent,
    ProjectStatus, ProjectRole,
)
from app.schemas.project import (
    CustomerCreate, CustomerUpdate, CustomerResponse, ProjectCreate, ProjectUpdate, ProjectTransition,
    MemberAdd, ClientShareRequest, ClientUserLink, ArchiveRequest,
)
from app.api.v1.endpoints.auth import get_current_user

router = APIRouter()

STAGE_ORDER = [
    ProjectStatus.REQUESTED, ProjectStatus.ESTIMATING, ProjectStatus.AWARDED,
    ProjectStatus.PLANNING, ProjectStatus.ENGINEERING, ProjectStatus.QC,
    ProjectStatus.CLIENT_REVIEW, ProjectStatus.APPROVED, ProjectStatus.EXECUTION,
    ProjectStatus.CLOSEOUT, ProjectStatus.ARCHIVED,
]


def allowed_transition(src: ProjectStatus, dst: ProjectStatus) -> bool:
    """One stage forward or back; ARCHIVED only from CLOSEOUT and is final."""
    if src == ProjectStatus.ARCHIVED or src == dst:
        return False
    if dst == ProjectStatus.ARCHIVED:
        return src == ProjectStatus.CLOSEOUT
    return abs(STAGE_ORDER.index(src) - STAGE_ORDER.index(dst)) == 1


def serialize_project(p: Project, user: User, customer_name: Optional[str] = None) -> dict:
    data = {
        "id": p.id,
        "project_number": p.project_number,
        "customer_id": p.customer_id,
        "customer_name": customer_name,
        "name": p.name,
        "description": p.description,
        "project_type": p.project_type,
        "site_location": p.site_location,
        "status": p.status.value,
        "review_status": p.review_status,
        "workflow_state": p.workflow_state,
        "priority": p.priority.value,
        "manager_id": p.manager_id,
        "start_date": p.start_date.isoformat() if p.start_date else None,
        "due_date": p.due_date.isoformat() if p.due_date else None,
        "started_at": p.started_at.isoformat() if p.started_at else None,
        "progress": p.progress,
        "version": p.version,
        "updated_at": p.updated_at.isoformat() if p.updated_at else None,
    }
    # Commercial values are never present in the payload for unauthorized roles.
    if can_view_finance(user):
        cv = float(p.contract_value) if p.contract_value is not None else None
        bg = float(p.budget) if p.budget is not None else None
        data["contract_value"] = p.contract_value
        data["budget"] = p.budget
        data["turnover"] = cv
        data["profit_margin"] = (
            round(((cv - bg) / cv) * 100.0, 2)
            if (cv and cv > 0 and bg is not None)
            else None
        )
    return strip_financial_fields(data, user)


def _next_number(db: Session, prefix: str, model_col, width: int = 4) -> str:
    last = db.query(func.max(model_col)).filter(model_col.like(f"{prefix}%")).scalar()
    seq = int(last.split("-")[-1]) + 1 if last else 1
    return f"{prefix}{seq:0{width}d}"


# ------------------------------------------------------------------ customers
@router.post("/customers", response_model=CustomerResponse, status_code=201)
def create_customer(
    req: CustomerCreate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not can_create_project(user):
        raise HTTPException(status_code=403, detail="Insufficient permissions")
    dup = db.query(Customer).filter(func.lower(Customer.name) == req.name.strip().lower()).first()
    if dup:
        raise HTTPException(status_code=409, detail="A customer with this name already exists")
    for _ in range(3):
        customer = Customer(
            name=req.name.strip(), email=req.email, phone=req.phone,
            billing_address=req.billing_address,
            customer_code=_next_number(db, "CUS-", Customer.customer_code),
        )
        db.add(customer)
        try:
            db.flush()
            break
        except IntegrityError:
            db.rollback()
    else:
        raise HTTPException(status_code=500, detail="Could not allocate customer code")
    record_audit(db, user, "customer.created", "customer", customer.id, detail={"name": customer.name})
    db.commit()
    db.refresh(customer)
    return customer


@router.get("/customers", response_model=List[CustomerResponse])
def list_customers(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if is_client(user):
        ids = [r[0] for r in db.query(CustomerUser.customer_id).filter(CustomerUser.user_id == user.id)]
        return db.query(Customer).filter(Customer.id.in_(ids)).all() if ids else []
    return db.query(Customer).order_by(Customer.name).all()


@router.get("/customers/{customer_id}")
def get_customer_detail(
    customer_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if is_client(user):
        linked = db.query(CustomerUser).filter_by(customer_id=customer_id, user_id=user.id).first()
        if not linked:
            raise HTTPException(status_code=404, detail="Customer not found")
    customer = db.query(Customer).filter(Customer.id == customer_id).first()
    if not customer:
        raise HTTPException(status_code=404, detail="Customer not found")

    proj_rows = (
        visible_projects_query(db, user)
        .filter(Project.customer_id == customer.id)
        .order_by(Project.updated_at.desc())
        .all()
    )
    return {
        "id": customer.id,
        "name": customer.name,
        "customer_code": customer.customer_code,
        "email": customer.email,
        "phone": customer.phone,
        "billing_address": customer.billing_address,
        "status": customer.status,
        "created_at": customer.created_at.isoformat() if customer.created_at else None,
        "projects_count": len(proj_rows),
        "projects": [serialize_project(p, user, customer.name) for p in proj_rows],
    }


@router.patch("/customers/{customer_id}", response_model=CustomerResponse)
def update_customer(
    customer_id: str,
    req: CustomerUpdate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not can_create_project(user):
        raise HTTPException(status_code=403, detail="Insufficient permissions")
    customer = db.query(Customer).filter(Customer.id == customer_id).first()
    if not customer:
        raise HTTPException(status_code=404, detail="Customer not found")

    changes = req.model_dump(exclude_unset=True)
    if "name" in changes and changes["name"]:
        clean_name = changes["name"].strip()
        dup = (
            db.query(Customer)
            .filter(func.lower(Customer.name) == clean_name.lower(), Customer.id != customer.id)
            .first()
        )
        if dup:
            raise HTTPException(status_code=409, detail="A customer with this name already exists")
        changes["name"] = clean_name

    for field, value in changes.items():
        setattr(customer, field, value)

    record_audit(
        db,
        user,
        "customer.updated",
        "customer",
        customer.id,
        detail={"fields": sorted(changes.keys())},
    )
    db.commit()
    db.refresh(customer)
    return customer


@router.post("/customers/{customer_id}/users", status_code=201)
def link_client_user(
    customer_id: str,
    req: ClientUserLink,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    require_roles(user, {UserRole.ADMIN})
    customer = db.query(Customer).filter(Customer.id == customer_id).first()
    target = db.query(User).filter(User.id == req.user_id).first()
    if not customer or not target:
        raise HTTPException(status_code=404, detail="Customer or user not found")
    if target.role != UserRole.CLIENT:
        raise HTTPException(status_code=422, detail="Only CLIENT users can be linked to a customer")
    exists = db.query(CustomerUser).filter_by(customer_id=customer_id, user_id=target.id).first()
    if not exists:
        db.add(CustomerUser(customer_id=customer_id, user_id=target.id))
        record_audit(db, user, "customer.user_linked", "customer", customer_id, detail={"user_id": target.id})
        db.commit()
    return {"success": True}


# ------------------------------------------------------------------- projects
@router.post("/projects", status_code=201)
def create_project(
    req: ProjectCreate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not can_create_project(user):
        raise HTTPException(status_code=403, detail="Insufficient permissions")
    customer = db.query(Customer).filter(Customer.id == req.customer_id).first()
    if not customer:
        raise HTTPException(status_code=404, detail="Customer not found")
    if req.start_date and req.due_date and req.due_date < req.start_date:
        raise HTTPException(status_code=422, detail="due_date cannot be before start_date")

    manager_id = req.manager_id or (user.id if user.role == UserRole.PROJECT_MANAGER else None)
    if manager_id:
        mgr = db.query(User).filter(User.id == manager_id).first()
        if not mgr or mgr.role not in {UserRole.PROJECT_MANAGER, UserRole.ADMIN}:
            raise HTTPException(status_code=422, detail="manager_id must be a PROJECT_MANAGER or ADMIN user")

    prefix = f"QC-{datetime.now(timezone.utc).year}-"
    project = None
    for _ in range(3):
        project = Project(
            project_number=_next_number(db, prefix, Project.project_number),
            customer_id=customer.id, name=req.name.strip(), description=req.description,
            project_type=req.project_type, site_location=req.site_location,
            priority=req.priority, manager_id=manager_id,
            start_date=req.start_date, due_date=req.due_date,
            created_by=user.id,
            contract_value=req.contract_value if can_view_finance(user) else None,
            budget=req.budget if can_view_finance(user) else None,
        )
        db.add(project)
        try:
            db.flush()
            break
        except IntegrityError:
            db.rollback()
            project = None
    if project is None:
        raise HTTPException(status_code=500, detail="Could not allocate project number")

    if manager_id:
        db.add(ProjectMember(project_id=project.id, user_id=manager_id,
                             project_role=ProjectRole.MANAGER, granted_by=user.id))
    record_audit(db, user, "project.created", "project", project.id, project.id,
                 {"project_number": project.project_number})
    db.commit()
    db.refresh(project)
    return serialize_project(project, user, customer.name)


@router.get("/projects")
def list_projects(
    status_filter: Optional[ProjectStatus] = Query(default=None, alias="status"),
    customer_id: Optional[str] = None,
    q: Optional[str] = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Single source for Grid and Kanban (Kanban just groups by `status`)."""
    query = visible_projects_query(db, user)
    if status_filter:
        query = query.filter(Project.status == status_filter)
    if customer_id:
        query = query.filter(Project.customer_id == customer_id)
    if q:
        like = f"%{q.strip()}%"
        query = query.filter(or_(Project.name.ilike(like), Project.project_number.ilike(like)))
    total = query.count()
    rows = query.order_by(Project.updated_at.desc()).offset((page - 1) * page_size).limit(page_size).all()
    names = {c.id: c.name for c in db.query(Customer).filter(Customer.id.in_({r.customer_id for r in rows})).all()} if rows else {}
    return {
        "total": total, "page": page, "page_size": page_size,
        "items": [serialize_project(p, user, names.get(p.customer_id)) for p in rows],
    }


@router.get("/projects/{project_id}")
def get_project(project_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    project = get_project_or_404(db, user, project_id)
    customer = db.query(Customer).filter(Customer.id == project.customer_id).first()
    return serialize_project(project, user, customer.name if customer else None)


@router.patch("/projects/{project_id}")
def update_project(
    project_id: str,
    req: ProjectUpdate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    project = get_project_or_404(db, user, project_id, manage=True)
    if req.version != project.version:
        raise HTTPException(status_code=409, detail="Project was modified by someone else; reload and retry")
    changes = req.model_dump(exclude_unset=True, exclude={"version"})
    if not can_view_finance(user):
        changes.pop("contract_value", None)
        changes.pop("budget", None)
    for field, value in changes.items():
        setattr(project, field, value)
    if project.start_date and project.due_date and project.due_date < project.start_date:
        raise HTTPException(status_code=422, detail="due_date cannot be before start_date")
    project.version += 1
    record_audit(db, user, "project.updated", "project", project.id, project.id,
                 {"fields": sorted(k for k in changes if k not in ("contract_value", "budget"))})
    db.commit()
    db.refresh(project)
    return serialize_project(project, user)


@router.post("/projects/{project_id}/transition")
def transition_project(
    project_id: str,
    req: ProjectTransition,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Kanban drag/drop lands here; the backend validates the move."""
    project = get_project_or_404(db, user, project_id, manage=True)
    if req.version != project.version:
        raise HTTPException(status_code=409, detail="Project was modified by someone else; reload and retry")
    if not allowed_transition(project.status, req.to_status):
        raise HTTPException(status_code=422,
                            detail=f"Transition {project.status.value} -> {req.to_status.value} is not allowed")
    previous = project.status
    project.status = req.to_status
    if req.to_status == ProjectStatus.ARCHIVED:
        project.archived_at = datetime.now(timezone.utc)
    project.version += 1
    record_audit(db, user, "project.status_changed", "project", project.id, project.id,
                 {"from": previous.value, "to": req.to_status.value})
    db.commit()
    db.refresh(project)
    return serialize_project(project, user)


@router.post("/projects/{project_id}/archive")
def archive_project(
    project_id: str,
    req: Optional[ArchiveRequest] = None,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    project = get_project_or_404(db, user, project_id, manage=True)
    if req and req.version is not None and req.version != project.version:
        raise HTTPException(status_code=409, detail="Project was modified by someone else; reload and retry")
    if project.status == ProjectStatus.ARCHIVED:
        return serialize_project(project, user)

    previous = project.status
    project.status = ProjectStatus.ARCHIVED
    project.archived_at = datetime.now(timezone.utc)
    project.version += 1
    record_audit(
        db,
        user,
        "project.archived",
        "project",
        project.id,
        project.id,
        {"from": previous.value, "to": ProjectStatus.ARCHIVED.value},
    )
    db.commit()
    db.refresh(project)
    return serialize_project(project, user)


@router.delete("/projects/{project_id}")
def delete_project(
    project_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    require_roles(user, {UserRole.ADMIN})
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    db.query(ProjectClientShare).filter(ProjectClientShare.project_id == project.id).delete()
    db.query(ProjectMember).filter(ProjectMember.project_id == project.id).delete()
    record_audit(
        db,
        user,
        "project.deleted",
        "project",
        project.id,
        None,
        {"project_number": project.project_number, "name": project.name},
    )
    db.delete(project)
    db.commit()
    return {"success": True, "id": project_id}


# -------------------------------------------------------------------- members
@router.get("/projects/{project_id}/members")
def list_members(project_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if is_client(user):
        raise HTTPException(status_code=403, detail="Insufficient permissions")
    project = get_project_or_404(db, user, project_id)
    rows = (db.query(ProjectMember, User)
            .join(User, User.id == ProjectMember.user_id)
            .filter(ProjectMember.project_id == project.id).all())
    return [{"user_id": u.id, "name": u.name, "email": u.email, "role": u.role.value,
             "project_role": m.project_role.value} for m, u in rows]


@router.post("/projects/{project_id}/members", status_code=201)
def add_member(
    project_id: str,
    req: MemberAdd,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    project = get_project_or_404(db, user, project_id, manage=True)
    target = db.query(User).filter(User.id == req.user_id).first()
    if not target:
        raise HTTPException(status_code=404, detail="User not found")
    if target.role == UserRole.CLIENT:
        raise HTTPException(status_code=422, detail="Client users are granted access via customer share, not membership")
    member = db.query(ProjectMember).filter_by(project_id=project.id, user_id=target.id).first()
    if member:
        member.project_role = req.project_role
        action = "project.member_role_changed"
    else:
        db.add(ProjectMember(project_id=project.id, user_id=target.id,
                             project_role=req.project_role, granted_by=user.id))
        action = "project.member_added"
    record_audit(db, user, action, "project", project.id, project.id,
                 {"user_id": target.id, "project_role": req.project_role.value})
    db.commit()
    return {"success": True}


@router.delete("/projects/{project_id}/members/{member_user_id}")
def remove_member(
    project_id: str,
    member_user_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    project = get_project_or_404(db, user, project_id, manage=True)
    if project.manager_id == member_user_id:
        raise HTTPException(status_code=422, detail="Reassign the project manager before removing them")
    member = db.query(ProjectMember).filter_by(project_id=project.id, user_id=member_user_id).first()
    if not member:
        raise HTTPException(status_code=404, detail="Member not found")
    db.delete(member)
    record_audit(db, user, "project.member_removed", "project", project.id, project.id,
                 {"user_id": member_user_id})
    db.commit()
    return {"success": True}


# --------------------------------------------------------------- client share
@router.post("/projects/{project_id}/client-share", status_code=201)
def share_with_client(
    project_id: str,
    req: ClientShareRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    project = get_project_or_404(db, user, project_id, manage=True)
    if req.customer_id != project.customer_id:
        raise HTTPException(status_code=422, detail="A project can only be shared with its own customer")
    if not db.query(ProjectClientShare).filter_by(project_id=project.id, customer_id=req.customer_id).first():
        db.add(ProjectClientShare(project_id=project.id, customer_id=req.customer_id, shared_by=user.id))
        record_audit(db, user, "project.client_shared", "project", project.id, project.id,
                     {"customer_id": req.customer_id})
        db.commit()
    return {"success": True}


@router.delete("/projects/{project_id}/client-share/{customer_id}")
def unshare_with_client(
    project_id: str,
    customer_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    project = get_project_or_404(db, user, project_id, manage=True)
    share = db.query(ProjectClientShare).filter_by(project_id=project.id, customer_id=customer_id).first()
    if share:
        db.delete(share)
        record_audit(db, user, "project.client_unshared", "project", project.id, project.id,
                     {"customer_id": customer_id})
        db.commit()
    return {"success": True}


# ------------------------------------------------------------------- activity
@router.get("/projects/{project_id}/activity")
def project_activity(
    project_id: str,
    limit: int = Query(default=50, ge=1, le=200),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if is_client(user):
        raise HTTPException(status_code=403, detail="Insufficient permissions")
    project = get_project_or_404(db, user, project_id)
    rows = (db.query(AuditEvent).filter(AuditEvent.project_id == project.id)
            .order_by(AuditEvent.created_at.desc()).limit(limit).all())
    return [{"id": r.id, "action": r.action, "actor_id": r.actor_id,
             "detail": r.detail, "created_at": r.created_at.isoformat() if r.created_at else None}
            for r in rows]

