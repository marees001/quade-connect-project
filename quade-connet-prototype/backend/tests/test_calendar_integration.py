"""Acceptance tests for One-Way Calendar Plugins (Google Calendar & Outlook)."""

import uuid
from datetime import date, datetime, timedelta, timezone
from unittest.mock import patch

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.crypto import decrypt_secret, encrypt_secret
from app.core.database import Base
from app.models.audit_event import AuditEvent
from app.models.calendar import CalendarConnection, CalendarEventLink, CalendarOAuthState
from app.models.operations import WorkOrder
from app.models.project import Customer, Project
from app.models.user import User, UserRole
from app.services.calendar_sync_service import (
    GOOGLE_SCOPES,
    OUTLOOK_SCOPES,
    build_event_title,
    create_oauth_auth_url,
    disconnect_calendar,
    sync_connection_push_only,
)


def _make_session():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    return sessionmaker(bind=engine)()


def _create_user(db, email: str, phone: str, tz: str = "America/New_York") -> User:
    u = User(
        id=str(uuid.uuid4()),
        name=email.split("@")[0],
        email=email,
        phone=phone,
        password_hash="hashed",
        role=UserRole.ENGINEER,
        is_verified=True,
        is_active=True,
        timezone=tz,
    )
    db.add(u)
    db.commit()
    return u


def test_minimal_oauth_scopes_and_csrf_state():
    db = _make_session()
    user = _create_user(db, "eng1@quade.io", "+10000000001")

    g = create_oauth_auth_url(db, user, "google")
    assert "calendar.events" in g["auth_url"]
    assert "calendar.readonly" not in g["auth_url"]
    assert GOOGLE_SCOPES == ["https://www.googleapis.com/auth/calendar.events"]

    o = create_oauth_auth_url(db, user, "outlook")
    assert "Calendars.ReadWrite" in o["auth_url"]
    assert OUTLOOK_SCOPES == ["Calendars.ReadWrite"]

    states = db.query(CalendarOAuthState).filter(CalendarOAuthState.user_id == user.id).all()
    assert len(states) == 2


def test_token_encryption_title_privacy_dedupe_and_completion_delete():
    db = _make_session()
    user_a = _create_user(db, "a@quade.io", "+10000000002")
    user_b = _create_user(db, "b@quade.io", "+10000000003")

    raw_token = "ya29.super-secret-access-token"
    conn = CalendarConnection(
        user_id=user_a.id,
        provider="google",
        encrypted_access_token=encrypt_secret(raw_token),
        encrypted_refresh_token=encrypt_secret("1//refresh-secret"),
        token_expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
        scopes=GOOGLE_SCOPES,
        include_project_name=False,
        include_client_name=False,
    )
    db.add(conn)
    db.commit()

    # Tokens encrypted at rest
    assert conn.encrypted_access_token != raw_token
    assert decrypt_secret(conn.encrypted_access_token) == raw_token

    # Privacy defaults: never leak project or client name by default
    assert build_event_title("Work Order due", conn, "Oasis HQ", "Acme Corp") == "QUADE: Work Order due"
    conn.include_project_name = True
    assert build_event_title("Work Order due", conn, "Oasis HQ", "Acme Corp") == "QUADE: Work Order due (Oasis HQ)"
    conn.include_client_name = True
    assert (
        build_event_title("Work Order due", conn, "Oasis HQ", "Acme Corp")
        == "QUADE: Work Order due (Oasis HQ - Acme Corp)"
    )
    conn.include_project_name = False
    conn.include_client_name = False
    db.commit()

    cust = Customer(id=str(uuid.uuid4()), name="Acme Corp", customer_code="ACME-01", email="acme@example.com")
    db.add(cust)
    proj = Project(id=str(uuid.uuid4()), project_number="PRJ-001", name="Oasis HQ", customer_id=cust.id)
    db.add(proj)
    wo = WorkOrder(
        id=str(uuid.uuid4()),
        wo_number="WO-001",
        project_id=proj.id,
        title="Reception Desk",
        scope="3D & 2D",
        status="In Progress",
        due_date=date(2026, 12, 15),
        assigned_to=user_a.id,
    )
    db.add(wo)
    db.commit()

    pushed_calls = []
    deleted_calls = []

    def fake_push(provider, access_token, title, start_iso, end_iso, tz_name, external_event_id=None):
        pushed_calls.append((title, external_event_id))
        return external_event_id or "ext-evt-101"

    def fake_delete(provider, access_token, external_event_id):
        deleted_calls.append(external_event_id)

    with patch("app.services.calendar_sync_service._push_event_to_provider", side_effect=fake_push), patch(
        "app.services.calendar_sync_service._delete_event_from_provider", side_effect=fake_delete
    ):
        # First push creates 1 event
        res1 = sync_connection_push_only(db, conn)
        assert res1["created"] == 1
        assert pushed_calls[-1][0] == "QUADE: Work Order due"
        assert db.query(CalendarEventLink).count() == 1

        # Second push with no changes skips (no duplicates)
        res2 = sync_connection_push_only(db, conn)
        assert res2["created"] == 0
        assert res2["skipped"] == 1
        assert db.query(CalendarEventLink).count() == 1

        # Completing work order deletes pushed event
        wo.status = "Completed"
        db.commit()
        res3 = sync_connection_push_only(db, conn)
        assert res3["deleted"] == 1
        assert deleted_calls == ["ext-evt-101"]
        assert db.query(CalendarEventLink).count() == 0

    # User B cannot disconnect User A's connection
    removed_by_b = disconnect_calendar(db, user_b)
    assert removed_by_b == 0
    assert db.query(CalendarConnection).count() == 1

    # User A disconnecting deletes tokens and logs audit event
    removed_by_a = disconnect_calendar(db, user_a)
    assert removed_by_a == 1
    assert db.query(CalendarConnection).count() == 0
    audit = db.query(AuditEvent).filter(AuditEvent.action == "calendar.disconnected").first()
    assert audit is not None
    assert audit.actor_id == user_a.id
