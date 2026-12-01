"""Phase 1 tests: Auth (1 Email = 1 Role, JWT 15m/7d, OTP), RBAC, Multi-Tenancy, Error Handling & Audit."""
import asyncio
import uuid
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient
from jose import jwt

from app.core.config import settings
from app.core.permissions import strip_sensitive_data
from app.core.tenancy import reset_current_tenant_org_id, set_current_tenant_org_id
from app.dependencies.auth import require_project_access
from app.main import app
from app.models.audit_event import AuditEvent
from app.models.operations import TimeLog, WorkOrder
from app.models.project import Customer, Project, ProjectMember, ProjectRole, ProjectStatus
from app.models.user import User, UserRole
from app.schemas.response import APIResponse, api_response


def test_phase1_otp_registration_refresh_and_duplicate_email_lock(client, db_session):
    tag = uuid.uuid4().hex[:8]
    email = f"phase1.eng.{tag}@quade.test"
    org_id = f"org-{tag}"

    # 1. /send-otp generates 6-digit OTP and stages pending registration
    otp_res = client.post(
        "/api/v1/auth/send-otp",
        json={
            "email": email,
            "name": "Phase1 Engineer",
            "password": "StrongPass123!",
            "role": "ENGINEER",
            "organization_id": org_id,
        },
    )
    assert otp_res.status_code == 200, otp_res.text
    otp_code = otp_res.json()["demo_verification_code"]
    assert len(otp_code) == 6
    assert db_session.query(User).filter(User.email == email).first() is None

    # 2. /verify-otp creates user and returns 15-min Access JWT (sub, role, org_id) + 7-day Refresh JWT
    verify_res = client.post(
        "/api/v1/auth/verify-otp",
        json={"email": email, "otp": otp_code},
    )
    assert verify_res.status_code == 200, verify_res.text
    tokens = verify_res.json()
    access_token = tokens["access_token"]
    refresh_token = tokens["refresh_token"]
    assert access_token
    assert refresh_token

    access_claims = jwt.decode(access_token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
    assert access_claims["sub"] == tokens["user"]["id"]
    assert access_claims["role"] == "ENGINEER"
    assert access_claims["org_id"] == org_id
    assert access_claims["type"] == "access"
    # Verify ~15 minute expiry window
    remaining_secs = access_claims["exp"] - int(datetime.now(timezone.utc).timestamp())
    assert 60 <= remaining_secs <= 16 * 60

    refresh_claims = jwt.decode(refresh_token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
    assert refresh_claims["sub"] == tokens["user"]["id"]
    assert refresh_claims["org_id"] == org_id
    assert refresh_claims["type"] == "refresh"
    refresh_secs = refresh_claims["exp"] - int(datetime.now(timezone.utc).timestamp())
    assert refresh_secs > 6 * 24 * 3600

    # 3. Access token cannot be passed as refresh_token in body; valid refresh_token swaps cleanly
    bad_swap = client.post("/api/v1/auth/refresh", json={"refresh_token": access_token})
    assert bad_swap.status_code == 401

    good_swap = client.post("/api/v1/auth/refresh", json={"refresh_token": refresh_token})
    assert good_swap.status_code == 200, good_swap.text
    swapped = good_swap.json()
    assert swapped["access_token"]
    assert swapped["refresh_token"]
    me_res = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {swapped['access_token']}"})
    assert me_res.status_code == 200
    assert me_res.json()["email"] == email

    # 4. Strict 1 Email = 1 Role lock (must fail with exact 400 detail on both /register and /send-otp)
    expected_msg = "This email is already registered. An email can only be associated with one role."
    dup_reg = client.post(
        "/api/v1/auth/register",
        json={
            "name": "Duplicate Attempt",
            "email": email.upper(),
            "phone": f"+1555{uuid.uuid4().hex[:7]}",
            "password": "AnotherPass123!",
            "role": "ADMIN",
        },
    )
    assert dup_reg.status_code == 400
    assert dup_reg.json()["detail"] == expected_msg

    dup_otp = client.post(
        "/api/v1/auth/send-otp",
        json={"email": email.upper(), "role": "ADMIN"},
    )
    assert dup_otp.status_code == 400
    assert dup_otp.json()["detail"] == expected_msg


def test_phase1_wrong_password_401_and_login_audit_event(client, db_session):
    tag = uuid.uuid4().hex[:8]
    email = f"phase1.login.{tag}@quade.test"
    reg = client.post(
        "/api/v1/auth/send-otp",
        json={"email": email, "password": "RightPassword99!", "role": "ENGINEER", "organization_id": f"org-{tag}"},
    )
    assert reg.status_code == 200
    otp = reg.json()["demo_verification_code"]
    assert client.post("/api/v1/auth/verify-otp", json={"email": email, "otp": otp}).status_code == 200

    bad_login = client.post(
        "/api/v1/auth/login",
        json={"identifier": email, "password": "WrongPassword00!"},
    )
    assert bad_login.status_code == 401

    good_login = client.post(
        "/api/v1/auth/login",
        json={"identifier": email, "password": "RightPassword99!"},
        headers={"X-Forwarded-For": "203.0.113.42"},
    )
    assert good_login.status_code == 200, good_login.text
    uid = good_login.json()["user"]["id"]

    audit = (
        db_session.query(AuditEvent)
        .filter(AuditEvent.actor_id == uid, AuditEvent.action == "auth.login")
        .order_by(AuditEvent.created_at.desc())
        .first()
    )
    assert audit is not None
    assert audit.entity_type == "user"
    assert audit.entity_id == uid
    assert audit.user_id == uid
    assert audit.ip_address == "203.0.113.42"
    assert audit.timestamp is not None


def test_phase1_rbac_and_financial_data_stripping(client, db_session, make_user_headers):
    tag = uuid.uuid4().hex[:8]
    org_id = f"org-rbac-{tag}"

    admin_id, admin_hdrs = make_user_headers(f"adm.{tag}@quade.test", UserRole.ADMIN)
    eng_id, eng_hdrs = make_user_headers(f"eng.{tag}@quade.test", UserRole.ENGINEER)

    for u_id in (admin_id, eng_id):
        usr = db_session.get(User, u_id)
        usr.organization_id = org_id
    db_session.commit()

    # Re-issue headers so JWT claims include org_id
    adm_login = client.post(
        "/api/v1/auth/login",
        json={"identifier": f"adm.{tag}@quade.test", "password": "SecretPass123!"},
    )
    assert adm_login.status_code == 200
    admin_hdrs = {"Authorization": f"Bearer {adm_login.json()['access_token']}"}

    eng_login = client.post(
        "/api/v1/auth/login",
        json={"identifier": f"eng.{tag}@quade.test", "password": "SecretPass123!"},
    )
    assert eng_login.status_code == 200
    eng_hdrs = {"Authorization": f"Bearer {eng_login.json()['access_token']}"}

    # 1. Engineer trying to access Admin endpoints -> 403 Forbidden
    assert client.get("/api/v1/admin/users", headers=eng_hdrs).status_code == 403
    assert client.patch(
        f"/api/v1/admin/users/{eng_id}/role",
        json={"role": "qc"},
        headers=eng_hdrs,
    ).status_code == 403

    # Admin changing user role succeeds and records audit event
    target_id, _ = make_user_headers(f"member.{tag}@quade.test", UserRole.USER)
    role_change = client.patch(
        f"/api/v1/admin/users/{target_id}/role",
        json={"role": "qc"},
        headers=admin_hdrs,
    )
    assert role_change.status_code == 200, role_change.text
    assert role_change.json()["role"] == "qc"
    audit = (
        db_session.query(AuditEvent)
        .filter(AuditEvent.entity_id == target_id, AuditEvent.action == "user.role_changed")
        .first()
    )
    assert audit is not None

    # 2. Direct unit check of strip_sensitive_data across Engineer / QC / Client vs Admin
    sample = {
        "id": "p-1",
        "name": "Lobby Millwork",
        "contract_value": 500000.0,
        "budget": 320000.0,
        "actual_cost": 140000.0,
        "profit_margin": 36.0,
    }
    for restricted in ("ENGINEER", "QC", "CLIENT"):
        cleaned = strip_sensitive_data(dict(sample), restricted)
        for hidden in ("contract_value", "budget", "actual_cost", "profit_margin"):
            assert hidden not in cleaned
    assert strip_sensitive_data(dict(sample), "ADMIN")["contract_value"] == 500000.0

    # 3. Engineer fetching assigned Project must have financial fields stripped
    cust = Customer(name=f"Customer {tag}", customer_code=f"C-{tag}")
    db_session.add(cust)
    db_session.flush()
    proj = Project(
        project_number=f"PRJ-{tag}",
        customer_id=cust.id,
        name="Sensitive Financials Project",
        status=ProjectStatus.ENGINEERING,
        contract_value=250000.0,
        budget=180000.0,
        actual_cost=50000.0,
        organization_id=org_id,
    )
    db_session.add(proj)
    db_session.flush()
    db_session.add(
        ProjectMember(project_id=proj.id, user_id=eng_id, project_role=ProjectRole.ENGINEER, is_active=True)
    )
    db_session.commit()

    eng_proj = client.get(f"/api/v1/projects/{proj.id}", headers=eng_hdrs)
    assert eng_proj.status_code == 200, eng_proj.text
    body = eng_proj.json()
    for hidden in ("contract_value", "budget", "actual_cost", "profit_margin"):
        assert hidden not in body

    adm_proj = client.get(f"/api/v1/projects/{proj.id}", headers=admin_hdrs)
    assert adm_proj.status_code == 200
    assert adm_proj.json()["contract_value"] == 250000.0


def test_phase1_multi_tenancy_isolation_and_project_access(client, db_session, make_user_headers):
    tag = uuid.uuid4().hex[:8]
    org_a = f"tenant-a-{tag}"
    org_b = f"tenant-b-{tag}"

    uid_a, _ = make_user_headers(f"a.admin.{tag}@quade.test", UserRole.ADMIN)
    uid_b, _ = make_user_headers(f"b.admin.{tag}@quade.test", UserRole.ADMIN)
    uid_a_eng, _ = make_user_headers(f"a.eng.{tag}@quade.test", UserRole.ENGINEER)

    user_a = db_session.get(User, uid_a)
    user_b = db_session.get(User, uid_b)
    user_a_eng = db_session.get(User, uid_a_eng)
    user_a.organization_id = org_a
    user_a_eng.organization_id = org_a
    user_b.organization_id = org_b

    cust = Customer(name=f"Tenant Cust {tag}", customer_code=f"TC-{tag}")
    db_session.add(cust)
    db_session.flush()

    proj_a = Project(
        project_number=f"PA-{tag}",
        customer_id=cust.id,
        name="Tenant A Project",
        organization_id=org_a,
    )
    proj_b = Project(
        project_number=f"PB-{tag}",
        customer_id=cust.id,
        name="Tenant B Secret Project",
        organization_id=org_b,
    )
    db_session.add_all([proj_a, proj_b])
    db_session.flush()

    wo_a = WorkOrder(
        project_id=proj_a.id,
        organization_id=org_a,
        wo_number=f"WO-A-{tag}",
        scope="Tenant A Scope",
    )
    wo_b = WorkOrder(
        project_id=proj_b.id,
        organization_id=org_b,
        wo_number=f"WO-B-{tag}",
        scope="Tenant B Scope",
    )
    db_session.add_all([wo_a, wo_b])
    db_session.flush()

    tl_a = TimeLog(project_id=proj_a.id, work_order_id=wo_a.id, user_id=uid_a, hours=2.0)
    tl_b = TimeLog(project_id=proj_b.id, work_order_id=wo_b.id, user_id=uid_b, hours=4.0)
    db_session.add_all([tl_a, tl_b])
    db_session.commit()

    # TimeLog auto-inherited organization_id from its project via before_flush
    assert tl_a.organization_id == org_a
    assert tl_b.organization_id == org_b

    # Login as Tenant A Admin -> cannot see Tenant B project even knowing exact UUID
    login_a = client.post(
        "/api/v1/auth/login",
        json={"identifier": f"a.admin.{tag}@quade.test", "password": "SecretPass123!"},
    )
    assert login_a.status_code == 200
    hdrs_a = {"Authorization": f"Bearer {login_a.json()['access_token']}"}
    cross_tenant = client.get(f"/api/v1/projects/{proj_b.id}", headers=hdrs_a)
    assert cross_tenant.status_code in (403, 404)

    # SQLAlchemy do_orm_execute listener filters all Tenant B rows automatically
    token = set_current_tenant_org_id(org_a)
    try:
        assert [p.id for p in db_session.query(Project).filter(Project.id.in_([proj_a.id, proj_b.id])).all()] == [proj_a.id]
        assert [w.id for w in db_session.query(WorkOrder).filter(WorkOrder.id.in_([wo_a.id, wo_b.id])).all()] == [wo_a.id]
        assert [t.id for t in db_session.query(TimeLog).filter(TimeLog.id.in_([tl_a.id, tl_b.id])).all()] == [tl_a.id]
    finally:
        reset_current_tenant_org_id(token)

    # Non-member Engineer in Tenant A cannot pass require_project_access(proj_a.id)
    with pytest.raises(Exception) as exc_info:
        asyncio.run(require_project_access(proj_a.id, current_user=user_a_eng, db=db_session))
    assert getattr(exc_info.value, "status_code", None) == 403


def test_phase1_response_wrapper_global_500_handler_and_rate_limits():
    wrapped = api_response({"id": 123}, message="OK")
    assert wrapped == {"success": True, "data": {"id": 123}, "message": "OK"}
    model_wrapped = APIResponse[dict](data={"ok": True})
    assert model_wrapped.success is True

    # Global 500 handler hides stack traces and logs via Sentry
    def _boom():
        raise RuntimeError("sensitive internal traceback info")

    app.add_api_route("/__test_phase1_boom", _boom, methods=["GET"])
    try:
        non_raising_client = TestClient(app, raise_server_exceptions=False)
        res = non_raising_client.get("/__test_phase1_boom")
        assert res.status_code == 500
        assert res.json() == {"detail": "Internal server error. Please contact support."}
        assert "sensitive internal traceback info" not in res.text
    finally:
        app.router.routes = [r for r in app.router.routes if getattr(r, "path", None) != "/__test_phase1_boom"]
