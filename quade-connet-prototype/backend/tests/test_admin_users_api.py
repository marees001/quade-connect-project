"""Admin User Management API test suite (Create / List / Toggle Status / Auth Login)."""
from app.models.user import User


def test_admin_create_list_status_and_login_employee(
    client, db_session, admin_headers, engineer_headers
):
    adm_uid, adm = admin_headers
    _, eng_hdr = engineer_headers

    # Give admin an organization_id to verify propagation
    adm_user = db_session.get(User, adm_uid)
    adm_user.organization_id = "org-quade-001"
    db_session.commit()

    emp_email = "new.engineer.emp@quade.io"
    emp_password = "EmployeePassword123!"

    # 1. Non-admin (Engineer) gets 403 on GET and POST /api/v1/admin/users
    assert client.get("/api/v1/admin/users", headers=eng_hdr).status_code == 403
    assert (
        client.post(
            "/api/v1/admin/users",
            json={
                "name": "Blocked Emp",
                "email": "blocked@quade.io",
                "password": emp_password,
                "role": "engineer",
            },
            headers=eng_hdr,
        ).status_code
        == 403
    )

    # 2. Admin can create an employee; organization_id & is_verified=True are set automatically
    created = client.post(
        "/api/v1/admin/users",
        json={
            "name": "Liam Drafter",
            "email": emp_email,
            "password": emp_password,
            "role": "engineer",
            "phone": "+15559990011",
        },
        headers=adm,
    )
    assert created.status_code in (200, 201), created.text
    emp_data = created.json()
    assert emp_data["email"] == emp_email
    assert emp_data["role"] == "engineer"
    assert emp_data["is_active"] is True
    assert emp_data["is_verified"] is True
    assert emp_data["organization_id"] == "org-quade-001"

    # 3. Admin cannot create a duplicate email (400) or a client account (400)
    dup = client.post(
        "/api/v1/admin/users",
        json={
            "name": "Duplicate Liam",
            "email": emp_email,
            "password": emp_password,
            "role": "pm",
        },
        headers=adm,
    )
    assert dup.status_code == 400

    client_role_attempt = client.post(
        "/api/v1/admin/users",
        json={
            "name": "Invalid Client",
            "email": "not.an.employee@quade.io",
            "password": emp_password,
            "role": "client",
        },
        headers=adm,
    )
    assert client_role_attempt.status_code == 400

    # 4. Newly created employee can log in immediately via POST /api/v1/auth/login
    login_res = client.post(
        "/api/v1/auth/login",
        json={"identifier": emp_email, "password": emp_password},
    )
    assert login_res.status_code == 200, login_res.text
    assert login_res.json()["access_token"]
    assert login_res.json()["user"]["email"] == emp_email

    # 5. GET /api/v1/admin/users lists internal employees and excludes clients
    employees = client.get("/api/v1/admin/users", headers=adm)
    assert employees.status_code == 200
    items = employees.json()
    assert any(u["email"] == emp_email for u in items)
    assert all(u["role"] != "client" for u in items)

    # 6. PATCH /api/v1/admin/users/{id}/status toggles active status
    deact = client.patch(
        f"/api/v1/admin/users/{emp_data['id']}/status",
        json={"is_active": False},
        headers=adm,
    )
    assert deact.status_code == 200
    assert deact.json()["is_active"] is False

    # Deactivated employee cannot log in
    blocked_login = client.post(
        "/api/v1/auth/login",
        json={"identifier": emp_email, "password": emp_password},
    )
    assert blocked_login.status_code == 403

    react = client.patch(
        f"/api/v1/admin/users/{emp_data['id']}/status",
        json={"is_active": True},
        headers=adm,
    )
    assert react.status_code == 200
    assert react.json()["is_active"] is True

    # Reset admin organization_id so other tests see default None
    adm_user.organization_id = None
    db_session.commit()
