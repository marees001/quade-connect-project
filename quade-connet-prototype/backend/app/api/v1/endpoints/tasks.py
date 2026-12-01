from datetime import date, datetime, timezone
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.v1.endpoints.admin_work_orders import _can_manage_work_orders, _parse_date
from app.api.v1.endpoints.auth import get_current_user
from app.core.database import get_db
from app.core.permissions import record_audit
from app.dependencies.auth import _normalize_role, require_project_access
from app.models.operations import WorkOrder
from app.models.project import Project, ProjectMember
from app.models.task import Task
from app.models.user import User
from app.services.notifications import create_notification

router = APIRouter()


class TaskCreatePayload(BaseModel):
    title: str
    description: Optional[str] = None
    assigned_user_id: Optional[str] = None
    due_date: Optional[str] = None
    estimated_hours: float = 0.0


class TaskUpdatePayload(BaseModel):
    status: Optional[str] = None
    notes: Optional[str] = None
    title: Optional[str] = None
    description: Optional[str] = None
    assigned_user_id: Optional[str] = None
    due_date: Optional[str] = None
    estimated_hours: Optional[float] = None


def serialize_task(
    task: Task,
    assignee: Optional[User] = None,
    project: Optional[Project] = None,
    work_order: Optional[WorkOrder] = None,
) -> Dict[str, Any]:
    due_str = (
        task.due_date.isoformat()
        if isinstance(task.due_date, (date, datetime))
        else (str(task.due_date) if task.due_date else None)
    )
    return {
        "id": task.id,
        "work_order_id": task.work_order_id,
        "project_id": task.project_id,
        "title": task.title,
        "description": task.description or "",
        "status": task.status or "Todo",
        "assigned_user_id": task.assigned_user_id,
        "assigned_user_name": assignee.name if assignee else None,
        "assigned_user_email": assignee.email if assignee else None,
        "due_date": due_str,
        "estimated_hours": float(task.estimated_hours or 0.0),
        "notes": task.notes or "",
        "completed_at": task.completed_at.isoformat() if task.completed_at else None,
        "created_by": task.created_by,
        "created_at": task.created_at.isoformat() if task.created_at else None,
        "updated_at": task.updated_at.isoformat() if task.updated_at else None,
        "project_name": project.name if project else None,
        "project_number": project.project_number if project else None,
        "work_order_title": (work_order.title or work_order.scope) if work_order else None,
        "work_order_number": work_order.wo_number if work_order else None,
    }


def _resolve_pm_user_ids(db: Session, project: Project) -> List[str]:
    pm_ids = set()
    if getattr(project, "manager_id", None):
        pm_ids.add(project.manager_id)
    members = (
        db.query(ProjectMember)
        .filter(
            ProjectMember.project_id == project.id,
            ProjectMember.is_active.is_(True),
        )
        .all()
    )
    for m in members:
        if _normalize_role(m.project_role) in {"manager", "pm", "project_manager"}:
            pm_ids.add(m.user_id)
    return list(pm_ids)


@router.get("/work-orders/{work_order_id}/tasks")
async def list_work_order_tasks(
    work_order_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    wo = db.query(WorkOrder).filter(WorkOrder.id == work_order_id).first()
    if not wo:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Work order not found")

    project = await require_project_access(wo.project_id, current_user, db)
    tasks = (
        db.query(Task)
        .filter(Task.work_order_id == wo.id)
        .order_by(Task.created_at.asc())
        .all()
    )
    user_ids = {t.assigned_user_id for t in tasks if t.assigned_user_id}
    user_map = (
        {u.id: u for u in db.query(User).filter(User.id.in_(user_ids)).all()}
        if user_ids
        else {}
    )
    return [serialize_task(t, user_map.get(t.assigned_user_id), project, wo) for t in tasks]


@router.post("/work-orders/{work_order_id}/tasks", status_code=status.HTTP_201_CREATED)
async def create_work_order_task(
    work_order_id: str,
    req: TaskCreatePayload,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    wo = db.query(WorkOrder).filter(WorkOrder.id == work_order_id).first()
    if not wo:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Work order not found")

    project = await require_project_access(wo.project_id, current_user, db)
    if not _can_manage_work_orders(current_user, project, db):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only Admin, Product Engineer, Team Lead, or PM can create tasks.",
        )

    clean_title = (req.title or "").strip()
    if not clean_title:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Task title is required.",
        )

    assignee = None
    if req.assigned_user_id:
        assignee = db.query(User).filter(User.id == req.assigned_user_id).first()
        if not assignee:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Assigned user not found.",
            )

    task = Task(
        work_order_id=wo.id,
        project_id=project.id,
        title=clean_title,
        description=(req.description or "").strip() or None,
        status="Todo",
        assigned_user_id=req.assigned_user_id,
        due_date=_parse_date(req.due_date),
        estimated_hours=req.estimated_hours or 0.0,
        created_by=current_user.id,
    )
    db.add(task)
    db.flush()

    if task.assigned_user_id:
        await create_notification(
            db,
            user_id=task.assigned_user_id,
            type="task_assigned",
            title=f"New task assigned: {task.title}",
            message=f"You have been assigned to '{task.title}' under work order {wo.wo_number} ({project.name}).",
            entity_type="task",
            entity_id=task.id,
            action_url="/dashboard/engineer",
        )

    record_audit(
        db,
        current_user,
        action="task.created",
        entity_type="task",
        entity_id=task.id,
        project_id=project.id,
        detail={"title": task.title, "work_order_id": wo.id, "assigned_user_id": task.assigned_user_id},
    )
    db.commit()
    db.refresh(task)
    return serialize_task(task, assignee, project, wo)


@router.patch("/tasks/{task_id}")
async def update_task(
    task_id: str,
    req: TaskUpdatePayload,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    task = db.query(Task).filter(Task.id == task_id).first()
    if not task:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found")

    project = await require_project_access(task.project_id, current_user, db)
    is_manager = _can_manage_work_orders(current_user, project, db)
    is_assigned_engineer = task.assigned_user_id == current_user.id

    if not (is_manager or is_assigned_engineer):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are only allowed to update tasks assigned to you.",
        )

    prev_status = task.status
    changes = req.model_dump(exclude_unset=True)

    if "status" in changes and changes["status"] is not None:
        task.status = changes["status"].strip()
    if "notes" in changes and changes["notes"] is not None:
        task.notes = changes["notes"]
    if "title" in changes and changes["title"] is not None and is_manager:
        task.title = changes["title"].strip()
    if "description" in changes and is_manager:
        task.description = (changes["description"] or "").strip() or None
    if "assigned_user_id" in changes and is_manager:
        task.assigned_user_id = changes["assigned_user_id"]
    if "due_date" in changes and is_manager:
        task.due_date = _parse_date(changes["due_date"])
    if "estimated_hours" in changes and changes["estimated_hours"] is not None and is_manager:
        task.estimated_hours = changes["estimated_hours"]

    wo = db.query(WorkOrder).filter(WorkOrder.id == task.work_order_id).first()

    if task.status == "Done" and prev_status != "Done":
        task.completed_at = datetime.now(timezone.utc)
        for pm_id in _resolve_pm_user_ids(db, project):
            await create_notification(
                db,
                user_id=pm_id,
                type="task_completed",
                title=f"Task completed: {task.title}",
                message=f"{current_user.name} marked '{task.title}' as Done on {project.name}.",
                entity_type="task",
                entity_id=task.id,
                action_url=f"/dashboard/admin?project={project.id}",
            )
    elif task.status != "Done":
        task.completed_at = None

    record_audit(
        db,
        current_user,
        action="task.updated",
        entity_type="task",
        entity_id=task.id,
        project_id=project.id,
        detail={"status": task.status, "fields": sorted(changes.keys())},
    )
    db.commit()
    db.refresh(task)
    assignee = db.query(User).filter(User.id == task.assigned_user_id).first() if task.assigned_user_id else None
    return serialize_task(task, assignee, project, wo)
