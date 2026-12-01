"""
Phase 7 Verification Tests:
- Real SQLAlchemy aggregations on:
  - GET /api/v1/analytics/profitability
  - GET /api/v1/analytics/engineer-performance
  - GET /api/v1/analytics/qc-insights
- Strict RBAC: Admin & Product Engineer allowed (200); Engineer, QC, Client denied (403).
- Strict multi-tenant organization_id isolation.
- Notification Center PATCH /api/v1/notifications/{id}/read support.
"""

import json
import uuid

from fastapi.testclient import TestClient

from app.core.database import SessionLocal
from app.core.security import create_access_token, get_password_hash
from app.main import app
from app.models.audit_event import AuditEvent
from app.models.employee import AIDrawingInspection
from app.models.notification import Notification
from app.models.operations import TimeLog, WorkOrder, WorkOrderBreakdown
from app.models.project import Project
from app.models.user import User, UserRole

client = TestClient(app)


def _create_user(db, *, role: UserRole, org_id: str, name: str) -> tuple[User, dict]:
    uid = str(uuid.uuid4())
    user = User(
        id=uid,
        name=name,
        email=f"p7_{uid[:8]}@quade.test",
        phone=f"+1555{uid[:7]}",
        password_hash=get_password_hash("TestPass123!"),
        role=role,
        organization_id=org_id,
        is_verified=True,
        is_active=True,
    )
    db.add(user)
    db.flush()
    token = create_access_token(data={"sub": user.id, "role": user.role.value, "org_id": org_id})
    return user, {"Authorization": f"Bearer {token}"}


def test_phase7_analytics_rbac_and_aggregations():
    db = SessionLocal()
    org_a = f"org-p7-a-{uuid.uuid4().hex[:8]}"
    org_b = f"org-p7-b-{uuid.uuid4().hex[:8]}"

    try:
        admin_a, hdr_admin = _create_user(db, role=UserRole.ADMIN, org_id=org_a, name="Admin A")
        pe_a, hdr_pe = _create_user(db, role=UserRole.PRODUCT_ENGINEER, org_id=org_a, name="PE A")
        eng1, hdr_eng = _create_user(db, role=UserRole.ENGINEER, org_id=org_a, name="Alice Eng")
        eng2, _ = _create_user(db, role=UserRole.ENGINEER, org_id=org_a, name="Bob Eng")
        qc_a, hdr_qc = _create_user(db, role=UserRole.QC_REVIEWER, org_id=org_a, name="QC Reviewer A")
        client_a, hdr_client = _create_user(db, role=UserRole.CLIENT, org_id=org_a, name="Client A")

        # Separate tenant user & project to confirm tenant isolation
        admin_b, hdr_admin_b = _create_user(db, role=UserRole.ADMIN, org_id=org_b, name="Admin B")
        proj_b = Project(
            id=str(uuid.uuid4()),
            project_number=f"PRJ-B-{uuid.uuid4().hex[:6]}",
            customer_id=admin_b.id,
            name="Tenant B Secret Tower",
            organization_id=org_b,
            status="In Progress",
        )
        db.add(proj_b)
        db.flush()
        wo_b = WorkOrder(
            id=str(uuid.uuid4()),
            project_id=proj_b.id,
            organization_id=org_b,
            wo_number=f"WO-B-{uuid.uuid4().hex[:6]}",
            scope="Secret Millwork",
            eng_estimated_hours=500.0,
            qc_estimated_hours=100.0,
            actual_hours=200.0,
        )
        db.add(wo_b)

        # Org A Projects & Work Orders
        proj_1 = Project(
            id=str(uuid.uuid4()),
            project_number=f"PRJ-A1-{uuid.uuid4().hex[:6]}",
            customer_id=client_a.id,
            name="Alpha Millwork Tower",
            organization_id=org_a,
            status="In Progress",
        )
        proj_2 = Project(
            id=str(uuid.uuid4()),
            project_number=f"PRJ-A2-{uuid.uuid4().hex[:6]}",
            customer_id=client_a.id,
            name="Beta Reception Suite",
            organization_id=org_a,
            status="In Progress",
        )
        db.add_all([proj_1, proj_2])
        db.flush()

        # WO1: Est = 8 + 2 = 10h, Actual TimeLog = 8h (eng1), Approved
        wo1 = WorkOrder(
            id=str(uuid.uuid4()),
            project_id=proj_1.id,
            organization_id=org_a,
            wo_number=f"WO-A1-{uuid.uuid4().hex[:6]}",
            scope="Reception Desk",
            status="Approved",
            eng_status="Completed",
            qc_status="Approved",
            assigned_engineer_id=eng1.id,
            eng_estimated_hours=8.0,
            qc_estimated_hours=2.0,
            qc_actual_hours=1.5,
        )
        # WO2: Est = 12 + 3 = 15h, Actual TimeLog = 12h (eng2), Rejected
        wo2 = WorkOrder(
            id=str(uuid.uuid4()),
            project_id=proj_2.id,
            organization_id=org_a,
            wo_number=f"WO-A2-{uuid.uuid4().hex[:6]}",
            scope="Conference Wall Paneling",
            status="Rejected",
            eng_status="In Progress",
            qc_status="Rejected",
            assigned_engineer_id=eng2.id,
            eng_estimated_hours=12.0,
            qc_estimated_hours=3.0,
            qc_actual_hours=2.5,
        )
        db.add_all([wo1, wo2])
        db.flush()

        # Breakdown tasks
        bd1 = WorkOrderBreakdown(
            id=str(uuid.uuid4()),
            work_order_id=wo1.id,
            category="engineering",
            task_name="3D Creation",
            assigned_engineer_id=eng1.id,
            status="Completed",
        )
        bd2 = WorkOrderBreakdown(
            id=str(uuid.uuid4()),
            work_order_id=wo1.id,
            category="engineering",
            task_name="2D Elevation",
            assigned_engineer_id=eng1.id,
            status="Completed",
        )
        db.add_all([bd1, bd2])

        # TimeLogs: eng1 = 8h on proj_1, eng2 = 12h on proj_2 => Total Est = 25h, Total Act = 20h => Efficiency = 125.0%
        tl1 = TimeLog(
            id=str(uuid.uuid4()),
            project_id=proj_1.id,
            organization_id=org_a,
            work_order_id=wo1.id,
            user_id=eng1.id,
            hours=8.0,
            is_running=False,
        )
        tl2 = TimeLog(
            id=str(uuid.uuid4()),
            project_id=proj_2.id,
            organization_id=org_a,
            work_order_id=wo2.id,
            user_id=eng2.id,
            hours=12.0,
            is_running=False,
        )
        db.add_all([tl1, tl2])

        # QC Rejection Audit Event & Failed Rules Inspection
        db.add(
            AuditEvent(
                id=str(uuid.uuid4()),
                entity_type="work_order",
                entity_id=wo2.id,
                project_id=proj_2.id,
                action="QC_AUTOMATION_REJECTED",
                actor_id=qc_a.id,
            )
        )
        db.add(
            AIDrawingInspection(
                id=str(uuid.uuid4()),
                work_order_id=wo2.id,
                model_id="QC-Rejection-Redlines",
                missing_annotations_json=json.dumps(
                    [
                        {"rule_id": "R2", "condition": "Cross-Sheet Consistency"},
                        {"rule_id": "R2", "condition": "Cross-Sheet Consistency"},
                        {"rule_id": "R5", "condition": "Scale Annotation"},
                    ]
                ),
            )
        )

        # Notification for PATCH read verification
        notif = Notification(
            id=str(uuid.uuid4()),
            user_id=eng2.id,
            type="qc_rejected",
            title="Drawing Rejected by QC",
            message="Click to view redlines.",
            entity_type="work_order",
            entity_id=wo2.id,
            action_url=f"/engineer/work-orders/{wo2.id}",
            is_read=False,
        )
        db.add(notif)
        db.commit()

        # 1. RBAC checks: Engineer, QC, Client MUST receive 403 on all 3 analytics endpoints
        for endpoint in (
            "/api/v1/analytics/profitability",
            "/api/v1/analytics/engineer-performance",
            "/api/v1/analytics/qc-insights",
        ):
            assert client.get(endpoint, headers=hdr_eng).status_code == 403
            assert client.get(endpoint, headers=hdr_qc).status_code == 403
            assert client.get(endpoint, headers=hdr_client).status_code == 403
            assert client.get(endpoint, headers=hdr_pe).status_code == 200
            assert client.get(endpoint, headers=hdr_admin).status_code == 200

        # 2. Verify Profitability math + tenant isolation
        r_prof = client.get("/api/v1/analytics/profitability", headers=hdr_admin)
        assert r_prof.status_code == 200
        prof = r_prof.json()
        assert prof["total_estimated_hours"] == 25.0
        assert prof["total_actual_hours"] == 20.0
        assert prof["efficiency_ratio"] == 125.0
        proj_names = [p["project_name"] for p in prof["project_profitability"]]
        assert "Alpha Millwork Tower" in proj_names
        assert "Beta Reception Suite" in proj_names
        assert "Tenant B Secret Tower" not in proj_names

        # 3. Verify Engineer Performance sorting & stats
        r_perf = client.get("/api/v1/analytics/engineer-performance", headers=hdr_pe)
        assert r_perf.status_code == 200
        stats = r_perf.json()["engineer_stats"]
        assert len(stats) == 2
        # Sorted by total_hours_logged descending => Bob (12h) first, Alice (8h) second
        assert stats[0]["name"] == "Bob Eng"
        assert stats[0]["total_hours_logged"] == 12.0
        assert stats[0]["qc_rejections"] == 1
        assert stats[1]["name"] == "Alice Eng"
        assert stats[1]["total_hours_logged"] == 8.0
        assert stats[1]["total_tasks_completed"] == 3  # 2 completed breakdowns + 1 completed WO
        assert stats[1]["qc_rejections"] == 0

        # 4. Verify QC Insights
        r_qc = client.get("/api/v1/analytics/qc-insights", headers=hdr_admin)
        assert r_qc.status_code == 200
        qc_data = r_qc.json()
        assert qc_data["total_work_orders"] == 2
        assert qc_data["rejected_work_orders"] == 1
        assert qc_data["rejection_rate"] == 50.0
        assert qc_data["avg_time_in_qc"] == 2.0  # avg(1.5, 2.5)
        assert qc_data["top_failed_rules"][0]["rule_id"] == "R2"
        assert qc_data["top_failed_rules"][0]["count"] == 2

        # 5. Verify Tenant B sees only its own project
        r_prof_b = client.get("/api/v1/analytics/profitability", headers=hdr_admin_b)
        assert r_prof_b.status_code == 200
        assert r_prof_b.json()["total_estimated_hours"] == 600.0
        assert len(r_prof_b.json()["project_profitability"]) == 1

        # 6. Verify PATCH /api/v1/notifications/{id}/read marks notification as read
        r_patch = client.patch(
            f"/api/v1/notifications/{notif.id}/read",
            headers={"Authorization": f"Bearer {create_access_token(data={'sub': eng2.id, 'role': eng2.role.value, 'org_id': org_a})}"},
        )
        assert r_patch.status_code == 200
        assert r_patch.json()["is_read"] is True

    finally:
        # Clean up test records
        db.rollback()
        db.query(Notification).filter(Notification.title == "Drawing Rejected by QC").delete()
        for oid in (org_a, org_b):
            wos = db.query(WorkOrder.id).filter(WorkOrder.organization_id == oid).all()
            wo_ids = [w[0] for w in wos]
            if wo_ids:
                db.query(AuditEvent).filter(AuditEvent.entity_id.in_(wo_ids)).delete(synchronize_session=False)
                db.query(AIDrawingInspection).filter(AIDrawingInspection.work_order_id.in_(wo_ids)).delete(synchronize_session=False)
                db.query(WorkOrderBreakdown).filter(WorkOrderBreakdown.work_order_id.in_(wo_ids)).delete(synchronize_session=False)
                db.query(TimeLog).filter(TimeLog.work_order_id.in_(wo_ids)).delete(synchronize_session=False)
                db.query(WorkOrder).filter(WorkOrder.id.in_(wo_ids)).delete(synchronize_session=False)
            db.query(Project).filter(Project.organization_id == oid).delete()
            db.query(User).filter(User.organization_id == oid).delete()
        db.commit()
        db.close()
