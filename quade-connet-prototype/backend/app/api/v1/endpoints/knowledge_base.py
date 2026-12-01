import uuid
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.v1.endpoints.auth import get_current_user
from app.core.database import get_db
from app.models.client_portal import ClientSupportTicket
from app.models.user import User

router = APIRouter(prefix="/knowledge-base", tags=["Client Knowledge Base & Support"])

CATEGORIES = [
    {"id": "getting-started", "label": "Getting Started", "icon": "Sparkles"},
    {"id": "submittals", "label": "Submittals & Drawings", "icon": "FileText"},
    {"id": "rfis", "label": "RFIs & Change Orders", "icon": "HelpCircle"},
    {"id": "approvals", "label": "Client Approvals & QC", "icon": "CheckCircle"},
]

ARTICLES = [
    {
        "id": "kb-01",
        "category": "Getting Started",
        "category_id": "getting-started",
        "title": "How to Submit a New Architectural Millwork Project",
        "slug": "submit-new-project",
        "short_description": "Step-by-step guide to submitting project scope, Architecture PDFs, PMWB Excel, and CTA documents.",
        "content": (
            "1. Click '+ Submit New Project' in the top bar or open the Intake & Uploads tab.\n"
            "2. Fill in your Project Name, Project Type, Site Location, and Target Dates.\n"
            "3. Attach your mandatory intake files: Architecture Plan (PDF), PMWB Workbook (Excel), and CTA (PDF). "
            "CAD Cut Sheets (.dwg/.dxf) are optional.\n"
            "4. Once submitted, your project is routed directly to the QUADE Admin & Product Engineering team for review."
        ),
        "reading_time_min": 3,
        "is_popular": True,
        "is_video_tutorial": False,
        "tags": ["intake", "upload", "submit", "new project", "pmwb", "cta"],
        "contextual_module": "intake_list",
        "created_at": "Nov 10, 2026",
    },
    {
        "id": "kb-02",
        "category": "Submittals & Drawings",
        "category_id": "submittals",
        "title": "Understanding Rooms, Elevations & Block Registers",
        "slug": "rooms-elevations-blocks",
        "short_description": "Learn how architectural rooms map to individual elevations, MOD blocks, and fabrication schedules.",
        "content": (
            "The Rooms & Elevations Register tracks every room in your architectural scope along with its level, "
            "architectural plan reference, mockup status, and individual elevation sheets.\n\n"
            "The Block Creation Register tracks modular fabrication units (MODs), planned vs. actual submission dates, "
            "client review deadlines, and required-on-site milestones."
        ),
        "reading_time_min": 4,
        "is_popular": True,
        "is_video_tutorial": False,
        "tags": ["rooms", "elevations", "blocks", "mod", "register", "scope"],
        "contextual_module": "rooms",
        "created_at": "Nov 12, 2026",
    },
    {
        "id": "kb-03",
        "category": "RFIs & Change Orders",
        "category_id": "rfis",
        "title": "Responding to RFIs & Field Dimension Clarifications",
        "slug": "responding-to-rfis",
        "short_description": "How to review open RFIs requiring client action and keep fabrication timelines on track.",
        "content": (
            "Open the RFIs & Changes tab to view all active Requests for Information.\n"
            "Items flagged with 'Client Action Required' need your confirmation on finishes, veneer grain direction, "
            "site dimensions, or MEP/equipment cutouts before shop drawings can be finalized for fabrication."
        ),
        "reading_time_min": 3,
        "is_popular": True,
        "is_video_tutorial": False,
        "tags": ["rfi", "change", "clarification", "dimensions", "field"],
        "contextual_module": "rfis",
        "created_at": "Nov 14, 2026",
    },
    {
        "id": "kb-04",
        "category": "Client Approvals & QC",
        "category_id": "approvals",
        "title": "Reviewing & Approving Shop Drawing Submittals",
        "slug": "approving-shop-drawings",
        "short_description": "How to inspect QC-verified shop drawings, request revisions, or issue final approval.",
        "content": (
            "Navigate to the Documents or Approvals tab to inspect QC-approved shop drawing packages.\n"
            "Click 'Review / Approve' on any drawing to either issue 'Approved' sign-off or 'Revision Requested' "
            "with specific markup comments. Every decision is permanently recorded in the Approval History audit log."
        ),
        "reading_time_min": 3,
        "is_popular": True,
        "is_video_tutorial": True,
        "video_url": "",
        "tags": ["approval", "qc", "revision", "shop drawing", "submittal", "sign-off"],
        "contextual_module": "approvals",
        "created_at": "Nov 16, 2026",
    },
]


@router.get("/articles")
def list_articles(
    category_id: Optional[str] = Query(None),
    search: Optional[str] = Query(None),
    popular_only: Optional[bool] = Query(False),
    contextual_module: Optional[str] = Query(None),
    current_user: User = Depends(get_current_user),
):
    items = ARTICLES
    if category_id and category_id != "all":
        items = [a for a in items if a["category_id"] == category_id]
    if popular_only:
        items = [a for a in items if a["is_popular"]]
    if contextual_module:
        items = [a for a in items if a.get("contextual_module") == contextual_module]
    if search:
        q = search.strip().lower()
        items = [
            a for a in items
            if q in a["title"].lower()
            or q in a["short_description"].lower()
            or any(q in t.lower() for t in a["tags"])
        ]

    cat_counts = []
    for c in CATEGORIES:
        count = len([a for a in ARTICLES if a["category_id"] == c["id"]])
        cat_counts.append({**c, "count": count})

    return {"total": len(items), "categories": cat_counts, "articles": items}


@router.get("/articles/{slug_or_id}")
def get_article(slug_or_id: str, current_user: User = Depends(get_current_user)):
    for a in ARTICLES:
        if a["id"] == slug_or_id or a["slug"] == slug_or_id:
            return a
    raise HTTPException(status_code=404, detail="Article not found")


class AskPayload(BaseModel):
    query: str


@router.post("/assistant/ask")
def ask_assistant(payload: AskPayload, current_user: User = Depends(get_current_user)):
    q = payload.query.strip().lower()
    scored = []
    for a in ARTICLES:
        score = 0
        if q in a["title"].lower():
            score += 5
        if q in a["short_description"].lower():
            score += 3
        for tag in a["tags"]:
            if tag in q or any(word in tag for word in q.split() if len(word) > 2):
                score += 2
        if score > 0:
            scored.append((score, a))

    scored.sort(key=lambda x: x[0], reverse=True)
    if scored:
        primary = scored[0][1]
        related = [x[1] for x in scored[1:3]]
        return {
            "found": True,
            "answer": primary["content"],
            "primary_guide": {
                "title": primary["title"],
                "slug": primary["slug"],
                "category": primary["category"],
            },
            "related_articles": [
                {"title": r["title"], "slug": r["slug"], "category": r["category"]}
                for r in related
            ],
            "suggested_questions": [
                "How do I submit a new project?",
                "How do I approve shop drawings?",
                "How do RFIs work?",
            ],
        }

    return {
        "found": False,
        "answer": (
            "I couldn't find an exact article for that question, but you can browse the guides below "
            "or submit a direct support inquiry to your QUADE Project Manager."
        ),
        "related_articles": [
            {"title": a["title"], "slug": a["slug"], "category": a["category"]}
            for a in ARTICLES[:3]
        ],
        "suggested_questions": [
            "How do I submit a new project?",
            "How do I approve shop drawings?",
            "How do rooms and blocks work?",
        ],
    }


@router.get("/progress")
def get_learning_progress(current_user: User = Depends(get_current_user)):
    return {
        "tour_completed": False,
        "tour_step": 0,
        "viewed_count": 1,
        "total_articles": len(ARTICLES),
        "learning_percentage": 25,
    }


class TourPayload(BaseModel):
    tour_completed: bool
    tour_step: int


@router.post("/progress/tour")
def update_tour(payload: TourPayload, current_user: User = Depends(get_current_user)):
    return {"success": True, "tour_completed": payload.tour_completed}


class SupportTicketPayload(BaseModel):
    project_id: Optional[str] = None
    project_name: Optional[str] = None
    topic: str = "General Help"
    subject: str
    description: str


@router.post("/support")
def submit_support_ticket(
    payload: SupportTicketPayload,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    ticket_num = f"SUP-{str(uuid.uuid4())[:6].upper()}"
    ticket = ClientSupportTicket(
        ticket_number=ticket_num,
        user_id=current_user.id,
        project_id=payload.project_id,
        project_name=payload.project_name,
        topic=payload.topic,
        subject=payload.subject.strip(),
        description=payload.description.strip(),
        status="Open",
    )
    db.add(ticket)
    db.commit()
    return {
        "success": True,
        "ticket_number": ticket_num,
        "message": f"Support inquiry {ticket_num} submitted successfully.",
    }


@router.get("/support/my-tickets")
def get_my_tickets(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    rows = (
        db.query(ClientSupportTicket)
        .filter(ClientSupportTicket.user_id == current_user.id)
        .order_by(ClientSupportTicket.created_at.desc())
        .all()
    )
    return {
        "total": len(rows),
        "tickets": [
            {
                "id": r.id,
                "ticket_number": r.ticket_number,
                "topic": r.topic,
                "subject": r.subject,
                "project_name": r.project_name or "General",
                "status": r.status,
                "created_at": r.created_at.strftime("%b %d, %Y") if r.created_at else "Today",
            }
            for r in rows
        ],
    }
