import asyncio
from fastapi import HTTPException
import pytest

from app.dependencies.auth import APPROVER_ROLES, require_approver, require_project_access
from app.models import AuditEvent, EmailLog, Notification, ProjectReview
from app.models.project import Customer, Project, ProjectMember, ProjectRole
from app.models.user import User, UserRole
from app.services.notifications import (
    notify_approvers_project_submitted,
    notify_build_started,
    notify_client_approved,
    notify_client_info_requested,
    notify_client_rejected,
    notify_members_assigned,
)


@pytest.fixture(autouse=True)
def reset_stage2_tables(db_session):
    db_session.query(EmailLog).delete()
    db_session.query(Notification).delete()
    db_session.query(ProjectReview).delete()
    db_session.query(ProjectMember).delete()
    db_session.query(AuditEvent).delete()
    db_session.query(Project).delete()
    db_session.query(Customer).delete()
    db_session.commit()
    yield


def test_stage2_models_persist_cleanly(db_session, admin_headers, client_headers):
    adm_uid, _ = admin_headers
    cli_uid, _ = client_headers

    cust = Customer(name="Stage2 Corp", customer_code="CUS-S201")
    db_session.add(cust)
    db_session.flush()

    proj = Project(
        project_number="QC-2026-S201",
        customer_id=cust.id,
        name="Stage 2 Test Project",
        review_status="pending",
        created_by=cli_uid,
    )
    db_session.add(proj)
    db_session.flush()

    review = ProjectReview(project_id=proj.id, reviewer_id=adm_uid, action="approve", notes="Looks complete")
    notif = Notification(
        user_id=adm_uid,
        type="project_submitted",
        title="Submitted",
        entity_type="project",
        entity_id=proj.id,
    )
    email = EmailLog(recipient_email="approver@quade.io", subject="New project", body_preview="Body")
    audit = AuditEvent(
        actor_id=adm_uid,
        action="project.review_approved",
        entity_type="project",
        entity_id=proj.id,
        project_id=proj.id,
        before_state='{"review_status": "pending"}',
        after_state='{"review_status": "approved"}',
        metadata_='{"source": "pytest"}',
        request_id="req-123",
    )
    db_session.add_all([review, notif, email, audit])
    db_session.commit()

    saved_audit = db_session.query(AuditEvent).filter(AuditEvent.id == audit.id).first()
    assert saved_audit is not None
    assert saved_audit.metadata_ == '{"source": "pytest"}'
    assert db_session.query(ProjectReview).count() == 1
    assert db_session.query(Notification).count() == 1
    assert db_session.query(EmailLog).count() == 1


def test_stage2_dependencies_approver_and_project_access(
    db_session, admin_headers, engineer_headers, client_headers, make_user_headers
):
    assert APPROVER_ROLES == ("admin", "product_engineer", "team_lead")

    adm_uid, _ = admin_headers
    eng_uid, _ = engineer_headers
    outsider_uid, _ = make_user_headers("outsider-eng@quade.io", UserRole.ENGINEER)
    cli_uid, _ = client_headers

    adm_user = db_session.query(User).filter(User.id == adm_uid).first()
    eng_user = db_session.query(User).filter(User.id == eng_uid).first()
    outsider_user = db_session.query(User).filter(User.id == outsider_uid).first()
    cli_user = db_session.query(User).filter(User.id == cli_uid).first()

    # require_approver checks
    assert asyncio.run(require_approver(adm_user)).id == adm_uid
    for non_approver in (eng_user, cli_user):
        with pytest.raises(HTTPException) as exc:
            asyncio.run(require_approver(non_approver))
        assert exc.value.status_code == 403

    cust = Customer(name="Access Corp", customer_code="CUS-S202")
    db_session.add(cust)
    db_session.flush()
    proj = Project(project_number="QC-2026-S202", customer_id=cust.id, name="Access Gate Build")
    db_session.add(proj)
    db_session.flush()

    db_session.add(
        ProjectMember(project_id=proj.id, user_id=eng_uid, project_role=ProjectRole.ENGINEER, is_active=True)
    )
    db_session.add(
        ProjectMember(project_id=proj.id, user_id=outsider_uid, project_role=ProjectRole.ENGINEER, is_active=False)
    )
    db_session.commit()

    # Approver bypasses ProjectMember check
    assert asyncio.run(require_project_access(proj.id, adm_user, db_session)).id == proj.id
    # Active member succeeds
    assert asyncio.run(require_project_access(proj.id, eng_user, db_session)).id == proj.id
    # Inactive member and non-member are denied (403)
    for denied in (outsider_user, cli_user):
        with pytest.raises(HTTPException) as exc:
            asyncio.run(require_project_access(proj.id, denied, db_session))
        assert exc.value.status_code == 403
    # Unknown project returns 404
    with pytest.raises(HTTPException) as exc:
        asyncio.run(require_project_access("missing-project-id", adm_user, db_session))
    assert exc.value.status_code == 404


def test_stage2_notification_service_and_client_intake_hook(
    client, db_session, admin_headers, engineer_headers, client_headers, monkeypatch, tmp_path
):
    adm_uid, _ = admin_headers
    eng_uid, _ = engineer_headers
    cli_uid, cli_hdr = client_headers

    cust = Customer(name="Notify Corp", customer_code="CUS-S203")
    db_session.add(cust)
    db_session.flush()
    proj = Project(
        project_number="QC-2026-S203",
        customer_id=cust.id,
        name="Notify Casework",
        created_by=cli_uid,
    )
    db_session.add(proj)
    db_session.flush()
    db_session.add(ProjectMember(project_id=proj.id, user_id=eng_uid, project_role=ProjectRole.ENGINEER, is_active=True))
    db_session.commit()

    asyncio.run(notify_approvers_project_submitted(proj, db_session))
    assert db_session.query(Notification).filter_by(type="project_submitted").count() >= 1
    assert db_session.query(EmailLog).filter(EmailLog.subject.contains("New project")).count() >= 1

    asyncio.run(notify_client_approved(proj, db_session))
    asyncio.run(notify_client_rejected(proj, db_session, "Missing elevation dims"))
    asyncio.run(notify_client_info_requested(proj, db_session, "Please upload CTA PDF"))
    asyncio.run(notify_members_assigned(proj, [eng_uid], db_session))
    asyncio.run(notify_build_started(proj, db_session))

    types = {n.type for n in db_session.query(Notification).all()}
    assert {
        "project_submitted",
        "project_approved",
        "project_rejected",
        "project_info_requested",
        "team_assigned",
        "build_started",
    }.issubset(types)

    # Verify POST /api/v1/client/projects triggers notify_approvers_project_submitted without external Box/S3 calls
    import app.api.v1.endpoints.client_intake as intake_ep

    monkeypatch.setattr(intake_ep, "CLIENT_PROJECTS_FILE", str(tmp_path / "client_projects.json"))
    monkeypatch.setattr(
        intake_ep,
        "provision_box_cloud",
        lambda h, d, db=None: {"folder_path": "/X/Y/", "status": "Mocked", "live_api_active": False},
    )
    monkeypatch.setattr(
        intake_ep,
        "provision_s3_cloud",
        lambda h, d: {"s3_path": "s3://test/X/Y/", "live_s3_active": False},
    )
    before_count = db_session.query(Notification).filter_by(type="project_submitted").count()
    docs = [
        {"category": "1. Architecture File (PDF)", "status": "UPLOADED", "file_name": "A-101.pdf", "file_size": "1 MB"},
        {"category": "3. PMWB (Excel File)", "status": "UPLOADED", "file_name": "PMWB.xlsx", "file_size": "1 MB"},
        {"category": "4. CTA (PDF)", "status": "UPLOADED", "file_name": "CTA.pdf", "file_size": "1 MB"},
    ]
    res = client.post(
        "/api/v1/client/projects",
        headers=cli_hdr,
        json={
            "name": "Intake Trigger Check",
            "client_company": "Notify Corp",
            "contact_person": "Olivia",
            "contact_email": "olivia@example.com",
            "documents": docs,
        },
    )
    assert res.status_code == 200, res.text
    after_count = db_session.query(Notification).filter_by(type="project_submitted").count()
    assert after_count > before_count
    # Submission is persisted as a real DB project in Pending_Review
    created = db_session.get(Project, res.json()["project"]["id"])
    assert created is not None and created.workflow_state == "pending_review"
    assert created.created_by == cli_uid
