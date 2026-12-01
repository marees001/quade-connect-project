"""Phase 3 tests: AWS S3 Presigned Service, 3-Step Client Project Intake,
Admin Review Queue, Project Rooms/Blocks/Operations Completion & RFI Clarification Chat."""
from app.models.audit_event import AuditEvent
from app.models.notification import Notification
from app.models.operations import ProjectDocument
from app.models.project import Project
from app.models.user import UserRole
from app.services.s3_service import (
    generate_presigned_download_url,
    generate_presigned_upload_url,
)


def test_s3_service_presigned_upload_and_download_urls():
    up = generate_presigned_upload_url(
        file_name="A-101_FloorPlan.pdf",
        project_id="proj-123",
        file_type="Arch PDF",
        content_type="application/pdf",
        client_name="Vance Arch",
        project_name="HQ Joinery",
    )
    assert isinstance(up, str)
    assert up.startswith("https://")
    assert "Vance_Arch-HQ_Joinery/input/Arch_PDF/A-101_FloorPlan.pdf" in up.s3_key
    assert up["s3_key"] == "Vance_Arch-HQ_Joinery/input/Arch_PDF/A-101_FloorPlan.pdf"
    assert up["expires_in"] == 900

    dl = generate_presigned_download_url(up.s3_key)
    assert isinstance(dl, str)
    assert dl.startswith("https://")
    assert up.s3_key in dl
    assert dl["expires_in"] == 300


def test_phase3_client_intake_admin_review_and_rfi_clarification_flow(
    client, db_session, make_user_headers
):
    client_uid, client_hdr = make_user_headers("phase3-client@quade.io", UserRole.CLIENT, name="Phase3 Client")
    admin_uid, admin_hdr = make_user_headers("phase3-admin@quade.io", UserRole.ADMIN, name="Phase3 Admin")
    pe_uid, pe_hdr = make_user_headers("phase3-pe@quade.io", UserRole.PRODUCT_ENGINEER, name="Phase3 PE")

    # 1. Step 1: Client creates project in Pending_Review
    create_res = client.post(
        "/api/v1/client/projects",
        headers=client_hdr,
        json={
            "name": "Phase 3 Flagship Lobby Millwork",
            "description": "Custom walnut acoustic paneling and curved reception desk",
            "client_contact": "Sophia Vance",
            "site_location": "Austin, TX",
        },
    )
    assert create_res.status_code == 200, create_res.text
    c_body = create_res.json()
    project_id = c_body["project_id"]
    assert project_id
    assert c_body["status"] == "Pending_Review"

    # Verify newly created project has 0 fake auto-seeded rooms or blocks
    rooms0 = client.get(f"/api/v1/client-portal/projects/{project_id}/rooms", headers=client_hdr)
    assert rooms0.status_code == 200
    assert rooms0.json()["total"] == 0

    # 2. Step 2: Request presigned upload URLs; verify mandatory validation on /finalize
    f1 = client.post(
        f"/api/v1/client/projects/{project_id}/files",
        headers=client_hdr,
        json={
            "file_name": "Master_Arch_Plan.pdf",
            "file_type": "Arch PDF",
            "content_type": "application/pdf",
        },
    )
    assert f1.status_code == 200, f1.text
    assert "/input/Arch_PDF/Master_Arch_Plan.pdf" in f1.json()["s3_key"]
    assert f1.json()["presigned_url"].startswith("https://")

    # Calling finalize before PMWB and CTA are uploaded must fail with 400
    premature_fin = client.post(
        f"/api/v1/client/projects/{project_id}/finalize",
        headers=client_hdr,
        json={},
    )
    assert premature_fin.status_code == 400
    assert "PMWB" in premature_fin.json()["detail"]
    assert "CTA" in premature_fin.json()["detail"]

    # Upload remaining mandatory files (PMWB, CTA) + optional CAD
    for f_name, f_type, c_type in [
        ("CutSheet_Joinery.dwg", "CAD", "application/acad"),
        ("Scope_Schedule_PMWB.xlsx", "PMWB", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
        ("Signed_CTA_Attachment.pdf", "CTA", "application/pdf"),
    ]:
        f_res = client.post(
            f"/api/v1/client/projects/{project_id}/files",
            headers=client_hdr,
            json={"file_name": f_name, "file_type": f_type, "content_type": c_type},
        )
        assert f_res.status_code == 200, f_res.text

    # 3. Step 3: Finalize project submission
    fin_res = client.post(
        f"/api/v1/client/projects/{project_id}/finalize",
        headers=client_hdr,
        json={},
    )
    assert fin_res.status_code == 200, fin_res.text
    assert fin_res.json()["status"] == "Pending_Review"
    assert fin_res.json()["files_saved"] == 4

    # Verify rows saved in project_documents table
    saved_pdocs = db_session.query(ProjectDocument).filter_by(project_id=project_id).all()
    assert len(saved_pdocs) == 4

    # Verify Admin and PE received in-app notification
    admin_notifs = db_session.query(Notification).filter_by(user_id=admin_uid, type="project_submitted").all()
    pe_notifs = db_session.query(Notification).filter_by(user_id=pe_uid, type="project_submitted").all()
    assert len(admin_notifs) >= 1
    assert len(pe_notifs) >= 1

    # 4. Admin Review Queue returns project in Pending_Review with presigned download URLs
    rq_res = client.get("/api/v1/admin/review-queue", headers=admin_hdr)
    assert rq_res.status_code == 200, rq_res.text
    queue = rq_res.json()
    matching = [item for item in queue if item["id"] == project_id]
    assert len(matching) == 1
    q_item = matching[0]
    assert q_item["file_count"] == 4
    assert all(f["download_url"].startswith("https://") for f in q_item["files"])

    # 5. Admin Approves Project -> status becomes Approved, audit logged, client notified
    app_res = client.post(
        f"/api/v1/admin/projects/{project_id}/approve",
        headers=admin_hdr,
        json={"notes": "All 4 S3 documents verified."},
    )
    assert app_res.status_code == 200, app_res.text
    assert app_res.json()["review_status"] == "approved"

    audit_row = (
        db_session.query(AuditEvent)
        .filter_by(project_id=project_id, action="project.review_approved")
        .first()
    )
    assert audit_row is not None

    # 6. Operations / PE assigns Room, Block, and raises RFI Clarification Request for this project
    room_res = client.post(
        f"/api/v1/client-portal/projects/{project_id}/rooms",
        headers=pe_hdr,
        json={
            "room_name": "Main Reception Atrium",
            "room_number": "RM-101",
            "level": "Level 01",
            "elevation_count": 3,
        },
    )
    assert room_res.status_code == 201, room_res.text

    block_res = client.post(
        f"/api/v1/client-portal/projects/{project_id}/blocks",
        headers=pe_hdr,
        json={
            "arch_ref_name": "DWG-101.01 Curved Walnut Reception Desk",
            "mod": "MOD-101",
            "quantity": 2,
        },
    )
    assert block_res.status_code == 201, block_res.text

    rfi_res = client.post(
        f"/api/v1/client-portal/projects/{project_id}/rfis",
        headers=pe_hdr,
        json={
            "affected_room_elevation": "RM-101 / EL-01",
            "remark": "Please clarify brass reveal inlay width (6mm vs 10mm).",
            "client_action_required": True,
        },
    )
    assert rfi_res.status_code == 201, rfi_res.text
    rfi_id = rfi_res.json()["rfi"]["id"]

    # 7. Client clarifies the RFI in RFI Clarification Chat
    clarify_res = client.post(
        f"/api/v1/client-portal/projects/{project_id}/rfis/{rfi_id}/clarify",
        headers=client_hdr,
        json={"clarification": "Confirmed 6mm brushed brass reveal inlay per detail A-402."},
    )
    assert clarify_res.status_code == 200, clarify_res.text
    assert clarify_res.json()["rfi"]["status"] == "Answered"
    assert clarify_res.json()["rfi"]["client_action_required"] is False
    assert "6mm brushed brass reveal" in clarify_res.json()["rfi"]["remark"]

    # 8. Admin marks project completed -> notifies Client -> Client verifies project
    comp_res = client.post(
        f"/api/v1/admin/projects/{project_id}/complete",
        headers=admin_hdr,
        json={"summary_notes": "All rooms, blocks, and shop drawings completed for client verification."},
    )
    assert comp_res.status_code == 200, comp_res.text
    assert comp_res.json()["workflow_state"] == "client_review"

    ver_res = client.post(
        f"/api/v1/client-portal/projects/{project_id}/verify",
        headers=client_hdr,
        json={"verified": True, "comments": "Verified rooms, blocks, and final deliverables."},
    )
    assert ver_res.status_code == 200, ver_res.text
    assert ver_res.json()["workflow_state"] == "approved_released"

    db_session.expire_all()
    final_proj = db_session.get(Project, project_id)
    assert final_proj.workflow_state == "approved_released"


def test_workflow_gating_and_client_overview_dashboard(client, db_session, make_user_headers):
    client_uid, client_hdr = make_user_headers("wf-client@quade.io", UserRole.CLIENT, name="WF Client")
    admin_uid, admin_hdr = make_user_headers("wf-admin@quade.io", UserRole.ADMIN, name="WF Admin")
    pe_uid, pe_hdr = make_user_headers("wf-pe@quade.io", UserRole.PRODUCT_ENGINEER, name="WF PE")

    pid = client.post(
        "/api/v1/client/projects",
        headers=client_hdr,
        json={"name": "Gating Project", "description": "x", "client_contact": "A", "site_location": "B"},
    ).json()["project_id"]
    for n, t in [("a.pdf", "Arch PDF"), ("p.xlsx", "PMWB"), ("c.pdf", "CTA")]:
        assert client.post(
            f"/api/v1/client/projects/{pid}/files", headers=client_hdr,
            json={"file_name": n, "file_type": t, "content_type": "application/octet-stream"},
        ).status_code == 200
    assert client.post(f"/api/v1/client/projects/{pid}/finalize", headers=client_hdr, json={}).status_code == 200

    # Cannot be completed / verified before approval
    assert client.post(f"/api/v1/admin/projects/{pid}/complete", headers=admin_hdr, json={}).status_code == 400
    assert client.post(f"/api/v1/client-portal/projects/{pid}/verify", headers=client_hdr, json={}).status_code == 400

    assert client.post(f"/api/v1/admin/projects/{pid}/approve", headers=admin_hdr, json={}).status_code == 200
    # Approved but engineering has not returned work: client still cannot verify
    assert client.post(f"/api/v1/client-portal/projects/{pid}/verify", headers=client_hdr, json={}).status_code == 400

    # Clients cannot author rooms / blocks / RFIs
    assert client.post(
        f"/api/v1/client-portal/projects/{pid}/rooms", headers=client_hdr,
        json={"room_name": "R", "room_number": "1"},
    ).status_code == 403

    # Product engineer returns a file -> appears separately on the client's overview
    db_session.add(ProjectDocument(
        project_id=pid, folder_type="project_files", sheet_id="Shop Drawings",
        file_name="Shop_Drawing_Rev1.pdf", s3_key="C-P/project_files/Shop_Drawing_Rev1.pdf", uploaded_by=pe_uid,
    ))
    db_session.commit()

    ov = client.get("/api/v1/client-portal/overview", headers=client_hdr)
    assert ov.status_code == 200, ov.text
    body = ov.json()
    assert body["total_projects"] >= 1
    card = next(p for p in body["projects"] if p["id"] == pid)
    assert card["status"] == "Approved" and 0 < card["progress"] < 100
    assert [f["file_name"] for f in body["returned_files"]] == ["Shop_Drawing_Rev1.pdf"]
    assert body["returned_files"][0]["returned_by"] == "WF PE"
    # Client intake files are never listed as "returned"
    assert all(f["category"] not in ("Arch PDF", "PMWB", "CTA") for f in body["returned_files"])


def test_extract_pdf_details_autofill(client, make_user_headers):
    _, client_hdr = make_user_headers("pdf-client@quade.io", UserRole.CLIENT, name="PDF Client")
    # Build a valid single-page PDF containing architectural millwork project metadata
    text_stream = (
        b"BT /F1 12 Tf 50 750 Td "
        b"(Project Name: Skyline Executive Lounge Millwork) Tj 0 -18 Td "
        b"(Client Company: Apex Architectural Group) Tj 0 -18 Td "
        b"(Client Contact: Elena Vance) Tj 0 -18 Td "
        b"(Email: elena@apexarch.com) Tj 0 -18 Td "
        b"(Site Location: Dallas, TX) Tj 0 -18 Td "
        b"(Target Date: 2027-03-15) Tj 0 -18 Td "
        b"(Material Specs: Rift-Cut Walnut Veneer, Brushed Brass) Tj 0 -18 Td "
        b"(Scope of Work: Custom reception desk, boardroom wall paneling A-101) Tj "
        b"ET"
    )
    objs = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
        b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >> endobj\n",
        f"4 0 obj << /Length {len(text_stream)} >> stream\n".encode() + text_stream + b"\nendstream endobj\n",
        b"5 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
    ]
    pdf = bytearray(b"%PDF-1.4\n")
    offsets = []
    for o in objs:
        offsets.append(len(pdf))
        pdf.extend(o)
    xref_pos = len(pdf)
    pdf.extend(f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode())
    for off in offsets:
        pdf.extend(f"{off:010d} 00000 n \n".encode())
    pdf.extend(f"trailer << /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF".encode())

    res = client.post(
        "/api/v1/client/projects/extract-pdf-details",
        headers=client_hdr,
        files=[("files", ("Skyline_Arch.pdf", bytes(pdf), "application/pdf"))],
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["success"] is True
    assert body["pages_scanned"] == 1
    d = body["details"]
    assert "Skyline Executive Lounge Millwork" in d["name"]
    assert "Apex Architectural Group" in d["client_company"]
    assert "Elena Vance" in d["client_contact"]
    assert d["contact_email"] == "elena@apexarch.com"
    assert "Dallas, TX" in d["site_location"]
    assert d["target_date"] == "2027-03-15"
    assert "Walnut" in d["material_specs"]
    assert "reception desk" in d["description"].lower()
