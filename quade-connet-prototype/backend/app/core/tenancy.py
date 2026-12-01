"""Multi-tenant request context & automatic SQLAlchemy organization_id isolation."""
from contextvars import ContextVar, Token
from typing import Optional

from sqlalchemy import event
from sqlalchemy.orm import Session, with_loader_criteria

_current_tenant_org_id: ContextVar[Optional[str]] = ContextVar("quade_tenant_org_id", default=None)
_current_request_ip: ContextVar[Optional[str]] = ContextVar("quade_request_ip", default=None)
_LISTENERS_REGISTERED = False


def get_current_tenant_org_id() -> Optional[str]:
    return _current_tenant_org_id.get()


def set_current_tenant_org_id(org_id: Optional[str]) -> Token:
    cleaned = str(org_id).strip() if org_id else None
    return _current_tenant_org_id.set(cleaned or None)


def reset_current_tenant_org_id(token: Token) -> None:
    _current_tenant_org_id.reset(token)


def clear_current_tenant_org_id() -> None:
    _current_tenant_org_id.set(None)


def get_current_request_ip() -> Optional[str]:
    return _current_request_ip.get()


def set_current_request_ip(ip_address: Optional[str]) -> Token:
    cleaned = str(ip_address).strip() if ip_address else None
    return _current_request_ip.set(cleaned or None)


def reset_current_request_ip(token: Token) -> None:
    _current_request_ip.reset(token)


def clear_current_request_ip() -> None:
    _current_request_ip.set(None)


def _resolve_work_order_org_id(session: Session, wo, active_org: Optional[str]) -> Optional[str]:
    from app.models.project import Project

    if wo.project_id:
        for obj in session.new:
            if isinstance(obj, Project) and obj.id == wo.project_id and obj.organization_id:
                return obj.organization_id
        proj = session.get(Project, wo.project_id, execution_options={"ignore_tenant": True})
        if proj and proj.organization_id:
            return proj.organization_id
    return active_org


def _resolve_time_log_org_id(session: Session, tl, active_org: Optional[str]) -> Optional[str]:
    from app.models.operations import WorkOrder
    from app.models.project import Project
    from app.models.user import User

    if tl.project_id:
        for obj in session.new:
            if isinstance(obj, Project) and obj.id == tl.project_id and obj.organization_id:
                return obj.organization_id
        proj = session.get(Project, tl.project_id, execution_options={"ignore_tenant": True})
        if proj and proj.organization_id:
            return proj.organization_id
    if tl.work_order_id:
        wo = session.get(WorkOrder, tl.work_order_id, execution_options={"ignore_tenant": True})
        if wo and wo.organization_id:
            return wo.organization_id
    if tl.user_id:
        usr = session.get(User, tl.user_id, execution_options={"ignore_tenant": True})
        if usr and usr.organization_id:
            return usr.organization_id
    return active_org


def register_tenant_listeners() -> None:
    """Attach global SQLAlchemy ORM tenant filtering and auto-stamping listeners once."""
    global _LISTENERS_REGISTERED
    if _LISTENERS_REGISTERED:
        return
    _LISTENERS_REGISTERED = True

    @event.listens_for(Session, "do_orm_execute")
    def _enforce_tenant_filter(execute_state) -> None:
        if not execute_state.is_select:
            return
        if execute_state.is_column_load or execute_state.is_relationship_load:
            return
        if execute_state.execution_options.get("ignore_tenant", False):
            return

        org_id = get_current_tenant_org_id()
        if not org_id:
            return

        from app.models.operations import TimeLog, WorkOrder
        from app.models.project import Project

        execute_state.statement = execute_state.statement.options(
            with_loader_criteria(
                Project,
                lambda cls: cls.organization_id == org_id,
                include_aliases=True,
            ),
            with_loader_criteria(
                WorkOrder,
                lambda cls: cls.organization_id == org_id,
                include_aliases=True,
            ),
            with_loader_criteria(
                TimeLog,
                lambda cls: cls.organization_id == org_id,
                include_aliases=True,
            ),
        )

    @event.listens_for(Session, "before_flush")
    def _stamp_organization_id(session: Session, flush_context, instances) -> None:
        from app.models.operations import TimeLog, WorkOrder
        from app.models.project import Project

        active_org = get_current_tenant_org_id()
        for obj in session.new:
            if isinstance(obj, Project):
                if not obj.organization_id and active_org:
                    obj.organization_id = active_org
            elif isinstance(obj, WorkOrder):
                if not obj.organization_id:
                    resolved = _resolve_work_order_org_id(session, obj, active_org)
                    if resolved:
                        obj.organization_id = resolved
            elif isinstance(obj, TimeLog):
                if not obj.organization_id:
                    resolved = _resolve_time_log_org_id(session, obj, active_org)
                    if resolved:
                        obj.organization_id = resolved
