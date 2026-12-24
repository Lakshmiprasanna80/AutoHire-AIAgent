# AIAuto Hire — AI-Powered Telegram Job Monitoring, Resume Matching & Chrome Extension

An end-to-end AI job discovery and fresher eligibility agent that monitors 50–100 joined Telegram IT job channels, fetches the actual job description behind every link, compares it against your PDF resume, enforces strict fresher eligibility (0–1 years), filters at `>= 60%` match score, removes duplicates, verifies official company application links, and emails you a clean digest every day at **8:00 PM IST** (`Asia/Kolkata`).

---

## Project Structure

```text
AIAuto Hire/
├── backend/                  # FastAPI API, SQLAlchemy DB, AI matcher, JD extractor, link verifier, emailer
│   ├── app/
│   │   ├── api/routes.py
│   │   ├── services/
│   │   │   ├── resume_parser.py
│   │   │   ├── jd_extractor.py
│   │   │   ├── matcher.py
│   │   │   ├── link_verifier.py
│   │   │   ├── deduplicator.py
│   │   │   ├── emailer.py
│   │   │   ├── llm_client.py
│   │   │   └── pipeline.py
│   │   ├── config.py
│   │   ├── database.py
│   │   ├── models.py
│   │   ├── schemas.py
│   │   ├── security.py
│   │   └── main.py
│   ├── requirements.txt
│   └── Dockerfile
├── worker/                   # Persistent Telethon worker for 50-100 Telegram channels
│   ├── telegram_worker.py
│   ├── generate_session.py
│   ├── requirements.txt
│   └── Dockerfile
├── scheduler/                # Daily 8:00 PM IST (Asia/Kolkata) email digest scheduler
│   ├── daily_scheduler.py
│   ├── requirements.txt
│   └── Dockerfile
├── extension/                # Chrome Extension (Manifest V3, HTML/CSS/JS)
│   ├── manifest.json
│   ├── background.js
│   ├── popup.html / .css / .js
│   ├── dashboard.html / .css / .js
│   └── icons/
├── docs/
│   ├── ARCHITECTURE.md
│   ├── TELEGRAM_SETUP.md
│   └── DEPLOYMENT.md
├── tests/
│   └── test_pipeline.py
├── .env.example              # Safe environment variable template
├── .gitignore                # Protects .env, *.session, *.pdf, *.db
├── docker-compose.yml
├── render.yaml               # One-click 24/7 cloud blueprint (Render)
└── railway.toml
```

---

## Local Setup (VS Code)

### 1. Create Virtual Environment & Install Backend Dependencies
```bash
python -m venv .venv
# Windows PowerShell:
.venv\Scripts\Activate.ps1
# macOS/Linux:
source .venv/bin/activate

pip install -r backend/requirements.txt
```

### 2. Configure Environment Variables
```bash
cp .env.example .env
```
Edit `.env` with your email provider, optional LLM key (OpenAI/Gemini), and Telegram credentials.
Without an LLM key, the backend runs cleanly in deterministic heuristic mode.

### 3. Start the Backend API
```bash
uvicorn backend.app.main:app --reload --port 8000
```
Interactive API docs: http://localhost:8000/docs

### 4. Start the Telegram Worker (Optional Locally)
See [docs/TELEGRAM_SETUP.md](docs/TELEGRAM_SETUP.md) to generate `TELEGRAM_STRING_SESSION` once, then run:
```bash
pip install -r worker/requirements.txt
python worker/telegram_worker.py
```

### 5. Start the Daily 8:00 PM IST Scheduler
```bash
pip install -r scheduler/requirements.txt
python scheduler/daily_scheduler.py
```

### 6. Load the Chrome Extension (Manifest V3)
1. Open Chrome and navigate to `chrome://extensions`.
2. Turn ON **Developer mode** (top-right).
3. Click **Load unpacked** and select the `extension/` folder.
4. Click the **AIAuto Hire** icon → **Open Full Dashboard**.

### 7. Run Automated Tests
```bash
pytest -v
```

---

## Cloud Deployment (Runs 24/7 Even When Laptop Is OFF)
See [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) for complete Render Blueprint (`render.yaml`) and Docker Compose instructions.

## Security Checklist Before Pushing to GitHub
- Never commit `.env`
- Never commit `*.session` or `TELEGRAM_STRING_SESSION`
- Never commit personal resume PDFs (`uploads/`, `*.pdf`)
- Never commit local SQLite databases (`*.db`)
All of these are already protected by `.gitignore`.
