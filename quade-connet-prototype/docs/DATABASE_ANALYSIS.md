# QUADE CONNECT — Database Analysis

## 1. Existing Schema (Migrations `0001`–`0013`)
- **Core Entities:** `users`, `roles`, `permissions`, `customers`, `projects`, `project_members`, `project_reviews`, `audit_events`, `notifications`, `email_log`.
- **Operations & WBS:** `work_orders`, `work_order_breakdowns`, `tasks`, `time_logs`, `drawings`, `drawing_revisions`, `work_order_documents`, `project_documents`, `project_notes`, `documents`, `document_versions`.
- **QC & Employee Experience:** `qc_checklist_categories`, `qc_checklist_items`, `qc_review_responses`, `employee_questions`, `question_messages`, `employee_achievements`, `learning_courses`, `employee_enrollments`.
- **AI Platform:** `ai_knowledge_documents`, `ai_knowledge_chunks`, `ai_gateway_logs`, `ai_drawing_inspections`.

## 2. New Tables Added in Migration `0014_production_upgrade`
1. **`project_folders`**:
   - Columns: `id` (PK), `project_id` (FK -> `projects.id`, indexed), `name` (String 120), `parent_id` (self-FK -> `project_folders.id`, nullable), `s3_prefix` (String 512), `is_deleted` (Boolean), `created_by` (FK -> `users.id`), `created_at`, `updated_at`.
2. **`internal_qc_results`**:
   - Columns: `id` (PK), `work_order_id` (FK -> `work_orders.id`, indexed), `item_key` (String 60), `item_label` (String 160), `status` (String 20: `Pass` / `Fail` / `N/A`), `comment` (Text), `evidence` (String 255), `checked_by` (FK -> `users.id`), `updated_at`.
   - Unique constraint: `(work_order_id, item_key)` for idempotent upsert.
