"""Stage 7 tests for Work Orders and Tasks APIs."""
import uuid
from app.core.security import create_access_token, get_password_hash as hash_password
from app.models.notification import Notification
from app.models.project import Customer, Project, ProjectMember, ProjectRole, ProjectStatus
from app.models.user import User, UserRole


def _seed_stage7_team(db_session):
    tag = uuid.uuid4().hex[:6].upper()
    pm = User(
        name="PM Sarah",
        email=f"pm.{tag}@quade.test",
        phone=f"5551{tag}",
        role=UserRole.PROJECT_MANAGER,
        password_hash=hash_password("Pass123!"),
        organization_id="quade-org",
        is_verified=True,
        is_active=True,
    )
    eng1 = User(
        name="David Chen",
        email=f"david.{tag}@quade.test",
        phone=f"5552{tag}",
        role=UserRole.ENGINEER,
        password_hash=hash_password("Pass123!"),
        organization_id="quade-org",
        is_verified=True,
        is_active=True,
    )
    eng2 = User(
        name="Elena Ross",
        email=f"elena.{tag}@quade.test",
        phone=f"5553{tag}",
        role=UserRole.ENGINEER,
        password_hash=hash_password("Pass123!"),
        organization_id="quade-org",
        is_verified=True,
        is_active=True,
    )
    db_session.add_all([pm, eng1, eng2])
    db_session.flush()

    cust = Customer(
        name="Stage 7 Client Corp",
        customer_code=f"CUST-{tag}",
    )
    db_session.add(cust)
    db_session.flush()

    proj = Project(
        project_number=f"QC-{tag}",
        customer_id=cust.id,
        name="Executive Millwork Build",
        status=ProjectStatus.EXECUTION,
        review_status="In_Progress",
        workflow_state="In_Progress",
        organization_id="quade-org",
        manager_id=pm.id,
    )
    db_session.add(proj)
    db_session.flush()

    db_session.add_all(
        [
            ProjectMember(
                project_id=proj.id,
                user_id=pm.id,
                project_role=ProjectRole.MANAGER,
                is_active=True,
            ),
            ProjectMember(
                project_id=proj.id,
                user_id=eng1.id,
                project_role=ProjectRole.ENGINEER,
                is_active=True,
            ),
            ProjectMember(
                project_id=proj.id,
                user_id=eng2.id,
                project_role=ProjectRole.ENGINEER,
                is_active=True,
            ),
        ]
    )
    db_session.commit()
    return proj, pm, eng1, eng2


def _auth(user: User) -> dict[str, str]:
    token = create_access_token(
        data={"sub": user.id, "role": user.role.value, "email": user.email}
    )
    return {"Authorization": f"Bearer {token}"}


def test_pm_can_create_work_order_and_engineer_cannot(client, db_session):
    proj, pm, eng1, _ = _seed_stage7_team(db_session)

    # Engineer cannot create a work order (403)
    res_eng = client.post(
        f"/api/v1/projects/{proj.id}/work-orders",
        json={
            "title": "CNC Fabrication Phase 1",
            "description": "Millwork panels & framing",
            "due_date": "2026-12-15",
        },
        headers=_auth(eng1),
    )
    assert res_eng.status_code == 403

    # PM can create a work order
    res_pm = client.post(
        f"/api/v1/projects/{proj.id}/work-orders",
        json={
            "title": "CNC Fabrication Phase 1",
            "description": "Millwork panels & framing",
            "due_date": "2026-12-15",
        },
        headers=_auth(pm),
    )
    assert res_pm.status_code == 201
    body = res_pm.json()
    assert body["title"] == "CNC Fabrication Phase 1"
    assert body["status"] == "Draft"
    assert body["work_order_number"] == f"WO-{proj.project_number}-01"
    assert body["total_tasks"] == 0
    assert body["completed_tasks"] == 0


def test_pm_can_assign_task_and_engineer_updates_only_own_task(client, db_session):
    proj, pm, eng1, eng2 = _seed_stage7_team(db_session)

    wo = client.post(
        f"/api/v1/projects/{proj.id}/work-orders",
        json={
            "title": "Shop Drawings & CAD",
            "description": "Detailed joinery shop drawings",
            "due_date": "2026-12-20",
        },
        headers=_auth(pm),
    ).json()

    # PM assigns a task to David Chen (eng1)
    task_res = client.post(
        f"/api/v1/work-orders/{wo['id']}/tasks",
        json={
            "title": "Draft Reception Desk Elevation",
            "description": "Include veneer grain direction and LED recess",
            "assigned_user_id": eng1.id,
            "due_date": "2026-12-10",
            "estimated_hours": 8.5,
        },
        headers=_auth(pm),
    )
    assert task_res.status_code == 201
    task = task_res.json()
    assert task["status"] == "Todo"
    assert task["assigned_user_id"] == eng1.id
    assert task["assigned_user_name"] == "David Chen"

    # Notification sent to assigned engineer
    notif = (
        db_session.query(Notification)
        .filter(Notification.user_id == eng1.id, Notification.type == "task_assigned")
        .first()
    )
    assert notif is not None

    # Another engineer (eng2) cannot update eng1's task (403)
    forbidden_res = client.patch(
        f"/api/v1/tasks/{task['id']}",
        json={"status": "In Progress"},
        headers=_auth(eng2),
    )
    assert forbidden_res.status_code == 403

    # Assigned engineer (eng1) can update their task status and notes
    done_res = client.patch(
        f"/api/v1/tasks/{task['id']}",
        json={"status": "Done", "notes": "Completed CAD elevation and uploaded rev A."},
        headers=_auth(eng1),
    )
    assert done_res.status_code == 200
    updated_task = done_res.json()
    assert updated_task["status"] == "Done"
    assert updated_task["notes"] == "Completed CAD elevation and uploaded rev A."
    assert updated_task["completed_at"] is not None

    # PM receives task completion notification
    pm_notif = (
        db_session.query(Notification)
        .filter(Notification.user_id == pm.id, Notification.type == "task_completed")
        .first()
    )
    assert pm_notif is not None

    # Work order list reflects 1/1 completed tasks (100%)
    wo_list = client.get(
        f"/api/v1/projects/{proj.id}/work-orders",
        headers=_auth(eng1),
    ).json()
    assert len(wo_list) == 1
    assert wo_list[0]["total_tasks"] == 1
    assert wo_list[0]["completed_tasks"] == 1
    assert wo_list[0]["progress_percent"] == 100
