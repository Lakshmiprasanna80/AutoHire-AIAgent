# Cloud Deployment Guide (24/7 Operation When Laptop Is OFF)

This project is designed to run continuously in the cloud with:
1. **FastAPI Backend API** (`backend/Dockerfile`)
2. **Persistent Telegram Worker** (`worker/Dockerfile`)
3. **Managed PostgreSQL Database**
4. **Automated 8:00 PM IST Scheduler** (`scheduler/Dockerfile`, `Asia/Kolkata`, `30 14 * * *` UTC)
5. **Email Delivery Service** (Resend API recommended for cloud, or Gmail SMTP with App Password)

---

## Option A: One-Click Render Deployment (Recommended)

A complete `render.yaml` Blueprint is included at the repository root.

1. Push this repo to a **private** or public GitHub repository (verify `.gitignore` hides `.env`, `*.session`, `*.pdf`, `*.db`).
2. Go to https://dashboard.render.com → **New** → **Blueprint**.
3. Connect your GitHub repository. Render will detect:
   - `aiautohire-db` (PostgreSQL)
   - `aiautohire-backend` (Web service)
   - `aiautohire-telegram-worker` (Persistent background worker)
   - `aiautohire-daily-digest` (Cron job at `30 14 * * *` UTC = **8:00 PM IST**)
4. Fill in the secret environment variables marked `sync: false`:
   - `TELEGRAM_API_ID`
   - `TELEGRAM_API_HASH`
   - `TELEGRAM_STRING_SESSION`
   - `LLM_API_KEY` (OpenAI or Gemini key)
   - `RESEND_API_KEY` (from https://resend.com)
   - `EMAIL_FROM` (e.g. `AIAuto Hire <onboarding@resend.dev>`)
   - `EMAIL_TO` (your email address)
5. Click **Apply**. Your AI agent will now monitor Telegram 24/7 and email you every day at **8:00 PM IST**, even when your laptop is switched OFF.

## Option B: Docker Compose (VPS / AWS EC2 / DigitalOcean / Railway)

```bash
cp .env.example .env
# Edit .env with your real keys and PostgreSQL URL
docker compose up -d --build
```

Check status:
```bash
docker compose ps
docker compose logs -f worker
```

## Connecting the Chrome Extension to Your Cloud Backend
1. Open Chrome → `chrome://extensions` → enable **Developer mode**.
2. Click **Load unpacked** → select the `extension/` folder.
3. Click the extension icon → **Open Full Dashboard** → **Schedule & Settings**.
4. Enter your deployed `Backend API URL` (e.g. `https://aiautohire-backend.onrender.com`) and your `API_SECRET_KEY`.
5. Click **Save Connection & Reload**.
6. Go to **Resume Profile** and upload your PDF resume.
