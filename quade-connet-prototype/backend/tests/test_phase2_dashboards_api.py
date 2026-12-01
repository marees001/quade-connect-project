"""Phase 2 tests: Real SQLAlchemy dashboard metrics, tenant scoping & RBAC enforcement."""
import uuid
from datetime import datetime, timezone

from app.core.audit import log_audit_event
from app.models.operations import TimeLog, WorkOrder, WorkOrderBreakdown
from app.models.project import Customer, Project, ProjectStatus
from app.models.user import User, UserRole


def test_phase2_role_dashboards_metrics_rbac_and_tenant_isolation(client, db_session, make_user_headers):
    tag = uuid.uuid4().hex[:8]
    org_a = f"org-p2-a-{tag}"
    org_b = f"org-p2-b-{tag}"
    today = datetime.now(timezone.utc).date()

    adm_id, _ = make_user_headers(f"adm.{tag}@quade.test", UserRole.ADMIN)
    pe_id, _ = make_user_headers(f"pe.{tag}@quade.test", UserRole.PRODUCT_ENGINEER)
    eng_id, _ = make_user_headers(f"eng.{tag}@quade.test", UserRole.ENGINEER)
    qc_id, _ = make_user_headers(f"qc.{tag}@quade.test", UserRole.QC_REVIEWER)
    other_adm_id, _ = make_user_headers(f"other.{tag}@quade.test", UserRole.ADMIN)

    for uid in (adm_id, pe_id, eng_id, qc_id):
        db_session.get(User, uid).organization_id = org_a
    db_session.get(User, other_adm_id).organization_id = org_b
    db_session.commit()

    def _login_headers(email: str) -> dict:
        r = client.post("/api/v1/auth/login", json={"identifier": email, "password": "SecretPass123!"})
        assert r.status_code == 200, r.text
        return {"Authorization": f"Bearer {r.json()['access_token']}"}

    adm_h = _login_headers(f"adm.{tag}@quade.test")
    pe_h = _login_headers(f"pe.{tag}@quade.test")
    eng_h = _login_headers(f"eng.{tag}@quade.test")
    qc_h = _login_headers(f"qc.{tag}@quade.test")

    cust = Customer(name=f"P2 Cust {tag}", customer_code=f"P2-{tag}")
    db_session.add(cust)
    db_session.flush()

    proj_a = Project(
        project_number=f"P2A-{tag}",
        customer_id=cust.id,
        name="Tenant A Lobby",
        status=ProjectStatus.ENGINEERING,
        organization_id=org_a,
    )
    proj_b = Project(
        project_number=f"P2B-{tag}",
        customer_id=cust.id,
        name="Tenant B Secret",
        status=ProjectStatus.EXECUTION,
        organization_id=org_b,
    )
    db_session.add_all([proj_a, proj_b])
    db_session.flush()

    wo_in_prog = WorkOrder(
        project_id=proj_a.id,
        organization_id=org_a,
        wo_number=f"WO-IP-{tag}",
        code="A-101",
        title="Lobby Reception Desk",
        scope="Reception",
        room_name="Lobby",
        status="In Progress",
        qc_status="Rejected",
        qc_notes="Check scribe filler width",
        engineer_id=eng_id,
        estimated_engineer_hours=10.0,
    )
    wo_qc_ready = WorkOrder(
        project_id=proj_a.id,
        organization_id=org_a,
        wo_number=f"WO-QC-{tag}",
        code="B-202",
        title="Executive Wall Paneling",
        scope="Wall Paneling",
        room_name="Boardroom",
        status="Ready for QC",
        engineer_id=eng_id,
        estimated_engineer_hours=6.0,
    )
    wo_unassigned_draft = WorkOrder(
        project_id=proj_a.id,
        organization_id=org_a,
        wo_number=f"WO-DR-{tag}",
        code="C-303",
        title="Kitchen Pantry",
        scope="Pantry",
        room_name="Pantry",
        status="Draft",
    )
    wo_tenant_b = WorkOrder(
        project_id=proj_b.id,
        organization_id=org_b,
        wo_number=f"WO-TB-{tag}",
        code="Z-999",
        title="Hidden Tenant B WO",
        scope="Hidden",
        status="In Progress",
    )
    db_session.add_all([wo_in_prog, wo_qc_ready, wo_unassigned_draft, wo_tenant_b])
    db_session.flush()

    wbs = WorkOrderBreakdown(
        work_order_id=wo_in_prog.id,
        task_name="Draw Elevation A-101",
        assigned_engineer_id=eng_id,
        planned_date=today,
        estimated_hours=4.0,
        status="In Progress",
    )
    tl_a = TimeLog(
        project_id=proj_a.id,
        organization_id=org_a,
        work_order_id=wo_in_prog.id,
        user_id=eng_id,
        hours=3.5,
        work_date=today,
    )
    tl_b = TimeLog(
        project_id=proj_b.id,
        organization_id=org_b,
        work_order_id=wo_tenant_b.id,
        user_id=other_adm_id,
        hours=99.0,
        work_date=today,
    )
    db_session.add_all([wbs, tl_a, tl_b])

    qc_user = db_session.get(User, qc_id)
    log_audit_event(
        db_session,
        qc_user,
        action="qc.work_order_rejected",
        entity_type="work_order",
        entity_id=wo_in_prog.id,
        project_id=proj_a.id,
        detail={"wo_number": "A-101", "reason": "Check scribe filler width"},
    )
    db_session.commit()

    # 1. RBAC: Engineer blocked from Admin and PE dashboards
    assert client.get("/api/v1/dashboard/admin", headers=eng_h).status_code == 403
    assert client.get("/api/v1/dashboard/product-engineer", headers=eng_h).status_code == 403

    # 2. Admin Dashboard (tenant isolated: ignores Tenant B's proj_b, wo_tenant_b, and 99h tl_b)
    adm_res = client.get("/api/v1/dashboard/admin", headers=adm_h)
    assert adm_res.status_code == 200, adm_res.text
    adm_data = adm_res.json()
    assert adm_data["total_projects"] == 1
    assert adm_data["active_work_orders"] == 1
    assert adm_data["pending_qc"] == 1
    assert adm_data["total_hours"] == 3.5
    assert len(adm_data["weekly_hours"]) == 7
    assert [p["id"] for p in adm_data["recent_projects"]] == [proj_a.id]

    # 3. Product Engineer Dashboard
    pe_res = client.get("/api/v1/dashboard/product-engineer", headers=pe_h)
    assert pe_res.status_code == 200, pe_res.text
    pe_data = pe_res.json()
    assert pe_data["unassigned_work_orders"] == 1
    assert pe_data["pending_estimations"] == 1
    assert pe_data["rejected_by_qc"] == 1
    assert pe_data["engineer_workload"][0]["assigned_hours"] == 16.0
    assert pe_data["unassigned_list"][0]["id"] == wo_unassigned_draft.id

    # 4. Engineer Dashboard
    eng_res = client.get("/api/v1/dashboard/engineer", headers=eng_h)
    assert eng_res.status_code == 200, eng_res.text
    eng_data = eng_res.json()
    assert eng_data["my_tasks_today"] == 1
    assert eng_data["my_hours_logged"] == 3.5
    assert [w["id"] for w in eng_data["action_required"]] == [wo_in_prog.id]
    assert len(eng_data["today_tasks"]) == 1

    # 5. QC Dashboard
    qc_res = client.get("/api/v1/dashboard/qc", headers=qc_h)
    assert qc_res.status_code == 200, qc_res.text
    qc_data = qc_res.json()
    assert qc_data["pending_reviews"] == 1
    assert qc_data["rejected_today"] == 1
    assert qc_data["queue"][0]["id"] == wo_qc_ready.id
    assert qc_data["recent_history"][0]["action"] == "Rejected"
