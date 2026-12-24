from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from sqlalchemy.orm import Session
from backend.app.config import get_settings
from backend.app.models import AppSettings, CandidateProfile, DailyReport, JobPosting, TelegramChannel
from backend.app.schemas import JobIngestIn
from backend.app.services.deduplicator import build_dedupe_key, find_duplicate_job
from backend.app.services.emailer import build_digest_content, send_email
from backend.app.services.jd_extractor import (
    clean_html_to_text,
    extract_job_details,
    extract_urls,
    fetch_page_following_redirects,
    pick_best_job_url,
)
from backend.app.services.link_verifier import verify_official_application_link
from backend.app.services.matcher import evaluate_match


def get_or_create_settings(db: Session) -> AppSettings:
    cfg = get_settings()
    row = db.query(AppSettings).first()
    if not row:
        row = AppSettings(
            recipient_email=cfg.EMAIL_TO,
            min_match_score=cfg.MIN_MATCH_SCORE,
            max_required_experience_years=cfg.MAX_REQUIRED_EXPERIENCE_YEARS,
            daily_email_enabled=True,
            daily_email_hour=cfg.DAILY_EMAIL_HOUR,
            daily_email_minute=cfg.DAILY_EMAIL_MINUTE,
            timezone=cfg.TIMEZONE,
        )
        db.add(row)
        db.commit()
        db.refresh(row)
    return row


def process_job_message(
    db: Session,
    payload: JobIngestIn,
    skip_live_network: bool = False,
) -> JobPosting:
    """
    Full pipeline for an incoming Telegram job notification:
    1. Extract URL & follow redirects to fetch actual job description
    2. Parse structured job details (company, title, skills, experience, mandatory vs preferred)
    3. Deduplicate against previously collected postings
    4. Match against active candidate resume profile + enforce fresher eligibility rules
    5. Verify official company application link
    6. Persist record in database
    """
    now = datetime.now(timezone.utc)
    app_settings = get_or_create_settings(db)

    urls = extract_urls(payload.message_text)
    shared_url = payload.shared_url or pick_best_job_url(urls)
    resolved_url = shared_url
    page_title = ""
    jd_text = ""
    jd_fetch_status = "fallback_message"

    if payload.override_html:
        page_title, jd_text = clean_html_to_text(payload.override_html)
        jd_fetch_status = "fetched"
    elif shared_url and not skip_live_network:
        resolved_url, html_body, _status, fetch_status = fetch_page_following_redirects(shared_url)
        jd_fetch_status = fetch_status
        if html_body:
            page_title, jd_text = clean_html_to_text(html_body)

    details = extract_job_details(
        message_text=payload.message_text,
        resolved_url=resolved_url,
        page_title=page_title,
        jd_text=jd_text,
    )

    dedupe_key = build_dedupe_key(
        details["company_name"],
        details["job_title"],
        details["location"],
        resolved_url,
    )
    duplicate = find_duplicate_job(
        db,
        dedupe_key=dedupe_key,
        company_name=details["company_name"],
        job_title=details["job_title"],
        resolved_url=resolved_url,
    )

    job = JobPosting(
        dedupe_key=dedupe_key,
        source_channel_id=payload.source_channel_id,
        source_channel_name=payload.source_channel_name,
        source_message_id=payload.source_message_id,
        source_message_text=payload.message_text[:5000],
        original_shared_url=shared_url,
        resolved_url=resolved_url,
        company_name=details["company_name"],
        job_title=details["job_title"],
        location=details["location"],
        job_description=details["job_description"],
        required_skills=details["required_skills"],
        preferred_skills=details["preferred_skills"],
        mandatory_requirements=details["mandatory_requirements"],
        preferred_qualifications=details["preferred_qualifications"],
        education_requirements=details["education_requirements"],
        experience_text=details["experience_text"],
        min_experience_years=details["min_experience_years"],
        max_experience_years=details["max_experience_years"],
        graduation_years_allowed=details["graduation_years_allowed"],
        jd_fetch_status=jd_fetch_status,
        collected_at=now,
        processed_at=now,
    )

    if duplicate:
        job.is_duplicate = True
        job.duplicate_of_id = duplicate.id
        job.eligibility_status = "duplicate"
        job.rejection_reason = f"Duplicate of job #{duplicate.id} ({duplicate.company_name} - {duplicate.job_title})."
    else:
        profile = (
            db.query(CandidateProfile)
            .filter(CandidateProfile.is_active == True)  # noqa: E712
            .order_by(CandidateProfile.updated_at.desc())
            .first()
        )
        if profile:
            candidate_dict = {
                "skills": profile.skills or [],
                "education": profile.education or [],
                "projects": profile.projects or [],
                "experience": profile.experience or [],
                "total_experience_years": profile.total_experience_years or 0.0,
                "graduation_year": profile.graduation_year,
                "preferred_roles": profile.preferred_roles or [],
            }
            match_res = evaluate_match(
                details,
                candidate_dict,
                min_match_score=app_settings.min_match_score,
                max_required_experience_years=app_settings.max_required_experience_years,
            )
            job.match_score = match_res["match_score"]
            job.skill_score = match_res["skill_score"]
            job.role_relevance_score = match_res["role_relevance_score"]
            job.education_score = match_res["education_score"]
            job.eligibility_status = match_res["eligibility_status"]
            job.is_fresher_eligible = match_res["is_fresher_eligible"]
            job.is_shortlisted = match_res["is_shortlisted"]
            job.match_reason = match_res["match_reason"]
            job.rejection_reason = match_res["rejection_reason"]
            job.matched_skills = match_res["matched_skills"]
            job.missing_skills = match_res["missing_skills"]
        else:
            job.eligibility_status = "pending_resume"
            job.rejection_reason = "No active resume uploaded yet."

        # Verify official application link (especially for shortlisted jobs)
        if job.is_shortlisted or resolved_url:
            link_res = verify_official_application_link(
                company_name=job.company_name,
                job_title=job.job_title,
                resolved_url=resolved_url,
                skip_live_probe=skip_live_network,
            )
            job.official_apply_url = link_res["official_apply_url"]
            job.official_domain = link_res["official_domain"]
            job.link_verified = link_res["link_verified"]
            job.link_verification_status = link_res["link_verification_status"]
            job.link_verification_notes = link_res["link_verification_notes"]
            job.link_http_status = link_res["link_http_status"]

            if app_settings.require_verified_official_link and not job.link_verified:
                job.is_shortlisted = False
                job.eligibility_status = "rejected_unverified_link"
                job.rejection_reason = "Official company application link could not be verified."

    # Update channel counter if tracked
    if payload.source_channel_id:
        ch = db.query(TelegramChannel).filter(TelegramChannel.channel_id == payload.source_channel_id).first()
        if ch:
            ch.messages_collected = (ch.messages_collected or 0) + 1
            ch.last_message_at = now

    db.add(job)
    db.commit()
    db.refresh(job)
    return job


def generate_and_send_daily_report(db: Session, hours_back: int = 24) -> DailyReport:
    """
    Generates the daily report for jobs collected in the previous `hours_back` hours,
    sends the email digest (or 'no suitable opportunities found' notification), and saves history.
    """
    app_settings = get_or_create_settings(db)
    tz = ZoneInfo(app_settings.timezone or "Asia/Kolkata")
    now_utc = datetime.now(timezone.utc)
    period_start = now_utc - timedelta(hours=hours_back)
    report_date = now_utc.astimezone(tz).strftime("%Y-%m-%d")

    jobs_in_period = (
        db.query(JobPosting)
        .filter(JobPosting.collected_at >= period_start, JobPosting.collected_at <= now_utc)
        .order_by(JobPosting.match_score.desc())
        .all()
    )

    total_collected = len(jobs_in_period)
    total_duplicates = sum(1 for j in jobs_in_period if j.is_duplicate)
    shortlisted = [j for j in jobs_in_period if j.is_shortlisted and not j.is_duplicate]
    total_rejected = total_collected - total_duplicates - len(shortlisted)
    total_verified = sum(1 for j in shortlisted if j.link_verified)

    stats = {
        "total_collected": total_collected,
        "total_duplicates": total_duplicates,
        "total_rejected": total_rejected,
        "total_shortlisted": len(shortlisted),
    }

    subject, plain_text, html_body = build_digest_content(report_date, shortlisted, stats)
    recipient = app_settings.recipient_email or get_settings().EMAIL_TO
    if not recipient:
        profile = db.query(CandidateProfile).filter(CandidateProfile.is_active == True).first()  # noqa: E712
        if profile and profile.email:
            recipient = profile.email

    email_status, email_error = send_email(recipient, subject, plain_text, html_body)

    report = DailyReport(
        report_date=report_date,
        period_start=period_start,
        period_end=now_utc,
        total_collected=total_collected,
        total_duplicates=total_duplicates,
        total_rejected=total_rejected,
        total_shortlisted=len(shortlisted),
        total_verified_links=total_verified,
        recipient_email=recipient or "",
        email_status=email_status,
        email_error=email_error,
    )
    db.add(report)
    db.commit()
    db.refresh(report)

    for job in shortlisted:
        job.emailed_in_report_id = report.id
    db.commit()

    return report
