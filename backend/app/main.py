import asyncio
import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from zoneinfo import ZoneInfo

from backend.app.api.routes import router as api_router
from backend.app.config import get_settings
from backend.app.database import SessionLocal, init_db
from backend.app.services.pipeline import generate_and_send_daily_report

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)
settings = get_settings()
_scheduler: BackgroundScheduler | None = None
_worker_task: asyncio.Task | None = None


def _run_embedded_digest():
    db = SessionLocal()
    try:
        logger.info("Running embedded daily 8:00 PM IST digest job...")
        generate_and_send_daily_report(db, hours_back=24)
    except Exception:
        logger.exception("Embedded daily digest failed")
    finally:
        db.close()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    global _scheduler, _worker_task
    init_db()
    if settings.ENABLE_EMBEDDED_SCHEDULER:
        tz = ZoneInfo(settings.TIMEZONE or "Asia/Kolkata")
        _scheduler = BackgroundScheduler(timezone=tz)
        _scheduler.add_job(
            _run_embedded_digest,
            CronTrigger(hour=settings.DAILY_EMAIL_HOUR, minute=settings.DAILY_EMAIL_MINUTE, timezone=tz),
            id="daily_digest_ist",
            replace_existing=True,
        )
        _scheduler.start()
        logger.info(
            "Embedded scheduler started for %02d:%02d %s",
            settings.DAILY_EMAIL_HOUR,
            settings.DAILY_EMAIL_MINUTE,
            settings.TIMEZONE,
        )
    if settings.ENABLE_EMBEDDED_WORKER:
        port = os.getenv("PORT", str(settings.APP_PORT))
        os.environ.setdefault("BACKEND_API_URL", f"http://127.0.0.1:{port}")
        try:
            from worker.telegram_worker import run_worker
            _worker_task = asyncio.create_task(run_worker())
            logger.info("Embedded Telegram worker started.")
        except Exception:
            logger.exception("Failed to start embedded Telegram worker")
    yield
    if _worker_task:
        _worker_task.cancel()
    if _scheduler:
        _scheduler.shutdown(wait=False)


app = FastAPI(
    title="AIAuto Hire API",
    description="AI-Powered Telegram Job Monitoring, Resume Matching, Official Link Verification & Daily Email Digest API",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(api_router)

FRONTEND_DIR = Path(__file__).resolve().parents[2] / "frontend"
if FRONTEND_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="frontend-static")


@app.get("/")
def root():
    index_file = FRONTEND_DIR / "index.html"
    if index_file.exists():
        return FileResponse(str(index_file))
    return {
        "name": "AIAuto Hire API",
        "version": "1.0.0",
        "docs": "/docs",
        "health": "/api/health",
    }
