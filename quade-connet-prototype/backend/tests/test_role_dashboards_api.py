"""Tests for Role-Specific Dashboards & Manual Work Order Creation + In_Progress Team Assignment."""
import io
import uuid

import httpx

from app.core.security import create_access_token, get_password_hash as hash_password
from app.models.notification import Notification
from app.models.project import Customer, Project, ProjectMember, ProjectRole, ProjectStatus
from app.models.user import User, UserRole


def _auth(user: User) -> dict[str, str]:
    token = create_access_token(
        data={"sub": user.id, "role": user.role.value, "email": user.email}
    )
    return {"Authorization": f"Bearer {token}"}


def _seed_role_dashboard_users(db_session):
    tag = uuid.uuid4().hex[:6].upper()
    pe = User(
        name="PE Lead",
        email=f"pe.{tag}@quade.test",
        phone=f"5554{tag}",
        role=UserRole.PRODUCT_ENGINEER,
        password_hash=hash_password("Pass123!"),
        organization_id="quade-org",
        is_verified=True,
        is_active=True,
    )
    pm = User(
        name="PM Alex",
        email=f"pm.{tag}@quade.test",
        phone=f"5555{tag}",
        role=UserRole.PROJECT_MANAGER,
        password_hash=hash_password("Pass123!"),
        organization_id="quade-org",
        is_verified=True,
        is_active=True,
    )
    eng = User(
        name="David Chen",
        email=f"eng.{tag}@quade.test",
        phone=f"5556{tag}",
        role=UserRole.ENGINEER,
        password_hash=hash_password("Pass123!"),
        organization_id="quade-org",
        is_verified=True,
        is_active=True,
    )
    qc = User(
        name="QC Maya",
        email=f"qc.{tag}@quade.test",
        phone=f"5557{tag}",
        role=UserRole.QC_REVIEWER,
        password_hash=hash_password("Pass123!"),
        organization_id="quade-org",
        is_verified=True,
        is_active=True,
    )
    db_session.add_all([pe, pm, eng, qc])
    db_session.flush()

    cust = Customer(
        name="Role Dashboard Customer",
        customer_code=f"CUST-RD-{tag}",
    )
    db_session.add(cust)
    db_session.flush()

    proj = Project(
        project_number=f"QC-RD-{tag}",
        customer_id=cust.id,
        name="Role Dashboard Millwork Project",
        status=ProjectStatus.ENGINEERING,
        review_status="approved",
        workflow_state="in_progress",
        organization_id="quade-org",
        manager_id=pm.id,
    )
    db_session.add(proj)
    db_session.flush()

    db_session.add_all(
        [
            ProjectMember(project_id=proj.id, user_id=pm.id, project_role=ProjectRole.MANAGER, is_active=True),
            ProjectMember(project_id=proj.id, user_id=eng.id, project_role=ProjectRole.ENGINEER, is_active=True),
            ProjectMember(project_id=proj.id, user_id=qc.id, project_role=ProjectRole.QC, is_active=True),
        ]
    )
    db_session.commit()
    return proj, pe, pm, eng, qc


def test_assign_members_allows_in_progress_and_preserves_state(client, db_session):
    proj, pe, pm, eng, qc = _seed_role_dashboard_users(db_session)
    assert proj.workflow_state == "in_progress"

    res = client.post(
        f"/api/v1/admin/projects/{proj.id}/assign-members",
        json={
            "pm_id": pm.id,
            "engineer_ids": [eng.id],
            "qc_ids": [qc.id],
            "field_ids": [],
        },
        headers=_auth(pe),
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["workflow_state"] == "in_progress"
    assert body["project_status"] == "In_Progress"


def test_manual_work_order_creation_engineer_kanban_timer_and_qc_flow(client, db_session, monkeypatch):
    proj, pe, pm, eng, qc = _seed_role_dashboard_users(db_session)

    # 1. Product Engineer creates a Work Order manually (3 elevations * 4h New Drawing = 12h suggested)
    wo_res = client.post(
        f"/api/v1/projects/{proj.id}/work-orders/manual",
        json={
            "room_name": "Main Lobby Reception",
            "elevation_count": 3,
            "level": "L1",
            "work_type": "New Drawing",
            "product_type": "Reception Desk",
            "engineer_id": eng.id,
            "qc_id": qc.id,
            "estimated_engineer_hours": 12.0,
        },
        headers=_auth(pe),
    )
    assert wo_res.status_code == 201, wo_res.text
    wo = wo_res.json()
    wo_id = wo["id"]
    assert wo["status"] == "Assigned"
    assert wo["room_name"] == "Main Lobby Reception"
    assert wo["estimated_engineer_hours"] == 12.0
    assert wo["estimated_qc_hours"] == 3.0

    # 2. Engineer sees the work order in 'To Do' on GET /api/v1/engineer/my-work-orders
    eng_board = client.get("/api/v1/engineer/my-work-orders", headers=_auth(eng))
    assert eng_board.status_code == 200
    board_data = eng_board.json()
    assert any(item["id"] == wo_id for item in board_data["To Do"])

    # 3. Engineer starts & stops the floating timer -> logs actual_hours & moves to In Progress
    start_res = client.post(
        "/api/v1/engineer/timer/start",
        json={"work_order_id": wo_id},
        headers=_auth(eng),
    )
    assert start_res.status_code == 200
    assert start_res.json()["active"]["is_running"] is True

    active_res = client.get("/api/v1/engineer/timer/active", headers=_auth(eng))
    assert active_res.status_code == 200
    assert active_res.json()["active"]["work_order_id"] == wo_id

    stop_res = client.post("/api/v1/engineer/timer/stop", json={}, headers=_auth(eng))
    assert stop_res.status_code == 200
    assert stop_res.json()["work_order_actual_hours"] >= 0.01

    # 4. Engineer uploads a PDF drawing -> links drawing & transitions to 'Ready for QC'
    pdf_bytes = b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\nendobj\n%%EOF"
    up_res = client.post(
        f"/api/v1/engineer/work-orders/{wo_id}/upload-drawing",
        files={"file": ("reception_desk_rev1.pdf", io.BytesIO(pdf_bytes), "application/pdf")},
        headers=_auth(eng),
    )
    assert up_res.status_code == 200, up_res.text
    uploaded_wo = up_res.json()
    assert uploaded_wo["status"] == "Ready for QC"
    assert uploaded_wo["drawing_file_name"] == "reception_desk_rev1.pdf"
    assert uploaded_wo["s3_key"].startswith(f"projects/{proj.project_number}_")
    assert f"/drafting/{wo_id}/reception_desk_rev1.pdf" in uploaded_wo["s3_key"]

    # 4b. Verify GET /api/v1/engineer/work-orders/{id}/drawings returns work_order_documents with presigned view URL
    dwg_list_res = client.get(
        f"/api/v1/engineer/work-orders/{wo_id}/drawings",
        headers=_auth(eng),
    )
    assert dwg_list_res.status_code == 200, dwg_list_res.text
    dwg_list = dwg_list_res.json()
    assert len(dwg_list) == 1
    assert dwg_list[0]["file_name"] == "reception_desk_rev1.pdf"
    assert f"/drafting/{wo_id}/reception_desk_rev1.pdf" in dwg_list[0]["s3_key"]
    assert dwg_list[0]["presigned_url"]

    # 5. QC sees the work order in GET /api/v1/qc/pending-reviews
    qc_list = client.get("/api/v1/qc/pending-reviews", headers=_auth(qc))
    assert qc_list.status_code == 200
    assert any(w["id"] == wo_id for w in qc_list.json())

    # 6. QC rejects with notes -> status becomes 'Rejected', eng_status becomes 'In Progress' & Engineer is notified
    rej_res = client.post(
        f"/api/v1/qc/work-orders/{wo_id}/reject",
        json={"reason": "Add LED channel dimension on elevation B.", "sheet_id": "A-101"},
        headers=_auth(qc),
    )
    assert rej_res.status_code == 200
    assert rej_res.json()["status"] == "Rejected"
    assert rej_res.json()["qc_status"] == "Rejected"
    assert rej_res.json()["eng_status"] == "In Progress"
    assert rej_res.json()["qc_notes"] == "Add LED channel dimension on elevation B."

    notif = (
        db_session.query(Notification)
        .filter(Notification.user_id == eng.id, Notification.type == "QC_REJECTED")
        .first()
    )
    assert notif is not None
    assert notif.action_url == f"/projects/{proj.id}/work-orders/{wo_id}?tab=engineering"

    # 7. Engineer moves back to Ready for QC and QC approves -> qc_status='Approved' and status='Completed'
    client.patch(
        f"/api/v1/engineer/work-orders/{wo_id}/status",
        json={"status": "Ready for QC"},
        headers=_auth(eng),
    )
    app_res = client.post(
        f"/api/v1/qc/work-orders/{wo_id}/approve",
        json={"notes": "Dimensions verified. Approved for release."},
        headers=_auth(qc),
    )
    assert app_res.status_code == 200
    assert app_res.json()["qc_status"] == "Approved"
    assert app_res.json()["status"] == "Completed"

    # 8. QC 101 Checklist: GET /api/v1/qc/checklist & POST /api/v1/qc/work-orders/{id}/submit-review
    cl_res = client.get(f"/api/v1/qc/checklist?work_order_id={wo_id}", headers=_auth(qc))
    assert cl_res.status_code == 200, cl_res.text
    cl_data = cl_res.json()
    assert cl_data["total_categories"] == 12
    assert cl_data["total_items"] >= 35
    first_item_id = cl_data["categories"][0]["items"][0]["id"]
    second_item_id = cl_data["categories"][1]["items"][0]["id"]

    # Rejecting with 0 failed items is blocked (400)
    bad_rej = client.post(
        f"/api/v1/qc/work-orders/{wo_id}/submit-review",
        json={
            "responses": [{"checklist_item_id": first_item_id, "status": "Pass"}],
            "overall_status": "Rejected",
            "general_notes": "No fails",
        },
        headers=_auth(qc),
    )
    assert bad_rej.status_code == 400

    # Rejecting with >= 1 failed item succeeds, updates WO to Rejected / Eng In Progress, and saves responses
    ok_rej = client.post(
        f"/api/v1/qc/work-orders/{wo_id}/submit-review",
        json={
            "responses": [
                {"checklist_item_id": first_item_id, "status": "Pass"},
                {
                    "checklist_item_id": second_item_id,
                    "status": "Fail",
                    "notes": "Missing overall length dimension on elevation.",
                },
            ],
            "overall_status": "Rejected",
            "general_notes": "Fix dimensions per 101 checklist.",
        },
        headers=_auth(qc),
    )
    assert ok_rej.status_code == 200, ok_rej.text
    assert ok_rej.json()["failed_count"] == 1
    assert ok_rej.json()["work_order"]["qc_status"] == "Rejected"
    assert ok_rej.json()["work_order"]["eng_status"] == "In Progress"

    # Approving with 0 failed items succeeds and sets status = Completed
    ok_app = client.post(
        f"/api/v1/qc/work-orders/{wo_id}/submit-review",
        json={
            "responses": [
                {"checklist_item_id": first_item_id, "status": "Pass"},
                {"checklist_item_id": second_item_id, "status": "Pass"},
            ],
            "overall_status": "Approved",
            "general_notes": "All 101 checklist items verified.",
        },
        headers=_auth(qc),
    )
    assert ok_app.status_code == 200, ok_app.text
    assert ok_app.json()["work_order"]["qc_status"] == "Approved"
    assert ok_app.json()["work_order"]["status"] == "Completed"

    # 9. Employee Experience Module: /api/v1/employee/dashboard, /my-day, /questions, /questions/{id}/reply
    emp_dash = client.get("/api/v1/employee/dashboard", headers=_auth(eng))
    assert emp_dash.status_code == 200, emp_dash.text
    assert "kpi" in emp_dash.json()
    assert "rejected_tasks" in emp_dash.json()

    my_day = client.get("/api/v1/employee/my-day", headers=_auth(eng))
    assert my_day.status_code == 200, my_day.text
    assert isinstance(my_day.json(), list)
    assert len(my_day.json()) >= 1

    q_create = client.post(
        "/api/v1/employee/questions",
        json={
            "title": "Clarify brass inlay thickness on Reception Desk",
            "description": "Sheet A-101 shows 3mm while spec says 5mm.",
            "project_id": proj.id,
            "work_order_id": wo_id,
            "is_blocking": True,
        },
        headers=_auth(eng),
    )
    assert q_create.status_code == 201, q_create.text
    q_id = q_create.json()["id"]
    assert q_create.json()["status"] == "Open"
    assert q_create.json()["is_blocking"] is True

    q_reply = client.post(
        f"/api/v1/employee/questions/{q_id}/reply",
        json={"message": "Use 5mm solid brass inlay per RFI-019."},
        headers=_auth(pm),
    )
    assert q_reply.status_code == 200, q_reply.text
    assert q_reply.json()["status"] == "In Progress"
    assert len(q_reply.json()["messages"]) == 1

    q_list = client.get("/api/v1/employee/questions", headers=_auth(eng))
    assert q_list.status_code == 200
    assert any(item["id"] == q_id for item in q_list.json())

    # 10. Ask QUADE AI, Learning Center & QC Training Loop
    class _FakeLLMResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {
                "choices": [
                    {
                        "message": {
                            "content": "Per AWI standards, provide 19mm wall scribe fillers and verify V.I.F. tolerances prior to shop release."
                        }
                    }
                ]
            }

    async def _fake_llm_post(self, url, headers=None, json=None, **kwargs):
        return _FakeLLMResponse()

    monkeypatch.setenv("VLLM_BASE_URL", "http://mock-vllm:8001/v1/chat/completions")
    monkeypatch.setenv("VLLM_MODEL", "meta-llama/Llama-3.3-70B-Instruct")
    monkeypatch.setenv("LLM_API_KEY", "test-key")
    monkeypatch.setattr(httpx.AsyncClient, "post", _fake_llm_post)

    ai_res = client.post(
        "/api/v1/employee/ask-ai",
        json={
            "question": "What are the AWI scribe and dimension tolerances?",
            "project_id": proj.id,
            "work_order_id": wo_id,
        },
        headers=_auth(eng),
    )
    assert ai_res.status_code == 200, ai_res.text
    assert "V.I.F." in ai_res.json()["answer"] or "scribe" in ai_res.json()["answer"].lower()
    assert ai_res.json()["context_work_order_code"] is not None

    courses_res = client.get("/api/v1/employee/learning/courses", headers=_auth(eng))
    assert courses_res.status_code == 200, courses_res.text
    courses_list = courses_res.json()
    assert len(courses_list) >= 6
    first_course_id = courses_list[0]["id"]

    # QC rejects Work Order and assigns a training module to the Engineer
    rej_with_training = client.post(
        f"/api/v1/qc/work-orders/{wo_id}/reject",
        json={
            "reason": "Missing wall scribe filler dimension on elevation.",
            "sheet_id": "A-101",
            "training_course_id": first_course_id,
        },
        headers=_auth(qc),
    )
    assert rej_with_training.status_code == 200, rej_with_training.text

    # Engineer dashboard now shows the rejected task linked to the assigned training module
    dash_after_rej = client.get("/api/v1/employee/dashboard", headers=_auth(eng)).json()
    assert len(dash_after_rej["rejected_tasks"]) >= 1
    linked_rej = next(r for r in dash_after_rej["rejected_tasks"] if r["work_order_id"] == wo_id)
    assert linked_rej["training_course_id"] == first_course_id
    assert linked_rej["training_course_title"] == courses_list[0]["title"]

    # Engineer watches 50% and then 100% of the assigned training module
    prog_50 = client.post(
        f"/api/v1/employee/learning/courses/{first_course_id}/progress",
        json={"progress": 50},
        headers=_auth(eng),
    )
    assert prog_50.status_code == 200
    assert prog_50.json()["progress"] == 50
    assert prog_50.json()["status"] == "In Progress"

    prog_100 = client.post(
        f"/api/v1/employee/learning/courses/{first_course_id}/progress",
        json={"progress": 100},
        headers=_auth(eng),
    )
    assert prog_100.status_code == 200
    assert prog_100.json()["progress"] == 100
    assert prog_100.json()["status"] == "Completed"

    # 11. Multi-Model AI Architecture Platform (Gateway, BAAI/bge-m3 RAG, Llama-3.3-70B, Qwen2.5-VL, Qwen2.5-Coder)
    models_res = client.get("/api/v1/ai/models", headers=_auth(eng))
    assert models_res.status_code == 200
    model_ids = {m["model_id"] for m in models_res.json()["models"]}
    assert {
        "meta-llama/Llama-3.3-70B-Instruct",
        "BAAI/bge-m3",
        "Qwen/Qwen2.5-VL-7B-Instruct",
        "Qwen/Qwen2.5-VL-72B-Instruct",
        "Qwen/Qwen2.5-Coder-32B-Instruct",
    }.issubset(model_ids)
    assert models_res.json()["credentials_exposed_to_frontend"] is False

    # Product Engineer ingests a new approved SOP into BAAI/bge-m3 knowledge base
    ing_res = client.post(
        "/api/v1/ai/knowledge/ingest",
        json={
            "title": "SOP-109: Custom Brass Inlay & LED Channel Routing",
            "source_type": "Approved company SOPs",
            "version": "v1.1",
            "content": "All brass inlay channels on Type IV reception desks require a 5mm CNC rabbet groove and 18mm recessed aluminum LED diffuser profile.",
        },
        headers=_auth(pe),
    )
    assert ing_res.status_code == 201, ing_res.text
    assert ing_res.json()["embedding_model"] == "BAAI/bge-m3"

    # Hybrid BGE-M3 search retrieves the newly indexed SOP
    search_res = client.post(
        "/api/v1/ai/knowledge/search",
        json={"query": "brass inlay CNC rabbet groove LED diffuser", "top_k": 3},
        headers=_auth(eng),
    )
    assert search_res.status_code == 200
    assert any("SOP-109" in r["title"] for r in search_res.json()["results"])

    # Ask QUADE AI returns cited answer + log_id, supports feedback and escalation to EmployeeQuestion
    ask_res = client.post(
        "/api/v1/ai/ask",
        json={
            "question": "What are the Blum hinge and scribe filler requirements?",
            "project_id": proj.id,
            "work_order_id": wo_id,
        },
        headers=_auth(eng),
    )
    assert ask_res.status_code == 200
    ask_json = ask_res.json()
    assert ask_json["model"] == "meta-llama/Llama-3.3-70B-Instruct"
    assert ask_json["embedding_model"] == "BAAI/bge-m3"
    assert len(ask_json["citations"]) >= 1
    log_id = ask_json["log_id"]

    fb_res = client.post(
        f"/api/v1/ai/feedback/{log_id}",
        json={"rating": 1, "comment": "Accurate citation from SOP-101"},
        headers=_auth(eng),
    )
    assert fb_res.status_code == 200

    esc_res = client.post(
        f"/api/v1/ai/escalate/{log_id}",
        json={"is_blocking": True, "additional_notes": "Need PM confirmation on field wall condition."},
        headers=_auth(eng),
    )
    assert esc_res.status_code == 201
    assert esc_res.json()["question_id"]

    # Qwen2.5-VL Drawing Intelligence pre-check & Engineer verification
    vl_res = client.post(
        "/api/v1/ai/drawing-intelligence/analyze",
        json={"work_order_id": wo_id, "use_advanced_72b": False},
        headers=_auth(eng),
    )
    assert vl_res.status_code == 200
    vl_json = vl_res.json()
    assert vl_json["model_id"] == "Qwen/Qwen2.5-VL-7B-Instruct"
    assert vl_json["is_preliminary"] is True
    assert vl_json["engineer_verified"] is False

    ver_res = client.post(
        f"/api/v1/ai/drawing-intelligence/{vl_json['id']}/verify",
        headers=_auth(eng),
    )
    assert ver_res.status_code == 200
    assert ver_res.json()["engineer_verified"] is True

    # Qwen2.5-Coder-32B Internal Developer Assistant: forbidden for regular engineer (403), allowed for PE
    dev_forbidden = client.post(
        "/api/v1/ai/dev-assistant",
        json={"task_type": "alembic_migration", "prompt": "Add index on work_orders"},
        headers=_auth(eng),
    )
    assert dev_forbidden.status_code == 403

    dev_ok = client.post(
        "/api/v1/ai/dev-assistant",
        json={"task_type": "alembic_migration", "prompt": "Add index on work_orders"},
        headers=_auth(pe),
    )
    assert dev_ok.status_code == 200
    assert dev_ok.json()["model"] == "Qwen/Qwen2.5-Coder-32B-Instruct"
    assert dev_ok.json()["requires_human_review"] is True
    assert dev_ok.json()["employee_conversations_accessible"] is False

    # Monitoring Dashboard
    mon_res = client.get("/api/v1/ai/monitoring/dashboard", headers=_auth(pe))
    assert mon_res.status_code == 200
    assert mon_res.json()["metrics"]["total_requests"] >= 3
