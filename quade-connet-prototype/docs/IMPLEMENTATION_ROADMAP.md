# QUADE CONNECT — Production Upgrade Implementation Roadmap

1. **Phase 1 — Database Schema (`0014_production_upgrade`)**: Add `project_folders` and `internal_qc_results` with indexes and FKs; update `test_alembic_migrations.py`.
2. **Phase 2 — Backend Production APIs**:
   - `project_folders.py`: S3 folder CRUD + `{client}-{project}/{folder_name}/` prefix generation + presigned PUT upload URLs.
   - `internal_qc.py`: 7-item Engineer Internal QC checklist persistence + `POST /work-orders/{id}/submit-to-qc` gated submission workflow.
   - `project_analytics.py`: Real SQLAlchemy aggregations (`Completed WBS / Total WBS * 100`, QC Rejection Reasons, Engineer Workload).
   - `ai_platform.py` + `ai_gateway_service.py`: `/api/v1/ai/chat` (vLLM / Ollama / HF / OpenAI real inference + top-5 RAG) and `/api/v1/ai/analyze-drawing` (`Qwen2.5-VL-7B` with `"Needs Human Verification"` flags).
3. **Phase 3 — Frontend Production UI**:
   - `ProductionPdfViewer.tsx`: Virtualized single-page PDF.js `<canvas>` viewer with Zoom, Pan, Fit Page, Fit Width, Rotate, Fullscreen.
   - `WorkOrderDetailPage.tsx`: Role-specific tabs (Engineer 6 tabs + Internal QC + Direct Submit to QC; QC 3 tabs: Formal QC, Drawings, AI Pre-Check).
   - `ProjectAnalyticsTab.tsx` & `ProjectFoldersPanel.tsx` integrated into `AdminDashboard.tsx` with `"Welcome back, {User Name}"`.
4. **Phase 4 — Verification & Testing**: Run Alembic migration, full `pytest` regression + production upgrade suite, and `npx tsc --noEmit && npm run build`.
