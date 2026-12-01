from datetime import datetime, timezone
import pytest

from app.models.document import Document, DocumentVersion
from app.models.operations import Drawing, DrawingRevision, RateHistory, TimeLog, WorkOrder
from app.models.project import (
    AuditEvent,
    Customer,
    CustomerUser,
    Project,
    ProjectClientShare,
    ProjectMember,
)
from app.models.user import UserRole


@pytest.fixture(autouse=True)
def reset_domain_tables(db_session):
    db_session.query(TimeLog).delete()
    db_session.query(DrawingRevision).delete()
    db_session.query(Drawing).delete()
    db_session.query(WorkOrder).delete()
    db_session.query(RateHistory).delete()
    db_session.query(DocumentVersion).delete()
    db_session.query(Document).delete()
    db_session.query(ProjectClientShare).delete()
    db_session.query(ProjectMember).delete()
    db_session.query(CustomerUser).delete()
    db_session.query(AuditEvent).delete()
    db_session.query(Project).delete()
    db_session.query(Customer).delete()
    db_session.commit()
    yield


def test_customer_crud_and_permissions(client, admin_headers, engineer_headers, client_headers, make_user_headers):
    _, adm = admin_headers
    _, eng = engineer_headers
    c_uid, cli = client_headers

    # Unauthenticated / unauthorized creation blocked
    assert client.post("/api/v1/customers", json={"name": "Nope"}).status_code == 401
    assert client.post("/api/v1/customers", json={"name": "Eng Cust"}, headers=eng).status_code == 403
    assert client.post("/api/v1/customers", json={"name": "Cli Cust"}, headers=cli).status_code == 403

    # Create customer -> auto CUS-0001
    c1 = client.post(
        "/api/v1/customers",
        json={"name": "Hensel Phelps", "email": "hp@example.com", "phone": "+15125550101"},
        headers=adm,
    )
    assert c1.status_code == 201
    cid = c1.json()["id"]
    assert c1.json()["customer_code"] == "CUS-0001"

    # Duplicate customer name rejected (409)
    dup = client.post("/api/v1/customers", json={"name": "hensel phelps"}, headers=adm)
    assert dup.status_code == 409

    # GET & PATCH customer
    detail = client.get(f"/api/v1/customers/{cid}", headers=adm)
    assert detail.status_code == 200
    assert detail.json()["projects_count"] == 0

    upd = client.patch(
        f"/api/v1/customers/{cid}",
        json={"billing_address": "100 Congress Ave, Austin TX"},
        headers=adm,
    )
    assert upd.status_code == 200
    assert upd.json()["billing_address"] == "100 Congress Ave, Austin TX"

    # Unlinked client cannot inspect customer detail; linked client can
    assert client.get(f"/api/v1/customers/{cid}", headers=cli).status_code == 404
    link = client.post(f"/api/v1/customers/{cid}/users", json={"user_id": c_uid}, headers=adm)
    assert link.status_code == 201
    assert client.get(f"/api/v1/customers/{cid}", headers=cli).status_code == 200


def test_project_crud_concurrency_transitions_archive_and_delete(
    client, admin_headers, pm_headers, engineer_headers
):
    _, adm = admin_headers
    pm_uid, pm = pm_headers
    eng_uid, eng = engineer_headers

    cust = client.post("/api/v1/customers", json={"name": "Turner Construction"}, headers=adm).json()

    # Invalid dates rejected (422)
    bad_dates = client.post(
        "/api/v1/projects",
        json={
            "customer_id": cust["id"],
            "name": "Bad Dates",
            "start_date": "2026-10-10",
            "due_date": "2026-10-01",
        },
        headers=pm,
    )
    assert bad_dates.status_code == 422

    # Sequential QC-YYYY-0001 & QC-YYYY-0002 allocation
    year = datetime.now(timezone.utc).year
    p1 = client.post(
        "/api/v1/projects",
        json={
            "customer_id": cust["id"],
            "name": "Oasis Main Terminal",
            "contract_value": 1500000.0,
            "budget": 950000.0,
        },
        headers=adm,
    )
    assert p1.status_code == 201
    p1_data = p1.json()
    assert p1_data["project_number"] == f"QC-{year}-0001"
    assert p1_data["status"] == "REQUESTED"
    assert p1_data["version"] == 1

    p2 = client.post(
        "/api/v1/projects",
        json={"customer_id": cust["id"], "name": "Oasis Lounge Annex"},
        headers=pm,
    )
    assert p2.status_code == 201
    assert p2.json()["project_number"] == f"QC-{year}-0002"

    # Search & status filter
    search = client.get("/api/v1/projects?q=Lounge", headers=adm)
    assert search.status_code == 200
    assert search.json()["total"] == 1
    assert search.json()["items"][0]["id"] == p2.json()["id"]

    # Optimistic concurrency update (version 1 -> 2, stale v1 -> 409)
    patch_ok = client.patch(
        f"/api/v1/projects/{p1_data['id']}",
        json={"version": 1, "name": "Oasis Main Terminal Updated"},
        headers=adm,
    )
    assert patch_ok.status_code == 200
    assert patch_ok.json()["version"] == 2

    patch_stale = client.patch(
        f"/api/v1/projects/{p1_data['id']}",
        json={"version": 1, "name": "Stale Overwrite"},
        headers=adm,
    )
    assert patch_stale.status_code == 409

    # Valid transition (REQUESTED -> ESTIMATING) vs invalid skip (ESTIMATING -> EXECUTION)
    tr_ok = client.post(
        f"/api/v1/projects/{p1_data['id']}/transition",
        json={"to_status": "ESTIMATING", "version": 2},
        headers=adm,
    )
    assert tr_ok.status_code == 200
    assert tr_ok.json()["status"] == "ESTIMATING"
    assert tr_ok.json()["version"] == 3

    tr_bad = client.post(
        f"/api/v1/projects/{p1_data['id']}/transition",
        json={"to_status": "EXECUTION", "version": 3},
        headers=adm,
    )
    assert tr_bad.status_code == 422

    # Archive project
    arch = client.post(
        f"/api/v1/projects/{p1_data['id']}/archive",
        json={"version": 3},
        headers=adm,
    )
    assert arch.status_code == 200
    assert arch.json()["status"] == "ARCHIVED"

    # Non-admin cannot delete; ADMIN can delete
    assert client.delete(f"/api/v1/projects/{p2.json()['id']}", headers=pm).status_code == 403
    assert client.delete(f"/api/v1/projects/{p2.json()['id']}", headers=eng).status_code == 403
    del_ok = client.delete(f"/api/v1/projects/{p2.json()['id']}", headers=adm)
    assert del_ok.status_code == 200


def test_members_client_isolation_and_finance_masking(
    client, admin_headers, pm_headers, finance_headers, engineer_headers, client_headers
):
    _, adm = admin_headers
    pm_uid, pm = pm_headers
    _, fin = finance_headers
    eng_uid, eng = engineer_headers
    c_uid, cli = client_headers

    cust_a = client.post("/api/v1/customers", json={"name": "Alpha Corp"}, headers=adm).json()
    cust_b = client.post("/api/v1/customers", json={"name": "Beta Corp"}, headers=adm).json()
    client.post(f"/api/v1/customers/{cust_a['id']}/users", json={"user_id": c_uid}, headers=adm)

    proj = client.post(
        "/api/v1/projects",
        json={
            "customer_id": cust_a["id"],
            "name": "Restricted Finance Build",
            "manager_id": pm_uid,
            "contract_value": 850000.0,
            "budget": 520000.0,
        },
        headers=adm,
    ).json()
    pid = proj["id"]

    # Reject adding CLIENT user directly to project_members (422)
    bad_mem = client.post(
        f"/api/v1/projects/{pid}/members",
        json={"user_id": c_uid, "project_role": "VIEWER"},
        headers=adm,
    )
    assert bad_mem.status_code == 422

    # Reject removing active project manager (422)
    assert client.delete(f"/api/v1/projects/{pid}/members/{pm_uid}", headers=adm).status_code == 422

    # Add engineer & inspect list
    assert client.post(
        f"/api/v1/projects/{pid}/members",
        json={"user_id": eng_uid, "project_role": "ENGINEER"},
        headers=adm,
    ).status_code == 201
    members = client.get(f"/api/v1/projects/{pid}/members", headers=pm)
    assert members.status_code == 200
    assert {m["user_id"] for m in members.json()} == {pm_uid, eng_uid}

    # Client isolation: unshared -> 404; sharing with wrong customer -> 422; sharing with own customer -> 200
    assert client.get(f"/api/v1/projects/{pid}", headers=cli).status_code == 404
    assert client.post(
        f"/api/v1/projects/{pid}/client-share",
        json={"customer_id": cust_b["id"]},
        headers=adm,
    ).status_code == 422
    assert client.post(
        f"/api/v1/projects/{pid}/client-share",
        json={"customer_id": cust_a["id"]},
        headers=adm,
    ).status_code == 201

    # Finance fields strictly visible ONLY to ADMIN & FINANCE
    for hdr in (adm, fin):
        res = client.get(f"/api/v1/projects/{pid}", headers=hdr).json()
        assert res["contract_value"] == 850000.0
        assert res["budget"] == 520000.0

    for hdr in (pm, eng, cli):
        res = client.get(f"/api/v1/projects/{pid}", headers=hdr).json()
        assert "contract_value" not in res
        assert "budget" not in res


def test_operations_overview_work_orders_drawings_and_pay_plan(
    client, admin_headers, finance_headers, engineer_headers, client_headers
):
    _, adm = admin_headers
    _, fin = finance_headers
    eng_uid, eng = engineer_headers
    _, cli = client_headers

    cust = client.post("/api/v1/customers", json={"name": "Ops Customer"}, headers=adm).json()
    proj = client.post(
        "/api/v1/projects",
        json={"customer_id": cust["id"], "name": "Ops Millwork", "contract_value": 400000.0, "budget": 200000.0},
        headers=adm,
    ).json()
    pid = proj["id"]
    client.post(
        f"/api/v1/projects/{pid}/members",
        json={"user_id": eng_uid, "project_role": "ENGINEER"},
        headers=adm,
    )

    # Work Orders CRUD
    wo = client.post(
        f"/api/v1/projects/{pid}/work-orders",
        json={"scope": "Bar counter joinery", "stage": "Engineering", "budget_hours": 120.0},
        headers=adm,
    )
    assert wo.status_code == 201
    wo_id = wo.json()["id"]
    assert client.patch(
        f"/api/v1/work-orders/{wo_id}",
        json={"actual_hours": 45.5, "stage": "Approved"},
        headers=adm,
    ).json()["actual_hours"] == 45.5
    assert len(client.get(f"/api/v1/projects/{pid}/work-orders", headers=eng).json()) == 1

    # Shop Drawings CRUD
    dwg = client.post(
        f"/api/v1/projects/{pid}/drawings",
        json={
            "drawing_number": "101.00",
            "title": "BAR COUNTER ELEVATION",
            "version_set": "PACKAGE #1",
            "work_order_id": wo_id,
        },
        headers=eng,
    )
    assert dwg.status_code == 201
    dwg_id = dwg.json()["id"]
    assert dwg.json()["wo_number"] == wo.json()["wo_number"]
    assert len(dwg.json()["revisions"]) == 1

    dwg_upd = client.patch(
        f"/api/v1/drawings/{dwg_id}",
        json={"tags": "Hospitality - Bar", "status": "APPROVED"},
        headers=eng,
    )
    assert dwg_upd.status_code == 200
    assert dwg_upd.json()["status"] == "APPROVED"

    # Pay plan restricted exclusively to ADMIN & FINANCE
    assert client.get("/api/v1/reports/pay-plan", headers=eng).status_code == 403
    assert client.get("/api/v1/reports/pay-plan", headers=cli).status_code == 403
    rate = client.post(
        "/api/v1/reports/pay-plan",
        json={"role_name": "Cabinet maker", "hourly_rate": 42.5, "budget_hours": 100.0},
        headers=fin,
    )
    assert rate.status_code == 201
    report = client.get("/api/v1/reports/pay-plan", headers=adm).json()
    assert report["total_budget_hours"] == 100.0
    assert report["total_planned_labor"] == 4250.0

    # Overview aggregates scoped properly & finance masked
    ov_adm = client.get("/api/v1/dashboard/overview", headers=adm).json()
    assert ov_adm["total_projects"] == 1
    assert ov_adm["total_work_orders"] == 1
    assert ov_adm["total_drawings"] == 1
    assert ov_adm["total_contract_value"] == 400000.0

    ov_eng = client.get("/api/v1/dashboard/overview", headers=eng).json()
    assert "total_contract_value" not in ov_eng
    assert "total_budget" not in ov_eng
