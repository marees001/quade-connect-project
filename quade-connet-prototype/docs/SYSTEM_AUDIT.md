# QUADE CONNECT — System Audit

**Audit Date:** 2026-11-25  
**Scope:** Full-stack inspection of `quade-connet-prototype/backend` (FastAPI + SQLAlchemy + Alembic) and `quade-connet-prototype/frontend` (React 18 + TypeScript + Vite + Tailwind CSS).

## 1. Current System Inventory
- **Backend Framework:** Python 3.12, FastAPI, SQLAlchemy 2.0 ORM, Alembic (13 migrations `0001` through `0013_multi_model_ai_platform`).
- **Database:** SQLite (`quade_connect.db`) in local dev; PostgreSQL-ready SQLAlchemy models & Alembic migrations (`DATABASE_URL` env var).
- **Authentication & RBAC:** JWT Bearer tokens (`app/core/security.py`, `app/api/v1/endpoints/auth.py`), enforcing `ONE EMAIL = ONE ROLE` across 6 core roles (`client`, `admin`, `product_engineer`/`team_lead`, `pm`, `engineer`, `qc`).
- **Storage:** AWS S3 Presigned PUT/GET URLs (`app/services/s3.py`) with local fallback vault when AWS credentials are absent, plus Box OAuth 2.0 (`box_oauth.py`).
- **Frontend:** React 18, TypeScript, Vite 5, Tailwind CSS, React Router v6, TanStack Query v5, Lucide Icons.

## 2. Diagnosed Production Gaps
1. **S3 Folder Hierarchy:** Files are stored in `documents` / `project_documents`, but there is no database-backed `project_folders` table tracking custom folder trees and S3 prefixes (`{client}-{project}/{folder_name}/`).
2. **Role-Specific WBS Views & Engineer Internal QC:** `WorkOrderDetailPage.tsx` currently shows the same 5 tabs to every role; Engineers need 6 dedicated tabs (including a persistent 7-item **Internal QC** gate and direct **Submit to QC** action), while QC Reviewers need a focused 3-tab view (`Formal QC`, `Drawings`, `AI Pre-Check`).
3. **PDF Viewer Performance:** `CanvasPdfViewer.tsx` needs explicit single-page virtualization, stale-render task cancellation, pan/zoom/pinch controls, Fit-to-Page, Fit-to-Width, Rotate, and Fullscreen controls for large multi-page architectural PDFs.
4. **Real AI Inference Gateway:** `ai_gateway_service.py` has the 5-model catalog and BGE-M3 hybrid RAG, but needs dedicated `/api/v1/ai/chat` (vLLM / Ollama / HF Inference / OpenAI configurable client for Llama 3.3 70B + top-5 RAG) and `/api/v1/ai/analyze-drawing` (`Qwen2.5-VL-7B` vision endpoint flagging `"Needs Human Verification"`).
5. **Real Project Analytics:** No dedicated SQLAlchemy aggregation endpoint computing `(Completed WBS Tasks / Total WBS Tasks) * 100`, QC Rejection Reasons (Pie Chart), and Engineer Workload (Bar Chart).
