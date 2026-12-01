import uuid
from fastapi.testclient import TestClient

from app.main import app
from app.core.security import create_access_token
from app.core.database import SessionLocal
from app.models.user import User, UserRole
from app.models.project import Customer, Project
from app.models.operations import WorkOrder, WorkOrderBreakdown, WorkOrderDocument


client = TestClient(app)


def _seed_entities():
    db = SessionLocal()
    try:
        suffix = uuid.uuid4().hex[:6]
        admin = User(
            id=str(uuid.uuid4()),
            email=f"prod_admin_{suffix}@quade.io",
            name="Prod Admin",
            phone=f"+1555100{suffix}",
            password_hash="x",
            role=UserRole.ADMIN,
            is_active=True,
        )
        engineer = User(
            id=str(uuid.uuid4()),
            email=f"prod_eng_{suffix}@quade.io",
            name="Prod Engineer",
            phone=f"+1555200{suffix}",
            password_hash="x",
            role=UserRole.ENGINEER,
            is_active=True,
        )
        other_client = User(
            id=str(uuid.uuid4()),
            email=f"other_client_{suffix}@external.com",
            name="External Client",
            phone=f"+1555300{suffix}",
            password_hash="x",
            role=UserRole.CLIENT,
            is_active=True,
        )
        cust = Customer(
            id=str(uuid.uuid4()),
            name=f"Acme Millwork {suffix}",
            customer_code=f"ACME-{suffix}",
        )
        proj = Project(
            id=str(uuid.uuid4()),
            project_number=f"PRJ-{suffix}",
            name=f"Hotel Lobby {suffix}",
            customer_id=cust.id,
            status="ENGINEERING",
        )
        wo = WorkOrder(
            id=str(uuid.uuid4()),
            project_id=proj.id,
            wo_number=f"WO-{suffix}",
            code=f"WO-{suffix}",
            title="Reception Desk",
            room_name="Reception Desk",
            scope="3D & 2D",
            status="In Progress",
            eng_status="In Progress",
            qc_status="Pending",
            assigned_engineer_id=engineer.id,
            estimated_hours=10.0,
            actual_hours=4.0,
        )
        bd1 = WorkOrderBreakdown(
            id=str(uuid.uuid4()),
            work_order_id=wo.id,
            category="engineering",
            task_name="3D Modeling",
            estimated_hours=5.0,
            actual_hours=2.0,
            status="Done",
            assigned_engineer_id=engineer.id,
        )
        bd2 = WorkOrderBreakdown(
            id=str(uuid.uuid4()),
            work_order_id=wo.id,
            category="engineering",
            task_name="2D Shop Drawings",
            estimated_hours=5.0,
            actual_hours=2.0,
            status="In Progress",
            assigned_engineer_id=engineer.id,
        )
        dwg = WorkOrderDocument(
            id=str(uuid.uuid4()),
            work_order_id=wo.id,
            file_name="WO-Reception-REV0.pdf",
            file_size=12345,
            mime_type="application/pdf",
            s3_key=f"test/{suffix}/WO-Reception-REV0.pdf",
            uploaded_by=engineer.id,
        )
        db.add_all([admin, engineer, other_client, cust, proj, wo, bd1, bd2, dwg])
        db.commit()
        return {
            "admin_token": create_access_token(data={"sub": admin.id, "role": "admin"}),
            "eng_token": create_access_token(data={"sub": engineer.id, "role": "engineer"}),
            "client_token": create_access_token(data={"sub": other_client.id, "role": "client"}),
            "project_id": proj.id,
            "work_order_id": wo.id,
        }
    finally:
        db.close()


def test_project_folders_s3_prefix_and_rbac():
    ctx = _seed_entities()
    admin_hdr = {"Authorization": f"Bearer {ctx['admin_token']}"}
    client_hdr = {"Authorization": f"Bearer {ctx['client_token']}"}

    # Create folder
    res = client.post(
        f"/api/v1/projects/{ctx['project_id']}/folders",
        headers=admin_hdr,
        json={"name": "Shop Drawings"},
    )
    assert res.status_code == 201, res.text
    folder = res.json()
    assert folder["name"] == "Shop Drawings"
    assert folder["s3_prefix"].endswith("/Shop_Drawings/")

    # Presigned upload URL
    up = client.post(
        f"/api/v1/projects/{ctx['project_id']}/folders/{folder['id']}/upload-url",
        headers=admin_hdr,
        json={"file_name": "A-101.pdf", "content_type": "application/pdf"},
    )
    assert up.status_code == 200, up.text
    up_data = up.json()
    assert up_data["s3_key"].startswith(folder["s3_prefix"])
    assert "A-101.pdf" in up_data["s3_key"]

    # External client cannot list or create folders on another project
    blocked = client.get(f"/api/v1/projects/{ctx['project_id']}/folders", headers=client_hdr)
    assert blocked.status_code == 403


def test_internal_qc_7_item_checklist_and_submit_to_qc():
    ctx = _seed_entities()
    eng_hdr = {"Authorization": f"Bearer {ctx['eng_token']}"}

    # Initial GET auto-seeds 7 items
    res = client.get(f"/api/v1/work-orders/{ctx['work_order_id']}/internal-qc", headers=eng_hdr)
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["total_items"] == 7
    assert data["is_ready_for_qc_submission"] is False

    # Fail without comment must return 400
    bad_save = client.post(
        f"/api/v1/work-orders/{ctx['work_order_id']}/internal-qc",
        headers=eng_hdr,
        json={"items": [{"item_key": "dimensions", "status": "Fail", "comment": ""}]},
    )
    assert bad_save.status_code == 400

    # Submitting to QC before all 7 pass must be blocked (400)
    early_submit = client.post(
        f"/api/v1/work-orders/{ctx['work_order_id']}/submit-to-qc",
        headers=eng_hdr,
    )
    assert early_submit.status_code == 400

    # Mark all 7 items Pass
    all_pass_payload = {
        "items": [{"item_key": item["item_key"], "status": "Pass", "comment": "Verified"} for item in data["items"]]
    }
    saved = client.post(
        f"/api/v1/work-orders/{ctx['work_order_id']}/internal-qc",
        headers=eng_hdr,
        json=all_pass_payload,
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["is_ready_for_qc_submission"] is True

    # Submit to QC succeeds now
    submitted = client.post(
        f"/api/v1/work-orders/{ctx['work_order_id']}/submit-to-qc",
        headers=eng_hdr,
    )
    assert submitted.status_code == 200, submitted.text
    assert submitted.json()["work_order"]["qc_status"] == "Pending"


def test_real_ai_chat_and_analyze_drawing():
    ctx = _seed_entities()
    eng_hdr = {"Authorization": f"Bearer {ctx['eng_token']}"}

    chat = client.post(
        "/api/v1/ai/chat",
        headers=eng_hdr,
        json={"question": "What are standard AWI millwork reveal tolerances?", "work_order_id": ctx["work_order_id"]},
    )
    assert chat.status_code == 200, chat.text
    chat_data = chat.json()
    assert "answer" in chat_data
    assert "inference_provider" in chat_data
    assert "model" in chat_data

    vision = client.post(
        "/api/v1/ai/analyze-drawing",
        headers=eng_hdr,
        json={"work_order_id": ctx["work_order_id"], "use_advanced_72b": False},
    )
    assert vision.status_code == 200, vision.text
    vdata = vision.json()
    assert vdata["verification_status"] == "Needs Human Verification"
    assert len(vdata["qc_101_precheck"]) > 0
    for item in vdata["qc_101_precheck"]:
        assert item["verification_status"] == "Needs Human Verification"


def test_real_project_analytics():
    ctx = _seed_entities()
    admin_hdr = {"Authorization": f"Bearer {ctx['admin_token']}"}

    res = client.get(f"/api/v1/projects/{ctx['project_id']}/analytics", headers=admin_hdr)
    assert res.status_code == 200, res.text
    data = res.json()
    # 1 of 2 WBS tasks is Done => 50.0%
    assert data["total_wbs_tasks"] == 2
    assert data["completed_wbs_tasks"] == 1
    assert data["completion_percent"] == 50.0
    assert len(data["engineer_workload"]) == 1
    assert data["engineer_workload"][0]["estimated_hours"] == 10.0
    assert data["engineer_workload"][0]["actual_hours"] == 4.0
