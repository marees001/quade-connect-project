"""Stage 7 tests for Engineer Dashboard (/api/v1/engineer/my-tasks)."""
from app.core.security import create_access_token, get_password_hash as hash_password
from app.models.project import Customer, Project, ProjectMember, ProjectRole, ProjectStatus
from app.models.user import User, UserRole


def _auth(user: User) -> dict[str, str]:
    token = create_access_token(
        data={"sub": user.id, "role": user.role.value, "email": user.email}
    )
    return {"Authorization": f"Bearer {token}"}


def test_engineer_sees_only_their_assigned_tasks(client, db_session):
    pm = User(
        name="PM Lead",
        email="pm.dash@quade.test",
        phone="5550702001",
        role=UserRole.PROJECT_MANAGER,
        password_hash=hash_password("Pass123!"),
        organization_id="quade-org",
        is_verified=True,
        is_active=True,
    )
    david = User(
        name="David Chen",
        email="david.dash@quade.test",
        phone="5550702002",
        role=UserRole.ENGINEER,
        password_hash=hash_password("Pass123!"),
        organization_id="quade-org",
        is_verified=True,
        is_active=True,
    )
    other_eng = User(
        name="Marco Silva",
        email="marco.dash@quade.test",
        phone="5550702003",
        role=UserRole.ENGINEER,
        password_hash=hash_password("Pass123!"),
        organization_id="quade-org",
        is_verified=True,
        is_active=True,
    )
    db_session.add_all([pm, david, other_eng])
    db_session.flush()

    cust = Customer(
        name="Skyline Properties",
        customer_code="CUST-S7-02",
    )
    db_session.add(cust)
    db_session.flush()

    proj = Project(
        project_number="QC-702",
        customer_id=cust.id,
        name="Skyline Lobby Millwork",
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
            ProjectMember(project_id=proj.id, user_id=pm.id, project_role=ProjectRole.MANAGER, is_active=True),
            ProjectMember(project_id=proj.id, user_id=david.id, project_role=ProjectRole.ENGINEER, is_active=True),
            ProjectMember(project_id=proj.id, user_id=other_eng.id, project_role=ProjectRole.ENGINEER, is_active=True),
        ]
    )
    db_session.commit()

    wo = client.post(
        f"/api/v1/projects/{proj.id}/work-orders",
        json={
            "title": "Wall Cladding Assembly",
            "description": "Acoustic walnut slats",
            "due_date": "2026-12-28",
        },
        headers=_auth(pm),
    ).json()

    # Assign 2 tasks to David Chen and 1 task to Marco Silva
    t1 = client.post(
        f"/api/v1/work-orders/{wo['id']}/tasks",
        json={
            "title": "Prepare CNC Cut List",
            "description": "Panel nesting for walnut sheets",
            "assigned_user_id": david.id,
            "due_date": "2026-12-18",
            "estimated_hours": 6.0,
        },
        headers=_auth(pm),
    ).json()
    t2 = client.post(
        f"/api/v1/work-orders/{wo['id']}/tasks",
        json={
            "title": "Verify Acoustic Backing Specs",
            "description": "Check fire-rating compliance",
            "assigned_user_id": david.id,
            "due_date": "2026-12-19",
            "estimated_hours": 4.0,
        },
        headers=_auth(pm),
    ).json()
    client.post(
        f"/api/v1/work-orders/{wo['id']}/tasks",
        json={
            "title": "Marco Exclusive Task",
            "description": "Edge banding schedule",
            "assigned_user_id": other_eng.id,
            "due_date": "2026-12-21",
            "estimated_hours": 5.0,
        },
        headers=_auth(pm),
    )

    # Move David's second task to In Progress
    client.patch(
        f"/api/v1/tasks/{t2['id']}",
        json={"status": "In Progress"},
        headers=_auth(david),
    )

    res = client.get("/api/v1/engineer/my-tasks", headers=_auth(david))
    assert res.status_code == 200
    data = res.json()

    assert data["total"] == 2
    assert len(data["Todo"]) == 1
    assert len(data["In Progress"]) == 1
    assert len(data["Done"]) == 0

    todo_task = data["Todo"][0]
    assert todo_task["id"] == t1["id"]
    assert todo_task["title"] == "Prepare CNC Cut List"
    assert todo_task["project_name"] == "Skyline Lobby Millwork"
    assert todo_task["work_order_title"] == "Wall Cladding Assembly"

    returned_titles = {t["title"] for t in data["tasks"]}
    assert "Marco Exclusive Task" not in returned_titles
