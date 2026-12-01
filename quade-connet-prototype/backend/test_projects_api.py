"""Phase 1 tests: roles, project scoping, finance hiding, client isolation, audit.

Runs against an isolated temporary SQLite database (never the dev DB).
    cd backend && python -m pytest test_projects_api.py -q
"""
import os
import sys
import tempfile
from pathlib import Path

_tmp = tempfile.mkdtemp(prefix="quade_test_")
os.environ["DATABASE_URL"] = f"sqlite:///{Path(_tmp, 'test.db').as_posix()}"
os.environ["APP_ENV"] = "development"

sys.path.insert(0, str(Path(__file__).resolve().parent))

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.core.database import SessionLocal
from app.core.security import create_access_token, get_password_hash
from app.models.user import User, UserRole

client = TestClient(app)


def make_user(name: str, role: UserRole) -> dict:
    db = SessionLocal()
    try:
        u = User(
            name=name, email=f"{name.lower()}@test.io", phone=f"+1555{abs(hash(name)) % 10**7:07d}",
            password_hash=get_password_hash("pw"), role=role, is_verified=True,
        )
        db.add(u)
        db.commit()
        db.refresh(u)
        return {"id": u.id, "h": {"Authorization": f"Bearer {create_access_token({'sub': u.id})}"}}
    finally:
        db.close()


@pytest.fixture(scope="module")
def world():
    w = {
        "admin": make_user("AdminT", UserRole.ADMIN),
        "pm": make_user("PmT", UserRole.PROJECT_MANAGER),
        "eng": make_user("EngT", UserRole.ENGINEER),
        "eng2": make_user("Eng2T", UserRole.ENGINEER),
        "client_a": make_user("ClientA", UserRole.CLIENT),
        "client_b": make_user("ClientB", UserRole.CLIENT),
    }
    ca = client.post("/api/v1/customers", json={"name": "Acme Millwork"}, headers=w["admin"]["h"]).json()
    cb = client.post("/api/v1/customers", json={"name": "Beta Interiors"}, headers=w["admin"]["h"]).json()
    w["cust_a"], w["cust_b"] = ca, cb
    assert client.post(f"/api/v1/customers/{ca['id']}/users", json={"user_id": w["client_a"]["id"]},
                       headers=w["admin"]["h"]).status_code == 201
    assert client.post(f"/api/v1/customers/{cb['id']}/users", json={"user_id": w["client_b"]["id"]},
                       headers=w["admin"]["h"]).status_code == 201

    p = client.post("/api/v1/projects", json={
        "customer_id": ca["id"], "name": "Lobby Millwork", "contract_value": 250000, "budget": 180000,
        "manager_id": w["pm"]["id"],
    }, headers=w["admin"]["h"])
    assert p.status_code == 201, p.text
    w["project"] = p.json()
    return w


def test_project_number_unique_and_audited(world):
    p = world["project"]
    assert p["project_number"].startswith("QC-") and p["project_number"].endswith("0001")
    p2 = client.post("/api/v1/projects", json={"customer_id": world["cust_b"]["id"], "name": "Second"},
                     headers=world["admin"]["h"]).json()
    assert p2["project_number"] != p["project_number"]
    act = client.get(f"/api/v1/projects/{p['id']}/activity", headers=world["admin"]["h"]).json()
    assert any(a["action"] == "project.created" for a in act)


def test_engineer_sees_only_assigned_projects(world):
    pid = world["project"]["id"]
    assert client.get("/api/v1/projects", headers=world["eng"]["h"]).json()["total"] == 0
    assert client.get(f"/api/v1/projects/{pid}", headers=world["eng"]["h"]).status_code == 404

    r = client.post(f"/api/v1/projects/{pid}/members",
                    json={"user_id": world["eng"]["id"], "project_role": "ENGINEER"},
                    headers=world["pm"]["h"])
    assert r.status_code == 201, r.text
    assert client.get(f"/api/v1/projects/{pid}", headers=world["eng"]["h"]).status_code == 200
    assert client.get(f"/api/v1/projects/{pid}", headers=world["eng2"]["h"]).status_code == 404


def test_finance_fields_hidden_from_engineer_and_pm(world):
    pid = world["project"]["id"]
    admin_view = client.get(f"/api/v1/projects/{pid}", headers=world["admin"]["h"]).json()
    assert admin_view["contract_value"] == 250000
    for who in ("eng", "pm"):
        view = client.get(f"/api/v1/projects/{pid}", headers=world[who]["h"]).json()
        assert "contract_value" not in view and "budget" not in view
        listing = client.get("/api/v1/projects", headers=world[who]["h"]).json()["items"]
        assert all("contract_value" not in i for i in listing)


def test_engineer_cannot_manage(world):
    pid = world["project"]["id"]
    v = client.get(f"/api/v1/projects/{pid}", headers=world["eng"]["h"]).json()["version"]
    assert client.patch(f"/api/v1/projects/{pid}", json={"version": v, "name": "Hacked"},
                        headers=world["eng"]["h"]).status_code == 403
    assert client.post("/api/v1/projects", json={"customer_id": world["cust_a"]["id"], "name": "x"},
                       headers=world["eng"]["h"]).status_code == 403


def test_optimistic_concurrency_and_transitions(world):
    pid = world["project"]["id"]
    h = world["pm"]["h"]
    v = client.get(f"/api/v1/projects/{pid}", headers=h).json()["version"]
    ok = client.patch(f"/api/v1/projects/{pid}", json={"version": v, "name": "Lobby Millwork R2"}, headers=h)
    assert ok.status_code == 200 and ok.json()["version"] == v + 1
    stale = client.patch(f"/api/v1/projects/{pid}", json={"version": v, "name": "stale"}, headers=h)
    assert stale.status_code == 409

    cur = ok.json()["version"]
    skip = client.post(f"/api/v1/projects/{pid}/transition", json={"to_status": "ENGINEERING", "version": cur}, headers=h)
    assert skip.status_code == 422
    step = client.post(f"/api/v1/projects/{pid}/transition", json={"to_status": "ESTIMATING", "version": cur}, headers=h)
    assert step.status_code == 200 and step.json()["status"] == "ESTIMATING"


def test_client_isolation(world):
    pid = world["project"]["id"]
    # Not shared yet: invisible to the owning customer's client
    assert client.get(f"/api/v1/projects/{pid}", headers=world["client_a"]["h"]).status_code == 404
    assert client.post(f"/api/v1/projects/{pid}/client-share", json={"customer_id": world["cust_a"]["id"]},
                       headers=world["pm"]["h"]).status_code == 201
    view = client.get(f"/api/v1/projects/{pid}", headers=world["client_a"]["h"])
    assert view.status_code == 200 and "contract_value" not in view.json()
    # Other customer's client cannot reach it even with the id
    assert client.get(f"/api/v1/projects/{pid}", headers=world["client_b"]["h"]).status_code == 404
    assert client.get("/api/v1/projects", headers=world["client_b"]["h"]).json()["total"] == 0
    # Clients cannot see internal activity or members
    assert client.get(f"/api/v1/projects/{pid}/activity", headers=world["client_a"]["h"]).status_code == 403
    assert client.get(f"/api/v1/projects/{pid}/members", headers=world["client_a"]["h"]).status_code == 403


def test_share_only_with_own_customer_and_no_client_members(world):
    pid = world["project"]["id"]
    assert client.post(f"/api/v1/projects/{pid}/client-share", json={"customer_id": world["cust_b"]["id"]},
                       headers=world["admin"]["h"]).status_code == 422
    assert client.post(f"/api/v1/projects/{pid}/members", json={"user_id": world["client_a"]["id"]},
                       headers=world["admin"]["h"]).status_code == 422


def test_unauthenticated_denied():
    assert client.get("/api/v1/projects").status_code == 401

