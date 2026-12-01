from datetime import datetime, timezone, timedelta
from typing import List, Optional, Dict, Any
import io
import os
import re
from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from pydantic import BaseModel
from sqlalchemy.orm import Session
from sqlalchemy import func

from app.core.database import get_db
from app.core.audit import log_audit_event
from app.core.permissions import record_audit
from app.dependencies.auth import require_approver
from app.api.v1.endpoints.auth import get_current_user
from app.models.user import User, UserRole
from app.models.project import Project, Customer, CustomerUser, ProjectClientShare, ProjectStatus
from app.models.project_review import ProjectReview
from app.models.notification import Notification
from app.models.document import Document, DocumentVersion, UploadStatus
from app.models.operations import ProjectDocument, WorkOrder
from app.models.client_portal import (
    ProjectRoom, RoomElevation, ProjectBlock, ProjectRFI,
    ProjectWorkstreamProgress, ClientApprovalRecord, ClientProfile
)
from app.services.notifications import notify_approvers_project_submitted
from app.services.s3_service import (
    ALLOWED_FILE_TYPES,
    MANDATORY_FILE_TYPES,
    OPTIONAL_FILE_TYPES,
    generate_presigned_download_url,
    generate_presigned_upload_url,
    normalize_file_type,
)

router = APIRouter(prefix="/client-portal", tags=["Client Portal"])
phase3_router = APIRouter(tags=["Phase 3 Client Intake & Admin Review"])


def _require_staff(user: User) -> None:
    """Rooms, blocks and RFIs are authored by the QUADE team, never by the client."""
    if user.role == UserRole.CLIENT:
        raise HTTPException(status_code=403, detail="Only the QUADE engineering team can perform this action.")


def verify_client_project_access(project_id: str, current_user: User, db: Session) -> Project:
    project = db.get(Project, project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    if current_user.role in [
        UserRole.ADMIN,
        UserRole.PROJECT_MANAGER,
        UserRole.PRODUCT_ENGINEER,
        UserRole.TEAM_LEAD,
        UserRole.ENGINEER,
        UserRole.QC_REVIEWER,
        UserRole.OPERATIONS_HEAD,
    ]:
        return project

    if project.created_by == current_user.id:
        return project

    cust_user = db.query(CustomerUser).filter(
        CustomerUser.user_id == current_user.id,
        CustomerUser.customer_id == project.customer_id,
    ).first()
    if cust_user:
        return project

    share = db.query(ProjectClientShare).filter(
        ProjectClientShare.project_id == project.id
    ).first()
    if share and current_user.role == UserRole.CLIENT:
        return project

    customer = db.get(Customer, project.customer_id) if project.customer_id else None
    if customer and customer.email and customer.email.lower() == (current_user.email or "").lower():
        return project

    raise HTTPException(status_code=403, detail="Access denied to this project")


def seed_project_client_data_if_empty(project_id: str, db: Session):
    """Auto-seed sample architectural scope data if the project is newly created or empty."""
    room_count = db.query(ProjectRoom).filter(ProjectRoom.project_id == project_id).count()
    if room_count > 0:
        return

    now = datetime.now(timezone.utc)

    sample_rooms = [
        {
            "name": "Executive Boardroom",
            "number": "RM-101",
            "level": "Level 01",
            "elevation_count": 4,
            "arch_plan_ref": "A-101.01",
            "arch_elevation_ref": "A-201.01",
            "work_type": "Architectural Millwork",
            "product_type": "Acoustic Wall Paneling & Credenza",
            "elevation_type": "Feature Wall",
            "mockup_required": True,
            "mockup_status": "Approved",
            "remark_rcp": "Reflected Ceiling Clr 10'-0\" integrated reveals",
            "similar_type": "Typ. Conference",
            "status": "In Progress",
        },
        {
            "name": "Reception Lobby & Feature Desk",
            "number": "RM-102",
            "level": "Level 01",
            "elevation_count": 3,
            "arch_plan_ref": "A-101.02",
            "arch_elevation_ref": "A-201.02",
            "work_type": "Custom Joinery",
            "product_type": "Curved Quartz & Walnut Desk",
            "elevation_type": "Focal Entry",
            "mockup_required": True,
            "mockup_status": "Submitted",
            "remark_rcp": "Flush LED cove channel interface",
            "similar_type": "Unique",
            "status": "Submitted",
        },
        {
            "name": "Hospitality Lounge & Coffee Bar",
            "number": "RM-103",
            "level": "Level 02",
            "elevation_count": 5,
            "arch_plan_ref": "A-102.01",
            "arch_elevation_ref": "A-202.01",
            "work_type": "Casework & Banquette",
            "product_type": "Upper / Lower Cabinets & Stone Top",
            "elevation_type": "Cabinetry Set",
            "mockup_required": False,
            "mockup_status": "N/A",
            "remark_rcp": "Soffit height 8'-6\" align with tile band",
            "similar_type": "Typ. Breakroom",
            "status": "In Progress",
        },
        {
            "name": "Private Office Suites",
            "number": "RM-104",
            "level": "Level 02",
            "elevation_count": 8,
            "arch_plan_ref": "A-102.04",
            "arch_elevation_ref": "A-202.04",
            "work_type": "Standard Joinery",
            "product_type": "Integrated Desking & Bookcases",
            "elevation_type": "Workstation",
            "mockup_required": False,
            "mockup_status": "N/A",
            "remark_rcp": "Acoustic tile ceiling standard 9'-0\"",
            "similar_type": "Typ. Offices",
            "status": "In Progress",
        },
        {
            "name": "Restroom Luxury Vanities",
            "number": "RM-105",
            "level": "Level 01",
            "elevation_count": 2,
            "arch_plan_ref": "A-101.08",
            "arch_elevation_ref": "A-201.08",
            "work_type": "Commercial Millwork",
            "product_type": "Floating Solid Surface Apron Vanity",
            "elevation_type": "Vanity Bank",
            "mockup_required": True,
            "mockup_status": "In Review",
            "remark_rcp": "Concealed plumbing chase and mirrors",
            "similar_type": "Typ. Core Restroom",
            "status": "Approved",
        },
    ]

    for r_data in sample_rooms:
        room = ProjectRoom(
            project_id=project_id,
            room_name=r_data["name"],
            room_number=r_data["number"],
            level=r_data["level"],
            elevation_count=r_data["elevation_count"],
            arch_plan_ref=r_data["arch_plan_ref"],
            arch_elevation_ref=r_data["arch_elevation_ref"],
            work_type=r_data["work_type"],
            product_type=r_data["product_type"],
            elevation_type=r_data["elevation_type"],
            mockup_required=r_data["mockup_required"],
            mockup_status=r_data["mockup_status"],
            remark_rcp=r_data["remark_rcp"],
            similar_type=r_data["similar_type"],
            status=r_data["status"],
        )
        db.add(room)
        db.flush()

        for e_idx in range(1, r_data["elevation_count"] + 1):
            db.add(RoomElevation(
                room_id=room.id,
                elevation_code=f"EL-{e_idx:02d}",
                title=f"{room.room_name} - Elevation {e_idx}",
                arch_reference=f"{r_data['arch_elevation_ref']}-{e_idx}",
                work_type=r_data["work_type"],
                status=r_data["status"],
            ))

    sample_blocks = [
        {
            "rfi": "RFI-001",
            "arch_ref": "DWG-101.01 (Wall Paneling Modules)",
            "mod": "MOD-01",
            "product_type": "Wall Paneling",
            "qty": 36,
            "unit": "Panels",
            "status": "Approved",
            "plan_sub": now - timedelta(days=20),
            "act_sub": now - timedelta(days=18),
            "review": now - timedelta(days=10),
            "appr": now - timedelta(days=8),
            "req_site": now + timedelta(days=40),
        },
        {
            "rfi": "RFI-002",
            "arch_ref": "DWG-102.01 (Reception Curved Counter)",
            "mod": "MOD-02",
            "product_type": "Feature Reception",
            "qty": 1,
            "unit": "Assembly",
            "status": "Submitted",
            "plan_sub": now - timedelta(days=12),
            "act_sub": now - timedelta(days=10),
            "review": now + timedelta(days=3),
            "appr": None,
            "req_site": now + timedelta(days=45),
        },
        {
            "rfi": "RFI-005",
            "arch_ref": "DWG-103.01 (Coffee Bar Base & Uppers)",
            "mod": "MOD-03",
            "product_type": "Casework",
            "qty": 14,
            "unit": "Boxes",
            "status": "In Progress",
            "plan_sub": now + timedelta(days=4),
            "act_sub": None,
            "review": now + timedelta(days=14),
            "appr": None,
            "req_site": now + timedelta(days=60),
        },
        {
            "rfi": "—",
            "arch_ref": "DWG-104.01 (Private Office Credenzas)",
            "mod": "MOD-04",
            "product_type": "Workstations",
            "qty": 8,
            "unit": "Sets",
            "status": "In Progress",
            "plan_sub": now + timedelta(days=7),
            "act_sub": None,
            "review": now + timedelta(days=18),
            "appr": None,
            "req_site": now + timedelta(days=70),
        },
        {
            "rfi": "RFI-007",
            "arch_ref": "DWG-105.01 (Restroom Solid Surface Frames)",
            "mod": "MOD-05",
            "product_type": "Solid Surface",
            "qty": 4,
            "unit": "Counters",
            "status": "Approved",
            "plan_sub": now - timedelta(days=15),
            "act_sub": now - timedelta(days=14),
            "review": now - timedelta(days=6),
            "appr": now - timedelta(days=4),
            "req_site": now + timedelta(days=30),
        },
    ]

    for b in sample_blocks:
        db.add(ProjectBlock(
            project_id=project_id,
            rfi_ref=b["rfi"],
            arch_ref_name=b["arch_ref"],
            mod=b["mod"],
            product_type=b["product_type"],
            quantity=b["qty"],
            quantity_unit=b["unit"],
            status=b["status"],
            planned_submission_date=b["plan_sub"],
            actual_submission_date=b["act_sub"],
            client_review_date=b["review"],
            approval_date=b["appr"],
            required_on_site_date=b["req_site"],
        ))

    sample_rfis = [
        {
            "num": "RFI-001",
            "affected": "RM-101 / EL-01 (Boardroom North Wall)",
            "type": "Design Clarification",
            "count": 2,
            "remark": "Confirm veneer grain direction (horizontal vs vertical bookmatch) along North feature reveal.",
            "status": "Closed",
            "resp": "Lead Architect",
            "due": now - timedelta(days=12),
            "client_action": False,
        },
        {
            "num": "RFI-002",
            "affected": "RM-102 / EL-02 (Reception Radius)",
            "type": "Site Dimension Verification",
            "count": 1,
            "remark": "Site field dimensions differ by +3/4\" on structural column chase; submittal adjusted to match site laser scan.",
            "status": "Answered",
            "resp": "General Contractor",
            "due": now - timedelta(days=2),
            "client_action": False,
        },
        {
            "num": "RFI-005",
            "affected": "RM-103 / EL-03 (Coffee Bar Island)",
            "type": "Scope Change",
            "count": 3,
            "remark": "Client requested addition of under-counter commercial ice machine and relocated GFI power cutouts.",
            "status": "Awaiting Response",
            "resp": "Client Representative",
            "due": now + timedelta(days=3),
            "client_action": True,
        },
        {
            "num": "RFI-007",
            "affected": "RM-105 / EL-01 (Vanity Chase)",
            "type": "Plumbing Coordination",
            "count": 2,
            "remark": "Confirm trap clearance for ADA sink apron; approved with 29\" knee space compliance.",
            "status": "Approved",
            "resp": "MEP Engineer",
            "due": now - timedelta(days=5),
            "client_action": False,
        },
    ]

    for r in sample_rfis:
        db.add(ProjectRFI(
            project_id=project_id,
            rfi_number=r["num"],
            affected_room_elevation=r["affected"],
            change_type=r["type"],
            affected_count=r["count"],
            remark=r["remark"],
            status=r["status"],
            responsible_party=r["resp"],
            response_due_date=r["due"],
            client_action_required=r["client_action"],
        ))

    workstreams = [
        ("Block Creation", "In Progress", 65.0, "Core casework blocks established; custom island blocks underway."),
        ("Elevation", "In Progress", 72.0, "18 of 22 elevations drafted and coordinated with architectural plans."),
        ("3D", "Submitted", 80.0, "3D isometric joinery renders submitted for client review and mockup check."),
        ("2D", "In Progress", 58.0, "Shop drawing package sheets G0.01 - G0.14 under final redline drafting."),
        ("QC", "Awaiting Client", 45.0, "Mockup submittal package QC reviewed; awaiting client submittal approval."),
    ]

    for ws, st, pct, rem in workstreams:
        db.add(ProjectWorkstreamProgress(
            project_id=project_id,
            workstream=ws,
            status=st,
            completion_percentage=pct,
            client_remarks=rem,
        ))

    db.commit()


@router.get("/projects/{project_id}/dashboard")
def get_client_dashboard(
    project_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    project = verify_client_project_access(project_id, current_user, db)

    rooms = db.query(ProjectRoom).filter(ProjectRoom.project_id == project.id).all()
    total_rooms = len(rooms)
    total_elevations = sum(r.elevation_count or 0 for r in rooms)

    blocks = db.query(ProjectBlock).filter(ProjectBlock.project_id == project.id).all()
    total_blocks = len(blocks)
    completed_blocks = len([b for b in blocks if b.status == "Approved"])
    total_quantity = sum(b.quantity or 0 for b in blocks)

    mockup_rooms = [r for r in rooms if r.mockup_required]
    total_mockups = len(mockup_rooms)
    mockups_approved = len([r for r in mockup_rooms if r.mockup_status == "Approved"])
    mockups_pending = len([r for r in mockup_rooms if r.mockup_status in ["In Review", "Submitted", "Pending"]])

    rfis = db.query(ProjectRFI).filter(ProjectRFI.project_id == project.id).all()
    total_rfis = len(rfis)
    open_rfis = len([r for r in rfis if r.status in ["Open", "Awaiting Response"]])
    answered_rfis = len([r for r in rfis if r.status in ["Answered", "Approved", "Closed"]])
    awaiting_client_rfis = len([r for r in rfis if r.client_action_required and r.status != "Closed"])

    workstreams = db.query(ProjectWorkstreamProgress).filter(
        ProjectWorkstreamProgress.project_id == project.id
    ).all()

    if workstreams:
        overall_completion = round(sum(w.completion_percentage for w in workstreams) / len(workstreams), 1)
    elif project.workflow_state in ("approved_released", "production_field", "closeout", "archived"):
        overall_completion = 100.0
    elif project.workflow_state == "client_review":
        overall_completion = 90.0
    elif project.review_status == "approved":
        overall_completion = 40.0
    else:
        overall_completion = 0.0

    customer = db.get(Customer, project.customer_id) if project.customer_id else None
    client_name = customer.name if customer else (current_user.name or "Client Representative")

    pm_user = db.query(User).filter(User.role == UserRole.PROJECT_MANAGER).first()
    pm_name = pm_user.name if pm_user else "Robert Sterling, PMP"

    return {
        "project": {
            "id": project.id,
            "project_number": project.project_number or f"QC-{project.id[:8]}",
            "name": project.name,
            "description": project.description,
            "client_name": client_name,
            "project_manager": pm_name,
            "status": project.status.value if hasattr(project.status, "value") else str(project.status),
            "start_date": project.created_at.strftime("%b %d, %Y") if project.created_at else "Nov 15, 2026",
            "target_date": project.due_date.strftime("%b %d, %Y") if project.due_date else "Dec 25, 2026",
            "last_updated": project.updated_at.strftime("%b %d, %Y %I:%M %p") if project.updated_at else datetime.now(timezone.utc).strftime("%b %d, %Y %I:%M %p"),
            "overall_completion": overall_completion,
        },
        "kpis": {
            "total_rooms": total_rooms,
            "total_elevations": total_elevations,
            "total_blocks": total_blocks,
            "completed_blocks": completed_blocks,
            "total_quantity": total_quantity,
            "total_mockups": total_mockups,
            "mockups_breakdown": {
                "approved": mockups_approved,
                "pending": mockups_pending,
            },
            "total_rfis": total_rfis,
            "rfis_breakdown": {
                "open": open_rfis,
                "answered": answered_rfis,
                "awaiting_client": awaiting_client_rfis,
            },
            "overall_completion_percentage": overall_completion,
        },
        "workstreams": [
            {
                "id": w.id,
                "workstream": w.workstream,
                "status": w.status,
                "completion_percentage": w.completion_percentage,
                "client_remarks": w.client_remarks,
                "last_updated": w.last_updated.strftime("%b %d, %Y") if w.last_updated else "Today",
            }
            for w in workstreams
        ],
    }


@router.get("/projects/{project_id}/rooms")
def get_project_rooms(
    project_id: str,
    level: Optional[str] = Query(None),
    work_type: Optional[str] = Query(None),
    status: Optional[str] = Query(None),
    search: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    project = verify_client_project_access(project_id, current_user, db)

    query = db.query(ProjectRoom).filter(ProjectRoom.project_id == project.id)
    if level:
        query = query.filter(ProjectRoom.level == level)
    if work_type:
        query = query.filter(ProjectRoom.work_type == work_type)
    if status:
        query = query.filter(ProjectRoom.status == status)
    if search:
        s = f"%{search.strip()}%"
        query = query.filter(
            (ProjectRoom.room_name.ilike(s))
            | (ProjectRoom.room_number.ilike(s))
            | (ProjectRoom.arch_plan_ref.ilike(s))
        )

    rooms = query.order_by(ProjectRoom.room_number.asc()).all()
    result = []
    for r in rooms:
        result.append({
            "id": r.id,
            "room_name": r.room_name,
            "room_number": r.room_number,
            "level": r.level,
            "elevation_count": r.elevation_count,
            "arch_plan_ref": r.arch_plan_ref,
            "arch_elevation_ref": r.arch_elevation_ref,
            "work_type": r.work_type,
            "product_type": r.product_type,
            "elevation_type": r.elevation_type,
            "mockup": "Required (" + r.mockup_status + ")" if r.mockup_required else "No",
            "mockup_required": r.mockup_required,
            "mockup_status": r.mockup_status,
            "remark_rcp": r.remark_rcp,
            "similar_type": r.similar_type,
            "status": r.status,
            "elevations": [
                {
                    "id": el.id,
                    "code": el.elevation_code,
                    "title": el.title,
                    "arch_reference": el.arch_reference,
                    "work_type": el.work_type,
                    "status": el.status,
                }
                for el in r.elevations
            ],
        })

    return {"total": len(result), "rooms": result}


@router.get("/projects/{project_id}/blocks")
def get_project_blocks(
    project_id: str,
    status: Optional[str] = Query(None),
    product_type: Optional[str] = Query(None),
    search: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    project = verify_client_project_access(project_id, current_user, db)

    query = db.query(ProjectBlock).filter(ProjectBlock.project_id == project.id)
    if status:
        query = query.filter(ProjectBlock.status == status)
    if product_type:
        query = query.filter(ProjectBlock.product_type == product_type)
    if search:
        s = f"%{search.strip()}%"
        query = query.filter(
            (ProjectBlock.arch_ref_name.ilike(s))
            | (ProjectBlock.rfi_ref.ilike(s))
            | (ProjectBlock.mod.ilike(s))
        )

    blocks = query.order_by(ProjectBlock.created_at.desc()).all()
    now = datetime.now(timezone.utc)
    result = []
    for b in blocks:
        is_overdue = False
        if b.client_review_date and b.status != "Approved":
            rev = b.client_review_date.replace(tzinfo=timezone.utc) if b.client_review_date.tzinfo is None else b.client_review_date
            is_overdue = rev < now

        result.append({
            "id": b.id,
            "rfi_ref": b.rfi_ref,
            "arch_ref_name": b.arch_ref_name,
            "mod": b.mod,
            "product_type": b.product_type,
            "quantity": b.quantity,
            "quantity_unit": b.quantity_unit,
            "status": b.status,
            "is_overdue": is_overdue,
            "milestones": {
                "planned_submission": b.planned_submission_date.strftime("%b %d, %Y") if b.planned_submission_date else "—",
                "actual_submission": b.actual_submission_date.strftime("%b %d, %Y") if b.actual_submission_date else "Pending",
                "client_review": b.client_review_date.strftime("%b %d, %Y") if b.client_review_date else "—",
                "approval": b.approval_date.strftime("%b %d, %Y") if b.approval_date else "Awaiting Approval",
                "required_on_site": b.required_on_site_date.strftime("%b %d, %Y") if b.required_on_site_date else "TBD",
            },
        })

    return {"total": len(result), "blocks": result}


@router.get("/projects/{project_id}/rfis")
def get_project_rfis(
    project_id: str,
    status: Optional[str] = Query(None),
    search: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    project = verify_client_project_access(project_id, current_user, db)

    query = db.query(ProjectRFI).filter(ProjectRFI.project_id == project.id)
    if status:
        query = query.filter(ProjectRFI.status == status)
    if search:
        s = f"%{search.strip()}%"
        query = query.filter(
            (ProjectRFI.rfi_number.ilike(s))
            | (ProjectRFI.affected_room_elevation.ilike(s))
            | (ProjectRFI.remark.ilike(s))
        )

    rfis = query.order_by(ProjectRFI.created_at.desc()).all()
    return {
        "total": len(rfis),
        "rfis": [
            {
                "id": r.id,
                "rfi_ref": r.rfi_number,
                "affected_room_elevation": r.affected_room_elevation,
                "change_type": r.change_type,
                "count": r.affected_count,
                "remark": r.remark,
                "status": r.status,
                "responsible_party": r.responsible_party,
                "response_due_date": r.response_due_date.strftime("%b %d, %Y") if r.response_due_date else "N/A",
                "revision_number": r.revision_number,
                "client_action_required": r.client_action_required,
                "created_at": r.created_at.strftime("%b %d, %Y") if r.created_at else "Today",
                "updated_at": r.updated_at.strftime("%b %d, %Y") if r.updated_at else "Today",
            }
            for r in rfis
        ],
    }


@router.get("/projects/{project_id}/documents")
def get_project_client_documents(
    project_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    project = verify_client_project_access(project_id, current_user, db)

    docs = db.query(Document).filter(
        Document.project_id == project.id,
        Document.is_client_visible.is_(True),
    ).order_by(Document.created_at.desc()).all()
    approvals = db.query(ClientApprovalRecord).filter(
        ClientApprovalRecord.project_id == project.id
    ).order_by(ClientApprovalRecord.created_at.desc()).all()

    doc_list = []
    for d in docs:
        latest_ver = (
            db.query(DocumentVersion)
            .filter(DocumentVersion.document_id == d.id)
            .order_by(DocumentVersion.version_number.desc())
            .first()
        )
        size_str = "2.4 MB"
        mime_type = "application/pdf"
        s3_key = ""
        ver_num = d.current_version or 1
        if latest_ver:
            s_bytes = latest_ver.size_bytes or 0
            if s_bytes > 1024 * 1024:
                size_str = f"{s_bytes / (1024 * 1024):.1f} MB"
            elif s_bytes > 1024:
                size_str = f"{s_bytes / 1024:.1f} KB"
            mime_type = latest_ver.mime_type
            s3_key = latest_ver.object_key
            ver_num = latest_ver.version_number

        dl_url = str(generate_presigned_download_url(s3_key)) if s3_key else ""
        doc_list.append({
            "id": d.id,
            "title": d.title,
            "file_name": d.file_name,
            "category": d.category or "Project Documents",
            "file_size": size_str,
            "mime_type": mime_type,
            "s3_key": s3_key,
            "download_url": dl_url,
            "presigned_url": dl_url,
            "version": f"Rev {ver_num}",
            "uploaded_by": "QUADE Engineering Team",
            "uploaded_at": d.created_at.strftime("%b %d, %Y") if d.created_at else "Recent",
            "last_updated": d.updated_at.strftime("%b %d, %Y") if d.updated_at else "Recent",
            "status": "Ready for Review",
        })

    # Also include any ProjectDocument records not already represented by s3_key
    seen_keys = {item["s3_key"] for item in doc_list if item.get("s3_key")}
    proj_docs = (
        db.query(ProjectDocument)
        .filter(ProjectDocument.project_id == project.id)
        .order_by(ProjectDocument.created_at.desc())
        .all()
    )
    for pd in proj_docs:
        if pd.s3_key and pd.s3_key in seen_keys:
            continue
        seen_keys.add(pd.s3_key)
        dl_url = str(generate_presigned_download_url(pd.s3_key)) if pd.s3_key else ""
        doc_list.append({
            "id": pd.id,
            "title": pd.file_name,
            "file_name": pd.file_name,
            "category": pd.sheet_id or pd.folder_type or "Intake Document",
            "file_size": "Uploaded",
            "mime_type": "application/pdf" if (pd.file_name or "").lower().endswith(".pdf") else "application/octet-stream",
            "s3_key": pd.s3_key,
            "download_url": dl_url,
            "presigned_url": dl_url,
            "version": "Rev 1",
            "uploaded_by": "Client Submission",
            "uploaded_at": pd.created_at.strftime("%b %d, %Y") if pd.created_at else "Recent",
            "last_updated": pd.created_at.strftime("%b %d, %Y") if pd.created_at else "Recent",
            "status": "Uploaded to S3",
        })

    return {
        "documents": doc_list,
        "approval_history": [
            {
                "id": a.id,
                "document_name": a.document_name,
                "client_user_name": a.client_user_name,
                "action": a.action,
                "comment": a.comment,
                "created_at": a.created_at.strftime("%b %d, %Y %I:%M %p") if a.created_at else "Just now",
            }
            for a in approvals
        ],
    }


class ApprovalSubmissionPayload(BaseModel):
    document_name: str
    action: str
    comment: Optional[str] = ""


@router.post("/projects/{project_id}/approve")
def submit_client_approval(
    project_id: str,
    payload: ApprovalSubmissionPayload,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    project = verify_client_project_access(project_id, current_user, db)

    record = ClientApprovalRecord(
        project_id=project.id,
        document_name=payload.document_name,
        client_user_id=current_user.id,
        client_user_name=current_user.name or "Client",
        action=payload.action,
        comment=payload.comment,
    )
    db.add(record)
    db.commit()

    return {
        "success": True,
        "message": f"Document {payload.document_name} marked as {payload.action}",
        "record_id": record.id,
    }


# ===========================================================================
# Client Management Endpoints (Create Client, List, Get, Update, Delete)
# ===========================================================================

EMAIL_REGEX = re.compile(r"^[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+$")


class ClientProfileCreate(BaseModel):
    client_name: str
    company_name: str
    email: str
    phone: str
    website: Optional[str] = None
    project_name: str
    project_description: Optional[str] = None
    start_date: Optional[str] = None
    expected_deadline: Optional[str] = None


class ClientProfileUpdate(BaseModel):
    client_name: Optional[str] = None
    company_name: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None
    website: Optional[str] = None
    project_name: Optional[str] = None
    project_description: Optional[str] = None
    start_date: Optional[str] = None
    expected_deadline: Optional[str] = None
    status: Optional[str] = None


def _format_client(c: ClientProfile) -> dict:
    return {
        "id": c.id,
        "client_name": c.client_name,
        "company_name": c.company_name,
        "email": c.email,
        "phone": c.phone,
        "website": c.website or "",
        "project_name": c.project_name,
        "project_description": c.project_description or "",
        "start_date": c.start_date.strftime("%Y-%m-%d") if c.start_date else None,
        "expected_deadline": c.expected_deadline.strftime("%Y-%m-%d") if c.expected_deadline else None,
        "status": c.status,
        "created_at": c.created_at.strftime("%b %d, %Y %I:%M %p") if c.created_at else None,
        "updated_at": c.updated_at.strftime("%b %d, %Y %I:%M %p") if c.updated_at else None,
    }


@router.get("/clients")
def list_clients(
    q: Optional[str] = Query(None, description="Search by client name, company, or email"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    query = db.query(ClientProfile)
    if q:
        term = f"%{q.strip().lower()}%"
        query = query.filter(
            func.lower(ClientProfile.client_name).like(term)
            | func.lower(ClientProfile.company_name).like(term)
            | func.lower(ClientProfile.email).like(term)
            | func.lower(ClientProfile.project_name).like(term)
        )
    clients = query.order_by(ClientProfile.created_at.desc()).all()
    return {"clients": [_format_client(c) for c in clients]}


@router.post("/clients", status_code=201)
def create_client(
    payload: ClientProfileCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if not payload.client_name.strip():
        raise HTTPException(status_code=422, detail="Client Name is required")
    if not payload.company_name.strip():
        raise HTTPException(status_code=422, detail="Company Name is required")
    if not payload.email.strip():
        raise HTTPException(status_code=422, detail="Email Address is required")
    if not EMAIL_REGEX.match(payload.email.strip()):
        raise HTTPException(status_code=422, detail="Invalid email format. Please provide a valid email (e.g. name@company.com)")
    if not payload.phone.strip():
        raise HTTPException(status_code=422, detail="Phone Number is required")
    if not payload.project_name.strip():
        raise HTTPException(status_code=422, detail="Project Name is required")

    start_dt = None
    if payload.start_date:
        try:
            start_dt = datetime.fromisoformat(payload.start_date.replace("Z", "+00:00"))
        except Exception:
            try:
                start_dt = datetime.strptime(payload.start_date, "%Y-%m-%d")
            except Exception:
                start_dt = None

    deadline_dt = None
    if payload.expected_deadline:
        try:
            deadline_dt = datetime.fromisoformat(payload.expected_deadline.replace("Z", "+00:00"))
        except Exception:
            try:
                deadline_dt = datetime.strptime(payload.expected_deadline, "%Y-%m-%d")
            except Exception:
                deadline_dt = None

    client = ClientProfile(
        client_name=payload.client_name.strip(),
        company_name=payload.company_name.strip(),
        email=payload.email.strip().lower(),
        phone=payload.phone.strip(),
        website=payload.website.strip() if payload.website else None,
        project_name=payload.project_name.strip(),
        project_description=payload.project_description.strip() if payload.project_description else None,
        start_date=start_dt,
        expected_deadline=deadline_dt,
        status="ACTIVE",
        created_by=current_user.id,
    )
    db.add(client)
    db.flush()

    customer = db.query(Customer).filter(func.lower(Customer.name) == payload.company_name.strip().lower()).first()
    if not customer:
        last_cus = db.query(func.max(Customer.customer_code)).filter(Customer.customer_code.like("CUS-%")).scalar()
        try:
            seq_cus = int(last_cus.split("-")[-1]) + 1 if last_cus else 1
        except Exception:
            seq_cus = 1
        customer = Customer(
            name=payload.company_name.strip(),
            email=payload.email.strip().lower(),
            phone=payload.phone.strip(),
            customer_code=f"CUS-{seq_cus:04d}",
            status="ACTIVE",
        )
        db.add(customer)
        db.flush()

    cust_user = db.query(CustomerUser).filter_by(customer_id=customer.id, user_id=current_user.id).first()
    if not cust_user:
        db.add(CustomerUser(customer_id=customer.id, user_id=current_user.id))

    last_prj = db.query(func.max(Project.project_number)).filter(Project.project_number.like("PRJ-%")).scalar()
    try:
        seq_prj = int(last_prj.split("-")[-1]) + 1 if last_prj else 1
    except Exception:
        seq_prj = 1
    project_number = f"PRJ-{seq_prj:04d}"

    project = Project(
        project_number=project_number,
        customer_id=customer.id,
        name=payload.project_name.strip(),
        description=payload.project_description.strip() if payload.project_description else None,
        start_date=start_dt.date() if start_dt else None,
        due_date=deadline_dt.date() if deadline_dt else None,
        created_by=current_user.id,
    )
    db.add(project)
    db.flush()

    share = db.query(ProjectClientShare).filter_by(project_id=project.id, customer_id=customer.id).first()
    if not share:
        db.add(ProjectClientShare(project_id=project.id, customer_id=customer.id, shared_by=current_user.id))

    seed_project_client_data_if_empty(project.id, db)

    db.commit()
    db.refresh(client)

    return {
        "success": True,
        "message": f"Client profile for '{client.client_name}' created successfully!",
        "client": _format_client(client),
        "project_id": project.id,
    }


@router.get("/clients/{client_id}")
def get_client(
    client_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    client = db.get(ClientProfile, client_id)
    if not client:
        raise HTTPException(status_code=404, detail="Client profile not found")
    return {"client": _format_client(client)}


@router.put("/clients/{client_id}")
def update_client(
    client_id: str,
    payload: ClientProfileUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    client = db.get(ClientProfile, client_id)
    if not client:
        raise HTTPException(status_code=404, detail="Client profile not found")

    if payload.client_name is not None:
        if not payload.client_name.strip():
            raise HTTPException(status_code=422, detail="Client Name cannot be empty")
        client.client_name = payload.client_name.strip()

    if payload.company_name is not None:
        if not payload.company_name.strip():
            raise HTTPException(status_code=422, detail="Company Name cannot be empty")
        client.company_name = payload.company_name.strip()

    if payload.email is not None:
        if not payload.email.strip():
            raise HTTPException(status_code=422, detail="Email cannot be empty")
        if not EMAIL_REGEX.match(payload.email.strip()):
            raise HTTPException(status_code=422, detail="Invalid email format")
        client.email = payload.email.strip().lower()

    if payload.phone is not None:
        client.phone = payload.phone.strip()

    if payload.website is not None:
        client.website = payload.website.strip() or None

    if payload.project_name is not None:
        if not payload.project_name.strip():
            raise HTTPException(status_code=422, detail="Project Name cannot be empty")
        client.project_name = payload.project_name.strip()

    if payload.project_description is not None:
        client.project_description = payload.project_description.strip() or None

    if payload.start_date is not None:
        try:
            client.start_date = datetime.strptime(payload.start_date, "%Y-%m-%d")
        except Exception:
            pass

    if payload.expected_deadline is not None:
        try:
            client.expected_deadline = datetime.strptime(payload.expected_deadline, "%Y-%m-%d")
        except Exception:
            pass

    if payload.status is not None:
        client.status = payload.status

    client.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(client)

    return {
        "success": True,
        "message": f"Client profile for '{client.client_name}' updated successfully!",
        "client": _format_client(client),
    }


@router.delete("/clients/{client_id}")
def delete_client(
    client_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    client = db.get(ClientProfile, client_id)
    if not client:
        raise HTTPException(status_code=404, detail="Client profile not found")

    client_name = client.client_name
    db.delete(client)
    db.commit()

    return {
        "success": True,
        "message": f"Client '{client_name}' has been deleted.",
    }


# ===========================================================================
# Phase 3: Client Intake S3 Upload, Finalize, Admin Review Queue,
# Per-Project Rooms/Blocks/Operation Reviews & RFI Clarification Endpoints
# ===========================================================================

class ClientFilePresignPayload(BaseModel):
    file_name: str
    file_type: str  # Arch PDF, CAD, PMWB, CTA
    content_type: Optional[str] = "application/octet-stream"


class FinalizeFileItem(BaseModel):
    file_name: str
    file_type: str
    s3_key: str
    content_type: Optional[str] = "application/octet-stream"
    size_bytes: Optional[int] = 0


class FinalizeProjectPayload(BaseModel):
    files: Optional[List[FinalizeFileItem]] = None


class CreateProjectRoomPayload(BaseModel):
    room_name: str
    room_number: str
    level: Optional[str] = "Level 01"
    elevation_count: int = 1
    arch_plan_ref: Optional[str] = "A-101"
    arch_elevation_ref: Optional[str] = "A-201"
    work_type: Optional[str] = "Architectural Millwork"
    product_type: Optional[str] = "Custom Joinery"
    elevation_type: Optional[str] = "Elevation"
    mockup_required: bool = False
    mockup_status: Optional[str] = "N/A"
    remark_rcp: Optional[str] = ""
    similar_type: Optional[str] = "Unique"
    status: Optional[str] = "In Progress"


class CreateProjectBlockPayload(BaseModel):
    rfi_ref: Optional[str] = "—"
    arch_ref_name: str
    mod: str
    product_type: Optional[str] = "Casework"
    quantity: int = 1
    quantity_unit: Optional[str] = "Units"
    status: Optional[str] = "In Progress"


class CreateProjectRFIPayload(BaseModel):
    rfi_number: Optional[str] = None
    affected_room_elevation: str
    change_type: Optional[str] = "Design Clarification"
    affected_count: int = 1
    remark: str
    responsible_party: Optional[str] = "Client Representative"
    client_action_required: bool = True


class ClarifyRFIPayload(BaseModel):
    clarification: str


class CompleteProjectReviewPayload(BaseModel):
    summary_notes: Optional[str] = "Operations & QC review completed. Ready for client verification."


class ClientVerifyProjectPayload(BaseModel):
    verified: bool = True
    comments: Optional[str] = "Verified and approved by client."


def _clean_filename_to_title(filename: str) -> str:
    stem = os.path.splitext(os.path.basename(filename or ""))[0]
    stem = re.sub(r"(?i)\b(arch|architecture|plans?|drawings?|cta|pmwb|rev\d*|v\d+|final|draft)\b", " ", stem)
    stem = re.sub(r"[_\-]+", " ", stem)
    stem = re.sub(r"\s+", " ", stem).strip()
    return stem.title() if stem else ""


def _parse_extracted_date(raw: str) -> Optional[str]:
    if not raw:
        return None
    s = raw.strip()
    for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%d/%m/%Y", "%m-%d-%Y", "%b %d, %Y", "%B %d, %Y", "%d %b %Y", "%d %B %Y"):
        try:
            return datetime.strptime(s, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return None


@phase3_router.post("/client/projects/extract-pdf-details")
async def extract_project_details_from_pdfs(
    files: List[UploadFile] = File(...),
    current_user: User = Depends(get_current_user),
):
    """
    Step 1 -> Step 2 Auto-Fill: Reads uploaded Architecture / CTA PDF(s) using `pypdf`
    and extracts project name, client contact, company, site location, project type,
    target delivery date, priority, material specs, and scope description.
    """
    from pypdf import PdfReader

    if not files:
        raise HTTPException(status_code=400, detail="At least one PDF file is required for extraction.")

    combined_texts: List[str] = []
    meta_title = ""
    meta_author = ""
    meta_subject = ""
    total_pages = 0
    source_files: List[str] = []

    for upload in files:
        fname = upload.filename or "document.pdf"
        source_files.append(fname)
        raw = await upload.read()
        if not raw:
            continue
        if fname.lower().endswith(".pdf") or (upload.content_type or "").lower() == "application/pdf":
            try:
                reader = PdfReader(io.BytesIO(raw))
                total_pages += len(reader.pages)
                meta = reader.metadata or {}
                if not meta_title and meta.get("/Title"):
                    meta_title = str(meta.get("/Title")).strip()
                if not meta_author and meta.get("/Author"):
                    meta_author = str(meta.get("/Author")).strip()
                if not meta_subject and meta.get("/Subject"):
                    meta_subject = str(meta.get("/Subject")).strip()
                for page in reader.pages[:10]:
                    txt = (page.extract_text() or "").strip()
                    if txt:
                        combined_texts.append(txt)
            except Exception:
                # Gracefully continue if a PDF is scanned/encrypted/malformed
                continue

    full_text = "\n".join(combined_texts)

    def _match_label(patterns: List[str]) -> str:
        for pat in patterns:
            m = re.search(pat, full_text, flags=re.IGNORECASE | re.MULTILINE)
            if m:
                val = re.sub(r"\s+", " ", m.group(1)).strip(" :-\t\r\n")
                if val and len(val) >= 2:
                    return val[:200]
        return ""

    extracted_fields: List[str] = []

    # 1. Project Name
    proj_name = _match_label([
        r"(?:project\s*name|project\s*title|project)\s*[:\-]\s*([^\n\r]{2,120})",
        r"(?:job\s*name|title)\s*[:\-]\s*([^\n\r]{2,120})",
    ])
    if proj_name:
        extracted_fields.append("name")
    elif meta_title:
        proj_name = meta_title[:120]
        extracted_fields.append("name")
    elif source_files:
        proj_name = _clean_filename_to_title(source_files[0])

    # 2. Client Company
    client_company = _match_label([
        r"(?:client\s*company|company|organization|owner|prepared\s*for|customer)\s*[:\-]\s*([^\n\r]{2,100})",
        r"(?:client)\s*[:\-]\s*([^\n\r]{2,100})",
    ])
    if client_company:
        extracted_fields.append("client_company")

    # 3. Client Contact
    client_contact = _match_label([
        r"(?:client\s*contact|contact\s*person|contact|architect|prepared\s*by|attention|attn)\s*[:\-]\s*([^\n\r]{2,100})",
    ])
    if client_contact:
        extracted_fields.append("client_contact")
    elif meta_author:
        client_contact = meta_author[:100]
        extracted_fields.append("client_contact")
    else:
        client_contact = current_user.name or ""

    # 4. Contact Email
    email_match = re.search(r"[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+", full_text)
    if email_match:
        contact_email = email_match.group(0).lower()
        extracted_fields.append("contact_email")
    else:
        contact_email = current_user.email or ""

    # 5. Site Location
    site_location = _match_label([
        r"(?:site\s*location|project\s*location|project\s*address|site\s*address|location|address|site)\s*[:\-]\s*([^\n\r]{2,120})",
    ])
    if site_location:
        extracted_fields.append("site_location")

    # 6. Target Delivery Date
    raw_date = _match_label([
        r"(?:target\s*(?:delivery\s*)?date|due\s*date|delivery\s*date|completion\s*date|required\s*on\s*site)\s*[:\-]\s*([A-Za-z0-9,\-\/ ]{6,25})",
    ])
    target_date = _parse_extracted_date(raw_date)
    if target_date:
        extracted_fields.append("target_date")

    # 7. Project Type
    explicit_type = _match_label([
        r"(?:project\s*type|building\s*type|sector)\s*[:\-]\s*([^\n\r]{2,80})",
    ])
    lower_text = full_text.lower()
    if explicit_type:
        project_type = explicit_type
        extracted_fields.append("project_type")
    elif any(k in lower_text for k in ("hotel", "hospitality", "resort", "restaurant", "lounge", "bar")):
        project_type = "Hospitality Casework"
        extracted_fields.append("project_type")
    elif any(k in lower_text for k in ("hospital", "clinic", "medical", "healthcare", "lab")):
        project_type = "Healthcare / Institutional"
        extracted_fields.append("project_type")
    elif any(k in lower_text for k in ("retail", "store", "boutique", "showroom")):
        project_type = "Custom Retail"
        extracted_fields.append("project_type")
    elif any(k in lower_text for k in ("office", "boardroom", "conference", "workstation", "corporate")):
        project_type = "Commercial Office Joinery"
        extracted_fields.append("project_type")
    else:
        project_type = "Architectural Millwork"

    # 8. Priority
    if any(k in lower_text for k in ("urgent", "rush", "expedited", "asap")):
        priority = "HIGH"
        extracted_fields.append("priority")
    else:
        priority = "MEDIUM"

    # 9. Material & Finish Specs
    material_specs = _match_label([
        r"(?:material\s*(?:&|and)?\s*finish(?:es)?|finish\s*spec(?:s|ifications)?|materials?|veneer|wood\s*species|laminate)\s*[:\-]\s*([^\n\r]{2,180})",
    ])
    if material_specs:
        extracted_fields.append("material_specs")
    else:
        detected_mats = [
            kw for kw in ("Walnut", "White Oak", "Maple", "Quartz", "Solid Surface", "Plastic Laminate", "Brushed Brass", "Acoustic Paneling", "Stainless Steel")
            if kw.lower() in lower_text
        ]
        if detected_mats:
            material_specs = ", ".join(detected_mats)
            extracted_fields.append("material_specs")

    # 10. Scope Description
    description = _match_label([
        r"(?:scope\s*of\s*work|scope\s*description|project\s*description|scope|description|summary)\s*[:\-]\s*([^\n\r]{5,350})",
    ])
    sheets_found = sorted(set(re.findall(r"\b(?:A|ID|MW|AD|I)-\d{3}(?:\.\d+)?\b", full_text)))[:12]
    if description:
        extracted_fields.append("description")
    elif meta_subject:
        description = meta_subject[:350]
        extracted_fields.append("description")
    elif full_text:
        detected_items = [
            kw for kw in (
                "reception desk", "boardroom", "wall paneling", "casework", "cabinetry",
                "credenza", "vanity", "coffee bar", "banquette", "shelving", "millwork", "joinery",
            )
            if kw in lower_text
        ]
        parts = []
        if detected_items:
            parts.append("Millwork scope includes " + ", ".join(detected_items[:6]) + ".")
        if sheets_found:
            parts.append(f"Referenced drawing sheets: {', '.join(sheets_found[:6])}.")
        if total_pages:
            parts.append(f"Extracted from {total_pages} PDF page(s).")
        description = " ".join(parts)
        if description:
            extracted_fields.append("description")

    return {
        "success": True,
        "pages_scanned": total_pages,
        "source_files": source_files,
        "detected_sheets": sheets_found,
        "extracted_fields": extracted_fields,
        "details": {
            "name": proj_name,
            "client_company": client_company,
            "client_contact": client_contact,
            "contact_email": contact_email,
            "site_location": site_location,
            "project_type": project_type,
            "target_date": target_date or "",
            "priority": priority,
            "material_specs": material_specs,
            "description": description,
            "submission_notes": "",
        },
    }


@phase3_router.post("/client/projects/{project_id}/files")
def generate_client_project_file_upload_url(
    project_id: str,
    payload: ClientFilePresignPayload,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Phase 3: Generates a 15-minute presigned S3 PUT URL for one of the 4 intake files:
    Arch PDF (mandatory), CAD (optional), PMWB (mandatory), CTA (mandatory).
    """
    project = verify_client_project_access(project_id, current_user, db)
    if not (payload.file_name or "").strip():
        raise HTTPException(status_code=422, detail="file_name is required")

    try:
        canonical_type = normalize_file_type(payload.file_type)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    customer = db.get(Customer, project.customer_id) if project.customer_id else None
    client_name = customer.name if customer else (current_user.name or "Client")

    presigned = generate_presigned_upload_url(
        file_name=payload.file_name.strip(),
        project_id=project.id,
        file_type=canonical_type,
        content_type=payload.content_type or "application/octet-stream",
        client_name=client_name,
        project_name=project.name,
    )

    # Upsert staged ProjectDocument row for this file_type so /finalize can verify mandatory files
    existing_doc = (
        db.query(ProjectDocument)
        .filter(
            ProjectDocument.project_id == project.id,
            ProjectDocument.folder_type == "input",
            ProjectDocument.sheet_id == canonical_type,
        )
        .first()
    )
    if existing_doc:
        existing_doc.file_name = payload.file_name.strip()
        existing_doc.s3_key = presigned.s3_key
        existing_doc.uploaded_by = current_user.id
    else:
        db.add(
            ProjectDocument(
                project_id=project.id,
                folder_type="input",
                sheet_id=canonical_type,
                file_name=payload.file_name.strip(),
                s3_key=presigned.s3_key,
                uploaded_by=current_user.id,
            )
        )
    db.commit()

    return {
        "presigned_url": str(presigned),
        "upload_url": str(presigned),
        "s3_key": presigned.s3_key,
        "bucket": presigned.bucket,
        "file_name": payload.file_name.strip(),
        "file_type": canonical_type,
        "content_type": payload.content_type or "application/octet-stream",
        "expires_in": presigned.expires_in,
        "mandatory": canonical_type in MANDATORY_FILE_TYPES,
        "mandatory_file_types": list(MANDATORY_FILE_TYPES),
        "optional_file_types": list(OPTIONAL_FILE_TYPES),
    }


@phase3_router.post("/client/projects/{project_id}/ finalize" if False else "/client/projects/{project_id}/finalize")
async def finalize_client_project_submission(
    project_id: str,
    payload: Optional[FinalizeProjectPayload] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Phase 3: Finalizes client project intake after S3 uploads complete.
    Validates that mandatory files (Arch PDF, PMWB, CTA) are present, saves metadata in
    `project_documents` (and `documents`/`document_versions`), sets status to Pending_Review,
    and sends in-app notification to Admins/Approvers.
    """
    project = verify_client_project_access(project_id, current_user, db)
    now = datetime.now(timezone.utc)

    # Merge any files explicitly passed in payload with staged ProjectDocument rows
    if payload and payload.files:
        for f_item in payload.files:
            try:
                canonical_type = normalize_file_type(f_item.file_type)
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc))

            existing_doc = (
                db.query(ProjectDocument)
                .filter(
                    ProjectDocument.project_id == project.id,
                    ProjectDocument.folder_type == "input",
                    ProjectDocument.sheet_id == canonical_type,
                )
                .first()
            )
            if existing_doc:
                existing_doc.file_name = f_item.file_name.strip()
                existing_doc.s3_key = f_item.s3_key.strip()
                existing_doc.uploaded_by = current_user.id
            else:
                db.add(
                    ProjectDocument(
                        project_id=project.id,
                        folder_type="input",
                        sheet_id=canonical_type,
                        file_name=f_item.file_name.strip(),
                        s3_key=f_item.s3_key.strip(),
                        uploaded_by=current_user.id,
                    )
                )
        db.flush()

    staged_docs = (
        db.query(ProjectDocument)
        .filter(
            ProjectDocument.project_id == project.id,
            ProjectDocument.folder_type == "input",
        )
        .all()
    )

    present_types = set()
    for d in staged_docs:
        if d.sheet_id:
            try:
                present_types.add(normalize_file_type(d.sheet_id))
            except ValueError:
                pass

    missing_mandatory = [ft for ft in MANDATORY_FILE_TYPES if ft not in present_types]
    if missing_mandatory:
        raise HTTPException(
            status_code=400,
            detail=f"Missing mandatory files: {', '.join(missing_mandatory)}. Arch PDF, PMWB, and CTA are required.",
        )

    # Ensure logical Document + DocumentVersion rows also exist for Admin Review & Document Vault
    saved_files = []
    for pd in staged_docs:
        doc_row = (
            db.query(Document)
            .filter(
                Document.project_id == project.id,
                Document.category == (pd.sheet_id or "GENERAL"),
            )
            .first()
        )
        if not doc_row:
            doc_row = Document(
                project_id=project.id,
                category=(pd.sheet_id or "GENERAL")[:120],
                title=pd.file_name,
                file_name=pd.file_name,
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
                    object_key=pd.s3_key,
                    bucket="quade-dev-files",
                    mime_type="application/pdf" if pd.file_name.lower().endswith(".pdf") else "application/octet-stream",
                    size_bytes=1024,
                    upload_status=UploadStatus.UPLOADED,
                    uploaded_by=current_user.id,
                    completed_at=now,
                )
            )
        dl_url = str(generate_presigned_download_url(pd.s3_key))
        saved_files.append(
            {
                "id": pd.id,
                "file_name": pd.file_name,
                "file_type": pd.sheet_id,
                "s3_key": pd.s3_key,
                "uploaded_by": pd.uploaded_by,
                "download_url": dl_url,
                "presigned_url": dl_url,
            }
        )

    project.review_status = "pending"
    project.workflow_state = "pending_review"
    project.submitted_at = now

    has_submitted_review = (
        db.query(ProjectReview)
        .filter(ProjectReview.project_id == project.id, ProjectReview.action == "submitted")
        .first()
    )
    if not has_submitted_review:
        db.add(
            ProjectReview(
                project_id=project.id,
                reviewer_id=current_user.id,
                action="submitted",
                notes="Client finalized S3 document intake.",
            )
        )

    record_audit(
        db,
        current_user,
        "project.finalized_intake",
        "project",
        project.id,
        project_id=project.id,
        detail={"files_count": len(saved_files)},
    )
    db.commit()
    db.refresh(project)

    await notify_approvers_project_submitted(project, db)

    return {
        "success": True,
        "project_id": project.id,
        "status": "Pending_Review",
        "review_status": project.review_status,
        "workflow_state": project.workflow_state,
        "files_saved": len(saved_files),
        "files": saved_files,
        "documents": saved_files,
    }


@phase3_router.get("/client-portal/overview")
def get_client_portal_overview(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Common client dashboard: project counts, per-project progress (for the bar chart),
    project grid cards, and files RETURNED by Product Engineers (kept separate from client intake files).
    """
    from sqlalchemy import or_

    q = db.query(Project).filter(Project.status != ProjectStatus.ARCHIVED)
    if current_user.role == UserRole.CLIENT:
        cust_ids = [
            r.customer_id for r in db.query(CustomerUser).filter(CustomerUser.user_id == current_user.id).all()
        ]
        cond = Project.created_by == current_user.id
        if cust_ids:
            cond = or_(cond, Project.customer_id.in_(cust_ids))
        q = q.filter(cond)
    projects = q.order_by(Project.created_at.desc()).limit(100).all()
    ids = [p.id for p in projects]

    wo_by_project: Dict[str, List[WorkOrder]] = {}
    if ids:
        for wo in db.query(WorkOrder).filter(WorkOrder.project_id.in_(ids)).all():
            wo_by_project.setdefault(wo.project_id, []).append(wo)

    def _label(p: Project) -> str:
        state = p.workflow_state or "pending_review"
        if p.review_status == "rejected" or state == "rejected":
            return "Rejected"
        if state == "info_requested":
            return "Info_Requested"
        if p.review_status == "pending" or state == "pending_review":
            return "Pending_Review"
        if state == "client_review":
            return "Ready_For_Verification"
        if state in ("approved_released", "production_field", "closeout", "archived"):
            return "Completed"
        if state in ("team_assigned", "in_progress", "qc_review"):
            return "In_Progress"
        return "Approved"

    stage_progress = {
        "pending_review": 5, "info_requested": 5, "rejected": 0, "approved": 15,
        "team_assigned": 25, "in_progress": 45, "qc_review": 75, "client_review": 90,
        "approved_released": 100, "production_field": 100, "closeout": 100, "archived": 100,
    }

    cards = []
    status_counts: Dict[str, int] = {}
    for p in projects:
        wos = wo_by_project.get(p.id, [])
        stage_pct = stage_progress.get(p.workflow_state or "pending_review", 5)
        if wos and stage_pct < 90:
            done = len([w for w in wos if (w.qc_status or "") == "Approved"])
            wo_pct = round(done * 100 / len(wos))
            progress = max(stage_pct, min(89, 25 + round(wo_pct * 0.6)))
        else:
            progress = stage_pct
        label = _label(p)
        status_counts[label] = status_counts.get(label, 0) + 1
        cust = db.get(Customer, p.customer_id) if p.customer_id else None
        cards.append({
            "id": p.id,
            "project_number": p.project_number or f"QC-{p.id[:8]}",
            "name": p.name,
            "client_name": cust.name if cust else "",
            "site_location": p.site_location or "",
            "status": label,
            "workflow_state": p.workflow_state,
            "progress": progress,
            "rooms": db.query(ProjectRoom).filter(ProjectRoom.project_id == p.id).count(),
            "blocks": db.query(ProjectBlock).filter(ProjectBlock.project_id == p.id).count(),
            "open_rfis": db.query(ProjectRFI).filter(
                ProjectRFI.project_id == p.id,
                ProjectRFI.client_action_required.is_(True),
                ProjectRFI.status != "Closed",
            ).count(),
            "work_orders": len(wos),
            "submitted_at": p.submitted_at.isoformat() if p.submitted_at else (p.created_at.isoformat() if p.created_at else None),
            "needs_verification": p.workflow_state == "client_review",
        })

    # Returned files: anything staff produced (NOT the client's own intake uploads)
    name_by_id = {p.id: p for p in projects}
    returned: List[Dict[str, Any]] = []
    seen_keys = set()
    if ids:
        for pd in (
            db.query(ProjectDocument)
            .filter(ProjectDocument.project_id.in_(ids), ProjectDocument.folder_type != "input")
            .order_by(ProjectDocument.created_at.desc())
            .all()
        ):
            if not pd.s3_key or pd.s3_key in seen_keys:
                continue
            seen_keys.add(pd.s3_key)
            uploader = db.get(User, pd.uploaded_by) if pd.uploaded_by else None
            returned.append({
                "id": pd.id,
                "project_id": pd.project_id,
                "project_name": name_by_id[pd.project_id].name,
                "file_name": pd.file_name,
                "category": pd.sheet_id or "Project Files",
                "returned_by": uploader.name if uploader else "Product Engineering",
                "returned_at": pd.created_at.isoformat() if pd.created_at else None,
                "s3_key": pd.s3_key,
                "view_url": f"/api/v1/projects/{pd.project_id}/files/{pd.id}/content?disposition=inline",
                "download_url": f"/api/v1/projects/{pd.project_id}/files/{pd.id}/content?disposition=attachment",
                "presigned_url": str(generate_presigned_download_url(pd.s3_key)),
            })
        intake_cats = {"Arch PDF", "CAD", "PMWB", "CTA"}
        for d in (
            db.query(Document)
            .filter(Document.project_id.in_(ids), Document.is_client_visible.is_(True))
            .order_by(Document.created_at.desc())
            .all()
        ):
            if (d.category or "") in intake_cats or not d.versions:
                continue
            author = db.get(User, d.created_by) if d.created_by else None
            if author is None or author.role == UserRole.CLIENT:
                continue
            key = d.versions[0].object_key
            if not key or key in seen_keys:
                continue
            seen_keys.add(key)
            returned.append({
                "id": d.id,
                "project_id": d.project_id,
                "project_name": name_by_id[d.project_id].name,
                "file_name": d.file_name,
                "category": d.category or "Deliverable",
                "returned_by": author.name,
                "returned_at": d.created_at.isoformat() if d.created_at else None,
                "s3_key": key,
                "download_url": str(generate_presigned_download_url(key)),
            })
    returned.sort(key=lambda r: r.get("returned_at") or "", reverse=True)

    avg = round(sum(c["progress"] for c in cards) / len(cards)) if cards else 0
    return {
        "total_projects": len(cards),
        "active_projects": len([c for c in cards if c["status"] in ("Approved", "In_Progress", "Ready_For_Verification")]),
        "pending_review": status_counts.get("Pending_Review", 0),
        "awaiting_verification": status_counts.get("Ready_For_Verification", 0),
        "completed": status_counts.get("Completed", 0),
        "open_rfis": sum(c["open_rfis"] for c in cards),
        "average_progress": avg,
        "status_breakdown": [{"status": k, "count": v} for k, v in status_counts.items()],
        "projects": cards,
        "returned_files": returned,
    }


@phase3_router.get("/admin/review-queue")
def get_admin_review_queue(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_approver),
):
    """
    Phase 3: Returns all projects in `Pending_Review`, including their uploaded files
    with 5-minute presigned S3 download URLs.
    """
    pending_projects = (
        db.query(Project)
        .filter(
            Project.review_status == "pending",
            Project.status != ProjectStatus.ARCHIVED,
        )
        .order_by(Project.submitted_at.desc(), Project.created_at.desc())
        .all()
    )

    queue = []
    for p in pending_projects:
        customer = db.get(Customer, p.customer_id) if p.customer_id else None
        creator = db.get(User, p.created_by) if p.created_by else None
        client_display = (
            customer.name
            if customer
            else (creator.name if creator else "Client Representative")
        )

        # Gather uploaded files from ProjectDocument and Document
        p_docs = (
            db.query(ProjectDocument)
            .filter(ProjectDocument.project_id == p.id)
            .order_by(ProjectDocument.created_at.asc())
            .all()
        )
        files_list = []
        seen_keys = set()
        for pd in p_docs:
            seen_keys.add(pd.s3_key)
            dl_url = str(generate_presigned_download_url(pd.s3_key)) if pd.s3_key else ""
            files_list.append(
                {
                    "id": pd.id,
                    "file_name": pd.file_name,
                    "file_type": pd.sheet_id or pd.folder_type or "Arch PDF",
                    "category": pd.sheet_id or pd.folder_type or "Arch PDF",
                    "s3_key": pd.s3_key,
                    "download_url": dl_url,
                    "presigned_url": dl_url,
                    "uploaded_by": pd.uploaded_by,
                    "created_at": pd.created_at.isoformat() if pd.created_at else None,
                }
            )

        logical_docs = (
            db.query(Document)
            .filter(Document.project_id == p.id)
            .order_by(Document.created_at.asc())
            .all()
        )
        for ld in logical_docs:
            latest_v = ld.versions[0] if ld.versions else None
            s3_key = latest_v.object_key if latest_v else ""
            if s3_key and s3_key in seen_keys:
                continue
            if s3_key:
                seen_keys.add(s3_key)
            dl_url = str(generate_presigned_download_url(s3_key)) if s3_key else ""
            files_list.append(
                {
                    "id": ld.id,
                    "file_name": ld.file_name,
                    "file_type": ld.category,
                    "category": ld.category,
                    "s3_key": s3_key,
                    "download_url": dl_url,
                    "presigned_url": dl_url,
                    "size_bytes": latest_v.size_bytes if latest_v else 0,
                    "mime_type": latest_v.mime_type if latest_v else "application/pdf",
                    "uploaded_by": ld.created_by,
                    "created_at": ld.created_at.isoformat() if ld.created_at else None,
                }
            )

        queue.append(
            {
                "id": p.id,
                "project_id": p.id,
                "project_number": p.project_number or f"QC-{p.id[:8]}",
                "name": p.name,
                "description": p.description or "",
                "client_name": client_display,
                "customer_name": customer.name if customer else client_display,
                "client_email": creator.email if creator else (customer.email if customer else ""),
                "site_location": p.site_location or "",
                "status": "Pending_Review",
                "review_status": p.review_status,
                "workflow_state": p.workflow_state,
                "submitted_at": p.submitted_at.isoformat() if p.submitted_at else (p.created_at.isoformat() if p.created_at else None),
                "created_at": p.created_at.isoformat() if p.created_at else None,
                "file_count": len(files_list),
                "files": files_list,
                "documents": files_list,
            }
        )

    return queue


@router.post("/projects/{project_id}/rooms", status_code=201)
def create_project_room(
    project_id: str,
    payload: CreateProjectRoomPayload,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Assign/create a specific Room and its Elevations under a project."""
    project = verify_client_project_access(project_id, current_user, db)
    _require_staff(current_user)
    if not payload.room_name.strip() or not payload.room_number.strip():
        raise HTTPException(status_code=422, detail="room_name and room_number are required")

    room = ProjectRoom(
        project_id=project.id,
        room_name=payload.room_name.strip(),
        room_number=payload.room_number.strip(),
        level=(payload.level or "Level 01").strip(),
        elevation_count=max(payload.elevation_count, 1),
        arch_plan_ref=payload.arch_plan_ref,
        arch_elevation_ref=payload.arch_elevation_ref,
        work_type=payload.work_type,
        product_type=payload.product_type,
        elevation_type=payload.elevation_type,
        mockup_required=payload.mockup_required,
        mockup_status=payload.mockup_status or ("Pending" if payload.mockup_required else "N/A"),
        remark_rcp=payload.remark_rcp,
        similar_type=payload.similar_type,
        status=payload.status or "In Progress",
    )
    db.add(room)
    db.flush()

    for e_idx in range(1, room.elevation_count + 1):
        db.add(
            RoomElevation(
                room_id=room.id,
                elevation_code=f"EL-{e_idx:02d}",
                title=f"{room.room_name} - Elevation {e_idx}",
                arch_reference=f"{payload.arch_elevation_ref or 'A-201'}-{e_idx}",
                work_type=payload.work_type or "Architectural Millwork",
                status=room.status,
            )
        )
    db.commit()
    db.refresh(room)
    return {
        "success": True,
        "room": {
            "id": room.id,
            "project_id": project.id,
            "room_name": room.room_name,
            "room_number": room.room_number,
            "level": room.level,
            "elevation_count": room.elevation_count,
            "work_type": room.work_type,
            "product_type": room.product_type,
            "status": room.status,
        },
    }


@router.post("/projects/{project_id}/blocks", status_code=201)
def create_project_block(
    project_id: str,
    payload: CreateProjectBlockPayload,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Assign/create a specific Millwork Block under a project."""
    project = verify_client_project_access(project_id, current_user, db)
    _require_staff(current_user)
    if not payload.arch_ref_name.strip() or not payload.mod.strip():
        raise HTTPException(status_code=422, detail="arch_ref_name and mod are required")

    now = datetime.now(timezone.utc)
    block = ProjectBlock(
        project_id=project.id,
        rfi_ref=payload.rfi_ref or "—",
        arch_ref_name=payload.arch_ref_name.strip(),
        mod=payload.mod.strip(),
        product_type=payload.product_type or "Casework",
        quantity=max(payload.quantity, 1),
        quantity_unit=payload.quantity_unit or "Units",
        status=payload.status or "In Progress",
        planned_submission_date=now + timedelta(days=7),
        client_review_date=now + timedelta(days=14),
        required_on_site_date=now + timedelta(days=45),
    )
    db.add(block)
    db.commit()
    db.refresh(block)
    return {
        "success": True,
        "block": {
            "id": block.id,
            "project_id": project.id,
            "rfi_ref": block.rfi_ref,
            "arch_ref_name": block.arch_ref_name,
            "mod": block.mod,
            "product_type": block.product_type,
            "quantity": block.quantity,
            "quantity_unit": block.quantity_unit,
            "status": block.status,
        },
    }


@router.post("/projects/{project_id}/rfis", status_code=201)
def create_project_rfi(
    project_id: str,
    payload: CreateProjectRFIPayload,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Employee/Admin raises an RFI on a specific project and optionally requests Client clarification."""
    project = verify_client_project_access(project_id, current_user, db)
    _require_staff(current_user)
    if not payload.remark.strip():
        raise HTTPException(status_code=422, detail="RFI remark/question is required")

    existing_count = db.query(ProjectRFI).filter(ProjectRFI.project_id == project.id).count()
    rfi_num = (payload.rfi_number or f"RFI-{existing_count + 1:03d}").strip()
    now = datetime.now(timezone.utc)

    rfi = ProjectRFI(
        project_id=project.id,
        rfi_number=rfi_num,
        affected_room_elevation=payload.affected_room_elevation.strip(),
        change_type=payload.change_type or "Design Clarification",
        affected_count=max(payload.affected_count, 1),
        remark=f"[{current_user.name or current_user.role.value}]: {payload.remark.strip()}",
        status="Awaiting Response" if payload.client_action_required else "Open",
        responsible_party=payload.responsible_party or "Client Representative",
        response_due_date=now + timedelta(days=3),
        client_action_required=payload.client_action_required,
    )
    db.add(rfi)

    # Notify the client owner if client clarification is required
    if payload.client_action_required and project.created_by:
        db.add(
            Notification(
                user_id=project.created_by,
                type="rfi_clarification_requested",
                title=f"RFI Clarification Requested: {rfi_num}",
                message=f"{current_user.name or 'Engineering'} requested clarification on {project.name} ({rfi.affected_room_elevation}): {payload.remark.strip()}",
                entity_type="project",
                entity_id=project.id,
                action_url=f"/dashboard/client?project={project.id}&tab=rfis",
            )
        )

    db.commit()
    db.refresh(rfi)
    return {
        "success": True,
        "rfi": {
            "id": rfi.id,
            "rfi_ref": rfi.rfi_number,
            "affected_room_elevation": rfi.affected_room_elevation,
            "change_type": rfi.change_type,
            "remark": rfi.remark,
            "status": rfi.status,
            "client_action_required": rfi.client_action_required,
        },
    }


@router.post("/projects/{project_id}/rfis/{rfi_id}/clarify")
def clarify_project_rfi(
    project_id: str,
    rfi_id: str,
    payload: ClarifyRFIPayload,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Client (or employee) posts a clarification message on an RFI in the RFI Clarification Chat.
    Updates the RFI thread, marks it Answered when the client responds, and notifies staff.
    """
    project = verify_client_project_access(project_id, current_user, db)
    rfi = (
        db.query(ProjectRFI)
        .filter(ProjectRFI.id == rfi_id, ProjectRFI.project_id == project.id)
        .first()
    )
    if not rfi:
        raise HTTPException(status_code=404, detail="RFI not found for this project")
    if not (payload.clarification or "").strip():
        raise HTTPException(status_code=422, detail="Clarification message cannot be empty")

    author_label = f"{current_user.name or 'User'} ({current_user.role.value})"
    timestamp_str = datetime.now(timezone.utc).strftime("%b %d %H:%M UTC")
    new_entry = f"\n[{timestamp_str} - {author_label}]: {payload.clarification.strip()}"
    rfi.remark = f"{rfi.remark or ''}{new_entry}".strip()
    rfi.updated_at = datetime.now(timezone.utc)

    if current_user.role == UserRole.CLIENT:
        rfi.status = "Answered"
        rfi.client_action_required = False
        # Notify project reviewer / admins that client clarified the RFI
        approvers = (
            db.query(User)
            .filter(User.role.in_([UserRole.ADMIN, UserRole.PRODUCT_ENGINEER, UserRole.TEAM_LEAD]))
            .all()
        )
        for appr in approvers:
            db.add(
                Notification(
                    user_id=appr.id,
                    type="rfi_client_clarified",
                    title=f"Client Clarified {rfi.rfi_number} ({project.name})",
                    message=f"{current_user.name or 'Client'} replied on {rfi.rfi_number}: {payload.clarification.strip()}",
                    entity_type="project",
                    entity_id=project.id,
                )
            )
    else:
        rfi.status = "Awaiting Response"
        rfi.client_action_required = True
        if project.created_by:
            db.add(
                Notification(
                    user_id=project.created_by,
                    type="rfi_clarification_requested",
                    title=f"Follow-up on {rfi.rfi_number} ({project.name})",
                    message=f"{current_user.name or 'Engineering'} added a follow-up on {rfi.rfi_number}: {payload.clarification.strip()}",
                    entity_type="project",
                    entity_id=project.id,
                )
            )

    db.commit()
    db.refresh(rfi)
    return {
        "success": True,
        "message": f"Clarification posted on {rfi.rfi_number}",
        "rfi": {
            "id": rfi.id,
            "rfi_ref": rfi.rfi_number,
            "affected_room_elevation": rfi.affected_room_elevation,
            "change_type": rfi.change_type,
            "remark": rfi.remark,
            "status": rfi.status,
            "client_action_required": rfi.client_action_required,
        },
    }


@phase3_router.post("/admin/projects/{project_id}/complete")
def mark_project_completed_for_client_verification(
    project_id: str,
    payload: Optional[CompleteProjectReviewPayload] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_approver),
):
    """
    Admin / Product Engineer marks a project's operations & deliverables complete
    and sends a notification to the Client so the Client can view and verify the project.
    """
    project = db.get(Project, project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    if project.review_status != "approved":
        raise HTTPException(
            status_code=400,
            detail="Project must be approved before it can be marked complete for client verification.",
        )
    if project.workflow_state in ("client_review", "approved_released", "production_field", "closeout", "archived"):
        raise HTTPException(status_code=400, detail="Project is already past the engineering completion stage.")

    notes = (payload.summary_notes if payload and payload.summary_notes else "Project operations and QC review completed. Ready for client verification.")
    now = datetime.now(timezone.utc)
    project.review_status = "approved"
    project.workflow_state = "client_review"
    project.reviewed_by = current_user.id
    project.reviewed_at = now

    db.add(
        ProjectReview(
            project_id=project.id,
            reviewer_id=current_user.id,
            action="operations_completed",
            notes=notes,
        )
    )

    if project.created_by:
        db.add(
            Notification(
                user_id=project.created_by,
                type="project_completed_for_verification",
                title=f"Project Ready for Your Verification: {project.name}",
                message=notes,
                entity_type="project",
                entity_id=project.id,
                action_url=f"/dashboard/client?project={project.id}",
            )
        )

    log_audit_event(
        db,
        user=current_user,
        action="COMPLETE_PROJECT_FOR_CLIENT_VERIFICATION",
        entity_type="project",
        entity_id=project.id,
        project_id=project.id,
    )
    db.commit()
    return {
        "success": True,
        "project_id": project.id,
        "status": "Awaiting_Client_Verification",
        "workflow_state": project.workflow_state,
        "message": "Project marked complete and client notified for verification.",
    }


@router.post("/projects/{project_id}/verify")
def client_verify_completed_project(
    project_id: str,
    payload: Optional[ClientVerifyProjectPayload] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Client verifies and approves the completed project deliverables."""
    project = verify_client_project_access(project_id, current_user, db)
    if project.workflow_state != "client_review":
        raise HTTPException(
            status_code=400,
            detail="Project is not ready for verification yet. Engineering must return the completed work first.",
        )
    comments = (payload.comments if payload and payload.comments else "Client verified and signed off on project deliverables.")
    verified = True if payload is None else payload.verified

    if verified:
        project.workflow_state = "approved_released"
        project.review_status = "approved"
        action_label = "client_verified"
    else:
        project.workflow_state = "in_progress"
        action_label = "client_revision_requested"

    record = ClientApprovalRecord(
        project_id=project.id,
        document_name=f"Project Verification Sign-Off: {project.name}",
        client_user_id=current_user.id,
        client_user_name=current_user.name or "Client",
        action=action_label,
        comment=comments,
    )
    db.add(record)
    db.add(
        ProjectReview(
            project_id=project.id,
            reviewer_id=current_user.id,
            action=action_label,
            notes=comments,
        )
    )

    approvers = (
        db.query(User)
        .filter(User.role.in_([UserRole.ADMIN, UserRole.PRODUCT_ENGINEER, UserRole.TEAM_LEAD]))
        .all()
    )
    for appr in approvers:
        db.add(
            Notification(
                user_id=appr.id,
                type=action_label,
                title=f"Client {'Verified' if verified else 'Requested Revision on'} Project: {project.name}",
                message=comments,
                entity_type="project",
                entity_id=project.id,
            )
        )

    db.commit()
    return {
        "success": True,
        "project_id": project.id,
        "verified": verified,
        "workflow_state": project.workflow_state,
        "message": "Project verification recorded.",
    }
