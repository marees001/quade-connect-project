"""
Phase 9 Verification Tests:
- Part 2: Snap Shorts (POST/GET /api/v1/feed/snap), Daily Quote (/api/v1/engagement/quote), Achievements (/api/v1/engagement/achievements)
- Part 3 (9.1): Daily Logs check-in, today, check-out (POST/GET /api/v1/employee/daily-log/*)
- Part 4 (9.2): Employee KPI Engine (/api/v1/analytics/employee-kpi/{user_id}, /api/v1/analytics/all-employees-kpi)
- Part 5 (9.3): Bluebeam Studio Deep-Link generator (/api/v1/bluebeam/deep-link)
"""

import uuid

from fastapi.testclient import TestClient

from app.core.database import SessionLocal
from app.core.security import create_access_token, get_password_hash
from app.main import app
from app.models.employee import DailyLog, SnapShort
from app.models.user import User, UserRole

client = TestClient(app)


def _make_user(db, *, role: UserRole, org_id: str, name: str, error_count: int = 0):
    uid = str(uuid.uuid4())
    u = User(
        id=uid,
        name=name,
        email=f"p9_{uid[:8]}@quade.test",
        phone=f"+1666{uid[:7]}",
        password_hash=get_password_hash("TestPass123!"),
        role=role,
        organization_id=org_id,
        is_verified=True,
        is_active=True,
        error_count=error_count,
    )
    db.add(u)
    db.flush()
    tok = create_access_token(data={"sub": u.id, "role": u.role.value, "org_id": org_id})
    return u, {"Authorization": f"Bearer {tok}"}


def test_phase9_daily_logs_engagement_kpi_and_bluebeam():
    db = SessionLocal()
    org_id = f"org-p9-{uuid.uuid4().hex[:8]}"
    try:
        admin, hdr_admin = _make_user(db, role=UserRole.ADMIN, org_id=org_id, name="Admin P9")
        eng, hdr_eng = _make_user(db, role=UserRole.ENGINEER, org_id=org_id, name="Eng P9", error_count=2)
        db.commit()

        # 1. Daily Quote & Achievements
        rq = client.get("/api/v1/engagement/quote", headers=hdr_eng)
        assert rq.status_code == 200
        assert "text" in rq.json() and "author" in rq.json()

        ra = client.get("/api/v1/engagement/achievements", headers=hdr_eng)
        assert ra.status_code == 200
        assert "unlocked" in ra.json()

        # 2. Snap Shorts POST + GET
        rs_post = client.post(
            "/api/v1/feed/snap",
            json={"content": "Finished A-101 elevations ahead of schedule!"},
            headers=hdr_eng,
        )
        assert rs_post.status_code == 201
        rs_get = client.get("/api/v1/feed/snap", headers=hdr_admin)
        assert rs_get.status_code == 200
        assert any("A-101 elevations" in s["content"] for s in rs_get.json()["items"])

        # 3. Daily Log Check-In -> Today -> Check-Out
        r_today0 = client.get("/api/v1/employee/daily-log/today", headers=hdr_eng)
        assert r_today0.status_code == 200
        assert r_today0.json()["exists"] is False

        r_in = client.post(
            "/api/v1/employee/daily-log/check-in",
            json={"morning_plan": "Complete Reception Desk 3D & Internal QC"},
            headers=hdr_eng,
        )
        assert r_in.status_code == 201
        assert r_in.json()["status"] == "Working"

        r_today1 = client.get("/api/v1/employee/daily-log/today", headers=hdr_eng)
        assert r_today1.status_code == 200
        assert r_today1.json()["exists"] is True

        r_out = client.post(
            "/api/v1/employee/daily-log/check-out",
            json={"eod_summary": "Uploaded A-101 to QC", "incomplete_reason": "Client Delay"},
            headers=hdr_eng,
        )
        assert r_out.status_code == 200
        assert r_out.json()["status"] == "Completed"
        assert r_out.json()["incomplete_reason"] == "Client Delay"

        # 4. Employee KPI Engine (Admin allowed, Engineer blocked)
        assert client.get(f"/api/v1/analytics/employee-kpi/{eng.id}", headers=hdr_eng).status_code == 403
        rk = client.get(f"/api/v1/analytics/employee-kpi/{eng.id}", headers=hdr_admin)
        assert rk.status_code == 200
        kpi = rk.json()
        assert kpi["login_streak"] >= 1
        assert kpi["error_count"] == 2
        assert 0.0 <= kpi["kpi_score"] <= 100.0

        r_all = client.get("/api/v1/analytics/all-employees-kpi", headers=hdr_admin)
        assert r_all.status_code == 200
        assert any(e["user_id"] == eng.id for e in r_all.json()["employees"])

        # 5. Bluebeam Deep Link
        rb = client.get(
            "/api/v1/bluebeam/deep-link",
            params={"file_url": "https://s3.amazonaws.com/quade-prod/A-101.pdf"},
            headers=hdr_eng,
        )
        assert rb.status_code == 200
        assert rb.json()["deep_link"].startswith("bluebeam://open?file=")
    finally:
        db.rollback()
        db.query(DailyLog).filter(DailyLog.user_id.in_([admin.id, eng.id])).delete(synchronize_session=False)
        db.query(SnapShort).filter(SnapShort.organization_id == org_id).delete(synchronize_session=False)
        db.query(User).filter(User.organization_id == org_id).delete(synchronize_session=False)
        db.commit()
        db.close()
