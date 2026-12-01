"""Phase 11 tests for the Unified Project Workspace:
- 1 Email = 1 Role case-insensitive registration check
- RBAC financial field stripping for Product Engineer, Engineer, QC, Client
- Strict S3 folder paths ({client}-{project}/input/ and {client}-{project}/project files/{sheet_id}/)
- Work Order timers (/work-orders/{id}/timer/start & /stop) with duplicate & authorization guards
- QC approval & rejection loop with notify_engineer_rejected()
- Universal project notes (/projects/{id}/notes) readable & editable by all project roles
"""
import io
import uuid

from app.core.security import create_access_token, get_password_hash as hash_password
from app.models.notification import Notification
from app.models.project import (
    Customer,
    CustomerUser,
    Project,
    ProjectClientShare,
    ProjectMember,
    ProjectRole,
    ProjectStatus,
)
from app.models.user import User, UserRole


def _auth(user: User) -> dict[str, str]:
    token = create_access_token(
        data={"sub": user.id, "role": user.role.value, "email": user.email}
    )
    return {"Authorization": f"Bearer {token}"}


def _seed_unified_workspace(db_session):
    tag = uuid.uuid4().hex[:6].upper()
    admin = User(
        name="Admin Boss",
        email=f"admin.uw.{tag}@quade.test",
        phone=f"555801{tag}",
        role=UserRole.ADMIN,
        password_hash=hash_password("Pass123!"),
        organization_id="quade-org",
        is_verified=True,
        is_active=True,
    )
    pe = User(
        name="PE Lead",
        email=f"pe.uw.{tag}@quade.test",
        phone=f"555802{tag}",
        role=UserRole.PRODUCT_ENGINEER,
        password_hash=hash_password("Pass123!"),
        organization_id="quade-org",
        is_verified=True,
        is_active=True,
    )
    eng1 = User(
        name="Eng One",
        email=f"eng1.uw.{tag}@quade.test",
        phone=f"555803{tag}",
        role=UserRole.ENGINEER,
        password_hash=hash_password("Pass123!"),
        organization_id="quade-org",
        is_verified=True,
        is_active=True,
    )
    eng2 = User(
        name="Eng Two",
        email=f"eng2.uw.{tag}@quade.test",
        phone=f"555804{tag}",
        role=UserRole.ENGINEER,
        password_hash=hash_password("Pass123!"),
        organization_id="quade-org",
        is_verified=True,
        is_active=True,
    )
    qc = User(
        name="QC Inspector",
        email=f"qc.uw.{tag}@quade.test",
        phone=f"555805{tag}",
        role=UserRole.QC_REVIEWER,
        password_hash=hash_password("Pass123!"),
        organization_id="quade-org",
        is_verified=True,
        is_active=True,
    )
    client_user = User(
        name="Apex Client",
        email=f"client.uw.{tag}@quade.test",
        phone=f"555806{tag}",
        role=UserRole.CLIENT,
        password_hash=hash_password("Pass123!"),
        organization_id="quade-org",
        is_verified=True,
        is_active=True,
    )
    outsider = User(
        name="Outsider Eng",
        email=f"out.uw.{tag}@quade.test",
        phone=f"555807{tag}",
        role=UserRole.ENGINEER,
        password_hash=hash_password("Pass123!"),
        organization_id="other-org",
        is_verified=True,
        is_active=True,
    )
    db_session.add_all([admin, pe, eng1, eng2, qc, client_user, outsider])
    db_session.flush()

    cust = Customer(
        name="Apex Hospitality",
        customer_code=f"CUST-UW-{tag}",
    )
    db_session.add(cust)
    db_session.flush()

    proj = Project(
        project_number=f"QC-UW-{tag}",
        customer_id=cust.id,
        name="Tower Suite",
        status=ProjectStatus.ENGINEERING,
        review_status="approved",
        workflow_state="in_progress",
        contract_value=500000.0,
        budget=350000.0,
        organization_id="quade-org",
        created_by=client_user.id,
    )
    db_session.add(proj)
    db_session.flush()

    db_session.add(CustomerUser(customer_id=cust.id, user_id=client_user.id))
    db_session.add(ProjectClientShare(project_id=proj.id, customer_id=cust.id, shared_by=admin.id))
    db_session.add_all(
        [
            ProjectMember(project_id=proj.id, user_id=eng1.id, project_role=ProjectRole.ENGINEER, is_active=True),
            ProjectMember(project_id=proj.id, user_id=eng2.id, project_role=ProjectRole.ENGINEER, is_active=True),
            ProjectMember(project_id=proj.id, user_id=qc.id, project_role=ProjectRole.QC, is_active=True),
        ]
    )
    db_session.commit()
    return proj, admin, pe, eng1, eng2, qc, client_user, outsider


def test_single_role_authentication_blocks_duplicate_email_case_insensitive(client, db_session):
    proj, admin, pe, *_ = _seed_unified_workspace(db_session)

    # Attempting to register with an existing email (even uppercase) returns 400 with exact message
    res = client.post(
        "/api/v1/auth/register",
        json={
            "name": "Duplicate Role Attempt",
            "email": pe.email.upper(),
            "phone": "+18889990011",
            "password": "StrongPassword123!",
            "role": "CLIENT",
        },
    )
    assert res.status_code == 400
    assert (
        res.json()["detail"]
        == "This email is already registered. An email can only be associated with one role."
    )


def test_rbac_financial_stripping_and_work_order_isolation(client, db_session):
    proj, admin, pe, eng1, eng2, qc, client_user, _ = _seed_unified_workspace(db_session)

    # Admin sees contract_value, budget, turnover, profit_margin
    admin_proj = client.get(f"/api/v1/projects/{proj.id}", headers=_auth(admin)).json()
    assert admin_proj["contract_value"] == 500000.0
    assert admin_proj["budget"] == 350000.0
    assert admin_proj["turnover"] == 500000.0
    assert admin_proj["profit_margin"] == 30.0

    # Product Engineer, Engineer, QC, and Client have all financial keys stripped
    for non_finance_user in (pe, eng1, qc, client_user):
        p_data = client.get(f"/api/v1/projects/{proj.id}", headers=_auth(non_finance_user)).json()
        for forbidden_key in ("contract_value", "budget", "turnover", "profit_margin"):
            assert forbidden_key not in p_data

    # Product Engineer creates 2 work orders: WO-101 for eng1, WO-102 for eng2
    wo1 = client.post(
        f"/api/v1/projects/{proj.id}/work-orders",
        json={
            "code": "WO-101",
            "description": "Lobby Reception Elevation",
            "sheet_id": "A-101",
            "estimated_hours": 10.0,
            "assigned_engineer_id": eng1.id,
        },
        headers=_auth(pe),
    )
    assert wo1.status_code == 201, wo1.text
    wo2 = client.post(
        f"/api/v1/projects/{proj.id}/work-orders",
        json={
            "code": "WO-102",
            "description": "Executive Lounge Casework",
            "sheet_id": "A-102",
            "estimated_hours": 14.0,
            "assigned_engineer_id": eng2.id,
        },
        headers=_auth(pe),
    )
    assert wo2.status_code == 201, wo2.text

    # eng1 only sees WO-101 on GET /projects/{id}/work-orders
    eng1_wos = client.get(f"/api/v1/projects/{proj.id}/work-orders", headers=_auth(eng1)).json()
    assert len(eng1_wos) == 1
    assert eng1_wos[0]["code"] == "WO-101"
    assert eng1_wos[0]["sheet_id"] == "A-101"


def test_strict_s3_paths_timers_qc_rejection_and_universal_notes(client, db_session):
    proj, admin, pe, eng1, eng2, qc, client_user, outsider = _seed_unified_workspace(db_session)

    wo = client.post(
        f"/api/v1/projects/{proj.id}/work-orders",
        json={
            "code": "WO-201",
            "description": "Main Feature Wall",
            "sheet_id": "A-101",
            "estimated_hours": 8.0,
            "assigned_engineer_id": eng1.id,
        },
        headers=_auth(pe),
    ).json()
    wo_id = wo["id"]

    # 1. Client uploads to input/ -> exact path {client_name}-{project_name}/input/{filename}
    pdf_bytes = b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\nendobj\n%%EOF"
    cli_up = client.post(
        f"/api/v1/projects/{proj.id}/files/upload",
        files={"file": ("architectural_brief.pdf", io.BytesIO(pdf_bytes), "application/pdf")},
        headers=_auth(client_user),
    )
    assert cli_up.status_code == 201, cli_up.text
    cli_doc = cli_up.json()
    assert cli_doc["folder_type"] == "input"
    assert cli_doc["s3_key"] == "Apex_Hospitality-Tower_Suite/input/architectural_brief.pdf"

    # 2. Engineer upload without sheet_id is rejected (400)
    missing_sheet = client.post(
        f"/api/v1/projects/{proj.id}/files/upload",
        files={"file": ("sheet_rev1.pdf", io.BytesIO(pdf_bytes), "application/pdf")},
        headers=_auth(eng1),
    )
    assert missing_sheet.status_code == 400

    # Path traversal in sheet_id is rejected (400)
    bad_sheet = client.post(
        f"/api/v1/projects/{proj.id}/files/upload?sheet_id=../secret",
        files={"file": ("sheet_rev1.pdf", io.BytesIO(pdf_bytes), "application/pdf")},
        headers=_auth(eng1),
    )
    assert bad_sheet.status_code == 400

    # QC cannot upload drawings (403)
    qc_up = client.post(
        f"/api/v1/projects/{proj.id}/files/upload?sheet_id=A-101",
        files={"file": ("sheet_rev1.pdf", io.BytesIO(pdf_bytes), "application/pdf")},
        headers=_auth(qc),
    )
    assert qc_up.status_code == 403

    # 3. Engineer uploads Revision 1 and Revision 2 to project files/A-101/
    rev1 = client.post(
        f"/api/v1/projects/{proj.id}/files/upload?sheet_id=A-101",
        files={"file": ("feature_wall_rev1.pdf", io.BytesIO(pdf_bytes), "application/pdf")},
        headers=_auth(eng1),
    )
    assert rev1.status_code == 201, rev1.text
    assert (
        rev1.json()["s3_key"]
        == "Apex_Hospitality-Tower_Suite/project files/A-101/feature_wall_rev1.pdf"
    )

    rev2 = client.post(
        f"/api/v1/projects/{proj.id}/files/upload?sheet_id=A-101",
        files={"file": ("feature_wall_rev2.pdf", io.BytesIO(pdf_bytes), "application/pdf")},
        headers=_auth(eng1),
    )
    assert rev2.status_code == 201, rev2.text

    # 4. GET /projects/{id}/files -> Engineer sees input + project_files grouped by A-101 (both revisions preserved)
    eng_files = client.get(f"/api/v1/projects/{proj.id}/files", headers=_auth(eng1)).json()
    assert len(eng_files["input"]) == 1
    assert "A-101" in eng_files["project_files"]
    assert len(eng_files["project_files"]["A-101"]) == 2
    assert eng_files["project_files"]["A-101"][0]["is_latest"] is False
    assert eng_files["project_files"]["A-101"][1]["is_latest"] is True

    # Client ONLY sees input/ (project_files is not exposed, and direct download of rev1 returns 403)
    cli_files = client.get(f"/api/v1/projects/{proj.id}/files", headers=_auth(client_user)).json()
    assert len(cli_files["input"]) == 1
    assert "project_files" not in cli_files
    forbidden_dl = client.get(
        f"/api/v1/projects/{proj.id}/files/{rev1.json()['id']}/content",
        headers=_auth(client_user),
    )
    assert forbidden_dl.status_code == 403

    # 5. Work Order Timers (/work-orders/{id}/timer/start & /stop)
    # Unassigned engineer (eng2) cannot start timer on eng1's work order (403)
    unauth_timer = client.post(
        f"/api/v1/work-orders/{wo_id}/timer/start",
        headers=_auth(eng2),
    )
    assert unauth_timer.status_code == 403

    # Assigned engineer starts timer
    t_start = client.post(
        f"/api/v1/work-orders/{wo_id}/timer/start",
        headers=_auth(eng1),
    )
    assert t_start.status_code == 200
    assert t_start.json()["end_time"] is None

    # Duplicate active timer rejected (400)
    dup_timer = client.post(
        f"/api/v1/work-orders/{wo_id}/timer/start",
        headers=_auth(eng1),
    )
    assert dup_timer.status_code == 400

    # Stop timer updates duration_minutes and actual_hours
    t_stop = client.post(
        f"/api/v1/work-orders/{wo_id}/timer/stop",
        headers=_auth(eng1),
    )
    assert t_stop.status_code == 200
    assert t_stop.json()["duration_minutes"] >= 0.01
    assert t_stop.json()["actual_hours"] >= 0.01

    # 6. QC Rejection loop triggers notify_engineer_rejected()
    rej = client.post(
        f"/api/v1/qc/work-orders/{wo_id}/reject",
        json={"reason": "Revise veneer thickness on Sheet A-101.", "sheet_id": "A-101"},
        headers=_auth(qc),
    )
    assert rej.status_code == 200
    assert rej.json()["status"] == "Rejected"
    assert rej.json()["qc_status"] == "Rejected"
    assert rej.json()["eng_status"] == "In Progress"

    notif = (
        db_session.query(Notification)
        .filter(Notification.user_id == eng1.id, Notification.type == "QC_REJECTED")
        .first()
    )
    assert notif is not None
    assert "A-101" in (notif.title or "")
    assert notif.action_url == f"/projects/{proj.id}/work-orders/{wo_id}?tab=engineering"

    # 7. Universal Project Notes: Admin, PE, Engineer, QC, and Client can all read and update
    for actor, text in [
        (admin, "Admin note"),
        (pe, "PE note"),
        (eng1, "Engineer note"),
        (qc, "QC note"),
        (client_user, "Client final note"),
    ]:
        post_note = client.post(
            f"/api/v1/projects/{proj.id}/notes",
            json={"content": text},
            headers=_auth(actor),
        )
        assert post_note.status_code == 200, post_note.text
        assert post_note.json()["content"] == text
        assert post_note.json()["updated_by"] == actor.id

    get_note = client.get(f"/api/v1/projects/{proj.id}/notes", headers=_auth(eng1))
    assert get_note.status_code == 200
    assert get_note.json()["content"] == "Client final note"

    # Outsider not on project is rejected (403)
    out_note = client.get(f"/api/v1/projects/{proj.id}/notes", headers=_auth(outsider))
    assert out_note.status_code == 403

    # 8. Millwork WBS Estimation Engine, Auto-Generated Breakdowns & Breakdown Timers
    preview = client.get(
        "/api/v1/work-orders/estimate-preview",
        params={
            "product_type": "Type II - Reception / Feature Desk",
            "quantity": 2,
            "work_type": "3D & 2D",
            "is_mockup": True,
            "similar_elevation_ref": "EL-100",
        },
        headers=_auth(pe),
    )
    assert preview.status_code == 200, preview.text
    p_json = preview.json()
    assert p_json["engineering_hours"] > 0
    assert p_json["qc_hours"] > 0
    assert len(p_json["engineering_breakdowns"]) >= 10
    assert len(p_json["qc_breakdowns"]) == 5

    # Create WBS Work Order with 3D & 2D work type, mockup, and references
    wbs_wo_res = client.post(
        f"/api/v1/projects/{proj.id}/work-orders/manual",
        json={
            "code": "WO-202",
            "room_name": "Executive Boardroom",
            "room_number": "RM-401",
            "rfi_ref": "RFI-019",
            "arch_plan_ref": "A-104",
            "arch_elevation_ref": "A-402",
            "mod_number": "MOD-14",
            "level": "Level 4",
            "work_type": "3D & 2D",
            "product_type": "Type II - Reception / Feature Desk",
            "quantity": 2,
            "is_mockup": True,
            "remarks": "Verify brass inlay & LED recess",
            "similar_elevation_ref": "A-401",
            "engineer_id": eng1.id,
            "assigned_2d_engineer_id": eng1.id,
            "qc_id": qc.id,
            "eng_planned_date": "2026-12-10",
            "qc_planned_date": "2026-12-12",
            "priority": "High",
            "sheet_id": "A-402",
        },
        headers=_auth(pe),
    )
    assert wbs_wo_res.status_code == 201, wbs_wo_res.text
    wbs_wo = wbs_wo_res.json()
    wbs_wo_id = wbs_wo["id"]
    assert wbs_wo["rfi_ref"] == "RFI-019"
    assert wbs_wo["arch_plan_ref"] == "A-104"
    assert wbs_wo["arch_elevation_ref"] == "A-402"
    assert wbs_wo["mod_number"] == "MOD-14"
    assert wbs_wo["is_mockup"] is True
    assert wbs_wo["quantity"] == 2
    assert wbs_wo["eng_estimated_hours"] > 0
    assert wbs_wo["qc_estimated_hours"] > 0
    assert wbs_wo["estimation_snapshot"] is not None
    assert wbs_wo["estimation_snapshot"]["rule_version"] == "WBS-EXCEL-2026.1"
    assert len(wbs_wo["engineering_breakdowns"]) >= 10
    assert len(wbs_wo["qc_breakdowns"]) == 5

    # Breakdown-level timer start & stop rolls up to breakdown.actual_hours, eng_actual_hours, and actual_hours
    first_eng_bd = wbs_wo["engineering_breakdowns"][0]
    bd_id = first_eng_bd["id"]

    bd_start = client.post(
        f"/api/v1/breakdowns/{bd_id}/timer/start",
        headers=_auth(eng1),
    )
    assert bd_start.status_code == 200, bd_start.text
    assert bd_start.json()["breakdown_id"] == bd_id

    bd_stop = client.post(
        f"/api/v1/breakdowns/{bd_id}/timer/stop",
        headers=_auth(eng1),
    )
    assert bd_stop.status_code == 200, bd_stop.text
    stop_payload = bd_stop.json()
    assert stop_payload["breakdown_actual_hours"] >= 0.01
    assert stop_payload["eng_actual_hours"] >= 0.01
    assert stop_payload["actual_hours"] >= 0.01

    # Completing all Engineering breakdowns sets eng_status = 'Submitted' and status = 'Ready for QC',
    # while keeping qc_status = 'Pending' (never auto-completing QC).
    for eng_bd in wbs_wo["engineering_breakdowns"]:
        patch_bd = client.patch(
            f"/api/v1/breakdowns/{eng_bd['id']}",
            json={"status": "Completed"},
            headers=_auth(eng1),
        )
        assert patch_bd.status_code == 200, patch_bd.text

    wo_list_after = client.get(f"/api/v1/projects/{proj.id}/work-orders", headers=_auth(pe)).json()
    updated_wbs_wo = next(item for item in wo_list_after if item["id"] == wbs_wo_id)
    assert updated_wbs_wo["eng_status"] == "Submitted"
    assert updated_wbs_wo["status"] == "Ready for QC"
    assert updated_wbs_wo["qc_status"] == "Pending"

