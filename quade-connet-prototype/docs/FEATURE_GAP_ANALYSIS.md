# QUADE CONNECT — Feature Gap Analysis

| Area | Existing State | Production Target | Action Required |
| :--- | :--- | :--- | :--- |
| **Role-Specific WBS Tabs** | Shared 5 tabs on `WorkOrderDetailPage.tsx` | Engineer: 6 tabs (incl. 7-item Internal QC & Direct Submit); QC: 3 tabs (`Formal QC`, `Drawings`, `AI Pre-Check`) | Build `internal_qc` API + role-specific tab switching with exact Tailwind active styling |
| **S3 Folder Management** | Flat `input/` & `project files/{sheet_id}/` | Database-backed `ProjectFolder` (`id, project_id, name, parent_id, s3_prefix`) synced with S3 presigned URLs | Add `project_folders` table (migration `0014`) + CRUD & presigned upload endpoints + UI panel |
| **PDF Drawing Viewer** | Basic canvas fallback | Virtualized single-page PDF.js `<canvas>` renderer with Zoom/Pan/Pinch, Fit Page/Width, Rotate, Fullscreen | Build `ProductionPdfViewer.tsx` with single-page virtualization & stale task cancellation |
| **Real AI Inference** | Gateway with local fallback | `/api/v1/ai/chat` (vLLM/Ollama/HF/OpenAI Llama 3.3 + top-5 RAG) & `/api/v1/ai/analyze-drawing` (Qwen2.5-VL-7B) | Wire real HTTP inference clients (`VLLM_BASE_URL`, `OLLAMA_BASE_URL`, `HF_API_TOKEN`) + `"Needs Human Verification"` flags |
| **Project Analytics** | Static KPI counters | Real SQLAlchemy aggregations: WBS Completion %, QC Rejection Reasons Pie Chart, Engineer Workload Bar Chart | Build `/api/v1/projects/{id}/analytics` + `ProjectAnalyticsTab.tsx` + `"Welcome back, {User Name}"` |
