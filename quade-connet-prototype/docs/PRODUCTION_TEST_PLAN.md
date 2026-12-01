# QUADE CONNECT — Production Test Plan

## Automated Test Matrix (`pytest`)
1. **Migration Roundtrip (`test_alembic_migrations.py`)**: Verify `0001` -> `0014_production_upgrade` upgrade & downgrade integrity.
2. **S3 Folder Management (`test_production_upgrade_api.py`)**:
   - Create folder -> verify `{client}-{project}/{folder_name}/` S3 prefix.
   - Rename folder, list folders, request presigned upload URL, soft-delete folder.
   - Verify unauthorized client/outsider receives `403 Forbidden`.
3. **Engineer Internal QC & Submit-to-QC Gate (`test_production_upgrade_api.py`)**:
   - Save 7-item Internal QC with a `Fail` item without comment -> `400 Bad Request`.
   - Attempt `POST /work-orders/{id}/submit-to-qc` while `Fail` item exists -> blocked (`400`).
   - Pass all 7 items + upload drawing -> `POST /work-orders/{id}/submit-to-qc` succeeds -> sets `status = 'Ready for QC'`, `eng_status = 'Submitted'`, and notifies QC team.
4. **Real AI Gateway (`/api/v1/ai/chat` & `/api/v1/ai/analyze-drawing`)**:
   - Verify `/api/v1/ai/chat` retrieves top-5 BGE-M3 chunks and returns citations + inference provider metadata.
   - Verify `/api/v1/ai/analyze-drawing` returns structured 101 checklist suggestions with `"Needs Human Verification"` flags.
5. **Real SQLAlchemy Analytics (`/api/v1/projects/{id}/analytics`)**:
   - Verify `completion_percent == round((completed_wbs / total_wbs) * 100, 1)` from live database rows.
   - Verify `qc_rejection_reasons` and `engineer_workload` aggregations match actual DB state.
6. **Regression Suite**: Re-run `test_role_dashboards_api.py`, `test_unified_project_workspace_api.py`, `test_work_orders_api.py`, and frontend `npx tsc --noEmit && npm run build`.
