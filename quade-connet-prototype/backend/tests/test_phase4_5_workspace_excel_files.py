"""Phase 4.5 tests: Excel .xlsx Template & Auto-Generation Import,
Drag-and-Drop File Move, and Sticky Notes Board APIs."""
import uuid
from app.models.client_portal import ProjectRoom
from app.models.operations import ProjectDocument, WorkOrder, WorkOrderBreakdown
from app.models.project import Customer, Project, ProjectStatus
from app.models.user import UserRole


def _create_project(db_session, creator_id: str) -> Project:
    tag = uuid.uuid4().hex[:6].upper()
    cust = Customer(name="Phase45 Client", customer_code=f"CUS-{tag}")
    db_session.add(cust)
    db_session.flush()
    proj = Project(
        project_number=f"QC-2026-{tag}",
        customer_id=cust.id,
        name="Workspace Polish Tower",
        status=ProjectStatus.ENGINEERING,
        review_status="approved",
        workflow_state="in_progress",
        created_by=creator_id,
    )
    db_session.add(proj)
    db_session.commit()
    db_session.refresh(proj)
    return proj


def test_phase4_5_excel_template_and_import_autogeneration(client, db_session, make_user_headers):
    admin_id, admin_hdr = make_user_headers("p45-admin@quade.io", UserRole.ADMIN, name="P45 Admin")
    proj = _create_project(db_session, admin_id)

    # 1. Download .xlsx template
    tpl = client.get("/api/v1/work-orders/template", headers=admin_hdr)
    assert tpl.status_code == 200, tpl.text
    assert "spreadsheetml.sheet" in tpl.headers.get("content-type", "")
    assert tpl.content[:2] == b"PK"  # Valid ZIP/XLSX container

    # 2. Re-upload the downloaded .xlsx template to auto-generate WorkOrders + Breakdowns
    imp = client.post(
        f"/api/v1/projects/{proj.id}/work-orders/import",
        headers=admin_hdr,
        files={"file": ("quade_work_orders_template.xlsx", tpl.content, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert imp.status_code == 201, imp.text
    body = imp.json()
    assert body["created_count"] == 3

    wos = db_session.query(WorkOrder).filter_by(project_id=proj.id).all()
    assert len(wos) == 3
    for wo in wos:
        breakdowns = db_session.query(WorkOrderBreakdown).filter_by(work_order_id=wo.id).all()
        assert len(breakdowns) >= 2
        assert (wo.eng_estimated_hours or 0) > 0


def test_phase4_5_drag_drop_file_move_and_sticky_notes(client, db_session, make_user_headers):
    admin_id, admin_hdr = make_user_headers("p45-lead@quade.io", UserRole.ADMIN, name="P45 Lead")
    pe_id, pe_hdr = make_user_headers("p45-pe@quade.io", UserRole.PRODUCT_ENGINEER, name="P45 PE")
    proj = _create_project(db_session, admin_id)

    # 1. Seed a file in input/ and move it via PATCH to project_files/A101/
    doc = ProjectDocument(
        project_id=proj.id,
        folder_type="input",
        sheet_id=None,
        file_name="Lobby_Plan.pdf",
        s3_key="Phase45_Client-Workspace_Polish_Tower/input/Lobby_Plan.pdf",
        uploaded_by=admin_id,
    )
    db_session.add(doc)
    db_session.commit()

    mv = client.patch(
        f"/api/v1/projects/{proj.id}/files/{doc.id}/move",
        headers=pe_hdr,
        json={"target_folder_type": "project_files", "target_sheet_id": "A101"},
    )
    assert mv.status_code == 200, mv.text
    mv_body = mv.json()
    assert mv_body["folder_type"] == "project_files"
    assert mv_body["sheet_id"] == "A101"
    assert "/project files/A101/Lobby_Plan.pdf" in mv_body["s3_key"]

    # 2. Sticky Notes: create, list, enforce author/admin delete, and delete
    c1 = client.post(
        f"/api/v1/projects/{proj.id}/sticky-notes",
        headers=pe_hdr,
        json={"content": "Verify 6mm brass reveal on EL-02.", "color": "yellow"},
    )
    assert c1.status_code == 201, c1.text
    note_id = c1.json()["id"]
    assert c1.json()["author_name"] == "P45 PE"

    lst = client.get(f"/api/v1/projects/{proj.id}/sticky-notes", headers=admin_hdr)
    assert lst.status_code == 200
    assert any(n["id"] == note_id for n in lst.json()["notes"])

    dl = client.delete(f"/api/v1/projects/{proj.id}/sticky-notes/{note_id}", headers=pe_hdr)
    assert dl.status_code == 200
    lst2 = client.get(f"/api/v1/projects/{proj.id}/sticky-notes", headers=pe_hdr)
    assert all(n["id"] != note_id for n in lst2.json()["notes"])


def test_quade_wbs_csv_import_and_excel_export(client, db_session, make_user_headers):
    admin_id, admin_hdr = make_user_headers("wbs-admin@quade.io", UserRole.ADMIN, name="WBS Admin")
    eng_id, _ = make_user_headers("wbs-eng@quade.io", UserRole.ENGINEER, name="Diviya")
    qc_id, _ = make_user_headers("wbs-qc@quade.io", UserRole.QC_REVIEWER, name="Qc DON")
    proj = _create_project(db_session, admin_id)

    # Multi-section QUADE WBS CSV with preamble rows before header row
    csv_body = (
        "QUADE MILLWORK ESTIMATION & WORK ORDER SHEET\n"
        "Project,Workspace Polish Tower\n"
        "Room Name,Elevation Count,Mod #,Level,Room #,Arch. Plan Ref.,Arch. Elevation Ref.,Work Type,Product & Elevation Type,Mockup,Remark,Engineer,QC Engineer\n"
        "Reception Lobby,3,MOD-1,L1,101,A-101,A-401,3D & 2D,Reception - Diewall - Bench - Displaycase - Type II,True,Curved oak front,Diviya,Qc DON\n"
        "Breakroom Casework,2,MOD-2,L2,204,A-102,A-402,2D,Casework - Mischellaneous Product - Countertops - Type III,False,Quartz top,Diviya,Qc DON\n"
    ).encode("utf-8")

    imp = client.post(
        f"/api/v1/projects/{proj.id}/work-orders/import",
        headers=admin_hdr,
        files={"file": ("quade_wbs.csv", csv_body, "text/csv")},
    )
    assert imp.status_code == 201, imp.text
    res_json = imp.json()
    assert res_json["created_count"] == 2

    wos = db_session.query(WorkOrder).filter_by(project_id=proj.id).all()
    assert len(wos) == 2
    assert any(w.engineer_id == eng_id for w in wos)
    assert any((w.qc_id == qc_id or w.assigned_qc_id == qc_id) for w in wos)
    assert any(w.is_mockup for w in wos)

    rooms = db_session.query(ProjectRoom).filter_by(project_id=proj.id).all()
    assert len(rooms) == 2

    # Export Excel (.xlsx) and verify ZIP/OOXML signature
    exp = client.get(f"/api/v1/projects/{proj.id}/work-orders/export", headers=admin_hdr)
    assert exp.status_code == 200, exp.text
    assert "spreadsheetml.sheet" in exp.headers.get("content-type", "")
    assert exp.content[:2] == b"PK"


def test_submit_completed_diagram_to_client_flow(client, db_session, make_user_headers):
    admin_id, admin_hdr = make_user_headers("sub-admin@quade.io", UserRole.ADMIN, name="Sub Admin")
    pe_id, pe_hdr = make_user_headers("sub-pe@quade.io", UserRole.PRODUCT_ENGINEER, name="Sub PE")
    eng_id, eng_hdr = make_user_headers("sub-eng@quade.io", UserRole.ENGINEER, name="Sub Eng")
    client_id, client_hdr = make_user_headers("sub-client@quade.io", UserRole.CLIENT, name="Sub Client")

    proj = _create_project(db_session, client_id)

    # Seed an approved work order + an uploaded shop drawing in project_files/A-101/
    wo = WorkOrder(
        project_id=proj.id,
        wo_number="WO-SUB-01",
        scope="Lobby Desk Millwork",
        room_name="Lobby Desk",
        level="L1",
        sheet_id="A-101",
        status="Approved",
        qc_status="Approved",
        engineer_id=eng_id,
        created_by=admin_id,
    )
    db_session.add(wo)
    doc = ProjectDocument(
        project_id=proj.id,
        folder_type="project_files",
        sheet_id="A-101",
        file_name="A-101_Lobby_Final_ShopDrawing.pdf",
        s3_key="Phase45_Client-Workspace_Polish_Tower/project files/A-101/A-101_Lobby_Final_ShopDrawing.pdf",
        uploaded_by=pe_id,
    )
    db_session.add(doc)
    db_session.commit()
    db_session.refresh(doc)

    # 1. Engineer cannot submit directly to client (403)
    forbid = client.post(
        f"/api/v1/projects/{proj.id}/submit-to-client",
        headers=eng_hdr,
        json={"diagram_doc_ids": [doc.id], "notes": "Trying from engineer"},
    )
    assert forbid.status_code == 403, forbid.text

    # 2. Product Engineer submits completed diagram to client (200)
    ok = client.post(
        f"/api/v1/projects/{proj.id}/submit-to-client",
        headers=pe_hdr,
        json={"diagram_doc_ids": [doc.id], "notes": "All QC checks passed."},
    )
    assert ok.status_code == 200, ok.text
    body = ok.json()
    assert body["workflow_state"] == "client_review"
    assert body["published_count"] == 1

    # 3. Verify diagram appears in Client Portal's returned_files section
    ov = client.get("/api/v1/client-portal/overview", headers=client_hdr)
    assert ov.status_code == 200, ov.text
    returned = ov.json().get("returned_files", [])
    assert any(r["file_name"] == "A-101_Lobby_Final_ShopDrawing.pdf" for r in returned)
