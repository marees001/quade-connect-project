import os
import sys

import pytest

BACKEND_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from fastapi.testclient import TestClient  # noqa: E402

from app.core.database import SessionLocal  # noqa: E402
from app.core.security import create_access_token, get_password_hash  # noqa: E402
from app.main import app  # noqa: E402
from app.models.document import Document, DocumentVersion  # noqa: E402
from app.models.project import (  # noqa: E402
    AuditEvent,
    Customer,
    CustomerUser,
    Project,
    ProjectClientShare,
    ProjectMember,
    ProjectRole,
)
from app.models.user import User, UserRole  # noqa: E402


client = TestClient(app)


def _make_user(email: str, role: UserRole) -> tuple[str, dict]:
    db = SessionLocal()
    try:
        user = db.query(User).filter(User.email == email).first()
        if user is None:
            user = User(
                name=f"User {email.split('@')[0]}",
                email=email,
                phone=f"+1666{abs(hash(email)) % 10000000:07d}",
                password_hash=get_password_hash("SecretPass123!"),
                role=role,
                is_verified=True,
            )
            db.add(user)
            db.commit()
            db.refresh(user)
        return user.id, {"Authorization": f"Bearer {create_access_token({'sub': user.id})}"}
    finally:
        db.close()


@pytest.fixture
def project_fixture():
    db = SessionLocal()
    try:
        db.query(DocumentVersion).delete()
        db.query(Document).delete()
        db.query(ProjectClientShare).delete()
        db.query(ProjectMember).delete()
        db.query(CustomerUser).delete()
        db.query(AuditEvent).delete()
        db.query(Project).delete()
        db.query(Customer).delete()
        db.commit()
    finally:
        db.close()

    admin_id, admin_hdr = _make_user("doc-admin@quade.io", UserRole.ADMIN)
    eng_id, eng_hdr = _make_user("doc-eng@quade.io", UserRole.ENGINEER)
    other_eng_id, other_eng_hdr = _make_user("doc-other-eng@quade.io", UserRole.ENGINEER)
    client_id, client_hdr = _make_user("doc-client@acme.io", UserRole.CLIENT)
    other_client_id, other_client_hdr = _make_user("doc-other@beta.io", UserRole.CLIENT)

    db = SessionLocal()
    try:
        cust_a = Customer(name="Acme Millwork", customer_code="CUS-ACME")
        cust_b = Customer(name="Beta Builders", customer_code="CUS-BETA")
        db.add_all([cust_a, cust_b])
        db.flush()

        db.add_all([
            CustomerUser(customer_id=cust_a.id, user_id=client_id),
            CustomerUser(customer_id=cust_b.id, user_id=other_client_id),
        ])

        proj = Project(
            project_number="QC-2026-9101",
            name="Acme Lobby Desk",
            customer_id=cust_a.id,
            created_by=admin_id,
        )
        db.add(proj)
        db.flush()

        db.add(ProjectMember(project_id=proj.id, user_id=eng_id, project_role=ProjectRole.ENGINEER))
        db.add(ProjectClientShare(project_id=proj.id, customer_id=cust_a.id, shared_by=admin_id))
        db.commit()
        project_id = proj.id
    finally:
        db.close()

    return {
        "project_id": project_id,
        "admin": admin_hdr,
        "eng": eng_hdr,
        "other_eng": other_eng_hdr,
        "client": client_hdr,
        "other_client": other_client_hdr,
    }


def test_backend_s3_proxy_endpoints_removed():
    _, admin_hdr = _make_user("doc-proxy-check@quade.io", UserRole.ADMIN)
    assert client.get("/api/v1/s3/documents", headers=admin_hdr).status_code == 404
    assert client.get("/api/v1/s3/documents/Testcase_1.pdf", headers=admin_hdr).status_code == 404


def test_presigned_upload_complete_download_and_versioning(project_fixture):
    pid = project_fixture["project_id"]
    eng_hdr = project_fixture["eng"]
    client_hdr = project_fixture["client"]

    # Unauthenticated upload-init rejected
    assert client.post(
        "/api/v1/documents/upload-init",
        json={"project_id": pid, "file_name": "floor.pdf", "size_bytes": 1024},
    ).status_code == 401

    # 1. Initiate upload via POST /api/v1/documents/upload-init
    init_resp = client.post(
        "/api/v1/documents/upload-init",
        json={
            "project_id": pid,
            "file_name": "Lobby_Elevations_R1.pdf",
            "title": "Lobby Elevations",
            "category": "1. Architecture File (PDF)",
            "mime_type": "application/pdf",
            "size_bytes": 245760,
            "is_client_visible": True,
        },
        headers=eng_hdr,
    )
    assert init_resp.status_code == 201
    init_data = init_resp.json()
    doc_id = init_data["document_id"]
    ver1_id = init_data["version_id"]
    assert init_data["version_number"] == 1
    assert init_data["upload_method"] == "PUT"
    assert init_data["expires_in_seconds"] == 900
    assert init_data["required_headers"] == {"Content-Type": "application/pdf"}
    assert "X-Amz-Signature=" in init_data["upload_url"]
    assert "quade-test-bucket" in init_data["upload_url"]
    # Internal object_key / bucket must never leak in response payload
    assert "object_key" not in init_data
    assert "bucket" not in init_data

    # Requesting download-url before upload-complete returns 409 Conflict
    early_dl = client.get(f"/api/v1/documents/{doc_id}/download-url", headers=eng_hdr)
    assert early_dl.status_code == 409

    # 2. Mark upload complete via POST /api/v1/documents/{id}/upload-complete
    comp_resp = client.post(
        f"/api/v1/documents/{doc_id}/upload-complete",
        json={
            "version_id": ver1_id,
            "size_bytes": 245760,
            "sha256_checksum": "a" * 64,
        },
        headers=eng_hdr,
    )
    assert comp_resp.status_code == 200
    comp_data = comp_resp.json()
    assert comp_data["current_version"] == 1
    assert comp_data["latest_version"]["upload_status"] == "UPLOADED"
    assert comp_data["latest_version"]["sha256_checksum"] == "a" * 64
    assert "object_key" not in str(comp_data)

    # 3. Upload v2 via POST /api/v1/projects/{id}/documents/upload-init
    v2_init = client.post(
        f"/api/v1/projects/{pid}/documents/upload-init",
        json={
            "document_id": doc_id,
            "file_name": "Lobby_Elevations_R2.pdf",
            "mime_type": "application/pdf",
            "size_bytes": 310000,
        },
        headers=eng_hdr,
    )
    assert v2_init.status_code == 201
    assert v2_init.json()["version_number"] == 2

    v2_comp = client.post(
        f"/api/v1/documents/{doc_id}/upload-complete",
        json={"version_id": v2_init.json()["version_id"], "size_bytes": 310000},
        headers=eng_hdr,
    )
    assert v2_comp.status_code == 200
    assert v2_comp.json()["current_version"] == 2
    assert len(v2_comp.json()["versions"]) == 2

    # 4. Authorized client can list, inspect metadata, and request short-lived presigned download URL
    list_resp = client.get(f"/api/v1/projects/{pid}/documents", headers=client_hdr)
    assert list_resp.status_code == 200
    assert len(list_resp.json()) == 1

    meta_resp = client.get(f"/api/v1/documents/{doc_id}", headers=client_hdr)
    assert meta_resp.status_code == 200
    assert meta_resp.json()["id"] == doc_id

    dl_resp = client.get(f"/api/v1/documents/{doc_id}/download-url?disposition=attachment", headers=client_hdr)
    assert dl_resp.status_code == 200
    dl_data = dl_resp.json()
    assert dl_data["version_number"] == 2
    assert dl_data["expires_in_seconds"] == 300
    assert dl_data["disposition"] == "attachment"
    assert "X-Amz-Signature=" in dl_data["download_url"]
    assert "response-content-disposition=attachment" in dl_data["download_url"]
    assert "object_key" not in dl_data

    # Audit trail recorded
    db = SessionLocal()
    try:
        actions = {a.action for a in db.query(AuditEvent).filter(AuditEvent.entity_id == doc_id).all()}
        assert "document.upload_initiated" in actions
        assert "document.uploaded" in actions
        assert "document.download_url_issued" in actions
    finally:
        db.close()


def test_presigned_document_isolation_visibility_and_validation(project_fixture):
    pid = project_fixture["project_id"]
    admin_hdr = project_fixture["admin"]
    other_eng_hdr = project_fixture["other_eng"]
    client_hdr = project_fixture["client"]
    other_client_hdr = project_fixture["other_client"]

    # Validation: disallowed extension & oversized file
    bad_ext = client.post(
        "/api/v1/documents/upload-init",
        json={"project_id": pid, "file_name": "malware.exe", "mime_type": "application/octet-stream", "size_bytes": 100},
        headers=admin_hdr,
    )
    assert bad_ext.status_code == 415

    too_big = client.post(
        "/api/v1/documents/upload-init",
        json={"project_id": pid, "file_name": "huge.pdf", "mime_type": "application/pdf", "size_bytes": 9 * 1024 ** 3},
        headers=admin_hdr,
    )
    assert too_big.status_code == 413

    # Upload an internal-only (is_client_visible=False) document
    internal_init = client.post(
        "/api/v1/documents/upload-init",
        json={
            "project_id": pid,
            "file_name": "Internal_Cost_Estimate.xlsx",
            "mime_type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            "size_bytes": 5000,
            "is_client_visible": False,
        },
        headers=admin_hdr,
    )
    assert internal_init.status_code == 201
    internal_doc_id = internal_init.json()["document_id"]
    client.post(f"/api/v1/documents/{internal_doc_id}/upload-complete", json={}, headers=admin_hdr)

    # Unassigned engineer and unrelated customer's client receive 404 on upload-init & document access
    assert client.get(f"/api/v1/documents/{internal_doc_id}", headers=other_eng_hdr).status_code == 404
    assert client.get(f"/api/v1/documents/{internal_doc_id}/download-url", headers=other_client_hdr).status_code == 404
    assert client.post(
        "/api/v1/documents/upload-init",
        json={"project_id": pid, "file_name": "sneak.pdf", "mime_type": "application/pdf", "size_bytes": 500},
        headers=other_eng_hdr,
    ).status_code == 404

    # Authorized project client CANNOT see or download internal-only documents
    client_list = client.get(f"/api/v1/projects/{pid}/documents", headers=client_hdr)
    assert client_list.status_code == 200
    assert client_list.json() == []
    assert client.get(f"/api/v1/documents/{internal_doc_id}", headers=client_hdr).status_code == 404
    assert client.get(f"/api/v1/documents/{internal_doc_id}/download-url", headers=client_hdr).status_code == 404
