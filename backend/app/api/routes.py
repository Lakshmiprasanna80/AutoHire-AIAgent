from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import List, Optional
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from sqlalchemy.orm import Session

from backend.app.config import get_settings
from backend.app.database import get_db
from backend.app.models import (
    AppSettings,
    CandidateProfile,
    DailyReport,
    JobPosting,
    TelegramChannel,
    TelegramStatus,
)
from backend.app.schemas import (
    AppSettingsIn,
    AppSettingsOut,
    CandidateProfileOut,
    DailyReportOut,
    DashboardStatsOut,
    JobIngestIn,
    JobPostingOut,
    TelegramChannelOut,
    TelegramHeartbeatIn,
    TelegramStatusOut,
)
from backend.app.security import verify_api_key
from backend.app.services.link_verifier import verify_official_application_link
from backend.app.services.pipeline import (
    generate_and_send_daily_report,
    get_or_create_settings,
    process_job_message,
)
from backend.app.services.resume_parser import (
    compute_sha256,
    extract_text_from_pdf,
    parse_resume_text,
)

router = APIRouter(prefix="/api")


@router.get("/health")
def health_check():
    return {
        "status": "ok",
        "service": "AIAuto Hire Backend",
        "timezone": get_settings().TIMEZONE,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


@router.get("/dashboard/stats", response_model=DashboardStatsOut, dependencies=[Depends(verify_api_key)])
def get_dashboard_stats(db: Session = Depends(get_db)):
    cfg = get_settings()
    tz = ZoneInfo(cfg.TIMEZONE or "Asia/Kolkata")
    now_ist = datetime.now(tz)
    start_of_day_utc = now_ist.replace(hour=0, minute=0, second=0, microsecond=0).astimezone(timezone.utc)

    total_jobs = db.query(JobPosting).count()
    jobs_today = db.query(JobPosting).filter(JobPosting.collected_at >= start_of_day_utc).count()
    shortlisted = db.query(JobPosting).filter(JobPosting.is_shortlisted == True, JobPosting.is_duplicate == False).count()  # noqa: E712
    shortlisted_today = (
        db.query(JobPosting)
        .filter(
            JobPosting.collected_at >= start_of_day_utc,
            JobPosting.is_shortlisted == True,  # noqa: E712
            JobPosting.is_duplicate == False,  # noqa: E712
        )
        .count()
    )
    duplicates = db.query(JobPosting).filter(JobPosting.is_duplicate == True).count()  # noqa: E712
    rejected = total_jobs - duplicates - shortlisted
    verified = (
        db.query(JobPosting)
        .filter(JobPosting.link_verified == True, JobPosting.is_duplicate == False)  # noqa: E712
        .count()
    )
    channels = db.query(TelegramChannel).filter(TelegramChannel.is_monitored == True).count()  # noqa: E712
    has_resume = db.query(CandidateProfile).filter(CandidateProfile.is_active == True).first() is not None  # noqa: E712

    tg_status = db.query(TelegramStatus).first()
    tg_connected = False
    if tg_status and tg_status.connected and tg_status.last_heartbeat_at:
        hb = tg_status.last_heartbeat_at
        if hb.tzinfo is None:
            hb = hb.replace(tzinfo=timezone.utc)
        tg_connected = (datetime.now(timezone.utc) - hb) < timedelta(minutes=10)

    last_report = db.query(DailyReport).order_by(DailyReport.created_at.desc()).first()

    return DashboardStatsOut(
        total_jobs_collected=total_jobs,
        jobs_today=jobs_today,
        shortlisted_jobs=shortlisted,
        shortlisted_today=shortlisted_today,
        rejected_jobs=max(0, rejected),
        duplicates_removed=duplicates,
        verified_official_links=verified,
        monitored_channels=channels,
        has_active_resume=has_resume,
        telegram_connected=tg_connected,
        last_report_date=last_report.report_date if last_report else None,
        last_report_status=last_report.email_status if last_report else None,
    )


# --- Resume Endpoints ---
@router.post("/resume/upload", response_model=CandidateProfileOut, dependencies=[Depends(verify_api_key)])
async def upload_resume(file: UploadFile = File(...), db: Session = Depends(get_db)):
    if not file.filename or not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Only PDF resume files are supported.")

    pdf_bytes = await file.read()
    if len(pdf_bytes) == 0:
        raise HTTPException(status_code=400, detail="Uploaded PDF file is empty.")
    if len(pdf_bytes) > 10 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="PDF file exceeds 10 MB limit.")

    try:
        raw_text = extract_text_from_pdf(pdf_bytes)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Failed to read PDF: {exc}")

    if not raw_text:
        raise HTTPException(status_code=400, detail="Could not extract any text from the PDF. Please upload a text-based PDF.")

    parsed = parse_resume_text(raw_text)
    file_hash = compute_sha256(pdf_bytes)

    # Save file safely outside git (uploads/ is gitignored)
    upload_dir = Path(get_settings().UPLOAD_DIR)
    upload_dir.mkdir(parents=True, exist_ok=True)
    safe_name = f"{file_hash[:16]}_{Path(file.filename).name}"
    (upload_dir / safe_name).write_bytes(pdf_bytes)

    # Deactivate previous active profiles
    db.query(CandidateProfile).update({CandidateProfile.is_active: False})

    profile = CandidateProfile(
        full_name=parsed["full_name"],
        email=parsed["email"],
        resume_filename=file.filename,
        resume_hash=file_hash,
        raw_text=raw_text[:30000],
        skills=parsed["skills"],
        education=parsed["education"],
        projects=parsed["projects"],
        experience=parsed["experience"],
        total_experience_years=parsed["total_experience_years"],
        graduation_year=parsed["graduation_year"],
        preferred_roles=parsed["preferred_roles"],
        is_active=True,
    )
    db.add(profile)
    db.commit()
    db.refresh(profile)

    # Populate recipient email if empty
    app_settings = get_or_create_settings(db)
    if not app_settings.recipient_email and profile.email:
        app_settings.recipient_email = profile.email
        db.commit()

    return profile


@router.get("/resume/profile", response_model=Optional[CandidateProfileOut], dependencies=[Depends(verify_api_key)])
def get_active_profile(db: Session = Depends(get_db)):
    profile = (
        db.query(CandidateProfile)
        .filter(CandidateProfile.is_active == True)  # noqa: E712
        .order_by(CandidateProfile.updated_at.desc())
        .first()
    )
    return profile


# --- Telegram Status & Channels ---
@router.post("/telegram/heartbeat", response_model=TelegramStatusOut, dependencies=[Depends(verify_api_key)])
def telegram_heartbeat(payload: TelegramHeartbeatIn, db: Session = Depends(get_db)):
    now = datetime.now(timezone.utc)
    status = db.query(TelegramStatus).first()
    if not status:
        status = TelegramStatus()
        db.add(status)

    status.connected = payload.connected
    status.account_name = payload.account_name
    status.monitored_channels_count = payload.monitored_channels_count
    status.status_message = payload.status_message
    status.last_heartbeat_at = now

    if payload.channels is not None:
        for ch_in in payload.channels:
            existing = db.query(TelegramChannel).filter(TelegramChannel.channel_id == ch_in.channel_id).first()
            if existing:
                existing.username = ch_in.username
                existing.title = ch_in.title
                existing.is_monitored = ch_in.is_monitored
            else:
                db.add(
                    TelegramChannel(
                        channel_id=ch_in.channel_id,
                        username=ch_in.username,
                        title=ch_in.title,
                        is_monitored=ch_in.is_monitored,
                    )
                )
        status.monitored_channels_count = len([c for c in payload.channels if c.is_monitored])

    db.commit()
    db.refresh(status)
    return status


@router.get("/telegram/status", response_model=TelegramStatusOut, dependencies=[Depends(verify_api_key)])
def get_telegram_status(db: Session = Depends(get_db)):
    status = db.query(TelegramStatus).first()
    if not status:
        return TelegramStatusOut(
            connected=False,
            account_name="",
            monitored_channels_count=0,
            last_heartbeat_at=None,
            last_message_at=None,
            status_message="Telegram worker has not reported in yet.",
        )
    return status


@router.get("/telegram/channels", response_model=List[TelegramChannelOut], dependencies=[Depends(verify_api_key)])
def list_telegram_channels(db: Session = Depends(get_db)):
    return db.query(TelegramChannel).order_by(TelegramChannel.messages_collected.desc(), TelegramChannel.title.asc()).all()


@router.patch("/telegram/channels/{channel_id}/toggle", response_model=TelegramChannelOut, dependencies=[Depends(verify_api_key)])
def toggle_telegram_channel(channel_id: str, db: Session = Depends(get_db)):
    ch = db.query(TelegramChannel).filter(TelegramChannel.channel_id == channel_id).first()
    if not ch:
        raise HTTPException(status_code=404, detail="Channel not found.")
    ch.is_monitored = not bool(ch.is_monitored)
    db.commit()
    db.refresh(ch)
    return ch


# --- Jobs Endpoints ---
@router.post("/jobs/ingest", response_model=JobPostingOut, dependencies=[Depends(verify_api_key)])
def ingest_job(payload: JobIngestIn, db: Session = Depends(get_db)):
    job = process_job_message(db, payload)
    status = db.query(TelegramStatus).first()
    if status:
        status.last_message_at = datetime.now(timezone.utc)
        db.commit()
    return job


@router.get("/jobs", response_model=List[JobPostingOut], dependencies=[Depends(verify_api_key)])
def list_jobs(
    shortlisted_only: bool = Query(default=False),
    include_duplicates: bool = Query(default=False),
    min_score: Optional[float] = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
):
    q = db.query(JobPosting)
    if shortlisted_only:
        q = q.filter(JobPosting.is_shortlisted == True)  # noqa: E712
    if not include_duplicates:
        q = q.filter(JobPosting.is_duplicate == False)  # noqa: E712
    if min_score is not None:
        q = q.filter(JobPosting.match_score >= min_score)
    return q.order_by(JobPosting.collected_at.desc(), JobPosting.match_score.desc()).limit(limit).all()


@router.get("/jobs/{job_id}", response_model=JobPostingOut, dependencies=[Depends(verify_api_key)])
def get_job(job_id: int, db: Session = Depends(get_db)):
    job = db.query(JobPosting).filter(JobPosting.id == job_id).first()
    if not job:
        raise HTTPException(status_code=404, detail="Job not found.")
    return job


@router.post("/jobs/{job_id}/reverify", response_model=JobPostingOut, dependencies=[Depends(verify_api_key)])
def reverify_job_link(job_id: int, db: Session = Depends(get_db)):
    job = db.query(JobPosting).filter(JobPosting.id == job_id).first()
    if not job:
        raise HTTPException(status_code=404, detail="Job not found.")
    res = verify_official_application_link(job.company_name, job.job_title, job.resolved_url or job.original_shared_url)
    job.official_apply_url = res["official_apply_url"]
    job.official_domain = res["official_domain"]
    job.link_verified = res["link_verified"]
    job.link_verification_status = res["link_verification_status"]
    job.link_verification_notes = res["link_verification_notes"]
    job.link_http_status = res["link_http_status"]
    db.commit()
    db.refresh(job)
    return job


# --- Reports & Email Scheduler Endpoints ---
@router.get("/reports", response_model=List[DailyReportOut], dependencies=[Depends(verify_api_key)])
def list_reports(limit: int = Query(default=30, ge=1, le=200), db: Session = Depends(get_db)):
    return db.query(DailyReport).order_by(DailyReport.created_at.desc()).limit(limit).all()


@router.post("/reports/send-now", response_model=DailyReportOut, dependencies=[Depends(verify_api_key)])
def trigger_daily_report(hours_back: int = Query(default=24, ge=1, le=168), db: Session = Depends(get_db)):
    return generate_and_send_daily_report(db, hours_back=hours_back)


# --- Settings Endpoints ---
@router.get("/settings", response_model=AppSettingsOut, dependencies=[Depends(verify_api_key)])
def read_settings(db: Session = Depends(get_db)):
    return get_or_create_settings(db)


@router.put("/settings", response_model=AppSettingsOut, dependencies=[Depends(verify_api_key)])
def update_settings(payload: AppSettingsIn, db: Session = Depends(get_db)):
    row: AppSettings = get_or_create_settings(db)
    data = payload.model_dump(exclude_unset=True)
    for key, value in data.items():
        setattr(row, key, value)
    db.commit()
    db.refresh(row)
    return row
