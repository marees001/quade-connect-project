# QUADE CONNECT — Internal Pilot Launch Plan (2 Weeks)

## 1. Objective & Scope
Validate end-to-end production readiness of QUADE CONNECT across the full millwork operational lifecycle (**Client Intake → Admin/PE Approval → WBS Breakdown → Engineering Execution & Timers → Internal QC → Automated R1–R6/B1 QC & Rejection Loop → Executive Analytics**) with **5 internal pilot users** over **14 calendar days**.

---

## 2. Pilot Cohort (5 Internal Users)

| # | Role | Primary Workspace | Key Pilot Responsibilities |
|---|---|---|---|
| 1 | **Admin** | `/dashboard/admin` & `/dashboard/admin/analytics` | Approve incoming projects, manage user roles, review profitability & QC rejection telemetry daily. |
| 2 | **Product Engineer (PE)** | `/dashboard/product-engineer` & `/dashboard/admin/analytics` | Break projects into WBS Work Orders, import/export Excel schedules, monitor engineer workload & efficiency. |
| 3 | **Engineer #1** | `/dashboard/engineer` & `/engineer/work-orders/:id` | Execute 6-tab WBS tasks with live timers, complete 7-item Internal QC, upload shop drawing PDFs to S3, resolve QC redlines. |
| 4 | **Engineer #2** | `/dashboard/engineer` & `/engineer/work-orders/:id` | Parallel execution of shop drawings, testing multi-user concurrency, timer accuracy, and WebSocket notifications. |
| 5 | **QC Reviewer** | `/dashboard/qc` | Run S3-backed automated R1–R6/B1 checks with 1:1 PyMuPDF overlays, generate Llama 3.3 AI fix instructions, approve or reject back to engineers. |

---

## 3. Two-Week Rollout Schedule

### Week 1 — Onboarding, Shadow Run & First Live Projects
- **Day 1 (Kickoff & Provisioning):**
  - Provision 5 accounts with strong passwords & verified roles.
  - Run 45-minute live walkthrough of each role's workspace and Notification Center.
  - Confirm SSL (`https://quadeconnect.com`), Sentry error capture, Prometheus `/metrics`, Grafana dashboard, and nightly 02:00 AM S3 backup (`scripts/backup.sh`).
- **Days 2–3 (Live Project Intake & WBS):**
  - Submit 100% of new internal millwork projects via the Client Intake PDF-first flow.
  - PE creates Work Orders + WBS breakdowns and assigns Engineers #1 and #2.
- **Days 4–5 (Engineering, Timers & QC Automation):**
  - Engineers run live timers, complete Internal QC, and submit PDFs to QC.
  - QC Reviewer runs automated R1–R6/B1 checks, tests at least 2 full Rejection → AI Fix Instruction → Engineer Resubmit loops.

### Week 2 — Full Production Load, Telemetry Review & Go/No-Go
- **Days 6–10 (Steady-State Operations):**
  - Daily 10-minute standup to review Sentry issues, Grafana p95 latency, and user friction points.
  - Admin & PE review `/dashboard/admin/analytics` to validate Estimated vs. Actual Hours variance and Top Failed QC Rules.
- **Day 11 (Disaster Recovery Drill):**
  - Run `scripts/backup.sh` and verify restore integrity in a staging PostgreSQL container using `scripts/restore.sh`.
- **Days 12–14 (Retrospective & Go/No-Go Sign-Off):**
  - Score all Go-Live criteria, prioritize P1/P2 backlog items, and sign off for full company rollout.

---

## 4. Daily Tracking & Feedback Cadence

| Signal | Source / Tool | Owner | Frequency |
|---|---|---|---|
| **Daily Active Usage** | Grafana (`Active Authenticated Sessions/min`) + Analytics Hub | Admin | Daily (9:00 AM) |
| **API Latency (p95) & 5xx Errors** | Grafana (`grafana/dashboards/quade.json`) & Prometheus `/metrics` | DevOps / Admin | Continuous |
| **Exceptions (Backend, React, AI)** | Sentry (`SENTRY_DSN` + `VITE_SENTRY_DSN`) | Engineering Lead | Real-time alerts |
| **Bug Reports & Feature Requests** | Shared Pilot Triage Sheet / GitHub Issues (`pilot-bug`, `pilot-feature`) | PE + All 5 Users | Daily standup |
| **Nightly DB Backup Health** | `/var/log/quade-backup.log` & `s3://quade-backups/postgres/` | DevOps / Admin | Daily (8:30 AM) |

### Severity Definitions
- **Critical (P0):** Data loss, authentication/RBAC bypass, S3 upload failure, or complete workspace outage → **Fix within 4 hours**.
- **High (P1):** Broken workflow step with manual workaround (e.g., timer drift, PDF overlay misalignment) → **Fix within 24 hours**.
- **Medium/Low (P2/P3):** UI polish, copy tweaks, new feature requests → **Logged for post-pilot sprint**.

---

## 5. Pilot Success Criteria (Go / No-Go Gate)

The platform is approved for company-wide Go-Live if **all** of the following are met at the end of Week 2:
1. **100% Adoption on New Projects:** Every new project initiated during the 2-week pilot is submitted, tracked, and reviewed end-to-end inside QUADE CONNECT.
2. **0 Data Loss:** Zero lost projects, work orders, time logs, or S3 drawing files; nightly S3 backup & restore drill passes 100%.
3. **< 3 Critical (P0) Bugs:** Fewer than 3 critical bugs encountered across the entire 14-day pilot, with 0 unresolved P0 bugs at sign-off.
4. **Performance SLA:** API p95 latency remains `< 500ms` and 5xx error rate `< 0.5%` under normal and peak load.
5. **Security & RBAC Integrity:** Zero unauthorized cross-tenant or cross-role data exposures verified across all 5 pilot accounts.
