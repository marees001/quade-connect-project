from datetime import date, datetime
from typing import List, Optional
from pydantic import BaseModel


class QuestionMessageCreate(BaseModel):
    message: str
    attachment_url: Optional[str] = None


class QuestionMessageResponse(BaseModel):
    id: str
    question_id: str
    user_id: str
    user_name: Optional[str] = None
    user_role: Optional[str] = None
    message: str
    attachment_url: Optional[str] = None
    created_at: datetime

    class Config:
        from_attributes = True


class EmployeeQuestionCreate(BaseModel):
    title: str
    description: Optional[str] = None
    project_id: Optional[str] = None
    work_order_id: Optional[str] = None
    is_blocking: bool = False


class EmployeeQuestionResponse(BaseModel):
    id: str
    user_id: str
    user_name: Optional[str] = None
    project_id: Optional[str] = None
    project_name: Optional[str] = None
    work_order_id: Optional[str] = None
    work_order_code: Optional[str] = None
    title: str
    description: Optional[str] = None
    status: str
    is_blocking: bool
    created_at: datetime
    messages: List[QuestionMessageResponse] = []

    class Config:
        from_attributes = True


class DashboardKPI(BaseModel):
    total_assigned_tasks: int
    total_tasks_today: int
    pending_qc: int
    open_questions: int


class RejectedTask(BaseModel):
    work_order_id: str
    project_id: str
    project_name: Optional[str] = None
    code: str
    room_name: Optional[str] = None
    reason: str
    training_course_id: Optional[str] = None
    training_course_title: Optional[str] = None
    training_progress: Optional[int] = None


class AskQuadeAIRequest(BaseModel):
    question: str
    project_id: Optional[str] = None
    work_order_id: Optional[str] = None
    history: Optional[List[dict]] = None


class AskQuadeAIResponse(BaseModel):
    answer: str
    model: str
    context_work_order_code: Optional[str] = None
    context_summary: Optional[str] = None


class LearningCourseResponse(BaseModel):
    id: str
    title: str
    description: Optional[str] = None
    video_url: str
    category: str
    duration_minutes: int = 15
    thumbnail_label: Optional[str] = None
    enrollment_id: Optional[str] = None
    status: str = "Not Started"
    progress: int = 0
    assigned_work_order_id: Optional[str] = None
    assigned_work_order_code: Optional[str] = None


class CourseProgressUpdate(BaseModel):
    progress: int


class AssignTrainingPayload(BaseModel):
    engineer_id: str
    course_id: str
    work_order_id: Optional[str] = None


class MyDayTaskItem(BaseModel):
    id: str
    work_order_id: str
    project_id: str
    work_order_code: str
    room_name: Optional[str] = None
    task_name: str
    category: str
    estimated_hours: float
    actual_hours: float
    planned_date: Optional[str] = None
    status: str
    is_overdue: bool = False
    is_timer_running: bool = False
