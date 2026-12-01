"""Tests for S3-backed QC Automation Engine (ported from karnesh-CSE R1-R6 + B1)."""
import io
import uuid
from reportlab.pdfgen import canvas

from app.models.audit_event import AuditEvent
from app.models.employee import AIDrawingInspection
from app.models.notification import Notification
from app.models.operations import WorkOrder
from app.models.project import Customer, Project, ProjectStatus
from app.models.user import UserRole


def _build_sample_drawing_pdf() -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(1224, 792))
    c.drawString(60, 740, "PROJECT: QUADE EXECUTIVE TOWER")
    c.drawString(60, 720, "ROOM: RECEPTION LOBBY 101")
    c.drawString(60, 700, "JOB #: 2026-104  MOD #: MOD-01  SHEET: A-101  REV: 01")
    c.drawString(60, 680, "ISSUE DATE: 11/27/2026  SUBMITTAL: SHOP DRAWINGS")
    c.drawString(60, 500, "1  ELEVATION NORTH - RECEPTION DESK   SCALE: 1/2\" = 1'-0\"   ARCH REF: 1/A5.20")
    c.drawString(60, 460, "MATERIAL TAGS: PL-1, SS-A   HARDWARE: H-4.6")
    c.showPage()
    c.save()
    return buf.getvalue()


def test_qc_automation_s3_analyze_and_exports(client, db_session, make_user_headers):
    admin_id, _ = make_user_headers("qca-admin@quade.io", UserRole.ADMIN, name="QCA Admin")
    qc_id, qc_hdr = make_user_headers("qca-qc@quade.io", UserRole.QC_REVIEWER, name="QCA Reviewer")
    _, client_hdr = make_user_headers("qca-client@quade.io", UserRole.CLIENT, name="QCA Client")

    tag = uuid.uuid4().hex[:6].upper()
    cust = Customer(name="QCA Client", customer_code=f"CUS-QCA-{tag}")
    db_session.add(cust)
    db_session.flush()
    proj = Project(
        project_number=f"QC-QCA-{tag}",
        customer_id=cust.id,
        name="QC Automation Tower",
        status=ProjectStatus.ENGINEERING,
        review_status="approved",
        workflow_state="qc_review",
        created_by=admin_id,
    )
    db_session.add(proj)
    db_session.flush()
    wo = WorkOrder(
        project_id=proj.id,
        wo_number=f"WO-QCA-{tag}",
        code=f"WO-QCA-{tag}",
        scope="Reception Lobby Millwork",
        room_name="Reception Lobby",
        sheet_id="A-101",
        status="Ready for QC",
        qc_status="Pending",
        qc_id=qc_id,
        created_by=admin_id,
    )
    db_session.add(wo)
    db_session.commit()
    db_session.refresh(wo)

    pdf_bytes = _build_sample_drawing_pdf()

    # 1. Client cannot access QC Automation (403)
    forbid = client.post(
        "/api/v1/qc-automation/analyze",
        headers=client_hdr,
        files={"file": ("A-101.pdf", pdf_bytes, "application/pdf")},
    )
    assert forbid.status_code == 403

    # 2. QC Reviewer uploads PDF & links to Work Order -> runs R1-R6 + B1 & saves AIDrawingInspection
    res = client.post(
        "/api/v1/qc-automation/analyze",
        headers=qc_hdr,
        data={"work_order_id": wo.id},
        files={"file": ("A-101_ShopDrawing.pdf", pdf_bytes, "application/pdf")},
    )
    assert res.status_code == 200, res.text
    body = res.json()
    report_id = body["report_id"]
    assert body["work_order_id"] == wo.id
    assert body["inspection_id"] is not None
    assert "qc_automation/" in body["source_storage"]["s3_key"]
    rule_ids = {c["rule_id"] for c in body["report"]["document_checks"]}
    assert {"R1", "R2", "R3", "R4", "R5", "R6", "B1"}.issubset(rule_ids)

    # Persisted in PostgreSQL/SQLite AIDrawingInspection
    insp = db_session.query(AIDrawingInspection).filter_by(id=body["inspection_id"]).first()
    assert insp is not None
    assert insp.model_id == "QUADE-QC-Automation-R1-R6-B1"

    # 3. List reports
    lst = client.get("/api/v1/qc-automation/reports", headers=qc_hdr)
    assert lst.status_code == 200
    assert any(r["report_id"] == report_id for r in lst.json()["items"])

    # 4. Export ReportLab PDF & CSV
    pdf_exp = client.get(f"/api/v1/qc-automation/reports/{report_id}/pdf", headers=qc_hdr)
    assert pdf_exp.status_code == 200, pdf_exp.text
    assert pdf_exp.content[:4] == b"%PDF"

    csv_exp = client.get(f"/api/v1/qc-automation/reports/{report_id}/csv", headers=qc_hdr)
    assert csv_exp.status_code == 200, csv_exp.text
    assert "Rule ID" in csv_exp.text

    # 5. Stream source PDF for full-screen SVG overlay viewer & fetch latest by Work Order ID
    src_pdf = client.get(f"/api/v1/qc-automation/reports/{report_id}/source-pdf", headers=qc_hdr)
    assert src_pdf.status_code == 200, src_pdf.text
    assert src_pdf.content[:4] == b"%PDF"

    latest = client.get(f"/api/v1/qc-automation/work-orders/{wo.id}/latest", headers=qc_hdr)
    assert latest.status_code == 200, latest.text
    assert latest.json()["report_id"] == report_id

    # 6. Render high-res PNG of page 1 via PyMuPDF for 1:1 SVG overlay viewer
    png_res = client.get(f"/api/v1/qc-automation/reports/{report_id}/page/1", headers=qc_hdr)
    assert png_res.status_code == 200, png_res.text
    assert png_res.content[:4] == b"\x89PNG"


def test_phase6_qc_rejection_loop_notifications_and_ai_explain(client, db_session, make_user_headers):
    admin_id, _ = make_user_headers("p6-admin@quade.io", UserRole.ADMIN, name="P6 Admin")
    qc_id, qc_hdr = make_user_headers("p6-qc@quade.io", UserRole.QC_REVIEWER, name="P6 QC")
    eng_id, eng_hdr = make_user_headers("p6-eng@quade.io", UserRole.ENGINEER, name="P6 Engineer")

    tag = uuid.uuid4().hex[:6].upper()
    cust = Customer(name="P6 Client", customer_code=f"CUS-P6-{tag}")
    db_session.add(cust)
    db_session.flush()
    proj = Project(
        project_number=f"QC-P6-{tag}",
        customer_id=cust.id,
        name="Phase 6 Redline Tower",
        status=ProjectStatus.ENGINEERING,
        review_status="approved",
        workflow_state="qc_review",
        created_by=admin_id,
    )
    db_session.add(proj)
    db_session.flush()
    wo = WorkOrder(
        project_id=proj.id,
        wo_number=f"WO-P6-{tag}",
        code=f"WO-P6-{tag}",
        scope="Boardroom Paneling",
        room_name="Boardroom 201",
        sheet_id="A-101",
        status="Ready for QC",
        eng_status="Submitted",
        qc_status="Pending",
        engineer_id=eng_id,
        assigned_engineer_id=eng_id,
        qc_id=qc_id,
        created_by=admin_id,
    )
    db_session.add(wo)
    db_session.commit()
    db_session.refresh(wo)

    failed_rules = [
        {
            "rule_id": "R2",
            "condition": "Cross-Sheet Consistency",
            "condition_id": "R2.1",
            "bounding_box": [100.0, 200.0, 300.0, 240.0],
            "actual_value": "A-102",
            "expected_value": "A-101",
            "page_number": 2,
            "message": "Sheet number mismatch on page 2.",
        }
    ]

    # 1. Generate AI Redline Explanation
    exp = client.post(
        f"/api/v1/qc-automation/work-orders/{wo.id}/ai-explain",
        headers=qc_hdr,
        json={"failed_rules": failed_rules},
    )
    assert exp.status_code == 200, exp.text
    ai_text = exp.json()["explanation"]
    assert len(ai_text) > 20

    # 2. Reject Work Order via QC Automation -> statuses + AuditEvent + Notification
    rej = client.post(
        f"/api/v1/qc-automation/work-orders/{wo.id}/reject",
        headers=qc_hdr,
        json={
            "failed_rules": failed_rules,
            "redline_notes": "Fix sheet number on page 2 to match A-101.",
            "ai_explanation": ai_text,
        },
    )
    assert rej.status_code == 200, rej.text
    rj = rej.json()
    assert rj["eng_status"] == "In Progress"
    assert rj["qc_status"] == "Rejected"
    assert rj["notified_engineer_id"] == eng_id

    # Verify Notification & AuditEvent created
    notif = db_session.query(Notification).filter_by(user_id=eng_id, entity_id=wo.id, type="QC_REJECTED").first()
    assert notif is not None
    assert "Rejected by QC" in notif.message

    audit = db_session.query(AuditEvent).filter_by(entity_id=wo.id, action="qc_automation.work_order_rejected").first()
    assert audit is not None

    # 3. Verify EngineerWorkOrderDetail endpoint exposes qc_feedback (AI explanation + failed_rules + redline_notes)
    det = client.get(f"/api/v1/work-orders/{wo.id}/details", headers=eng_hdr)
    assert det.status_code == 200, det.text
    fb = det.json()["qc_feedback"]
    assert fb["is_rejected"] is True
    assert fb["ai_explanation"] == ai_text
    assert len(fb["failed_rules"]) == 1
    assert fb["failed_rules"][0]["expected_value"] == "A-101"
