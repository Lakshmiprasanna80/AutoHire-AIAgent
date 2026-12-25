from datetime import datetime
from typing import Any, List, Optional
from pydantic import BaseModel, ConfigDict, Field


class CandidateProfileOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    full_name: str
    email: str
    resume_filename: str
    skills: List[str] = []
    education: List[Any] = []
    projects: List[Any] = []
    experience: List[Any] = []
    total_experience_years: float = 0.0
    graduation_year: Optional[int] = None
    preferred_roles: List[str] = []
    is_active: bool = True
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class TelegramChannelIn(BaseModel):
    channel_id: str
    username: str = ""
    title: str
    is_monitored: bool = True


class TelegramChannelOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    channel_id: str
    username: str
    title: str
    is_monitored: bool
    messages_collected: int
    last_message_at: Optional[datetime] = None


class TelegramHeartbeatIn(BaseModel):
    connected: bool = True
    account_name: str = ""
    monitored_channels_count: int = 0
    status_message: str = "Connected and monitoring"
    channels: Optional[List[TelegramChannelIn]] = None


class TelegramStatusOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    connected: bool
    account_name: str
    monitored_channels_count: int
    last_heartbeat_at: Optional[datetime] = None
    last_message_at: Optional[datetime] = None
    status_message: str


class JobIngestIn(BaseModel):
    source_channel_id: str = ""
    source_channel_name: str = "Manual Submission"
    source_message_id: str = ""
    message_text: str
    shared_url: Optional[str] = None
    override_html: Optional[str] = None  # optional for testing / pre-fetched HTML


class JobPostingOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    source_channel_name: str
    original_shared_url: str
    resolved_url: str
    company_name: str
    job_title: str
    location: str
    job_description: str = ""
    source_message_text: str = ""
    required_skills: List[str] = []
    preferred_skills: List[str] = []
    mandatory_requirements: List[str] = []
    preferred_qualifications: List[str] = []
    education_requirements: str
    experience_text: str
    min_experience_years: Optional[float] = None
    max_experience_years: Optional[float] = None
    jd_fetch_status: str
    match_score: float
    skill_score: float
    role_relevance_score: float
    education_score: float
    eligibility_status: str
    is_fresher_eligible: bool
    is_shortlisted: bool
    match_reason: str
    rejection_reason: str
    matched_skills: List[str] = []
    missing_skills: List[str] = []
    official_apply_url: str
    official_domain: str
    link_verified: bool
    link_verification_status: str
    link_verification_notes: str
    link_http_status: Optional[int] = None
    is_duplicate: bool
    collected_at: Optional[datetime] = None


class DailyReportOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    report_date: str
    period_start: Optional[datetime] = None
    period_end: Optional[datetime] = None
    total_collected: int
    total_duplicates: int
    total_rejected: int
    total_shortlisted: int
    total_verified_links: int
    recipient_email: str
    email_status: str
    email_error: str
    created_at: Optional[datetime] = None


class AppSettingsIn(BaseModel):
    recipient_email: Optional[str] = None
    min_match_score: Optional[float] = Field(default=None, ge=0, le=100)
    max_required_experience_years: Optional[float] = Field(default=None, ge=0, le=10)
    daily_email_enabled: Optional[bool] = None
    daily_email_hour: Optional[int] = Field(default=None, ge=0, le=23)
    daily_email_minute: Optional[int] = Field(default=None, ge=0, le=59)
    timezone: Optional[str] = None
    require_verified_official_link: Optional[bool] = None


class AppSettingsOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    recipient_email: str
    min_match_score: float
    max_required_experience_years: float
    daily_email_enabled: bool
    daily_email_hour: int
    daily_email_minute: int
    timezone: str
    require_verified_official_link: bool


class DashboardStatsOut(BaseModel):
    total_jobs_collected: int
    jobs_today: int
    shortlisted_jobs: int
    shortlisted_today: int
    rejected_jobs: int
    duplicates_removed: int
    verified_official_links: int
    monitored_channels: int
    has_active_resume: bool
    telegram_connected: bool
    last_report_date: Optional[str] = None
    last_report_status: Optional[str] = None
