"""Stage 6 — Team Assignment & Start Build API test suite."""
from datetime import datetime, timezone
import pytest

from app.models import AuditEvent, EmailLog, Notification, ProjectReview
from app.models.project import Customer, Project, ProjectMember, ProjectRole, ProjectStatus
from app.models.user import User, UserRole


@pytest.fixture(autouse=True)
def reset_assignment_tables(db_session):
    db_session.query(EmailLog).delete()
    db_session.query(Notification).delete()
    db_session.query(ProjectReview).delete()
    db_session.query(ProjectMember).delete()
    db_session.query(AuditEvent).delete()
    db_session.query(Project).delete()
    db_session.query(Customer).delete()
    db_session.commit()
    yield


def _create_approved_project(
    db_session,
    *,
    number: str,
    name: str,
    created_by: str,
    workflow_state: str = "approved",
    organization_id: str | None = None,
) -> Project:
    cust = db_session.query(Customer).filter_by(customer_code="CUS-STG6").first()
    if cust is None:
        cust = Customer(name="Stage 6 Client", customer_code="CUS-STG6")
        db_session.add(cust)
        db_session.flush()

    proj = Project(
        project_number=number,
        customer_id=cust.id,
        name=name,
        status=ProjectStatus.AWARDED if workflow_state == "approved" else ProjectStatus.PLANNING,
        review_status="approved",
        workflow_state=workflow_state,
        organization_id=organization_id,
        approved_at=datetime.now(timezone.utc),
        created_by=created_by,
    )
    db_session.add(proj)
    db_session.commit()
    db_session.refresh(proj)
    return proj


def test_assignment_validation_and_start_build_flow(
    client, db_session, admin_headers, pm_headers, engineer_headers, client_headers, make_user_headers
):
    adm_uid, adm = admin_headers
    pm_uid, _ = pm_headers
    eng_uid, eng_hdr = engineer_headers
    cli_uid, _ = client_headers
    qc_uid, _ = make_user_headers("stage6-qc@quade.io", UserRole.QC_REVIEWER, name="Stage6 QC")
    field_uid, _ = make_user_headers("stage6-field@quade.io", UserRole.FIELD, name="Stage6 Field")

    proj = _create_approved_project(
        db_session,
        number="QC-2026-A601",
        name="Stage 6 Assignment Project",
        created_by=cli_uid,
        workflow_state="approved",
    )

    # 1. Engineers cannot access available-members, assign-members, or start-build (403)
    assert client.get(f"/api/v1/admin/projects/{proj.id}/available-members", headers=eng_hdr).status_code == 403
    assert (
        client.post(
            f"/api/v1/admin/projects/{proj.id}/assign-members",
            json={"pm_id": pm_uid, "engineer_ids": [eng_uid], "qc_ids": [qc_uid]},
            headers=eng_hdr,
        ).status_code
        == 403
    )
    assert client.post(f"/api/v1/admin/projects/{proj.id}/start-build", headers=eng_hdr).status_code == 403

    # 2. Available members lists active pm, engineer, qc, field matching organization_id
    avail = client.get(f"/api/v1/admin/projects/{proj.id}/available-members", headers=adm)
    assert avail.status_code == 200
    avail_roles = {u["role"] for u in avail.json()}
    assert {"pm", "engineer", "qc", "field"}.issubset(avail_roles)
    assert "client" not in avail_roles

    # 3. Assigning without PM returns 400
    no_pm = client.post(
        f"/api/v1/admin/projects/{proj.id}/assign-members",
        json={"pm_id": "", "engineer_ids": [eng_uid], "qc_ids": [qc_uid]},
        headers=adm,
    )
    assert no_pm.status_code == 400

    # 4. Assigning without Engineer returns 400
    no_eng = client.post(
        f"/api/v1/admin/projects/{proj.id}/assign-members",
        json={"pm_id": pm_uid, "engineer_ids": [], "qc_ids": [qc_uid]},
        headers=adm,
    )
    assert no_eng.status_code == 400

    # 5. Assigning without QC returns 400
    no_qc = client.post(
        f"/api/v1/admin/projects/{proj.id}/assign-members",
        json={"pm_id": pm_uid, "engineer_ids": [eng_uid], "qc_ids": []},
        headers=adm,
    )
    assert no_qc.status_code == 400

    # 6. Assigning valid members sets status to Team_Assigned and notifies members
    ok_assign = client.post(
        f"/api/v1/admin/projects/{proj.id}/assign-members",
        json={
            "pm_id": pm_uid,
            "engineer_ids": [eng_uid],
            "qc_ids": [qc_uid],
            "field_ids": [field_uid],
        },
        headers=adm,
    )
    assert ok_assign.status_code == 200, ok_assign.text
    body = ok_assign.json()
    assert body["status"] == "success"
    assert body["assigned_count"] == 4
    assert body["workflow_state"] == "team_assigned"
    assert body["project_status"] == "Team_Assigned"

    db_session.expire_all()
    refreshed = db_session.get(Project, proj.id)
    assert refreshed.workflow_state == "team_assigned"
    assert refreshed.manager_id == pm_uid
    active_rows = (
        db_session.query(ProjectMember)
        .filter_by(project_id=proj.id, is_active=True)
        .all()
    )
    assert len(active_rows) == 4
    assert all(r.assigned_by == adm_uid for r in active_rows)

    # 7. Starting build without required members returns 400
    proj_incomplete = _create_approved_project(
        db_session,
        number="QC-2026-A602",
        name="Incomplete Team Project",
        created_by=cli_uid,
        workflow_state="team_assigned",
    )
    # Only PM and Engineer (missing QC)
    db_session.add_all(
        [
            ProjectMember(
                project_id=proj_incomplete.id,
                user_id=pm_uid,
                project_role=ProjectRole.MANAGER,
                is_active=True,
            ),
            ProjectMember(
                project_id=proj_incomplete.id,
                user_id=eng_uid,
                project_role=ProjectRole.ENGINEER,
                is_active=True,
            ),
        ]
    )
    db_session.commit()
    bad_start = client.post(
        f"/api/v1/admin/projects/{proj_incomplete.id}/start-build",
        headers=adm,
    )
    assert bad_start.status_code == 400

    # 8. Starting build with required members sets status to In_Progress
    ok_start = client.post(
        f"/api/v1/admin/projects/{proj.id}/start-build",
        headers=adm,
    )
    assert ok_start.status_code == 200, ok_start.text
    start_body = ok_start.json()
    assert start_body["status"] == "success"
    assert start_body["project_id"] == proj.id
    assert start_body["workflow_state"] == "in_progress"

    db_session.expire_all()
    started_proj = db_session.get(Project, proj.id)
    assert started_proj.workflow_state == "in_progress"
    assert started_proj.started_at is not None
    assert (
        db_session.query(Notification)
        .filter_by(user_id=cli_uid, type="build_started")
        .count()
        == 1
    )
