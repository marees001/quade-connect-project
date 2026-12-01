"""End-to-end Stage 2 pipeline: submit -> review -> assign -> build -> QC -> client -> release,
including the Role Permission Matrix (1.2), State Machine (1.3) and Notification Matrix (1.6)."""
import pytest

import app.api.v1.endpoints.client_intake as intake_ep
from app.models import AuditEvent, EmailLog, Notification, ProjectReview
from app.models.document import Document, DocumentVersion
from app.models.project import (
    Customer, CustomerUser, Project, ProjectClientShare, ProjectMember,
)
from app.models.user import User, UserRole
from app.services.project_workflow import TRANSITIONS, derive_state_from_review_status

API = "/api/v1"

DOCS = [
    {"category": "1. Architecture File (PDF)", "status": "UPLOADED", "file_name": "A-101.pdf", "file_size": "1 MB"},
    {"category": "2. Cut Sheet (CAD File)", "status": "NIL", "file_name": None, "file_size": "-", "nil_due_days": 5},
    {"category": "3. PMWB (Excel File)", "status": "UPLOADED", "file_name": "PMWB.xlsx", "file_size": "1 MB"},
    {"category": "4. CTA (PDF)", "status": "UPLOADED", "file_name": "CTA.pdf", "file_size": "1 MB"},
]


@pytest.fixture(autouse=True)
def clean_pipeline_tables(db_session):
    for model in (
        EmailLog, Notification, ProjectReview, ProjectMember, DocumentVersion, Document,
        AuditEvent, ProjectClientShare, CustomerUser, Project, Customer,
    ):
        db_session.query(model).delete()
    db_session.commit()
    yield


@pytest.fixture
def people(make_user_headers):
    def mk(email, role, name):
        uid, hdr = make_user_headers(email, role, name=name)
        return {"id": uid, "h": hdr, "email": email}

    return {
        "admin": mk("pipe-admin@quade.io", UserRole.ADMIN, "Pipe Admin"),
        "pe": mk("pipe-pe@quade.io", UserRole.PRODUCT_ENGINEER, "Pipe PE"),
        "tl": mk("pipe-tl@quade.io", UserRole.TEAM_LEAD, "Pipe TL"),
        "eng": mk("pipe-eng@quade.io", UserRole.ENGINEER, "Pipe Engineer"),
        "qc": mk("pipe-qc@quade.io", UserRole.QC_REVIEWER, "Pipe QC"),
        "pm": mk("pipe-pm@quade.io", UserRole.PROJECT_MANAGER, "Pipe PM"),
        "client": mk("pipe-client@quade.io", UserRole.CLIENT, "Pipe Client"),
        "outsider": mk("pipe-outsider@quade.io", UserRole.ENGINEER, "Pipe Outsider"),
    }


@pytest.fixture
def submit(client, monkeypatch, tmp_path):
    monkeypatch.setattr(intake_ep, "CLIENT_PROJECTS_FILE", str(tmp_path / "client_projects.json"))
    monkeypatch.setattr(
        intake_ep, "provision_box_cloud",
        lambda h, d, db=None: {"folder_path": "/X/Y/", "status": "Mocked", "live_api_active": False},
    )
    monkeypatch.setattr(
        intake_ep, "provision_s3_cloud",
        lambda h, d: {"s3_path": "s3://test/X/Y/", "live_s3_active": False},
    )

    def _submit(headers, docs=None, name="Pipeline Oasis"):
        return client.post(
            f"{API}/client/projects",
            headers=headers,
            json={
                "name": name,
                "client_company": "Pipeline Corp",
                "contact_person": "Olivia",
                "contact_email": "olivia@example.com",
                "documents": DOCS if docs is None else docs,
            },
        )

    return _submit


def _notifs(db_session, user_id, type_=None):
    db_session.expire_all()
    q = db_session.query(Notification).filter_by(user_id=user_id)
    if type_:
        q = q.filter_by(type=type_)
    return q.all()


def _emails_for(db_session, email):
    db_session.expire_all()
    return db_session.query(EmailLog).filter_by(recipient_email=email).count()


def test_state_machine_definition_matches_spec_figure():
    # Every state of Fig 1 is reachable and the happy path chains end to end.
    path = [
        ("draft", "submit"), ("pending_review", "approve"), ("approved", "assign_team"),
        ("team_assigned", "start_build"), ("in_progress", "drawings_ready"),
        ("qc_review", "qc_approved"), ("client_review", "client_approved"),
        ("approved_released", "release_to_production"), ("production_field", "closeout"),
        ("closeout", "archive"),
    ]
    state = "draft"
    for expected_state, event in path:
        assert state == expected_state
        t = TRANSITIONS[event]
        assert state in t.sources
        state = t.target
    assert state == "archived"
    # Loops from the figure
    assert TRANSITIONS["qc_rejected"].target == "in_progress"
    assert TRANSITIONS["client_revision"].target == "in_progress"
    assert TRANSITIONS["resubmit"].sources == frozenset({"rejected", "info_requested"})
    assert derive_state_from_review_status("pending") == "pending_review"


def test_permission_matrix_endpoint_and_submit_rules(client, people, submit):
    res = client.get(f"{API}/meta/permission-matrix", headers=people["admin"]["h"])
    assert res.status_code == 200
    rows = {r["action"]: r["grants"] for r in res.json()["rows"]}
    assert rows["submit_project"]["CLIENT"] is True
    assert all(rows["submit_project"][c] is None for c in ("ADMIN", "PRODUCT_ENGINEER", "TEAM_LEAD", "ENGINEER", "QC_REVIEWER"))
    assert rows["approve_project"]["PRODUCT_ENGINEER"] is True
    assert rows["approve_project"].get("ENGINEER") is None
    assert rows["see_assigned_projects"]["CLIENT"] == "own"
    assert client.get(f"{API}/meta/workflow", headers=people["admin"]["h"]).json()["states"][0] == "draft"
    assert client.get(f"{API}/meta/permission-matrix").status_code == 401

    # Only a Client can submit (matrix row 1) and mandatory files 1/3/4 are enforced server-side.
    for role in ("admin", "pe", "tl", "eng", "qc"):
        assert submit(people[role]["h"]).status_code == 403
    missing = submit(people["client"]["h"], docs=[DOCS[0], DOCS[1]])
    assert missing.status_code == 422
    assert "PMWB" in missing.json()["detail"] and "CTA" in missing.json()["detail"]


def test_full_pipeline_with_notification_matrix(client, db_session, people, submit):
    P = people
    # ---- 1. Client submits -> All Admin + PE + TL (in-app + email); nobody else
    res = submit(P["client"]["h"])
    assert res.status_code == 200, res.text
    pid = res.json()["project"]["id"]
    for role in ("admin", "pe", "tl"):
        assert len(_notifs(db_session, P[role]["id"], "project_submitted")) == 1
        assert _emails_for(db_session, P[role]["email"]) == 1
    for role in ("eng", "qc", "client", "pm"):
        assert _notifs(db_session, P[role]["id"], "project_submitted") == []
    proj = db_session.get(Project, pid)
    assert proj.workflow_state == "pending_review" and proj.review_status == "pending"
    assert db_session.query(Document).filter_by(project_id=pid).count() == 3
    assert db_session.query(ProjectReview).filter_by(project_id=pid, action="submitted").count() == 1

    # Pending queue: approvers only (matrix) and the client sees live state of their own project.
    assert client.get(f"{API}/admin/projects/pending", headers=P["eng"]["h"]).status_code == 403
    assert client.get(f"{API}/admin/projects/pending", headers=P["tl"]["h"]).status_code == 200
    mine = client.get(f"{API}/client/projects", headers=P["client"]["h"]).json()["projects"]
    assert [p["workflow_state"] for p in mine] == ["pending_review"]

    # ---- 2. Illegal early moves
    assign_body = {"members": [{"user_id": P["eng"]["id"], "project_role": "ENGINEER"}]}
    assert client.post(f"{API}/admin/projects/{pid}/assign-team", json=assign_body, headers=P["pe"]["h"]).status_code == 400
    assert client.post(f"{API}/admin/projects/{pid}/start-build", headers=P["pe"]["h"]).status_code == 400

    # ---- 3. PE rejects -> client + the rejecting approver (in-app + email)
    rej = client.post(f"{API}/admin/projects/{pid}/reject", json={"reason": "CTA unsigned"}, headers=P["pe"]["h"])
    assert rej.status_code == 200 and rej.json()["workflow_state"] == "rejected"
    assert len(_notifs(db_session, P["client"]["id"], "project_rejected")) == 1
    assert len(_notifs(db_session, P["pe"]["id"], "project_rejected_staff")) == 1
    assert _notifs(db_session, P["tl"]["id"], "project_rejected_staff") == []

    # ---- 4. Resubmit is client-only & owner-only; notifies ORIGINAL reviewers only (the PE)
    assert client.post(f"{API}/client/projects/{pid}/resubmit", headers=P["pe"]["h"]).status_code == 403
    assert client.post(f"{API}/client/projects/{pid}/resubmit", json={"notes": "signed"}, headers=P["client"]["h"]).status_code == 200
    assert len(_notifs(db_session, P["pe"]["id"], "project_resubmitted")) == 1
    assert _notifs(db_session, P["tl"]["id"], "project_resubmitted") == []
    assert _notifs(db_session, P["admin"]["id"], "project_resubmitted") == []
    # Can't resubmit while pending
    assert client.post(f"{API}/client/projects/{pid}/resubmit", headers=P["client"]["h"]).status_code == 400

    # ---- 5. TL requests info -> client only; then resubmit goes to the PE and TL (both reviewed)
    info = client.post(f"{API}/admin/projects/{pid}/request-info", json={"notes": "Need DWG"}, headers=P["tl"]["h"])
    assert info.status_code == 200 and info.json()["workflow_state"] == "info_requested"
    assert len(_notifs(db_session, P["client"]["id"], "project_info_requested")) == 1
    assert _notifs(db_session, P["admin"]["id"], "project_info_requested") == []
    assert client.post(f"{API}/client/projects/{pid}/resubmit", headers=P["client"]["h"]).status_code == 200
    assert len(_notifs(db_session, P["tl"]["id"], "project_resubmitted")) == 1
    assert len(_notifs(db_session, P["pe"]["id"], "project_resubmitted")) == 2

    # ---- 6. Common engineer cannot approve; admin approves -> client + ALL approvers
    assert client.post(f"{API}/admin/projects/{pid}/approve", json={}, headers=P["eng"]["h"]).status_code == 403
    assert client.post(f"{API}/admin/projects/{pid}/approve", json={}, headers=P["admin"]["h"]).status_code == 200
    assert len(_notifs(db_session, P["client"]["id"], "project_approved")) == 1
    for role in ("admin", "pe", "tl"):
        assert len(_notifs(db_session, P[role]["id"], "project_approved_staff")) == 1
    assert db_session.get(Project, pid).status.value == "AWARDED"

    # ---- 7. Assign team -> each assigned member + PM (in-app + email)
    bad = {"members": [{"user_id": P["client"]["id"], "project_role": "VIEWER"}]}
    assert client.post(f"{API}/admin/projects/{pid}/assign-team", json=bad, headers=P["tl"]["h"]).status_code == 422
    assert client.post(f"{API}/admin/projects/{pid}/assign-team", json=assign_body, headers=P["eng"]["h"]).status_code == 403
    team_body = {
        "members": [
            {"user_id": P["eng"]["id"], "project_role": "ENGINEER"},
            {"user_id": P["qc"]["id"], "project_role": "QC"},
        ],
        "manager_id": P["pm"]["id"],
    }
    emails_before = {k: _emails_for(db_session, P[k]["email"]) for k in ("eng", "qc", "pm", "client")}
    res = client.post(f"{API}/admin/projects/{pid}/assign-team", json=team_body, headers=P["tl"]["h"])
    assert res.status_code == 200, res.text
    assert res.json()["workflow_state"] == "team_assigned"
    assert {m["user_id"] for m in res.json()["members"]} == {P["eng"]["id"], P["qc"]["id"], P["pm"]["id"]}
    for role in ("eng", "qc", "pm"):
        assert len(_notifs(db_session, P[role]["id"], "team_assigned")) == 1
        assert _emails_for(db_session, P[role]["email"]) == emails_before[role] + (2 if role == "pm" else 1)
    assert len(_notifs(db_session, P["pm"]["id"], "team_assigned_pm")) == 1
    assert _notifs(db_session, P["outsider"]["id"]) == []

    # Matrix: engineer sees assigned project only; outsider engineer does not.
    assert client.get(f"{API}/projects/{pid}", headers=P["eng"]["h"]).status_code == 200
    assert client.get(f"{API}/projects/{pid}", headers=P["outsider"]["h"]).status_code == 404
    assert client.get(f"{API}/projects/{pid}", headers=P["pe"]["h"]).status_code == 200

    # ---- 8. Start build -> all members + client, IN-APP ONLY
    assert client.post(f"{API}/admin/projects/{pid}/start-build", headers=P["eng"]["h"]).status_code == 403
    total_emails_before = db_session.query(EmailLog).count()
    sb = client.post(f"{API}/admin/projects/{pid}/start-build", headers=P["pe"]["h"])
    assert sb.status_code == 200 and sb.json()["workflow_state"] == "in_progress"
    assert sb.json()["project_status"] == "ENGINEERING" and sb.json()["started_at"]
    for role in ("eng", "qc", "pm", "client"):
        assert len(_notifs(db_session, P[role]["id"], "build_started")) == 1
    assert db_session.query(EmailLog).count() == total_emails_before  # in-app only
    assert client.post(f"{API}/admin/projects/{pid}/start-build", headers=P["pe"]["h"]).status_code == 400

    # ---- 9. Later stages with role checks
    ev = lambda role, event: client.post(f"{API}/projects/{pid}/workflow/{event}", headers=P[role]["h"])  # noqa: E731
    assert ev("client", "drawings_ready").status_code == 403
    assert ev("eng", "drawings_ready").status_code == 200           # assigned engineer
    assert ev("eng", "qc_approved").status_code == 403              # engineer is not QC
    assert ev("qc", "qc_rejected").json()["workflow_state"] == "in_progress"
    assert ev("eng", "drawings_ready").status_code == 200
    assert ev("qc", "qc_approved").json()["workflow_state"] == "client_review"
    assert ev("client", "client_revision").json()["workflow_state"] == "in_progress"
    assert ev("eng", "drawings_ready").status_code == 200
    assert ev("qc", "qc_approved").status_code == 200
    assert ev("eng", "client_approved").status_code == 403
    assert ev("client", "client_approved").json()["workflow_state"] == "approved_released"
    assert ev("tl", "release_to_production").json()["project_status"] == "EXECUTION"
    assert ev("tl", "closeout").status_code == 200
    assert ev("tl", "approve").status_code == 400                    # dedicated endpoint only
    assert ev("tl", "nonsense").status_code == 404
    assert ev("admin", "archive").json()["workflow_state"] == "archived"
    assert ev("admin", "archive").status_code == 400
    assert db_session.get(Project, pid).is_archived is True


def test_member_removed_and_notification_inbox(client, db_session, people, submit):
    P = people
    pid = submit(P["client"]["h"]).json()["project"]["id"]
    assert client.post(f"{API}/admin/projects/{pid}/approve", json={}, headers=P["pe"]["h"]).status_code == 200
    team = {"members": [{"user_id": P["eng"]["id"], "project_role": "ENGINEER"}], "manager_id": P["pm"]["id"]}
    assert client.post(f"{API}/admin/projects/{pid}/assign-team", json=team, headers=P["pe"]["h"]).status_code == 200

    # Start build needs an active team; removing everyone blocks it.
    emails_before = db_session.query(EmailLog).count()
    assert client.delete(f"{API}/admin/projects/{pid}/members/{P['eng']['id']}", headers=P["eng"]["h"]).status_code == 403
    rm = client.delete(f"{API}/admin/projects/{pid}/members/{P['eng']['id']}", headers=P["tl"]["h"])
    assert rm.status_code == 200
    assert len(_notifs(db_session, P["eng"]["id"], "member_removed")) == 1
    assert len(_notifs(db_session, P["pm"]["id"], "member_removed_pm")) == 1
    assert db_session.query(EmailLog).count() == emails_before  # in-app only
    assert client.delete(f"{API}/admin/projects/{pid}/members/{P['eng']['id']}", headers=P["tl"]["h"]).status_code == 404
    # Removed engineer loses visibility
    assert client.get(f"{API}/projects/{pid}", headers=P["eng"]["h"]).status_code == 404
    # PM is still on the team, so build can start; remove PM then no one is left.
    assert client.delete(f"{API}/admin/projects/{pid}/members/{P['pm']['id']}", headers=P["tl"]["h"]).status_code == 200
    assert client.post(f"{API}/admin/projects/{pid}/start-build", headers=P["tl"]["h"]).status_code == 400

    # Inbox: own notifications only, unread count, read, read-all.
    h = P["client"]["h"]
    unread0 = client.get(f"{API}/notifications/unread-count", headers=h).json()["unread"]
    assert unread0 >= 1
    items = client.get(f"{API}/notifications", headers=h).json()
    assert items and all(i["is_read"] is False for i in items)
    nid = items[0]["id"]
    assert client.post(f"{API}/notifications/{nid}/read", headers=P["eng"]["h"]).status_code == 404  # not theirs
    assert client.post(f"{API}/notifications/{nid}/read", headers=h).json()["is_read"] is True
    assert client.get(f"{API}/notifications/unread-count", headers=h).json()["unread"] == unread0 - 1
    assert client.get(f"{API}/notifications?unread_only=true", headers=h).status_code == 200
    assert client.post(f"{API}/notifications/read-all", headers=h).status_code == 200
    assert client.get(f"{API}/notifications/unread-count", headers=h).json()["unread"] == 0
    assert client.get(f"{API}/notifications").status_code == 401

    # Assignable users picker is approver-only and never lists clients.
    assert client.get(f"{API}/admin/assignable-users", headers=P["eng"]["h"]).status_code == 403
    users = client.get(f"{API}/admin/assignable-users", headers=P["pe"]["h"]).json()
    assert users and all(u["role"] != "CLIENT" for u in users)
