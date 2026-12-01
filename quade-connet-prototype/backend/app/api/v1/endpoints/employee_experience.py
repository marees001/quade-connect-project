import json
import os
import urllib.request
from datetime import date, datetime, timezone
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.api.v1.endpoints.admin_work_orders import _generate_wbs_breakdowns_for_wo
from app.api.v1.endpoints.auth import get_current_user
from app.core.database import get_db
from app.dependencies.auth import _normalize_role
from app.models.employee import (
    DailyLog,
    EmployeeAchievement,
    EmployeeEnrollment,
    EmployeeQuestion,
    LearningCourse,
    QuestionMessage,
)
from app.models.operations import (
    QCReviewResponse,
    TimeLog,
    WorkOrder,
    WorkOrderBreakdown,
)
from app.models.project import Project, ProjectMember
from app.models.user import User
from app.schemas.employee import (
    AskQuadeAIRequest,
    AskQuadeAIResponse,
    AssignTrainingPayload,
    CourseProgressUpdate,
    DashboardKPI,
    EmployeeQuestionCreate,
    EmployeeQuestionResponse,
    LearningCourseResponse,
    MyDayTaskItem,
    QuestionMessageCreate,
    QuestionMessageResponse,
    RejectedTask,
)
from app.services.estimation_engine import calculate_estimate
from app.services.notifications import create_notification

router = APIRouter()

MANAGER_ROLES = {"admin", "product_engineer", "team_lead", "pm", "project_manager", "operations_head"}

QUADE_AI_SYSTEM_PROMPT = (
    "You are QUADE AI, an expert millwork engineering assistant. Answer technical questions "
    "about drafting, dimensions, hardware, and millwork standards accurately and concisely."
)

DEFAULT_LEARNING_COURSES = [
    {
        "title": "AWI Premium Grade Dimensions & Scribe Tolerances",
        "description": "Master overall elevation dimensioning, V.I.F. callouts, wall scribe fillers, and ADA knee-space clearances.",
        "video_url": "https://commondatastorage.googleapis.com/gtv-videos-bucket/sample/ForBiggerBlazes.mp4",
        "category": "Dimensions",
        "duration_minutes": 14,
        "thumbnail_label": "SOP-101 · DIMENSIONS",
    },
    {
        "title": "101 QC Checklist Mastery & Zero-Defect Shop Drawings",
        "description": "Walk through all 12 categories of the QUADE 101 QC Checklist so your drawings pass QC on the first submission.",
        "video_url": "https://commondatastorage.googleapis.com/gtv-videos-bucket/sample/ForBiggerEscapes.mp4",
        "category": "QC Standards",
        "duration_minutes": 18,
        "thumbnail_label": "SOP-102 · 101 CHECKLIST",
    },
    {
        "title": "Countertop Overhangs, Support Brackets & Cutout Standards",
        "description": "Engineering rules for stone and solid-surface overhangs, concealed steel stiffeners, sink cutouts, and grommets.",
        "video_url": "https://commondatastorage.googleapis.com/gtv-videos-bucket/sample/ForBiggerFun.mp4",
        "category": "Countertop",
        "duration_minutes": 12,
        "thumbnail_label": "SOP-103 · COUNTERTOPS",
    },
    {
        "title": "Wood Veneer Grain Direction & Sequence Book-Matching",
        "description": "How to annotate vertical vs. horizontal grain arrows and continuous architectural veneer flitch matching.",
        "video_url": "https://commondatastorage.googleapis.com/gtv-videos-bucket/sample/ForBiggerJoy.mp4",
        "category": "Material/Finish",
        "duration_minutes": 16,
        "thumbnail_label": "SOP-104 · VENEER GRAIN",
    },
    {
        "title": "Blum & Hafele Hardware Clearances, Hinges & Drawer Slides",
        "description": "Standard 32mm system boring, soft-close hinge reveal calculations, and heavy-duty undermount slide clearances.",
        "video_url": "https://commondatastorage.googleapis.com/gtv-videos-bucket/sample/ForBiggerMeltdowns.mp4",
        "category": "Hardware & Equipment",
        "duration_minutes": 20,
        "thumbnail_label": "SOP-105 · HARDWARE",
    },
    {
        "title": "3D & 2D Elevation, Plan View & Cross-Section Detailing",
        "description": "Structuring clean 16:9 shop drawing sheets with section bubbles, blocking callouts, and Z-clip wall strapping.",
        "video_url": "https://commondatastorage.googleapis.com/gtv-videos-bucket/sample/WeAreGoingOnBullrun.mp4",
        "category": "3D & 2D Drafting",
        "duration_minutes": 22,
        "thumbnail_label": "SOP-106 · 3D/2D DETAILS",
    },
]


def seed_learning_courses(db: Session) -> List[LearningCourse]:
    """Ensure standard Millwork Engineering training courses exist in learning_courses."""
    existing = db.query(LearningCourse).order_by(LearningCourse.created_at.asc()).all()
    if existing:
        return existing

    created: List[LearningCourse] = []
    for spec in DEFAULT_LEARNING_COURSES:
        course = LearningCourse(
            title=spec["title"],
            description=spec["description"],
            video_url=spec["video_url"],
            category=spec["category"],
            duration_minutes=spec["duration_minutes"],
            thumbnail_label=spec["thumbnail_label"],
        )
        db.add(course)
        created.append(course)
    db.commit()
    return db.query(LearningCourse).order_by(LearningCourse.created_at.asc()).all()


def _verify_project_or_wo_membership(
    db: Session,
    user: User,
    project_id: Optional[str],
    work_order: Optional[WorkOrder],
) -> None:
    role_str = _normalize_role(user.role)
    if role_str in MANAGER_ROLES:
        return

    if work_order and user.id in {
        work_order.assigned_engineer_id,
        work_order.assigned_2d_engineer_id,
        work_order.engineer_id,
        work_order.assigned_to,
        work_order.assigned_qc_id,
        work_order.qc_id,
    }:
        return

    target_pid = project_id or (work_order.project_id if work_order else None)
    if not target_pid:
        return

    member = (
        db.query(ProjectMember)
        .filter(
            ProjectMember.project_id == target_pid,
            ProjectMember.user_id == user.id,
            ProjectMember.is_active.is_(True),
        )
        .first()
    )
    if member:
        return

    has_wo_in_project = (
        db.query(WorkOrder.id)
        .filter(
            WorkOrder.project_id == target_pid,
            or_(
                WorkOrder.assigned_engineer_id == user.id,
                WorkOrder.assigned_2d_engineer_id == user.id,
                WorkOrder.engineer_id == user.id,
                WorkOrder.assigned_to == user.id,
                WorkOrder.assigned_qc_id == user.id,
                WorkOrder.qc_id == user.id,
            ),
        )
        .first()
    )
    if not has_wo_in_project:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not assigned to this project or work order.",
        )


def _serialize_question(
    db: Session,
    q: EmployeeQuestion,
    users_cache: Dict[str, User],
    projects_cache: Dict[str, Project],
    wos_cache: Dict[str, WorkOrder],
) -> EmployeeQuestionResponse:
    author = users_cache.get(q.user_id) or db.get(User, q.user_id)
    if author:
        users_cache[q.user_id] = author

    proj = (
        (projects_cache.get(q.project_id) or db.get(Project, q.project_id))
        if q.project_id
        else None
    )
    if proj and q.project_id:
        projects_cache[q.project_id] = proj

    wo = (
        (wos_cache.get(q.work_order_id) or db.get(WorkOrder, q.work_order_id))
        if q.work_order_id
        else None
    )
    if wo and q.work_order_id:
        wos_cache[q.work_order_id] = wo

    msg_items: List[QuestionMessageResponse] = []
    for m in q.messages or []:
        m_user = users_cache.get(m.user_id) or db.get(User, m.user_id)
        if m_user:
            users_cache[m.user_id] = m_user
        msg_items.append(
            QuestionMessageResponse(
                id=m.id,
                question_id=m.question_id,
                user_id=m.user_id,
                user_name=m_user.name if m_user else "Team Member",
                user_role=_normalize_role(m_user.role).upper() if m_user else "USER",
                message=m.message,
                attachment_url=m.attachment_url,
                created_at=m.created_at,
            )
        )

    return EmployeeQuestionResponse(
        id=q.id,
        user_id=q.user_id,
        user_name=author.name if author else "Employee",
        project_id=q.project_id,
        project_name=proj.name if proj else None,
        work_order_id=q.work_order_id,
        work_order_code=(wo.code or wo.wo_number) if wo else None,
        title=q.title,
        description=q.description,
        status=q.status or "Open",
        is_blocking=bool(q.is_blocking),
        created_at=q.created_at,
        messages=msg_items,
    )


@router.get("/dashboard")
async def get_employee_dashboard(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Return KPI counts (total_assigned_tasks, pending_qc, open_questions) and rejected_tasks for the logged-in employee."""
    uid = current_user.id

    # 1. Total assigned tasks (WBS breakdown tasks assigned to user, falling back to assigned WorkOrders)
    assigned_bd_count = (
        db.query(func.count(WorkOrderBreakdown.id))
        .join(WorkOrder, WorkOrder.id == WorkOrderBreakdown.work_order_id)
        .filter(
            or_(
                WorkOrderBreakdown.assigned_engineer_id == uid,
                WorkOrderBreakdown.assigned_qc_id == uid,
                WorkOrder.assigned_engineer_id == uid,
                WorkOrder.assigned_2d_engineer_id == uid,
                WorkOrder.engineer_id == uid,
                WorkOrder.assigned_to == uid,
            ),
            ~WorkOrderBreakdown.status.in_(["Done", "Completed", "Approved"]),
        )
        .scalar()
        or 0
    )
    if assigned_bd_count == 0:
        assigned_bd_count = (
            db.query(func.count(WorkOrder.id))
            .filter(
                or_(
                    WorkOrder.assigned_engineer_id == uid,
                    WorkOrder.assigned_2d_engineer_id == uid,
                    WorkOrder.engineer_id == uid,
                    WorkOrder.assigned_to == uid,
                )
            )
            .scalar()
            or 0
        )

    # 2. Pending QC count for user's Work Orders
    pending_qc_count = (
        db.query(func.count(WorkOrder.id))
        .filter(
            or_(
                WorkOrder.assigned_engineer_id == uid,
                WorkOrder.assigned_2d_engineer_id == uid,
                WorkOrder.engineer_id == uid,
                WorkOrder.assigned_to == uid,
                WorkOrder.assigned_qc_id == uid,
                WorkOrder.qc_id == uid,
            ),
            or_(
                WorkOrder.status.in_(["Ready for QC", "ready_for_qc", "QC_Review", "QC"]),
                WorkOrder.eng_status == "Submitted",
            ),
            WorkOrder.qc_status == "Pending",
        )
        .scalar()
        or 0
    )

    # 3. Open Questions count
    open_questions_count = (
        db.query(func.count(EmployeeQuestion.id))
        .filter(
            EmployeeQuestion.user_id == uid,
            EmployeeQuestion.status.in_(["Open", "In Progress"]),
        )
        .scalar()
        or 0
    )

    # 4. Rejected Work Orders assigned to the engineer (or all rejected WOs for managers/demo fallback)
    role_str = _normalize_role(current_user.role)
    rejected_wos = (
        db.query(WorkOrder)
        .filter(
            or_(
                WorkOrder.assigned_engineer_id == uid,
                WorkOrder.assigned_2d_engineer_id == uid,
                WorkOrder.engineer_id == uid,
                WorkOrder.assigned_to == uid,
            ),
            or_(
                WorkOrder.status == "Rejected",
                WorkOrder.qc_status == "Rejected",
            ),
        )
        .order_by(WorkOrder.updated_at.desc())
        .all()
    )
    if not rejected_wos and role_str in MANAGER_ROLES:
        rejected_wos = (
            db.query(WorkOrder)
            .filter(
                or_(
                    WorkOrder.status == "Rejected",
                    WorkOrder.qc_status == "Rejected",
                )
            )
            .order_by(WorkOrder.updated_at.desc())
            .all()
        )

    rejected_list: List[RejectedTask] = []
    for wo in rejected_wos:
        proj = db.get(Project, wo.project_id) if wo.project_id else None
        reason = (wo.qc_notes or "").strip()
        if not reason:
            latest_fail = (
                db.query(QCReviewResponse)
                .filter(
                    QCReviewResponse.work_order_id == wo.id,
                    QCReviewResponse.status == "Fail",
                )
                .order_by(QCReviewResponse.created_at.desc())
                .first()
            )
            if latest_fail and latest_fail.notes:
                reason = latest_fail.notes
        if not reason:
            reason = "Rejected during QC review — check 101 Checklist notes."

        linked_enrollment = (
            db.query(EmployeeEnrollment)
            .filter(EmployeeEnrollment.work_order_id == wo.id)
            .order_by(EmployeeEnrollment.updated_at.desc())
            .first()
        )
        linked_course = (
            db.get(LearningCourse, linked_enrollment.course_id)
            if linked_enrollment
            else None
        )

        rejected_list.append(
            RejectedTask(
                work_order_id=wo.id,
                project_id=wo.project_id,
                project_name=proj.name if proj else None,
                code=wo.code or wo.wo_number,
                room_name=wo.room_name or wo.title,
                reason=reason,
                training_course_id=linked_course.id if linked_course else None,
                training_course_title=linked_course.title if linked_course else None,
                training_progress=linked_enrollment.progress if linked_enrollment else None,
            )
        )

    kpi_obj = DashboardKPI(
        total_assigned_tasks=assigned_bd_count,
        total_tasks_today=assigned_bd_count,
        pending_qc=pending_qc_count,
        open_questions=open_questions_count,
    )

    return {
        "total_assigned_tasks": assigned_bd_count,
        "pending_qc": pending_qc_count,
        "open_questions": open_questions_count,
        "kpi": kpi_obj,
        "rejected_tasks": rejected_list,
    }


@router.get("/my-day", response_model=List[MyDayTaskItem])
async def get_employee_my_day(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Return all WorkOrderBreakdown tasks assigned to the user due today or overdue, plus active timer status."""
    uid = current_user.id
    today = datetime.now(timezone.utc).date()

    active_timers = (
        db.query(TimeLog)
        .filter(
            TimeLog.user_id == uid,
            TimeLog.is_running.is_(True),
        )
        .all()
    )
    running_breakdown_ids = {t.breakdown_id for t in active_timers if t.breakdown_id}

    rows = (
        db.query(WorkOrderBreakdown, WorkOrder)
        .join(WorkOrder, WorkOrder.id == WorkOrderBreakdown.work_order_id)
        .filter(
            or_(
                WorkOrderBreakdown.assigned_engineer_id == uid,
                WorkOrderBreakdown.assigned_qc_id == uid,
                WorkOrder.assigned_engineer_id == uid,
                WorkOrder.assigned_2d_engineer_id == uid,
                WorkOrder.engineer_id == uid,
                WorkOrder.assigned_to == uid,
            ),
            or_(
                WorkOrderBreakdown.planned_date <= today,
                WorkOrderBreakdown.planned_date.is_(None),
            ),
        )
        .order_by(
            WorkOrderBreakdown.planned_date.asc(),
            WorkOrderBreakdown.sequence_order.asc(),
        )
        .all()
    )

    # Demo / Manager fallback: if no breakdowns are directly assigned to uid yet, ensure existing WorkOrders
    # have WBS breakdowns seeded and return today's active breakdown tasks so "My Day" is ready to test.
    if not rows:
        all_wos = db.query(WorkOrder).order_by(WorkOrder.created_at.desc()).limit(5).all()
        for wo in all_wos:
            has_bd = (
                db.query(WorkOrderBreakdown.id)
                .filter(WorkOrderBreakdown.work_order_id == wo.id)
                .first()
            )
            if not has_bd:
                _, _, specs, _ = calculate_estimate(
                    product_type=wo.product_type or "Casework",
                    quantity=int(wo.quantity or wo.elevation_count or 1),
                    work_type=wo.work_type or "3D & 2D",
                    is_mockup=bool(wo.is_mockup),
                    similar_elevation_ref=wo.similar_elevation_ref,
                )
                _generate_wbs_breakdowns_for_wo(db, wo, specs)
                db.commit()

        rows = (
            db.query(WorkOrderBreakdown, WorkOrder)
            .join(WorkOrder, WorkOrder.id == WorkOrderBreakdown.work_order_id)
            .order_by(
                WorkOrderBreakdown.sequence_order.asc(),
            )
            .limit(25)
            .all()
        )

    items: List[MyDayTaskItem] = []
    for bd, wo in rows:
        p_date = bd.planned_date or wo.eng_planned_date or wo.due_date
        is_done = str(bd.status or "").lower() in {"done", "completed", "approved"}
        is_overdue = bool(p_date and isinstance(p_date, date) and p_date < today and not is_done)

        items.append(
            MyDayTaskItem(
                id=bd.id,
                work_order_id=wo.id,
                project_id=wo.project_id,
                work_order_code=wo.code or wo.wo_number,
                room_name=wo.room_name or wo.title,
                task_name=bd.task_name,
                category=bd.category or "engineering",
                estimated_hours=float(bd.estimated_hours or 0.0),
                actual_hours=float(bd.actual_hours or 0.0),
                planned_date=p_date.isoformat() if isinstance(p_date, (date, datetime)) else None,
                status=bd.status or "Pending",
                is_overdue=is_overdue,
                is_timer_running=bd.id in running_breakdown_ids,
            )
        )

    return items


@router.post("/questions", response_model=EmployeeQuestionResponse, status_code=status.HTTP_201_CREATED)
async def create_employee_question(
    payload: EmployeeQuestionCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Create a technical doubt ticket and notify the project's PM / Product Engineer."""
    title = (payload.title or "").strip()
    if not title:
        raise HTTPException(status_code=400, detail="Question title is required.")

    wo: Optional[WorkOrder] = None
    resolved_project_id = (payload.project_id or "").strip() or None
    resolved_wo_id = (payload.work_order_id or "").strip() or None

    if resolved_wo_id:
        wo = db.get(WorkOrder, resolved_wo_id)
        if not wo:
            raise HTTPException(status_code=404, detail="Work order not found.")
        if not resolved_project_id:
            resolved_project_id = wo.project_id

    if resolved_project_id:
        proj = db.get(Project, resolved_project_id)
        if not proj:
            raise HTTPException(status_code=404, detail="Project not found.")

    _verify_project_or_wo_membership(db, current_user, resolved_project_id, wo)

    q = EmployeeQuestion(
        user_id=current_user.id,
        project_id=resolved_project_id,
        work_order_id=resolved_wo_id,
        title=title,
        description=(payload.description or "").strip() or None,
        status="Open",
        is_blocking=bool(payload.is_blocking),
    )
    db.add(q)
    db.flush()

    # Notify assigned PM / Product Engineer / Team Lead on the project
    recipient_ids = set()
    if resolved_project_id:
        pm_members = (
            db.query(ProjectMember)
            .filter(
                ProjectMember.project_id == resolved_project_id,
                ProjectMember.is_active.is_(True),
            )
            .all()
        )
        for m in pm_members:
            u = db.get(User, m.user_id)
            if u and _normalize_role(u.role) in MANAGER_ROLES and u.id != current_user.id:
                recipient_ids.add(u.id)

    if not recipient_ids:
        managers = db.query(User).filter(User.is_active.is_(True)).all()
        for u in managers:
            if _normalize_role(u.role) in {"admin", "product_engineer", "team_lead", "pm"} and u.id != current_user.id:
                recipient_ids.add(u.id)

    wo_label = f" ({wo.code or wo.wo_number})" if wo else ""
    blocking_tag = "[BLOCKING] " if q.is_blocking else ""
    for rid in recipient_ids:
        await create_notification(
            db,
            user_id=rid,
            type="EMPLOYEE_QUESTION",
            title=f"{blocking_tag}Technical Question{wo_label}: {q.title}",
            message=f"{current_user.name} asked: {q.description or q.title}",
            entity_type="employee_question",
            entity_id=q.id,
            action_url="/dashboard/employee?tab=questions",
        )

    db.commit()
    db.refresh(q)
    return _serialize_question(db, q, {}, {}, {})


@router.post("/questions/{question_id}/reply", response_model=EmployeeQuestionResponse)
async def reply_to_employee_question(
    question_id: str,
    payload: QuestionMessageCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Add a reply message to a technical question thread and update its status to 'In Progress'."""
    q = db.get(EmployeeQuestion, question_id)
    if not q:
        raise HTTPException(status_code=404, detail="Question not found.")

    msg_text = (payload.message or "").strip()
    if not msg_text:
        raise HTTPException(status_code=400, detail="Reply message cannot be empty.")

    wo = db.get(WorkOrder, q.work_order_id) if q.work_order_id else None
    if q.user_id != current_user.id:
        _verify_project_or_wo_membership(db, current_user, q.project_id, wo)

    reply = QuestionMessage(
        question_id=q.id,
        user_id=current_user.id,
        message=msg_text,
        attachment_url=(payload.attachment_url or "").strip() or None,
    )
    db.add(reply)
    q.status = "In Progress"

    if q.user_id != current_user.id:
        await create_notification(
            db,
            user_id=q.user_id,
            type="QUESTION_REPLY",
            title=f"Reply on: {q.title}",
            message=f"{current_user.name}: {msg_text}",
            entity_type="employee_question",
            entity_id=q.id,
            action_url="/dashboard/employee?tab=questions",
        )

    db.commit()
    db.refresh(q)
    return _serialize_question(db, q, {}, {}, {})


@router.get("/questions", response_model=List[EmployeeQuestionResponse])
async def list_employee_questions(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Return questions created by the user (or all project questions if the user is a PM/PE/Admin)."""
    role_str = _normalize_role(current_user.role)
    query = db.query(EmployeeQuestion)

    if role_str not in MANAGER_ROLES:
        query = query.filter(EmployeeQuestion.user_id == current_user.id)

    rows = query.order_by(EmployeeQuestion.created_at.desc()).all()
    users_cache: Dict[str, User] = {}
    projects_cache: Dict[str, Project] = {}
    wos_cache: Dict[str, WorkOrder] = {}

    return [
        _serialize_question(db, q, users_cache, projects_cache, wos_cache)
        for q in rows
    ]


def _build_wo_context_summary(db: Session, user: User, project_id: Optional[str], work_order_id: Optional[str]):
    wo: Optional[WorkOrder] = None
    if work_order_id:
        wo = db.get(WorkOrder, work_order_id)
    if not wo and project_id:
        wo = (
            db.query(WorkOrder)
            .filter(WorkOrder.project_id == project_id)
            .order_by(WorkOrder.updated_at.desc())
            .first()
        )
    if not wo:
        wo = (
            db.query(WorkOrder)
            .filter(
                or_(
                    WorkOrder.assigned_engineer_id == user.id,
                    WorkOrder.engineer_id == user.id,
                    WorkOrder.assigned_2d_engineer_id == user.id,
                )
            )
            .order_by(WorkOrder.updated_at.desc())
            .first()
        )
    if not wo:
        wo = db.query(WorkOrder).order_by(WorkOrder.updated_at.desc()).first()

    if not wo:
        return None, "General QUADE Millwork Engineering Standards (AWI Premium Grade)"

    proj = db.get(Project, wo.project_id) if wo.project_id else None
    bds = (
        db.query(WorkOrderBreakdown)
        .filter(WorkOrderBreakdown.work_order_id == wo.id)
        .order_by(WorkOrderBreakdown.sequence_order.asc())
        .all()
    )
    bd_summary = ", ".join(
        f"{b.task_name} ({b.status}, {b.actual_hours:.1f}/{b.estimated_hours:.1f}h)"
        for b in bds[:8]
    )
    wo_code = wo.code or wo.wo_number
    summary = (
        f"Project: {proj.name if proj else 'Millwork Project'} | Work Order: {wo_code} | "
        f"Room: {wo.room_name or wo.title} (Level {wo.level or 'L1'}, {wo.mod_number or 'MOD-01'}) | "
        f"Product: {wo.product_type or 'Casework'} ({wo.work_type or '3D & 2D'}) | "
        f"Sheet: {wo.sheet_id or 'A-101'} | Eng Status: {wo.eng_status} | QC Status: {wo.qc_status}"
    )
    if wo.qc_notes:
        summary += f" | Latest QC Note: {wo.qc_notes}"
    if bd_summary:
        summary += f" | WBS Tasks: {bd_summary}"
    return wo_code, summary


def _query_external_llm_or_expert_fallback(
    question: str,
    context_summary: str,
    wo_code: Optional[str],
) -> tuple[str, str]:
    api_key = os.environ.get("OPENAI_API_KEY", "").strip()
    if api_key:
        try:
            req_body = json.dumps(
                {
                    "model": os.environ.get("OPENAI_MODEL", "gpt-4o-mini"),
                    "messages": [
                        {
                            "role": "system",
                            "content": f"{QUADE_AI_SYSTEM_PROMPT}\nActive Context: {context_summary}",
                        },
                        {"role": "user", "content": question},
                    ],
                    "temperature": 0.2,
                    "max_tokens": 350,
                }
            ).encode("utf-8")
            req = urllib.request.Request(
                "https://api.openai.com/v1/chat/completions",
                data=req_body,
                headers={
                    "Content-Type": "application/json",
                    "Authorization": f"Bearer {api_key}",
                },
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=8) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                answer = data["choices"][0]["message"]["content"].strip()
                return answer, data.get("model", "openai-gpt-4o-mini")
        except Exception:
            pass

    q_lower = question.lower()
    ctx_prefix = f"For **{wo_code}** ({context_summary.split('|')[2].strip() if '|' in context_summary else 'active package'}): " if wo_code else ""

    if any(k in q_lower for k in ("dimension", "scribe", "clearance", "ada", "toe", "height")):
        answer = (
            f"{ctx_prefix}Per AWI Premium Grade & QUADE 101 QC Checklist (Category 2 - Dimensions):\n"
            "• **Wall Scribe & Fillers**: Provide minimum 19mm (3/4\") scribe filler at adjacent field walls and mark overall opening as **V.I.F. (Verify in Field)**.\n"
            "• **Standard Casework Heights**: Base cabinet counter height 864mm (34\") ADA / 914mm (36\") standard; toe-kick 102mm (4\") H x 76mm (3\") recessed depth.\n"
            "• **ADA Knee Clearance**: Minimum 685mm (27\") H x 762mm (30\") W x 485mm (19\") D clear under front edge."
        )
    elif any(k in q_lower for k in ("hardware", "hinge", "slide", "blum", "drawer", "pull", "lock")):
        answer = (
            f"{ctx_prefix}Per QUADE Millwork Hardware Standards (Category 4 & 6):\n"
            "• **Hinges**: Use Blum CLIP top BLUMOTION 110° soft-close hinges (3mm reveal overlay, 35mm cup bore at 22.5mm setback); use 3 hinges for doors > 1200mm H.\n"
            "• **Drawer Slides**: Blum TANDEM plus BLUMOTION full-extension undermount slides (500mm nominal depth requires 518mm minimum interior cabinet depth).\n"
            "• **Callouts**: Always tag hardware codes (HW-01, HW-02) in both the 2D Section view and the sheet general notes."
        )
    elif any(k in q_lower for k in ("countertop", "overhang", "bracket", "corian", "stone", "sink", "cutout")):
        answer = (
            f"{ctx_prefix}Per QUADE 101 Checklist (Category 3 - Countertop):\n"
            "• **Overhang Support**: Any solid surface or stone overhang exceeding 300mm (12\") requires concealed heavy-duty steel L-brackets or 50x25mm tube stiffeners spaced at <= 600mm O.C.\n"
            "• **Backsplash & Joints**: Show 102mm (4\") H backsplash with 3mm silicone expansion joint and verify all sink/grommet centerlines against MEP rough-ins."
        )
    elif any(k in q_lower for k in ("grain", "veneer", "finish", "laminate", "edgeband", "material")):
        answer = (
            f"{ctx_prefix}Per QUADE 101 Checklist (Category 5 & 8 - Material/Finish & Grain Direction):\n"
            "• **Grain Direction**: Always place explicit vertical grain direction symbols on all exposed doors, drawer fronts, and architectural wall panels.\n"
            "• **Sequence Matching**: For reception desks and feature panelling, call out **Blueprint Sequence-Matched Book & Running Match** across adjacent MOD bays."
        )
    else:
        answer = (
            f"{ctx_prefix}Based on your active WBS context ({context_summary}):\n"
            "• Verify that all **Plan, Elevation, and Section bubble callouts** cross-reference the exact sheet number with zero broken links.\n"
            "• Ensure overall width, depth, and height dimensions, finish tags (PL/WD/MT), wall blocking/strapping, and V.I.F. tolerances are shown before submitting to the **101 QC Checklist**."
        )
    return answer, "quade-ai-millwork-expert-v1"


@router.post("/ask-ai")
async def ask_quade_ai_assistant(
    payload: AskQuadeAIRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Answer technical millwork engineering questions via the Centralized AI Gateway (Llama-3.3-70B + BAAI/bge-m3 RAG)."""
    question = (payload.question or "").strip()
    if not question:
        raise HTTPException(status_code=400, detail="Question is required.")

    from app.services.ai_gateway_service import run_ask_quade_ai_gateway

    return await run_ask_quade_ai_gateway(
        db,
        user=current_user,
        question=question,
        project_id=payload.project_id,
        work_order_id=payload.work_order_id,
        history=payload.history,
    )


@router.get("/learning/courses", response_model=List[LearningCourseResponse])
async def list_learning_courses(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Return all Learning Center courses with the current employee's enrollment progress and any QC-linked Work Order."""
    courses = seed_learning_courses(db)
    enrollments = (
        db.query(EmployeeEnrollment)
        .filter(EmployeeEnrollment.user_id == current_user.id)
        .all()
    )
    enroll_by_course: Dict[str, EmployeeEnrollment] = {e.course_id: e for e in enrollments}

    result: List[LearningCourseResponse] = []
    for c in courses:
        enr = enroll_by_course.get(c.id)
        wo_code = None
        if enr and enr.work_order_id:
            wo = db.get(WorkOrder, enr.work_order_id)
            if wo:
                wo_code = wo.code or wo.wo_number
        result.append(
            LearningCourseResponse(
                id=c.id,
                title=c.title,
                description=c.description,
                video_url=c.video_url,
                category=c.category,
                duration_minutes=c.duration_minutes or 15,
                thumbnail_label=c.thumbnail_label,
                enrollment_id=enr.id if enr else None,
                status=enr.status if enr else "Not Started",
                progress=int(enr.progress or 0) if enr else 0,
                assigned_work_order_id=enr.work_order_id if enr else None,
                assigned_work_order_code=wo_code,
            )
        )
    return result


@router.post("/learning/courses/{course_id}/progress", response_model=LearningCourseResponse)
async def update_learning_course_progress(
    course_id: str,
    payload: CourseProgressUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Update watched progress (0..100%) on a training course and award achievement on completion."""
    course = db.get(LearningCourse, course_id)
    if not course:
        raise HTTPException(status_code=404, detail="Learning course not found.")

    clamped = max(0, min(100, int(payload.progress)))
    enr = (
        db.query(EmployeeEnrollment)
        .filter(
            EmployeeEnrollment.user_id == current_user.id,
            EmployeeEnrollment.course_id == course.id,
        )
        .first()
    )
    if not enr:
        enr = EmployeeEnrollment(
            user_id=current_user.id,
            course_id=course.id,
            progress=clamped,
            status="Completed" if clamped >= 100 else "In Progress",
        )
        db.add(enr)
    else:
        enr.progress = clamped
        enr.status = "Completed" if clamped >= 100 else "In Progress"

    if clamped >= 100:
        badge_name = f"Certified: {course.title[:60]}"
        existing_badge = (
            db.query(EmployeeAchievement)
            .filter(
                EmployeeAchievement.user_id == current_user.id,
                EmployeeAchievement.achievement_type == badge_name,
            )
            .first()
        )
        if not existing_badge:
            db.add(
                EmployeeAchievement(
                    user_id=current_user.id,
                    achievement_type=badge_name,
                )
            )

    db.commit()
    db.refresh(enr)
    wo_code = None
    if enr.work_order_id:
        wo = db.get(WorkOrder, enr.work_order_id)
        if wo:
            wo_code = wo.code or wo.wo_number

    return LearningCourseResponse(
        id=course.id,
        title=course.title,
        description=course.description,
        video_url=course.video_url,
        category=course.category,
        duration_minutes=course.duration_minutes or 15,
        thumbnail_label=course.thumbnail_label,
        enrollment_id=enr.id,
        status=enr.status,
        progress=enr.progress,
        assigned_work_order_id=enr.work_order_id,
        assigned_work_order_code=wo_code,
    )


@router.post("/learning/assign", response_model=LearningCourseResponse)
async def assign_training_course_to_engineer(
    payload: AssignTrainingPayload,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Assign a specific training course to an Engineer (used by the QC Training Loop)."""
    seed_learning_courses(db)
    course = db.get(LearningCourse, payload.course_id)
    if not course:
        raise HTTPException(status_code=404, detail="Learning course not found.")

    enr = (
        db.query(EmployeeEnrollment)
        .filter(
            EmployeeEnrollment.user_id == payload.engineer_id,
            EmployeeEnrollment.course_id == course.id,
        )
        .first()
    )
    if not enr:
        enr = EmployeeEnrollment(
            user_id=payload.engineer_id,
            course_id=course.id,
            work_order_id=payload.work_order_id,
            assigned_by=current_user.id,
            status="Assigned",
            progress=0,
        )
        db.add(enr)
    else:
        enr.work_order_id = payload.work_order_id or enr.work_order_id
        enr.assigned_by = current_user.id
        if enr.status == "Completed":
            enr.status = "Assigned"
            enr.progress = 0

    wo_code = None
    if payload.work_order_id:
        wo = db.get(WorkOrder, payload.work_order_id)
        if wo:
            wo_code = wo.code or wo.wo_number

    await create_notification(
        db,
        user_id=payload.engineer_id,
        type="TRAINING_ASSIGNED",
        title=f"QC Assigned Training{f' ({wo_code})' if wo_code else ''}: {course.title}",
        message=f"{current_user.name} assigned training module '{course.title}' to help resolve your QC review.",
        entity_type="learning_course",
        entity_id=course.id,
        action_url="/dashboard/employee?tab=learning",
    )

    db.commit()
    db.refresh(enr)
    return LearningCourseResponse(
        id=course.id,
        title=course.title,
        description=course.description,
        video_url=course.video_url,
        category=course.category,
        duration_minutes=course.duration_minutes or 15,
        thumbnail_label=course.thumbnail_label,
        enrollment_id=enr.id,
        status=enr.status,
        progress=enr.progress,
        assigned_work_order_id=enr.work_order_id,
        assigned_work_order_code=wo_code,
    )


# ══════════════════════════════════════════════════════════════════════════════
# PHASE 9.1: EMPLOYEE DAILY LOG & TIME TRACKING (Check-In / Check-Out / Today)
# ══════════════════════════════════════════════════════════════════════════════

from pydantic import BaseModel as _PydBaseModel, Field as _PydField


class DailyLogCheckInPayload(_PydBaseModel):
    morning_plan: str = _PydField(..., min_length=2, max_length=2000)


class DailyLogCheckOutPayload(_PydBaseModel):
    eod_summary: str = _PydField(..., min_length=2, max_length=2000)
    incomplete_reason: Optional[str] = _PydField(default=None, max_length=120)


def _serialize_daily_log(db: Session, log: DailyLog) -> Dict[str, Any]:
    today_start = datetime(log.date.year, log.date.month, log.date.day, tzinfo=timezone.utc)
    today_end = today_start.replace(hour=23, minute=59, second=59)

    tl_rows = (
        db.query(TimeLog)
        .filter(
            TimeLog.user_id == log.user_id,
            or_(
                TimeLog.work_date == log.date,
                TimeLog.created_at >= today_start,
            ),
        )
        .all()
    )
    logged_hours = 0.0
    for tl in tl_rows:
        if tl.hours and tl.hours > 0:
            logged_hours += float(tl.hours)
        elif tl.duration_minutes and tl.duration_minutes > 0:
            logged_hours += float(tl.duration_minutes) / 60.0

    tasks_completed_today = (
        db.query(func.count(WorkOrderBreakdown.id))
        .filter(
            WorkOrderBreakdown.assigned_engineer_id == log.user_id,
            WorkOrderBreakdown.status.in_(("Completed", "Done", "Approved")),
            WorkOrderBreakdown.updated_at >= today_start,
            WorkOrderBreakdown.updated_at <= today_end,
        )
        .scalar()
        or 0
    )

    return {
        "id": log.id,
        "user_id": log.user_id,
        "date": log.date.isoformat(),
        "morning_plan": log.morning_plan,
        "eod_summary": log.eod_summary,
        "incomplete_reason": log.incomplete_reason,
        "total_hours": round(float(log.total_hours or logged_hours), 2),
        "logged_hours_today": round(logged_hours, 2),
        "tasks_completed_today": int(tasks_completed_today),
        "status": log.status,
        "check_in_at": log.check_in_at.isoformat() if log.check_in_at else None,
        "check_out_at": log.check_out_at.isoformat() if log.check_out_at else None,
        "created_at": log.created_at.isoformat() if log.created_at else None,
    }


@router.get("/daily-log/today")
def get_today_daily_log(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Dict[str, Any]:
    today = date.today()
    log = (
        db.query(DailyLog)
        .filter(DailyLog.user_id == current_user.id, DailyLog.date == today)
        .order_by(DailyLog.created_at.desc())
        .first()
    )
    if not log:
        return {"exists": False, "log": None}
    return {"exists": True, "log": _serialize_daily_log(db, log)}


@router.post("/daily-log/check-in", status_code=status.HTTP_201_CREATED)
def daily_log_check_in(
    payload: DailyLogCheckInPayload,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Dict[str, Any]:
    today = date.today()
    existing = (
        db.query(DailyLog)
        .filter(DailyLog.user_id == current_user.id, DailyLog.date == today)
        .first()
    )
    if existing:
        existing.morning_plan = payload.morning_plan.strip()
        if existing.status != "Completed":
            existing.status = "Working"
        db.commit()
        db.refresh(existing)
        return _serialize_daily_log(db, existing)

    log = DailyLog(
        user_id=current_user.id,
        date=today,
        morning_plan=payload.morning_plan.strip(),
        status="Working",
        total_hours=0.0,
        check_in_at=datetime.now(timezone.utc),
    )
    db.add(log)
    db.commit()
    db.refresh(log)
    return _serialize_daily_log(db, log)


@router.post("/daily-log/check-out")
def daily_log_check_out(
    payload: DailyLogCheckOutPayload,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Dict[str, Any]:
    today = date.today()
    now_utc = datetime.now(timezone.utc)
    log = (
        db.query(DailyLog)
        .filter(DailyLog.user_id == current_user.id, DailyLog.date == today)
        .first()
    )
    if not log:
        log = DailyLog(
            user_id=current_user.id,
            date=today,
            morning_plan="(Checked out without morning plan)",
            status="Working",
            check_in_at=now_utc,
        )
        db.add(log)
        db.flush()

    # Calculate total_hours from first time_log of the day or logged TimeLog sum
    today_start = datetime(today.year, today.month, today.day, tzinfo=timezone.utc)
    day_logs = (
        db.query(TimeLog)
        .filter(
            TimeLog.user_id == current_user.id,
            or_(TimeLog.work_date == today, TimeLog.created_at >= today_start),
        )
        .order_by(TimeLog.created_at.asc())
        .all()
    )
    total_hours = 0.0
    if day_logs:
        summed = sum(
            float(tl.hours) if (tl.hours and tl.hours > 0) else float(tl.duration_minutes or 0.0) / 60.0
            for tl in day_logs
        )
        if summed > 0:
            total_hours = summed
        else:
            first_ts = day_logs[0].start_time or day_logs[0].created_at
            if first_ts:
                if first_ts.tzinfo is None:
                    first_ts = first_ts.replace(tzinfo=timezone.utc)
                total_hours = max(0.0, (now_utc - first_ts).total_seconds() / 3600.0)
    elif log.check_in_at:
        ci = log.check_in_at
        if ci.tzinfo is None:
            ci = ci.replace(tzinfo=timezone.utc)
        total_hours = max(0.0, (now_utc - ci).total_seconds() / 3600.0)

    log.eod_summary = payload.eod_summary.strip()
    log.incomplete_reason = (payload.incomplete_reason or "").strip() or None
    log.total_hours = round(total_hours, 2)
    log.status = "Completed"
    log.check_out_at = now_utc

    db.commit()
    db.refresh(log)
    return _serialize_daily_log(db, log)

