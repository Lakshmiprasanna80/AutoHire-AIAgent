from datetime import datetime, timezone
from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    JSON,
    String,
    Text,
)
from sqlalchemy.orm import relationship
from backend.app.database import Base


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class CandidateProfile(Base):
    __tablename__ = "candidate_profiles"

    id = Column(Integer, primary_key=True, index=True)
    full_name = Column(String(200), default="Candidate")
    email = Column(String(255), default="")
    resume_filename = Column(String(255), nullable=False)
    resume_hash = Column(String(64), index=True)
    raw_text = Column(Text, default="")
    skills = Column(JSON, default=list)
    education = Column(JSON, default=list)
    projects = Column(JSON, default=list)
    experience = Column(JSON, default=list)
    total_experience_years = Column(Float, default=0.0)
    graduation_year = Column(Integer, nullable=True)
    preferred_roles = Column(JSON, default=list)
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime(timezone=True), default=utc_now)
    updated_at = Column(DateTime(timezone=True), default=utc_now, onupdate=utc_now)


class TelegramStatus(Base):
    __tablename__ = "telegram_status"

    id = Column(Integer, primary_key=True, index=True)
    connected = Column(Boolean, default=False)
    account_name = Column(String(200), default="")
    monitored_channels_count = Column(Integer, default=0)
    last_heartbeat_at = Column(DateTime(timezone=True), nullable=True)
    last_message_at = Column(DateTime(timezone=True), nullable=True)
    status_message = Column(String(500), default="Worker not connected yet")
    updated_at = Column(DateTime(timezone=True), default=utc_now, onupdate=utc_now)


class TelegramChannel(Base):
    __tablename__ = "telegram_channels"

    id = Column(Integer, primary_key=True, index=True)
    channel_id = Column(String(128), unique=True, index=True, nullable=False)
    username = Column(String(200), default="")
    title = Column(String(300), nullable=False)
    is_monitored = Column(Boolean, default=True)
    messages_collected = Column(Integer, default=0)
    last_message_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utc_now)


class JobPosting(Base):
    __tablename__ = "job_postings"

    id = Column(Integer, primary_key=True, index=True)

    # Deduplication & source tracking
    dedupe_key = Column(String(64), index=True, nullable=False)
    source_channel_id = Column(String(128), default="")
    source_channel_name = Column(String(300), default="")
    source_message_id = Column(String(128), default="")
    source_message_text = Column(Text, default="")
    original_shared_url = Column(String(2048), default="")
    resolved_url = Column(String(2048), default="")

    # Extracted job details
    company_name = Column(String(300), default="Unknown")
    job_title = Column(String(300), default="Unknown Role")
    location = Column(String(300), default="Not specified")
    job_description = Column(Text, default="")
    required_skills = Column(JSON, default=list)
    preferred_skills = Column(JSON, default=list)
    mandatory_requirements = Column(JSON, default=list)
    preferred_qualifications = Column(JSON, default=list)
    education_requirements = Column(String(500), default="")
    experience_text = Column(String(200), default="")
    min_experience_years = Column(Float, nullable=True)
    max_experience_years = Column(Float, nullable=True)
    graduation_years_allowed = Column(JSON, default=list)
    jd_fetch_status = Column(String(64), default="pending")  # fetched | fallback_message | failed

    # AI Matching & Fresher Eligibility
    match_score = Column(Float, default=0.0)
    skill_score = Column(Float, default=0.0)
    role_relevance_score = Column(Float, default=0.0)
    education_score = Column(Float, default=0.0)
    eligibility_status = Column(String(64), default="pending")  # eligible | rejected_experience | rejected_mandatory | rejected_low_score | rejected_graduation_year
    is_fresher_eligible = Column(Boolean, default=False)
    is_shortlisted = Column(Boolean, default=False)
    match_reason = Column(Text, default="")
    rejection_reason = Column(Text, default="")
    matched_skills = Column(JSON, default=list)
    missing_skills = Column(JSON, default=list)

    # Official company application link verification
    official_apply_url = Column(String(2048), default="")
    official_domain = Column(String(255), default="")
    link_verified = Column(Boolean, default=False)
    link_verification_status = Column(String(64), default="unverified")  # verified | unverified | unavailable | third_party_only
    link_verification_notes = Column(Text, default="")
    link_http_status = Column(Integer, nullable=True)

    # Deduplication & Email tracking
    is_duplicate = Column(Boolean, default=False)
    duplicate_of_id = Column(Integer, ForeignKey("job_postings.id"), nullable=True)
    emailed_in_report_id = Column(Integer, ForeignKey("daily_reports.id"), nullable=True)

    collected_at = Column(DateTime(timezone=True), default=utc_now, index=True)
    processed_at = Column(DateTime(timezone=True), nullable=True)

    report = relationship("DailyReport", back_populates="jobs")


class DailyReport(Base):
    __tablename__ = "daily_reports"

    id = Column(Integer, primary_key=True, index=True)
    report_date = Column(String(32), index=True)  # YYYY-MM-DD in Asia/Kolkata
    period_start = Column(DateTime(timezone=True), nullable=True)
    period_end = Column(DateTime(timezone=True), nullable=True)
    total_collected = Column(Integer, default=0)
    total_duplicates = Column(Integer, default=0)
    total_rejected = Column(Integer, default=0)
    total_shortlisted = Column(Integer, default=0)
    total_verified_links = Column(Integer, default=0)
    recipient_email = Column(String(255), default="")
    email_status = Column(String(64), default="pending")  # sent | failed | console_logged
    email_error = Column(Text, default="")
    created_at = Column(DateTime(timezone=True), default=utc_now)

    jobs = relationship("JobPosting", back_populates="report")


class AppSettings(Base):
    __tablename__ = "app_settings"

    id = Column(Integer, primary_key=True, index=True)
    recipient_email = Column(String(255), default="")
    min_match_score = Column(Float, default=60.0)
    max_required_experience_years = Column(Float, default=1.0)
    daily_email_enabled = Column(Boolean, default=True)
    daily_email_hour = Column(Integer, default=20)
    daily_email_minute = Column(Integer, default=0)
    timezone = Column(String(64), default="Asia/Kolkata")
    require_verified_official_link = Column(Boolean, default=False)
    updated_at = Column(DateTime(timezone=True), default=utc_now, onupdate=utc_now)
