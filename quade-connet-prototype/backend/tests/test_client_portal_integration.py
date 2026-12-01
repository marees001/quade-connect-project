import os
import tempfile
import uuid

os.environ["TESTING"] = "1"
_tmp_db = os.path.join(tempfile.gettempdir(), f"quade_test_client_portal_{uuid.uuid4().hex[:8]}.db")
os.environ["DATABASE_URL"] = f"sqlite:///{_tmp_db}"

from fastapi.testclient import TestClient

from app.core.database import Base, SessionLocal, engine
from app.core.security import create_access_token, get_password_hash
from app.main import app
from app.models.user import User, UserRole

Base.metadata.create_all(bind=engine)
client = TestClient(app)


def _create_user_and_token(role: UserRole, prefix: str):
    db = SessionLocal()
    try:
        u = User(
            name=f"{prefix} User",
            email=f"{prefix}_{uuid.uuid4().hex[:6]}@quade.test",
            phone=f"+1555{uuid.uuid4().hex[:7]}",
            password_hash=get_password_hash("TestPass123!"),
            role=role,
            is_verified=True,
            is_active=True,
        )
        db.add(u)
        db.commit()
        db.refresh(u)
        token = create_access_token(data={"sub": u.id, "role": u.role.value})
        return u.id, {"Authorization": f"Bearer {token}"}
    finally:
        db.close()


def test_client_portal_full_workflow():
    _, client_headers = _create_user_and_token(UserRole.CLIENT, "client")
    _, admin_headers = _create_user_and_token(UserRole.ADMIN, "admin")

    # 1. Create Client Profile (auto-creates Customer + Project + seeds Rooms/Blocks/RFIs)
    res = client.post(
        "/api/v1/client-portal/clients",
        headers=client_headers,
        json={
            "client_name": "Sophia Vance",
            "company_name": "Vance Architectural Group",
            "email": "sophia@vancearch.com",
            "phone": "+1 512 555 0199",
            "website": "https://vancearch.com",
            "project_name": "Vance HQ Executive Millwork",
            "project_description": "Boardroom paneling and curved reception desk",
            "start_date": "2026-11-26",
            "expected_deadline": "2027-02-15",
        },
    )
    assert res.status_code == 201, res.text
    body = res.json()
    assert body["success"] is True
    project_id = body["project_id"]
    client_id = body["client"]["id"]

    # 2. List & Update Client Profile
    list_res = client.get("/api/v1/client-portal/clients", headers=client_headers)
    assert list_res.status_code == 200
    assert any(c["id"] == client_id for c in list_res.json()["clients"])

    upd_res = client.put(
        f"/api/v1/client-portal/clients/{client_id}",
        headers=client_headers,
        json={"company_name": "Vance Architectural Studios"},
    )
    assert upd_res.status_code == 200
    assert upd_res.json()["client"]["company_name"] == "Vance Architectural Studios"

    # 3. Dashboard, Rooms, Blocks, RFIs, Documents & Approval
    dash = client.get(f"/api/v1/client-portal/projects/{project_id}/dashboard", headers=client_headers)
    assert dash.status_code == 200, dash.text
    assert dash.json()["kpis"]["total_rooms"] == 5

    rooms = client.get(f"/api/v1/client-portal/projects/{project_id}/rooms", headers=client_headers)
    assert rooms.status_code == 200
    assert rooms.json()["total"] == 5

    blocks = client.get(f"/api/v1/client-portal/projects/{project_id}/blocks", headers=client_headers)
    assert blocks.status_code == 200
    assert blocks.json()["total"] == 5

    rfis = client.get(f"/api/v1/client-portal/projects/{project_id}/rfis", headers=client_headers)
    assert rfis.status_code == 200
    assert rfis.json()["total"] == 4

    appr = client.post(
        f"/api/v1/client-portal/projects/{project_id}/approve",
        headers=client_headers,
        json={
            "document_name": "101.00 - Master Architectural Plan.pdf",
            "action": "approved",
            "comment": "Looks great, approved for fabrication.",
        },
    )
    assert appr.status_code == 200
    assert appr.json()["success"] is True

    docs = client.get(f"/api/v1/client-portal/projects/{project_id}/documents", headers=client_headers)
    assert docs.status_code == 200
    assert len(docs.json()["approval_history"]) == 1

    # 4. Workflow Extension: Submit New Project (multipart) + Admin Publish + Published View
    sub_res = client.post(
        "/api/v1/workflow-ext/client/submit-project",
        headers=client_headers,
        data={
            "name": "Lobby Millwork Expansion",
            "description": "Custom walnut louver wall",
            "project_type": "Architectural Millwork",
            "site_location": "Austin, TX",
            "requirements": "FSC walnut veneer",
        },
        files=[("files", ("plan_rev1.pdf", b"%PDF-1.4 dummy content", "application/pdf"))],
    )
    assert sub_res.status_code == 200, sub_res.text
    sub_proj_id = sub_res.json()["id"]
    assert len(sub_res.json()["documents"]) == 1

    est_res = client.put(
        f"/api/v1/workflow-ext/projects/{sub_proj_id}/estimation",
        headers=admin_headers,
        json={"material_cost": 12000, "labour_cost": 8000, "estimated_duration_days": 25},
    )
    assert est_res.status_code == 200

    pub_res = client.post(
        f"/api/v1/workflow-ext/admin/projects/{sub_proj_id}/publish",
        headers=admin_headers,
        json={"sections": ["all"], "notes": "Approved for client visibility"},
    )
    assert pub_res.status_code == 200

    view_res = client.get(f"/api/v1/workflow-ext/client/projects/{sub_proj_id}", headers=client_headers)
    assert view_res.status_code == 200, view_res.text
    assert view_res.json()["estimation"]["total_estimated_cost"] == 20000

    # 5. Knowledge Base & Support Ticket
    kb_res = client.get("/api/v1/knowledge-base/articles", headers=client_headers)
    assert kb_res.status_code == 200
    assert kb_res.json()["total"] >= 4

    ask_res = client.post(
        "/api/v1/knowledge-base/assistant/ask",
        headers=client_headers,
        json={"query": "How do I approve shop drawings?"},
    )
    assert ask_res.status_code == 200
    assert ask_res.json()["found"] is True

    sup_res = client.post(
        "/api/v1/knowledge-base/support",
        headers=client_headers,
        json={
            "project_id": project_id,
            "project_name": "Vance HQ Executive Millwork",
            "topic": "Drawing Question",
            "subject": "Clarify elevation finish",
            "description": "Please confirm satin vs matte finish on EL-02.",
        },
    )
    assert sup_res.status_code == 200
    assert sup_res.json()["success"] is True

    # 6. Delete Client Profile
    del_res = client.delete(f"/api/v1/client-portal/clients/{client_id}", headers=client_headers)
    assert del_res.status_code == 200
