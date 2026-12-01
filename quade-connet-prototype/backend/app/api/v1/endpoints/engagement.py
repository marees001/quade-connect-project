"""
Phase 9 Part 2 & Part 5 Backend Endpoints:
- Snap Shorts team micro-feed: POST /api/v1/feed/snap, GET /api/v1/feed/snap
- Daily Quote: GET /api/v1/engagement/quote
- Achievements (yesterday completion > 80%): GET /api/v1/engagement/achievements
- Bluebeam Studio Deep-Link generator: GET /api/v1/bluebeam/deep-link
"""

from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List, Optional
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.api.v1.endpoints.auth import get_current_user
from app.core.database import get_db
from app.models.employee import EmployeeAchievement, SnapShort
from app.models.operations import ProjectDocument, WorkOrder, WorkOrderBreakdown, WorkOrderDocument
from app.models.user import User
from app.services.s3_service import generate_presigned_download_url

router = APIRouter(tags=["Phase 9 Engagement & Integrations"])

DAILY_QUOTES: List[Dict[str, str]] = [
    {
        "text": "Precision in the drawing eliminates friction on the shop floor.",
        "author": "QUADE Millwork Standards",
        "category": "Craftsmanship",
    },
    {
        "text": "Measure twice, detail once, and verify every architectural reference.",
        "author": "AWI Engineering Principle",
        "category": "Quality",
    },
    {
        "text": "Great teams don't wait for redlines—they catch inconsistencies before submittal.",
        "author": "QUADE QC Guild",
        "category": "Excellence",
    },
    {
        "text": "Small, disciplined engineering steps compound into zero-defect project deliveries.",
        "author": "QUADE Operations",
        "category": "Execution",
    },
    {
        "text": "Clarity in scope, dimensions, and hardware callouts is the highest form of respect for fabrication.",
        "author": "Millwork Detailing Handbook",
        "category": "Craftsmanship",
    },
    {
        "text": "Every clean sheet revision saves hours on site and builds lasting client trust.",
        "author": "QUADE Delivery Team",
        "category": "Client Focus",
    },
    {
        "text": "Consistency across elevations, plans, and schedules turns complex architecture into buildable art.",
        "author": "QUADE Design Engineering",
        "category": "Standards",
    },
]


class SnapShortCreate(BaseModel):
    content: str = Field(..., min_length=2, max_length=280)


@router.post("/feed/snap", status_code=status.HTTP_201_CREATED)
def create_snap_short(
    payload: SnapShortCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Dict[str, Any]:
    text = payload.content.strip()
    if not text:
        raise HTTPException(status_code=400, detail="Snap update cannot be empty.")

    snap = SnapShort(
        user_id=current_user.id,
        organization_id=current_user.organization_id,
        author_name=current_user.name or current_user.email,
        author_role=getattr(current_user.role, "value", str(current_user.role)),
        content=text,
    )
    db.add(snap)
    db.commit()
    db.refresh(snap)

    return {
        "id": snap.id,
        "user_id": snap.user_id,
        "author_name": snap.author_name,
        "author_role": snap.author_role,
        "content": snap.content,
        "created_at": snap.created_at.isoformat() if snap.created_at else None,
    }


@router.get("/feed/snap")
def list_snap_shorts(
    limit: int = Query(default=15, ge=1, le=50),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Dict[str, Any]:
    q = db.query(SnapShort)
    if current_user.organization_id:
        q = q.filter(
            or_(
                SnapShort.organization_id == current_user.organization_id,
                SnapShort.organization_id.is_(None),
            )
        )
    rows = q.order_by(SnapShort.created_at.desc()).limit(limit).all()
    return {
        "items": [
            {
                "id": s.id,
                "user_id": s.user_id,
                "author_name": s.author_name,
                "author_role": s.author_role,
                "content": s.content,
                "created_at": s.created_at.isoformat() if s.created_at else None,
            }
            for s in rows
        ]
    }


@router.get("/engagement/quote")
def get_daily_quote(
    current_user: User = Depends(get_current_user),
) -> Dict[str, Any]:
    today = date.today()
    idx = today.toordinal() % len(DAILY_QUOTES)
    q = DAILY_QUOTES[idx]
    return {
        "date": today.isoformat(),
        "text": q["text"],
        "author": q["author"],
        "category": q["category"],
    }


@router.get("/engagement/achievements")
def get_engagement_achievements(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Dict[str, Any]:
    """Check yesterday's completion rate (> 80% unlocks achievement) + earned badges."""
    yesterday = date.today() - timedelta(days=1)
    y_start = datetime(yesterday.year, yesterday.month, yesterday.day, tzinfo=timezone.utc)
    y_end = y_start + timedelta(days=1)

    bd_all = (
        db.query(WorkOrderBreakdown)
        .filter(
            WorkOrderBreakdown.assigned_engineer_id == current_user.id,
            WorkOrderBreakdown.updated_at >= y_start,
            WorkOrderBreakdown.updated_at < y_end,
        )
        .all()
    )
    total_y = len(bd_all)
    completed_y = sum(
        1 for b in bd_all if (b.status or "").lower() in ("completed", "done", "approved")
    )

    if total_y == 0:
        wos = (
            db.query(WorkOrder)
            .filter(
                or_(
                    WorkOrder.assigned_engineer_id == current_user.id,
                    WorkOrder.engineer_id == current_user.id,
                    WorkOrder.assigned_to == current_user.id,
                )
            )
            .all()
        )
        total_y = len(wos)
        completed_y = sum(
            1
            for w in wos
            if (w.eng_status or "").lower() in ("completed", "approved", "ready for qc")
            or (w.status or "").lower() in ("completed", "approved", "verified_completed", "ready for qc")
        )

    completion_pct = round((completed_y / total_y) * 100.0, 1) if total_y > 0 else 0.0
    unlocked = completion_pct > 80.0

    existing = (
        db.query(EmployeeAchievement)
        .filter(EmployeeAchievement.user_id == current_user.id)
        .order_by(EmployeeAchievement.awarded_at.desc())
        .all()
    )
    if unlocked and not any(a.achievement_type == "HIGH_COMPLETION_STREAK" for a in existing):
        ach = EmployeeAchievement(
            user_id=current_user.id,
            achievement_type="HIGH_COMPLETION_STREAK",
        )
        db.add(ach)
        db.commit()
        db.refresh(ach)
        existing.insert(0, ach)

    return {
        "unlocked": unlocked,
        "banner_text": "🏆 Achievement Unlocked! Over 80% task completion rate." if unlocked else None,
        "yesterday_completion_pct": completion_pct,
        "achievements": [
            {
                "id": a.id,
                "achievement_type": a.achievement_type,
                "awarded_at": a.awarded_at.isoformat() if a.awarded_at else None,
            }
            for a in existing[:10]
        ],
    }


@router.get("/bluebeam/deep-link")
def generate_bluebeam_deep_link(
    s3_key: Optional[str] = Query(default=None),
    doc_id: Optional[str] = Query(default=None),
    file_url: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Dict[str, Any]:
    """
    Phase 9.3: Generate a Bluebeam Studio desktop deep link (`bluebeam://open?file={presigned_s3_url}`).
    """
    resolved_key = s3_key
    resolved_url = file_url

    if not resolved_key and doc_id:
        pdoc = db.query(ProjectDocument).filter(ProjectDocument.id == doc_id).first()
        if pdoc and pdoc.s3_key:
            resolved_key = pdoc.s3_key
        else:
            wdoc = db.query(WorkOrderDocument).filter(WorkOrderDocument.id == doc_id).first()
            if wdoc and wdoc.s3_key:
                resolved_key = wdoc.s3_key

    if resolved_key and not resolved_url:
        try:
            resolved_url = generate_presigned_download_url(resolved_key, expires_in=900)
        except Exception:
            resolved_url = None

    if not resolved_url:
        raise HTTPException(
            status_code=404,
            detail="Could not generate presigned URL for Bluebeam. Please download the PDF locally.",
        )

    deep_link = f"bluebeam://open?file={quote(resolved_url, safe='')}"
    return {
        "deep_link": deep_link,
        "presigned_url": resolved_url,
        "fallback_message": "Please download the file to open in Bluebeam.",
    }
