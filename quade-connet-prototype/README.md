# QUADE CONNECT — Enterprise Work Management, Teams Chat & Video Meetings

**QUADE CONNECT** is a local-first, open-source work management operating system combining the configurable board power of monday.com with native Teams channel messaging, in-app HD video meetings, and multi-role client portals.

---

## 🌟 Phase 1 Implementation Overview

### 1. High-Conversion SaaS Landing Page
- Modern dark-tech aesthetic with animated gradients and live interactive board preview.
- Quick role selectors for **Admin Console**, **Internal Team Workspace**, and **Client Portal**.
- One-click **"Launch Live Interactive Demo"** button.

### 2. Multi-Role Authentication with Phone/Email OTP Verification
- **Roles / Categories Supported:**
  - `admin`: Super Admin / Executive Governance
  - `user`: Internal Team Member / Engineering / PM
  - `client`: External Client / Stakeholder Portal
- **Create Account (Registration):**
  - Requires: `Full Name`, `Email (Mail ID)`, `Phone Number`, `Password`, `Role`.
  - **OTP Verification Workflow:** Dispatches a 6-digit OTP code to email/phone. Account is only activated once OTP is verified. Includes a convenient test auto-fill badge in development mode.
- **Login:**
  - Supports flexible authentication using **either Mail ID OR Phone Number** + Password.
  - Category / Role enforcement preventing cross-role privilege escalation.
  - **1-Click Demo Logins:**
    - 👑 **Admin:** `admin@quade.io` or `+19876543210` / `admin123`
    - 🧭 **Product Engineer:** `pe@quade.io` or `+19876543212` / `pe123456`
    - 👥 **Team Lead:** `teamlead@quade.io` or `+19876543216` / `lead123456`
    - 📋 **Project Manager:** `pm@quade.io` or `+19876543211` / `pm123456`
    - 🛠️ **Common Engineer:** `engineer@quade.io` or `+19876543213` / `eng123456`
    - ✅ **QC Reviewer:** `qc@quade.io` or `+19876543214` / `qc123456`
    - 🌐 **Client Portal:** `client@quade.io` or `+19876543215` / `client123`

### 3. Configurable Monday.com-Grade Dynamic Board Engine
- **Multiple Board Profiles:** Internal Engineering Roadmap vs. Client Portal Deliverables Tracker.
- **Groups:** Color-coded headers, item counters, progress bars, and collapse/expand.
- **Dynamic Columns & Values:**
  - Item Name & Checkbox selection
  - Owner (Avatars)
  - Interactive Status Pills (Done, Working on it, Stuck, In Review, Not Started) with 1-click color popover palette
  - Priority Badges (Critical, High, Medium, Low)
  - Timeline & Dates
  - Subitems: Expandable nested micro-tasks with independent owners and deadlines
  - Inline `+ Add Item` input row in every group
- **Multi-View System:**
  - **Table View**: Dynamic dense grid with inline editing.
  - **Kanban View**: Status-based visual columns with drag-ready cards.
  - **Gantt / Timeline View**: Horizontal schedule projection with progress bars.

### 4. Teams Chat System
- Real-time channel communications (`#general-announcements`, `#sprint-engineering`, `#client-feedback-room`).
- Direct messages with online status dots.
- Message threads with rich metadata, attachments, and interactive emoji reactions (`👍`, `🔥`, `🚀`, `❤️`).
- **1-Click "Start Video Call"** button directly from any channel.

### 5. HD Video Meeting Calls
- Real-time video conferencing interface.
- Dynamic participant video grid with active speaker detection and glowing indicator.
- Control bar:
  - 🎤 Mute / Unmute Microphone
  - 📹 Turn Camera On / Off
  - 🖥️ Screen Share Toggle
  - ✋ Raise Hand Toggle
  - 💬 In-Call Chat Drawer
  - 🔴 Leave Meeting Button
- One-click "Copy Meeting Link" sharing.

---

## 🚀 How to Run

### Frontend (React + TypeScript + Tailwind + Vite)
```bash
cd frontend
npm run dev
```
Open [http://localhost:3000](http://localhost:3000) in your browser.

### Backend (Python FastAPI)
```bash
cd backend
python main.py
```
API Documentation will be live at [http://localhost:8000/docs](http://localhost:8000/docs).

### Run Test Suites
```bash
# Backend unit tests
cd backend
python test_api.py

# Frontend production build verification
cd frontend
npm run build
```

