import sys
from pathlib import Path

backend_dir = Path(__file__).resolve().parent
if str(backend_dir) not in sys.path:
    sys.path.insert(0, str(backend_dir))

from fastapi.testclient import TestClient
from app.main import app
from app.core.database import SessionLocal
from app.models.user import User

client = TestClient(app)

def run_production_tests():
    print("=" * 60)
    print("QUADE CONNECT — Production API & Hybrid EAV Test Suite")
    print("=" * 60)

    # 1. Healthcheck
    res = client.get("/health")
    assert res.status_code == 200
    assert res.json()["status"] == "healthy"
    print("[PASS] 1. System Healthcheck verified")

    # 2. Registration Step 1: Request OTP
    reg_email = "senior_lead@quade.io"
    reg_phone = "+14155552671"
    reg_res = client.post("/api/v1/auth/register", json={
        "name": "Jordan Smith",
        "email": reg_email,
        "phone": reg_phone,
        "password": "production_secure_pass_2026",
        "role": "USER"
    })
    assert reg_res.status_code == 200
    reg_data = reg_res.json()
    assert reg_data["success"] is True
    otp_code = reg_data["demo_verification_code"]
    assert len(otp_code) == 6
    print(f"[PASS] 2. Registration initiated. 6-digit OTP generated: {otp_code}")

    # Verify user is NOT yet in the database (Crucial requirement!)
    db = SessionLocal()
    unverified_user = db.query(User).filter(User.email == reg_email).first()
    assert unverified_user is None, "CRITICAL ERROR: User must NOT be in DB before OTP verification!"
    db.close()
    print("[PASS] 3. Verified: User is NOT in DB until OTP verification occurs")

    # 4. Registration Step 2: Verify OTP
    verify_res = client.post("/api/v1/auth/verify-otp", json={
        "email": reg_email,
        "otp": otp_code
    })
    assert verify_res.status_code == 200
    token_data = verify_res.json()
    assert "access_token" in token_data
    assert token_data["user"]["email"] == reg_email
    assert token_data["user"]["role"] == "USER"
    access_token = token_data["access_token"]
    print("[PASS] 4. OTP verified. User created in PostgreSQL and JWT token issued")

    # 5. Login using Phone Number + Password
    login_phone_res = client.post("/api/v1/auth/login", json={
        "identifier": reg_phone,
        "password": "production_secure_pass_2026"
    })
    assert login_phone_res.status_code == 200
    assert login_phone_res.json()["user"]["name"] == "Jordan Smith"
    print("[PASS] 5. Login with Phone Number (+14155552671) verified")

    # 6. Login using Email + Password (Admin)
    admin_login_res = client.post("/api/v1/auth/login", json={
        "identifier": "admin@quade.io",
        "password": "admin123"
    })
    assert admin_login_res.status_code == 200
    admin_token = admin_login_res.json()["access_token"]
    print("[PASS] 6. Login with Email (admin@quade.io) verified")

    # 7. Google OAuth SSO Endpoint
    google_res = client.post("/api/v1/auth/google", json={
        "credential": "verified_google_token_jordan@gmail.com",
        "role": "CLIENT"
    })
    assert google_res.status_code == 200
    assert "access_token" in google_res.json()
    print("[PASS] 7. Google OAuth 2.0 endpoint verified")

    # 8. Protected /api/v1/auth/me
    auth_headers = {"Authorization": f"Bearer {access_token}"}
    me_res = client.get("/api/v1/auth/me", headers=auth_headers)
    assert me_res.status_code == 200
    assert me_res.json()["email"] == reg_email
    print("[PASS] 8. Protected /api/v1/auth/me token authorization verified")

    # 9. Workspace & Board Hierarchy Query
    ws_res = client.get("/api/v1/workspaces", headers={"Authorization": f"Bearer {admin_token}"})
    assert ws_res.status_code == 200
    workspaces = ws_res.json()
    assert len(workspaces) > 0
    ws_id = workspaces[0]["id"]
    print(f"[PASS] 9. Workspace hierarchy verified: {workspaces[0]['name']}")

    # 10. Board Details with Groups and Items
    boards = workspaces[0]["boards"]
    assert len(boards) > 0
    board_id = boards[0]["id"]
    board_res = client.get(f"/api/v1/boards/{board_id}", headers=auth_headers)
    assert board_res.status_code == 200
    board_data = board_res.json()
    assert len(board_data["groups"]) > 0
    first_item = board_data["groups"][0]["items"][0]
    print(f"[PASS] 10. Board Engine loaded: '{board_data['name']}' with {len(board_data['groups'])} groups")

    # 11. Dynamic EAV Cell Update (PATCH JSONB value)
    patch_res = client.patch(
        f"/api/v1/items/{first_item['id']}/cells/status",
        headers=auth_headers,
        json={"value": {"status": "stuck", "label": "Stuck"}}
    )
    assert patch_res.status_code == 200
    assert patch_res.json()["value"]["status"] == "stuck"
    print("[PASS] 11. Dynamic EAV cell updated to 'Stuck' (#e2445c)")

    print("=" * 60)
    print("ALL 11 PRODUCTION ENTERPRISE TESTS PASSED WITH 100% SUCCESS!")
    print("=" * 60)

if __name__ == "__main__":
    run_production_tests()

