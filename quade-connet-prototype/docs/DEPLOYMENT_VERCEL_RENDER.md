# QUADE CONNECT — Production Deployment Guide (Vercel + Render)

This guide deploys **QUADE CONNECT** as a live web application:
- **Frontend (React + Vite):** Hosted on **Vercel**
- **Backend (Python + FastAPI):** Hosted on **Render**
- **Database:** **Render Managed PostgreSQL** (recommended; local SQLite is ephemeral on Render)
- **File Storage:** **AWS S3** (recommended for persistent project/drawing PDFs) or **Box OAuth 2.0**

---

## 1. Deploy Backend on Render

1. Go to https://dashboard.render.com and click **New +** → **Blueprint** (recommended, uses `render.yaml`) OR **Web Service**.
2. Connect your GitHub repository: `marees001/quade-connect-project`.
3. If creating manually as a **Web Service**:
   - **Root Directory:** `quade-connet-prototype/backend`
   - **Runtime:** Python 3 (`3.11.11`)
   - **Build Command:** `pip install -r requirements.txt`
   - **Start Command:** `python -m alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port $PORT`
   - **Health Check Path:** `/health`
4. Create a **Render PostgreSQL** database and link its Internal Database URL to `DATABASE_URL`.
5. Set the required **Environment Variables** in Render (see `backend/.env.example`):
   - `APP_ENV=production`
   - `SECRET_KEY` (64-char random hex)
   - `TOKEN_ENCRYPTION_KEY` (Fernet key for OAuth tokens)
   - `DATABASE_URL` (from Render PostgreSQL)
   - `FRONTEND_URL` (set after Vercel deploy, e.g. `https://quade-connect-project.vercel.app`)
   - `BACKEND_CORS_ORIGINS` (same Vercel URL; comma-separated if multiple)
   - `BACKEND_PUBLIC_URL` (your Render URL, e.g. `https://quade-connect-api.onrender.com`)
   - `STORAGE_PROVIDER=s3`, `AWS_REGION`, `S3_BUCKET`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`
6. Verify `https://<your-render-service>.onrender.com/health` returns `{"status": "healthy", ...}`.

---

## 2. Deploy Frontend on Vercel

1. Go to https://vercel.com/new and import `marees001/quade-connect-project`.
2. Configure **Project Settings**:
   - **Framework Preset:** `Vite`
   - **Root Directory:** `quade-connet-prototype/frontend`
   - **Build Command:** `npm run build`
   - **Output Directory:** `dist`
3. Add **Environment Variable**:
   - `VITE_API_BASE_URL` = `https://<your-render-service>.onrender.com/api/v1`
   *(Optional: `VITE_GOOGLE_CLIENT_ID`, `VITE_SENTRY_DSN`)*
4. Click **Deploy**. `frontend/vercel.json` automatically handles React Router SPA rewrites.

---

## 3. Connect Frontend & Backend Live URLs

1. Copy your live Vercel URL (e.g., `https://quade-connect-project.vercel.app`).
2. In **Render → Environment**, set:
   - `FRONTEND_URL=https://quade-connect-project.vercel.app`
   - `BACKEND_CORS_ORIGINS=https://quade-connect-project.vercel.app`
3. Trigger a redeploy on Render so CORS picks up the live Vercel domain.

---

## 4. Live Deployment Testing Checklist

- [ ] `GET https://<render-url>/health` returns HTTP `200` (`healthy`)
- [ ] `GET https://<render-url>/docs` loads Swagger UI
- [ ] Opening `https://<vercel-url>` renders the Landing Page without console/CORS errors
- [ ] Refreshing `https://<vercel-url>/auth/login` or `/dashboard/admin` does NOT 404
- [ ] Login succeeds for Admin, Engineer, QC, and Client roles
- [ ] Project intake submission & S3 file upload/preview work
- [ ] Work Order creation, WBS timers, and 101 QC Checklist persist across page reloads
- [ ] Employee Settings → Calendar Plugins loads status without CORS errors
