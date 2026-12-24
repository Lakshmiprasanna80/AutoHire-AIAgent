"""
Automated Daily Email Scheduler (Asia/Kolkata - 8:00 PM IST)

Modes:
  - Continuous daemon (default, for docker-compose / Railway / VPS):
      python scheduler/daily_scheduler.py
  - One-shot run (for Render Cron Jobs / GitHub Actions / system cron):
      python scheduler/daily_scheduler.py --run-once
"""
import argparse
import logging
import os
from zoneinfo import ZoneInfo
import httpx
from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger
from dotenv import load_dotenv

load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("daily_scheduler")

BACKEND_API_URL = os.getenv("BACKEND_API_URL", "http://localhost:8000").rstrip("/")
if not BACKEND_API_URL.startswith(("http://", "https://")):
    BACKEND_API_URL = "https://" + BACKEND_API_URL

API_SECRET_KEY = os.getenv("API_SECRET_KEY", "")
TIMEZONE = os.getenv("TIMEZONE", "Asia/Kolkata")
DAILY_EMAIL_HOUR = int(os.getenv("DAILY_EMAIL_HOUR", "20"))
DAILY_EMAIL_MINUTE = int(os.getenv("DAILY_EMAIL_MINUTE", "0"))


def trigger_daily_email():
    headers = {"Content-Type": "application/json"}
    if API_SECRET_KEY:
        headers["X-API-Key"] = API_SECRET_KEY

    url = f"{BACKEND_API_URL}/api/reports/send-now?hours_back=24"
    logger.info("Triggering daily digest email via %s", url)
    try:
        with httpx.Client(timeout=60.0) as client:
            resp = client.post(url, headers=headers)
            resp.raise_for_status()
            data = resp.json()
            logger.info(
                "Daily digest completed: date=%s shortlisted=%s duplicates=%s status=%s",
                data.get("report_date"),
                data.get("total_shortlisted"),
                data.get("total_duplicates"),
                data.get("email_status"),
            )
    except Exception as exc:
        logger.error("Failed to trigger daily digest: %s", exc)
        raise


def main():
    parser = argparse.ArgumentParser(description="AIAuto Hire Daily IST Email Scheduler")
    parser.add_argument("--run-once", action="store_true", help="Trigger digest immediately and exit")
    args = parser.parse_args()

    if args.run_once:
        trigger_daily_email()
        return

    tz = ZoneInfo(TIMEZONE)
    scheduler = BlockingScheduler(timezone=tz)
    scheduler.add_job(
        trigger_daily_email,
        CronTrigger(hour=DAILY_EMAIL_HOUR, minute=DAILY_EMAIL_MINUTE, timezone=tz),
        id="daily_digest_email",
        replace_existing=True,
    )
    logger.info(
        "Scheduler started: daily digest will run at %02d:%02d %s",
        DAILY_EMAIL_HOUR,
        DAILY_EMAIL_MINUTE,
        TIMEZONE,
    )
    scheduler.start()


if __name__ == "__main__":
    main()
