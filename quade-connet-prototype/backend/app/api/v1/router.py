from fastapi import APIRouter
from app.api.v1.endpoints import (
    auth,
    boards,
    chat,
    projects,
    client_intake,
    box_oauth,
    documents,
    operations,
    admin_review,
    admin_assignment,
    admin_users,
    admin_work_orders,
    tasks,
    engineer_work,
    qc_review,
    project_workspace,
    workflow,
    employee_experience,
    ai_platform,
    project_folders,
    internal_qc,
    project_analytics,
    client_portal,
    project_workflow_ext,
    knowledge_base,
    dashboard,
    qc_automation,
    analytics,
    engagement,
    calendar_integration,
)

api_router = APIRouter()
api_router.include_router(auth.router, prefix="/auth", tags=["Authentication & Roles"])
api_router.include_router(boards.router, prefix="", tags=["Workspaces & Board Engine"])
api_router.include_router(chat.router, prefix="", tags=["Real-time Teams Chat & Item Updates"])
api_router.include_router(projects.router, prefix="", tags=["Project Management"])
api_router.include_router(admin_review.router, prefix="", tags=["Admin Review Workflow"])
api_router.include_router(admin_assignment.router, prefix="", tags=["Stage 6 Team Assignment & Start Build"])
api_router.include_router(admin_users.router, prefix="", tags=["Admin User Management"])
api_router.include_router(admin_work_orders.router, prefix="", tags=["Stage 7 Work Orders"])
api_router.include_router(tasks.router, prefix="", tags=["Stage 7 Tasks"])
api_router.include_router(engineer_work.router, prefix="", tags=["Stage 7 Engineer Dashboard"])
api_router.include_router(qc_review.router, prefix="", tags=["QC Review Center"])
api_router.include_router(project_workspace.router, prefix="", tags=["Unified Project Workspace"])
api_router.include_router(workflow.router, prefix="")
api_router.include_router(operations.router, prefix="", tags=["Operations, Work Orders & Drawings"])
api_router.include_router(documents.router, prefix="", tags=["Document Management & S3 Presigned URLs"])
api_router.include_router(box_oauth.router, prefix="/box", tags=["Box OAuth 2.0 Integration"])
api_router.include_router(client_intake.router, prefix="", tags=["Client Portal & Intake"])
api_router.include_router(employee_experience.router, prefix="/employee", tags=["Employee Experience"])
api_router.include_router(ai_platform.router, prefix="/ai", tags=["Multi-Model AI Platform & Gateway"])
api_router.include_router(project_folders.router, prefix="", tags=["S3 Project Folder Management"])
api_router.include_router(internal_qc.router, prefix="", tags=["Engineer Internal QC & Submit to QC"])
api_router.include_router(project_analytics.router, prefix="", tags=["Real SQLAlchemy Project Analytics"])
api_router.include_router(client_portal.router, prefix="", tags=["Client Portal"])
api_router.include_router(client_portal.phase3_router, prefix="", tags=["Phase 3 Client Intake & Admin Review"])
api_router.include_router(project_workflow_ext.router, prefix="", tags=["Project Workflow Extension"])
api_router.include_router(knowledge_base.router, prefix="", tags=["Client Knowledge Base & Support"])
api_router.include_router(dashboard.router, prefix="/dashboard", tags=["Role-Specific Dashboards"])
api_router.include_router(qc_automation.router, prefix="", tags=["QC Automation (S3 + R1-R6/B1)"])
api_router.include_router(analytics.router, prefix="/analytics", tags=["Phase 7 Executive Analytics"])
api_router.include_router(engagement.router, prefix="", tags=["Phase 9 Engagement & Integrations"])
api_router.include_router(calendar_integration.router, prefix="")
