"""Phase 5 tests: Engineer Work Orders list, 6-tab Work Order Details,
WBS Breakdown Timers (start/stop), 7-Item Internal QC, and strictly gated Submit-to-QC."""
import uuid
from app.models.operations import ProjectDocument, WorkOrder
from app.models.project import Customer, Project, ProjectStatus
from app.models.user import UserRole


def _seed_wo(db_session, creator_id: str, engineer_id: str, status: str = "In Progress", qc_notes: str = None):
    tag = uuid.uuid4().hex[:6].upper()
    cust = Customer(name="Phase5 Client", customer_code=f"CUS-P5-{tag}")
    db_session.add(cust)
    db_session.flush()
    proj = Project(
        project_number=f"QC-P5-{tag}",
        customer_id=cust.id,
        name="Phase 5 Millwork Tower",
        status=ProjectStatus.ENGINEERING,
        review_status="approved",
        workflow_state="in_progress",
        created_by=creator_id,
    )
    db_session.add(proj)
    db_session.flush()
    wo = WorkOrder(
        project_id=proj.id,
        wo_number=f"WO-P5-{tag}",
        code=f"WO-P5-{tag}",
        scope="Reception Desk Millwork",
        room_name="Reception Lobby",
        level="L1",
        mod_number="MOD-01",
        sheet_id="A-101",
        arch_plan_ref="A-101",
        arch_elevation_ref="A-401",
        status=status,
        qc_status="Rejected" if status == "Rejected" else "Pending",
        qc_notes=qc_notes,
        estimated_hours=8.0,
        engineer_id=engineer_id,
        assigned_engineer_id=engineer_id,
        created_by=creator_id,
    )
    db_session.add(wo)
    db_session.commit()
    db_session.refresh(wo)
    return proj, wo


def test_phase5_engineer_workspace_timers_internal_qc_and_submit_gate(client, db_session, make_user_headers):
    admin_id, _ = make_user_headers("p5-admin@quade.io", UserRole.ADMIN, name="P5 Admin")
    eng_id, eng_hdr = make_user_headers("p5-eng@quade.io", UserRole.ENGINEER, name="P5 Engineer")

    proj, wo_active = _seed_wo(db_session, admin_id, eng_id, status="In Progress")
    _, wo_rejected = _seed_wo(
        db_session, admin_id, eng_id, status="Rejected", qc_notes="Missing V.I.F. dimension on EL-02"
    )

    # 1. GET /api/v1/engineer/work-orders returns In Progress & Rejected WOs for current_user
    res = client.get("/api/v1/engineer/work-orders", headers=eng_hdr)
    assert res.status_code == 200, res.text
    ids = {item["id"] for item in res.json()["items"]}
    assert wo_active.id in ids
    assert wo_rejected.id in ids

    # 2. GET /api/v1/work-orders/{id}/details auto-seeds WBS breakdowns and returns 7 Internal QC items
    det = client.get(f"/api/v1/work-orders/{wo_active.id}/details", headers=eng_hdr)
    assert det.status_code == 200, det.text
    body = det.json()
    assert len(body["breakdowns"]) >= 3
    assert len(body["internal_qc"]["items"]) == 7
    assert body["internal_qc"]["can_submit_to_qc"] is False

    # 3. Start & Stop WBS breakdown timer -> updates actual_hours on WorkOrder & breakdown
    first_bd_id = body["breakdowns"][0]["id"]
    st = client.post(
        f"/api/v1/work-orders/{wo_active.id}/timer/start",
        headers=eng_hdr,
        json={"breakdown_id": first_bd_id},
    )
    assert st.status_code == 200, st.text
    assert st.json()["breakdown_id"] == first_bd_id
    assert st.json()["is_running"] is True

    sp = client.post(f"/api/v1/work-orders/{wo_active.id}/timer/stop", headers=eng_hdr)
    assert sp.status_code == 200, sp.text
    assert sp.json()["actual_hours"] > 0

    # 4. Submit to QC must FAIL when Internal QC is incomplete
    bad_sub = client.post(f"/api/v1/work-orders/{wo_active.id}/submit-to-qc", headers=eng_hdr, json={})
    assert bad_sub.status_code == 400

    # 5. Save all 7 Internal QC items as Pass
    all_keys = ["completeness", "dimensions", "notes", "material", "equipment", "graphics", "revision"]
    iqc_save = client.post(
        f"/api/v1/work-orders/{wo_active.id}/internal-qc",
        headers=eng_hdr,
        json={"items": [{"item_key": k, "status": "Pass", "comment": "Verified"} for k in all_keys]},
    )
    assert iqc_save.status_code == 200, iqc_save.text
    assert iqc_save.json()["is_ready_for_qc_submission"] is True

    # 6. Submit to QC must STILL FAIL when 0 drawings are uploaded
    no_doc_sub = client.post(f"/api/v1/work-orders/{wo_active.id}/submit-to-qc", headers=eng_hdr, json={})
    assert no_doc_sub.status_code == 400

    # 7. Upload a drawing under project_files/A-101/ and Submit to QC -> succeeds (Ready for QC)
    db_session.add(
        ProjectDocument(
            project_id=proj.id,
            folder_type="project_files",
            sheet_id="A-101",
            file_name="A-101_ShopDrawing.pdf",
            s3_key=f"Phase5_Client-Phase_5_Millwork_Tower/project files/A-101/A-101_ShopDrawing.pdf",
            uploaded_by=eng_id,
        )
    )
    db_session.commit()

    ok_sub = client.post(
        f"/api/v1/work-orders/{wo_active.id}/submit-to-qc",
        headers=eng_hdr,
        json={"submission_notes": "All 7 checks passed and A-101 uploaded."},
    )
    assert ok_sub.status_code == 200, ok_sub.text
    assert ok_sub.json()["work_order"]["status"] == "Ready for QC"
