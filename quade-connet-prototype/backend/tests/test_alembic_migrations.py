import os
import subprocess
import sys
import tempfile

import sqlalchemy as sa


BACKEND_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))

EXPECTED_PHASE1_TABLES = {
    "users",
    "roles",
    "permissions",
    "role_permissions",
    "user_roles",
    "customers",
    "customer_users",
    "projects",
    "project_members",
    "project_client_shares",
    "audit_events",
    "oauth_tokens",
    "documents",
    "document_versions",
    "work_orders",
    "drawings",
    "drawing_revisions",
    "rate_history",
    "time_logs",
    "workspaces",
    "boards",
    "groups",
    "items",
    "column_values",
    "channels",
    "messages",
    "project_reviews",
    "notifications",
    "email_log",
    "tasks",
    "work_order_documents",
    "project_documents",
    "project_notes",
    "work_order_breakdowns",
    "qc_checklist_categories",
    "qc_checklist_items",
    "qc_review_responses",
    "employee_questions",
    "question_messages",
    "employee_achievements",
    "learning_courses",
    "employee_enrollments",
    "ai_knowledge_documents",
    "ai_knowledge_chunks",
    "ai_gateway_logs",
    "ai_drawing_inspections",
    "project_folders",
    "internal_qc_results",
    "project_rooms",
    "room_elevations",
    "project_blocks",
    "project_rfis",
    "project_workstream_progress",
    "client_approvals",
    "client_profiles",
    "client_support_tickets",
    "project_estimations",
    "project_milestones",
    "project_updates",
    "project_approval_history",
}


def _run_alembic(args: list[str], db_url: str) -> str:
    env = os.environ.copy()
    env["DATABASE_URL"] = db_url
    env["DISABLE_REDIS"] = "1"
    env["TESTING"] = "1"
    proc = subprocess.run(
        [sys.executable, "-m", "alembic", *args],
        cwd=BACKEND_DIR,
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    return proc.stdout + proc.stderr


def test_alembic_upgrade_downgrade_roundtrip():
    tmp_dir = tempfile.mkdtemp(prefix="quade_alembic_test_")
    db_path = os.path.join(tmp_dir, "migrated.db").replace("\\", "/")
    db_url = f"sqlite:///{db_path}"

    # 1. Upgrade from empty database to head
    _run_alembic(["upgrade", "head"], db_url)
    current_out = _run_alembic(["current"], db_url)
    assert "0017_phase1_multitenancy_audit" in current_out

    engine = sa.create_engine(db_url)
    inspector = sa.inspect(engine)
    tables = set(inspector.get_table_names())
    assert EXPECTED_PHASE1_TABLES.issubset(tables)

    # Verify key columns & constraints from Master Spec Section 11 + 0002/0003/0004 Stage 2/6 workflow
    user_cols = {c["name"] for c in inspector.get_columns("users")}
    assert {
        "id", "email", "phone", "role", "organization_id", "is_verified", "is_active", "created_at", "updated_at",
    }.issubset(user_cols)

    project_cols = {c["name"] for c in inspector.get_columns("projects")}
    assert {
        "site_location", "version", "review_status", "workflow_state", "is_archived", "actual_cost",
    }.issubset(project_cols)

    pm_cols = {c["name"] for c in inspector.get_columns("project_members")}
    assert {"project_role", "is_active", "access_scope", "assigned_by"}.issubset(pm_cols)

    audit_cols = {c["name"] for c in inspector.get_columns("audit_events")}
    assert {"detail", "before_state", "after_state", "metadata", "request_id"}.issubset(audit_cols)

    oauth_uqs = {uq["name"] for uq in inspector.get_unique_constraints("oauth_tokens")}
    assert "uq_oauth_provider_account" in oauth_uqs

    doc_ver_uqs = {uq["name"] for uq in inspector.get_unique_constraints("document_versions")}
    assert "uq_document_version_number" in doc_ver_uqs

    drawing_uqs = {uq["name"] for uq in inspector.get_unique_constraints("drawings")}
    assert "uq_project_drawing_number" in drawing_uqs

    ai_chunk_cols = {c["name"] for c in inspector.get_columns("ai_knowledge_chunks")}
    assert "embedding_vector" in ai_chunk_cols

    wo_cols = {c["name"] for c in inspector.get_columns("work_orders")}
    assert "organization_id" in wo_cols

    tl_cols = {c["name"] for c in inspector.get_columns("time_logs")}
    assert "organization_id" in tl_cols

    audit_cols = {c["name"] for c in inspector.get_columns("audit_events")}
    assert {"detail", "before_state", "after_state", "metadata", "request_id", "ip_address"}.issubset(audit_cols)
    engine.dispose()

    # 2. Downgrade cleanly to base
    _run_alembic(["downgrade", "base"], db_url)
    engine = sa.create_engine(db_url)
    inspector = sa.inspect(engine)
    remaining_tables = set(inspector.get_table_names())
    assert remaining_tables.issubset({"alembic_version"})
    engine.dispose()

    # 3. Re-upgrade cleanly to head
    _run_alembic(["upgrade", "head"], db_url)
    engine = sa.create_engine(db_url)
    inspector = sa.inspect(engine)
    assert EXPECTED_PHASE1_TABLES.issubset(set(inspector.get_table_names()))
    reupgraded_chunk_cols = {c["name"] for c in inspector.get_columns("ai_knowledge_chunks")}
    assert "embedding_vector" in reupgraded_chunk_cols
    engine.dispose()
