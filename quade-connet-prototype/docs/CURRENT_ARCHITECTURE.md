# QUADE CONNECT — Current Architecture

## 1. High-Level Topology
- **Client Tier (`frontend/`, port `3000`)**: React 18 + TypeScript SPA served by Vite. Communicates exclusively with `/api/v1/*` via `frontend/src/lib/api.ts` using Bearer JWT tokens. Zero AWS, S3, or LLM provider keys exist in frontend code.
- **API & Business Logic Tier (`backend/`, port `8000`)**: FastAPI modular routers mounted under `/api/v1`:
  - `auth.py`, `admin_users.py`: Single-role JWT auth & employee directory.
  - `projects.py`, `client_intake.py`, `admin_review.py`, `admin_assignment.py`, `workflow.py`: 7-stage project lifecycle & multi-assignee teams.
  - `admin_work_orders.py`, `tasks.py`, `engineer_work.py`: Millwork WBS Work Orders, 18 auto-generated micro-tasks, Estimation Engine (`WBS-EXCEL-2026.1`), and breakdown timers.
  - `qc_review.py`: 12-category 101 QC Checklist, rejection loop, and QC training assignment.
  - `documents.py`, `project_workspace.py`, `box_oauth.py`: S3 presigned URLs, versioned sheets, shared project notes, and Box OAuth 2.0.
  - `employee_experience.py`, `ai_platform.py`: Employee Dashboard, My Day, Technical Questions, Learning Center, AI Gateway, BGE-M3 Hybrid RAG, Qwen2.5-VL, and Qwen2.5-Coder.
- **Persistence Tier**: SQLAlchemy ORM + Alembic migrations (`0001`–`0014`).
