from app.models.project import AuditEvent
from app.models.user import User, UserRole


def test_register_otp_verification_and_login_flow(client, db_session):
    email = "authflow.user@quade.io"
    phone = "+18885550101"

    # 1. Initiate registration -> returns OTP (user is NOT committed to DB yet)
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "name": "Alice Auth",
            "email": email,
            "phone": phone,
            "password": "StrongPassword99!",
            "role": "ENGINEER",
        },
    )
    assert reg.status_code == 200
    otp = reg.json()["demo_verification_code"]
    assert len(otp) == 6
    assert db_session.query(User).filter(User.email == email).first() is None

    # Wrong OTP fails
    bad_otp = client.post(
        "/api/v1/auth/verify-otp",
        json={"email": email, "otp": "000000"},
    )
    assert bad_otp.status_code == 400

    # Valid OTP verifies user, deletes OTP, and returns JWT
    verified = client.post(
        "/api/v1/auth/verify-otp",
        json={"email": email, "otp": otp},
    )
    assert verified.status_code == 200
    body = verified.json()
    assert body["token_type"] == "bearer"
    assert body["user"]["email"] == email
    assert body["user"]["role"] == "ENGINEER"
    assert body["user"]["is_verified"] is True

    # OTP replay rejected after consumption
    replay = client.post(
        "/api/v1/auth/verify-otp",
        json={"email": email, "otp": otp},
    )
    assert replay.status_code == 400

    # Duplicate email and duplicate phone registration rejected
    dup_email = client.post(
        "/api/v1/auth/register",
        json={
            "name": "Dup Email",
            "email": email,
            "phone": "+18885550199",
            "password": "StrongPassword99!",
            "role": "USER",
        },
    )
    assert dup_email.status_code == 400

    dup_phone = client.post(
        "/api/v1/auth/register",
        json={
            "name": "Dup Phone",
            "email": "another.email@quade.io",
            "phone": phone,
            "password": "StrongPassword99!",
            "role": "USER",
        },
    )
    assert dup_phone.status_code == 400

    # Login by email
    login_email = client.post(
        "/api/v1/auth/login",
        json={"identifier": email, "password": "StrongPassword99!"},
    )
    assert login_email.status_code == 200
    assert login_email.json()["access_token"]

    # Login by phone number
    login_phone = client.post(
        "/api/v1/auth/login",
        json={"identifier": phone, "password": "StrongPassword99!"},
    )
    assert login_phone.status_code == 200
    assert login_phone.json()["user"]["email"] == email

    # Wrong password -> 401; unknown identifier -> 404
    wrong_pw = client.post(
        "/api/v1/auth/login",
        json={"identifier": email, "password": "WrongPassword!"},
    )
    assert wrong_pw.status_code == 401

    unknown = client.post(
        "/api/v1/auth/login",
        json={"identifier": "nobody@quade.io", "password": "StrongPassword99!"},
    )
    assert unknown.status_code == 404


def test_resend_otp_and_disabled_account_login(client, db_session):
    email = "resend.tester@quade.io"
    phone = "+18885550202"

    # Unknown resend fails cleanly
    missing = client.post("/api/v1/auth/resend-otp", json={"email": "missing@quade.io"})
    assert missing.status_code == 400

    # Initiate registration and get first OTP
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "name": "Resend Tester",
            "email": email,
            "phone": phone,
            "password": "StrongPassword99!",
            "role": "ADMIN",
        },
    )
    assert reg.status_code == 200
    old_otp = reg.json()["demo_verification_code"]

    # Rotate OTP via /resend-otp
    resent = client.post("/api/v1/auth/resend-otp", json={"email": email})
    assert resent.status_code == 200
    new_otp = resent.json()["demo_verification_code"]
    assert len(new_otp) == 6

    # Old OTP no longer works if rotated; verify with new OTP succeeds
    if new_otp != old_otp:
        old_attempt = client.post("/api/v1/auth/verify-otp", json={"email": email, "otp": old_otp})
        assert old_attempt.status_code == 400

    verified = client.post("/api/v1/auth/verify-otp", json={"email": email, "otp": new_otp})
    assert verified.status_code == 200
    uid = verified.json()["user"]["id"]

    # Disabled user cannot log in
    user = db_session.query(User).filter(User.id == uid).first()
    user.is_active = False
    db_session.commit()
    try:
        blocked = client.post(
            "/api/v1/auth/login",
            json={"identifier": email, "password": "StrongPassword99!"},
        )
        assert blocked.status_code == 403
    finally:
        user.is_active = True
        db_session.commit()


def test_me_refresh_and_logout_lifecycle(client, db_session, make_user_headers):
    uid, headers = make_user_headers("refresh.tester@quade.io", UserRole.PROJECT_MANAGER)

    # Unauthenticated calls fail
    assert client.get("/api/v1/auth/me").status_code == 401
    assert client.get("/api/v1/auth/me", headers={"Authorization": "Bearer invalid.jwt.token"}).status_code == 401
    assert client.post("/api/v1/auth/refresh").status_code == 401
    assert client.post("/api/v1/auth/logout").status_code == 401

    # Valid /auth/me
    me = client.get("/api/v1/auth/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["id"] == uid
    assert me.json()["role"] == "PROJECT_MANAGER"

    # Refresh issues a valid JWT usable against /auth/me
    ref = client.post("/api/v1/auth/refresh", headers=headers)
    assert ref.status_code == 200
    new_token = ref.json()["access_token"]
    me_after = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {new_token}"})
    assert me_after.status_code == 200
    assert me_after.json()["id"] == uid

    # Logout records audit event
    lo = client.post("/api/v1/auth/logout", headers={"Authorization": f"Bearer {new_token}"})
    assert lo.status_code == 200
    assert lo.json()["success"] is True

    audit = (
        db_session.query(AuditEvent)
        .filter(AuditEvent.actor_id == uid, AuditEvent.action == "auth.logout")
        .first()
    )
    assert audit is not None

    # Inactive account cannot refresh
    user = db_session.query(User).filter(User.id == uid).first()
    user.is_active = False
    db_session.commit()
    try:
        disabled_ref = client.post("/api/v1/auth/refresh", headers=headers)
        assert disabled_ref.status_code == 403
    finally:
        user.is_active = True
        db_session.commit()


def test_google_oauth_login_provisions_and_reuses_user(client, db_session):
    email = "sso.architect@example.com"
    first = client.post(
        "/api/v1/auth/google",
        json={"credential": "mock-google-cred", "email": email, "name": "SSO Architect", "role": "CLIENT"},
    )
    assert first.status_code == 200
    data1 = first.json()
    assert data1["user"]["email"] == email
    assert data1["user"]["role"] == "CLIENT"
    assert data1["user"]["is_verified"] is True

    second = client.post(
        "/api/v1/auth/google",
        json={"credential": "mock-google-cred", "email": email},
    )
    assert second.status_code == 200
    assert second.json()["user"]["id"] == data1["user"]["id"]
    assert db_session.query(User).filter(User.email == email).count() == 1
