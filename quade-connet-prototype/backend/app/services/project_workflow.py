"""Project Status State Machine (spec section 1.3) and 7-stage pipeline helpers.

Authoritative lifecycle lives in ``Project.workflow_state``. Every transition keeps the
legacy ``review_status`` string and the Phase 1 ``ProjectStatus`` enum in sync so the
older dashboards/endpoints keep working.
"""
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Dict, FrozenSet, Optional

from fastapi import HTTPException

from app.models.project import Project, ProjectStatus
from app.models.user import User, UserRole
from app.core.rbac_matrix import role_can

STATES = (
    "draft",
    "pending_review",
    "approved",
    "rejected",
    "info_requested",
    "team_assigned",
    "in_progress",
    "qc_review",
    "client_review",
    "approved_released",
    "production_field",
    "closeout",
    "archived",
)

# state -> legacy review_status string
REVIEW_STATUS_BY_STATE: Dict[str, str] = {
    "draft": "draft",
    "pending_review": "pending",
    "approved": "approved",
    "rejected": "rejected",
    "info_requested": "info_requested",
}
# state -> Phase 1 ProjectStatus (forward-only mapping)
PROJECT_STATUS_BY_STATE: Dict[str, ProjectStatus] = {
    "draft": ProjectStatus.REQUESTED,
    "pending_review": ProjectStatus.REQUESTED,
    "rejected": ProjectStatus.REQUESTED,
    "info_requested": ProjectStatus.REQUESTED,
    "approved": ProjectStatus.AWARDED,
    "team_assigned": ProjectStatus.PLANNING,
    "in_progress": ProjectStatus.ENGINEERING,
    "qc_review": ProjectStatus.QC,
    "client_review": ProjectStatus.CLIENT_REVIEW,
    "approved_released": ProjectStatus.APPROVED,
    "production_field": ProjectStatus.EXECUTION,
    "closeout": ProjectStatus.CLOSEOUT,
    "archived": ProjectStatus.ARCHIVED,
}

APPROVER_GROUP = "approver"
CLIENT_GROUP = "client"
QC_GROUP = "qc"
ENGINEER_GROUP = "engineer"

STATE_LABELS: Dict[str, str] = {
    "draft": "Draft",
    "pending_review": "Pending Review",
    "approved": "Approved",
    "rejected": "Rejected - Changes Required",
    "info_requested": "Info Requested",
    "team_assigned": "Team Assigned",
    "in_progress": "In Progress",
    "qc_review": "QC Review",
    "client_review": "Client Review",
    "approved_released": "Approved & Released",
    "production_field": "Production / Field",
    "closeout": "Closeout",
    "archived": "Archived",
}


@dataclass(frozen=True)
class Transition:
    event: str
    sources: FrozenSet[str]
    target: str
    actors: FrozenSet[str]
    label: str


TRANSITIONS: Dict[str, Transition] = {
    t.event: t
    for t in (
        Transition("submit", frozenset({"draft"}), "pending_review", frozenset({CLIENT_GROUP}), "Client submits 4 files"),
        Transition("approve", frozenset({"pending_review"}), "approved", frozenset({APPROVER_GROUP}), "Approver approves"),
        Transition("reject", frozenset({"pending_review"}), "rejected", frozenset({APPROVER_GROUP}), "Approver rejects"),
        Transition("request_info", frozenset({"pending_review"}), "info_requested", frozenset({APPROVER_GROUP}), "Approver requests info"),
        Transition("resubmit", frozenset({"rejected", "info_requested"}), "pending_review", frozenset({CLIENT_GROUP}), "Client resubmits"),
        Transition("assign_team", frozenset({"approved"}), "team_assigned", frozenset({APPROVER_GROUP}), "Approver assigns team"),
        Transition("start_build", frozenset({"team_assigned"}), "in_progress", frozenset({APPROVER_GROUP}), "Approver starts build"),
        Transition("drawings_ready", frozenset({"in_progress"}), "qc_review", frozenset({APPROVER_GROUP, ENGINEER_GROUP}), "Drawings ready"),
        Transition("qc_rejected", frozenset({"qc_review"}), "in_progress", frozenset({APPROVER_GROUP, QC_GROUP}), "QC rejected"),
        Transition("qc_approved", frozenset({"qc_review"}), "client_review", frozenset({APPROVER_GROUP, QC_GROUP}), "QC approved"),
        Transition("client_revision", frozenset({"client_review"}), "in_progress", frozenset({APPROVER_GROUP, CLIENT_GROUP}), "Client revision"),
        Transition("client_approved", frozenset({"client_review"}), "approved_released", frozenset({APPROVER_GROUP, CLIENT_GROUP}), "Client approved"),
        Transition("release_to_production", frozenset({"approved_released"}), "production_field", frozenset({APPROVER_GROUP}), "Release to production/field"),
        Transition("closeout", frozenset({"production_field"}), "closeout", frozenset({APPROVER_GROUP}), "Closeout"),
        Transition("archive", frozenset({"closeout"}), "archived", frozenset({APPROVER_GROUP}), "Archive"),
    )
}


def derive_state_from_review_status(review_status: Optional[str]) -> str:
    """Used for column defaults and the 0003 migration backfill."""
    for state, rs in REVIEW_STATUS_BY_STATE.items():
        if rs == (review_status or "pending"):
            return state
    return "pending_review"


def actor_groups(user: User, is_project_member: bool = False) -> set:
    groups = set()
    if role_can(user.role, "approve_project"):
        groups.add(APPROVER_GROUP)
    if user.role == UserRole.CLIENT:
        groups.add(CLIENT_GROUP)
    if user.role == UserRole.QC_REVIEWER:
        groups.add(QC_GROUP)
    if user.role in (UserRole.ENGINEER, UserRole.PROJECT_MANAGER) and is_project_member:
        groups.add(ENGINEER_GROUP)
    return groups


def current_state(project: Project) -> str:
    return project.workflow_state or derive_state_from_review_status(project.review_status)


def apply_transition(
    project: Project,
    event: str,
    user: User,
    *,
    is_project_member: bool = False,
    now: Optional[datetime] = None,
) -> Transition:
    """Validate and apply ``event``; raises HTTPException(400/403/404). Caller commits."""
    transition = TRANSITIONS.get(event)
    if transition is None:
        raise HTTPException(404, f"Unknown workflow event '{event}'")

    groups = actor_groups(user, is_project_member)
    if not (groups & transition.actors):
        raise HTTPException(403, f"Your role cannot perform '{event.replace('_', ' ')}'.")

    state = current_state(project)
    if state not in transition.sources:
        raise HTTPException(
            400,
            f"Cannot {event.replace('_', ' ')} while project is '{state}' "
            f"(requires: {', '.join(sorted(transition.sources))}).",
        )

    now = now or datetime.now(timezone.utc)
    project.workflow_state = transition.target
    if transition.target in REVIEW_STATUS_BY_STATE:
        project.review_status = REVIEW_STATUS_BY_STATE[transition.target]
    project.status = PROJECT_STATUS_BY_STATE[transition.target]
    project.version = (project.version or 1) + 1

    if transition.target == "pending_review":
        project.submitted_at = now
    elif transition.target == "approved":
        project.approved_at = now
    elif transition.target == "in_progress" and event == "start_build":
        project.started_at = now
    elif transition.target == "archived":
        project.is_archived = True
        project.archived_at = now
    return transition


def workflow_as_json() -> dict:
    return {
        "states": list(STATES),
        "transitions": [
            {
                "event": t.event,
                "from": sorted(t.sources),
                "to": t.target,
                "actors": sorted(t.actors),
                "label": t.label,
            }
            for t in TRANSITIONS.values()
        ],
    }
