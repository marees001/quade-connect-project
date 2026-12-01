from datetime import datetime, timezone
import pytest

from app.models import AuditEvent, EmailLog, Notification, ProjectReview
from app.models.document import Document, DocumentVersion, UploadStatus
from app.models.project import Customer, Project, ProjectStatus
from app.models.user import User, UserRole


@pytest.fixture(autouse=True)
def reset_admin_review_tables(db_session):
    db_session.query(EmailLog).delete()
    db_session.query(Notification).delete()
    db_session.query(ProjectReview).delete()
    db_session.query(DocumentVersion).delete()
    db_session.query(Document).delete()
    db_session.query(AuditEvent).delete()
    db_session.query(Project).delete()
    db_session.query(Customer).delete()
    db_session.commit()
    yield


def _seed_review_project(
    db_session,
    *,
    number: str,
    name: str,
    created_by: str,
    review_status: str = "pending",
    include_doc: bool = False,
) -> Project:
    cust = db_session.query(Customer).filter_by(customer_code="CUS-REV1").first()
    if cust is None:
        cust = Customer(name="Review Customer", customer_code="CUS-REV1")
        db_session.add(cust)
        db_session.flush()

    proj = Project(
        project_number=number,
        customer_id=cust.id,
        name=name,
        status=ProjectStatus.REQUESTED,
        review_status=review_status,
        submitted_at=datetime.now(timezone.utc),
        contract_value=250000.0,
        budget=180000.0,
        created_by=created_by,
    )
    db_session.add(proj)
    db_session.flush()

    if include_doc:
        doc = Document(
            project_id=proj.id,
            category="1. Architecture File (PDF)",
            title="Arch_Plans.pdf",
            file_name="Arch_Plans.pdf",
            current_version=1,
            created_by=created_by,
        )
        db_session.add(doc)
        db_session.flush()
        db_session.add(
            DocumentVersion(
                document_id=doc.id,
                version_number=1,
                object_key=f"projects/{proj.id}/documents/{doc.id}/v1/Arch_Plans.pdf",
                bucket="quade-test-bucket",
                mime_type="application/pdf",
                size_bytes=4096,
                upload_status=UploadStatus.UPLOADED,
                uploaded_by=created_by,
            )
        )

    db_session.commit()
    db_session.refresh(proj)
    return proj


def test_admin_review_rbac_enforced(client, db_session, engineer_headers, client_headers):
    cli_uid, cli = client_headers
    _, eng = engineer_headers
    proj = _seed_review_project(db_session, number="QC-2026-R001", name="RBAC Review", created_by=cli_uid)

    # Unauthenticated -> 401
    assert client.get("/api/v1/admin/projects/pending").status_code == 401
    assert client.get(f"/api/v1/admin/projects/{proj.id}/review").status_code == 401
    assert client.post(f"/api/v1/admin/projects/{proj.id}/approve", json={}).status_code == 401

    # Non-approvers -> 403
    for hdr in (eng, cli):
        assert client.get("/api/v1/admin/projects/pending", headers=hdr).status_code == 403
        assert client.get(f"/api/v1/admin/projects/{proj.id}/review", headers=hdr).status_code == 403
        assert client.post(f"/api/v1/admin/projects/{proj.id}/approve", json={}, headers=hdr).status_code == 403
        assert client.post(f"/api/v1/admin/projects/{proj.id}/reject", json={"reason": "No"}, headers=hdr).status_code == 403
        assert client.post(f"/api/v1/admin/projects/{proj.id}/request-info", json={"notes": "Need CAD"}, headers=hdr).status_code == 403


def test_admin_review_pending_detail_and_approve(client, db_session, admin_headers, client_headers):
    adm_uid, adm = admin_headers
    cli_uid, _ = client_headers

    p_pending = _seed_review_project(
        db_session,
        number="QC-2026-R010",
        name="Pending Oasis",
        created_by=cli_uid,
        review_status="pending",
        include_doc=True,
    )
    _seed_review_project(
        db_session,
        number="QC-2026-R011",
        name="Already Approved",
        created_by=cli_uid,
        review_status="approved",
    )

    # Pending queue returns only pending project
    pending = client.get("/api/v1/admin/projects/pending", headers=adm)
    assert pending.status_code == 200
    assert [p["id"] for p in pending.json()] == [p_pending.id]

    # Detail returns project, serialized docs (no object_key), and reviews
    detail = client.get(f"/api/v1/admin/projects/{p_pending.id}/review", headers=adm)
    assert detail.status_code == 200
    body = detail.json()
    assert body["project"]["id"] == p_pending.id
    assert len(body["documents"]) == 1
    assert "object_key" not in body["documents"][0]
    assert body["documents"][0]["file_name"] == "Arch_Plans.pdf"
    assert client.get("/api/v1/admin/projects/nonexistent/review", headers=adm).status_code == 404

    # Approve moves workflow approved -> ProjectStatus.AWARDED & review_status="approved"
    app_res = client.post(
        f"/api/v1/admin/projects/{p_pending.id}/approve",
        json={"notes": "All 4 submittal sheets verified."},
        headers=adm,
    )
    assert app_res.status_code == 200
    assert app_res.json()["review_status"] == "approved"
    assert app_res.json()["workflow_state"] == "approved"
    assert app_res.json()["project_status"] == "AWARDED"

    db_session.expire_all()
    refreshed = db_session.get(Project, p_pending.id)
    assert refreshed.status == ProjectStatus.AWARDED
    assert refreshed.review_status == "approved"
    assert refreshed.workflow_state == "approved"
    assert refreshed.reviewed_by == adm_uid
    assert refreshed.approved_at is not None

    reviews = db_session.query(ProjectReview).filter_by(project_id=p_pending.id).all()
    assert len(reviews) == 1
    assert reviews[0].action == "approve"

    assert db_session.query(Notification).filter_by(user_id=cli_uid, type="project_approved").count() == 1
    client_email = db_session.get(User, cli_uid).email
    assert db_session.query(EmailLog).filter_by(recipient_email=client_email).count() == 1
    # Matrix: approver approves -> client + ALL approvers are notified
    assert db_session.query(Notification).filter_by(user_id=adm_uid, type="project_approved_staff").count() == 1

    # Double approve fails with 400
    again = client.post(f"/api/v1/admin/projects/{p_pending.id}/approve", json={}, headers=adm)
    assert again.status_code == 400


def test_admin_review_reject_and_request_info(client, db_session, admin_headers, client_headers):
    _, adm = admin_headers
    cli_uid, _ = client_headers

    p_rej = _seed_review_project(db_session, number="QC-2026-R020", name="Reject Case", created_by=cli_uid)
    p_info = _seed_review_project(db_session, number="QC-2026-R021", name="Info Case", created_by=cli_uid)

    rej = client.post(
        f"/api/v1/admin/projects/{p_rej.id}/reject",
        json={"reason": "Missing signed CTA schedule"},
        headers=adm,
    )
    assert rej.status_code == 200
    assert rej.json()["review_status"] == "rejected"

    info = client.post(
        f"/api/v1/admin/projects/{p_info.id}/request-info",
        json={"notes": "Upload DWG elevation views"},
        headers=adm,
    )
    assert info.status_code == 200
    assert info.json()["review_status"] == "info_requested"

    db_session.expire_all()
    assert db_session.get(Project, p_rej.id).rejection_reason == "Missing signed CTA schedule"
    assert db_session.get(Project, p_info.id).info_request_notes == "Upload DWG elevation views"
    assert db_session.query(Notification).filter_by(user_id=cli_uid, type="project_rejected").count() == 1
    assert db_session.query(Notification).filter_by(user_id=cli_uid, type="project_info_requested").count() == 1

    # Re-rejecting non-pending project fails with 400
    assert (
        client.post(f"/api/v1/admin/projects/{p_rej.id}/reject", json={"reason": "Again"}, headers=adm).status_code
        == 400
    )
