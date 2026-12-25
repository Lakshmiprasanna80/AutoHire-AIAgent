import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.app.database import Base
from backend.app.models import CandidateProfile
from backend.app.schemas import JobIngestIn
from backend.app.services.jd_extractor import extract_experience_bounds
from backend.app.services.link_verifier import verify_official_application_link
from backend.app.services.matcher import evaluate_match
from backend.app.services.pipeline import generate_and_send_daily_report, process_job_message
from backend.app.services.resume_parser import parse_resume_text


@pytest.fixture
def db_session():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    TestingSession = sessionmaker(bind=engine)
    session = TestingSession()
    try:
        yield session
    finally:
        session.close()


def test_resume_parser_extracts_fresher_profile():
    sample = """
    Rahul Kumar
    rahul.kumar@example.com
    Education
    B.Tech in Computer Science, 2025
    Technical Skills
    Python, FastAPI, SQL, React, JavaScript, Git, Docker, AWS
    Projects
    Job Tracker API using FastAPI and PostgreSQL
    """
    parsed = parse_resume_text(sample)
    assert parsed["email"] == "rahul.kumar@example.com"
    assert parsed["graduation_year"] == 2025
    assert parsed["total_experience_years"] == 0.0
    assert "python" in parsed["skills"]
    assert "fastapi" in parsed["skills"]
    assert "react" in parsed["skills"]


def test_fresher_eligibility_rejects_mandatory_2_plus_years_even_with_100_percent_skills():
    candidate = {
        "skills": ["python", "fastapi", "postgresql", "docker", "aws"],
        "education": ["B.Tech Computer Science"],
        "total_experience_years": 0.0,
        "graduation_year": 2025,
        "preferred_roles": ["software engineer", "backend developer"],
    }
    job = {
        "company_name": "Acme Corp",
        "job_title": "Backend Engineer",
        "required_skills": ["python", "fastapi", "postgresql", "docker", "aws"],
        "experience_text": "2-4 years",
        "min_experience_years": 2.0,
        "education_requirements": "B.Tech in CS",
        "job_description": "Mandatory minimum 2+ years of professional backend experience required.",
    }
    result = evaluate_match(job, candidate, min_match_score=60.0, max_required_experience_years=1.0)
    assert result["is_fresher_eligible"] is False
    assert result["is_shortlisted"] is False
    assert result["eligibility_status"] == "rejected_experience"


def test_fresher_eligibility_accepts_zero_to_one_year_high_match():
    candidate = {
        "skills": ["python", "fastapi", "sql", "git", "docker"],
        "education": ["B.Tech Computer Science"],
        "total_experience_years": 0.0,
        "graduation_year": 2025,
        "preferred_roles": ["software engineer"],
    }
    job = {
        "company_name": "NovaTech",
        "job_title": "Software Development Engineer (SDE-1)",
        "required_skills": ["python", "fastapi", "sql", "git"],
        "experience_text": "0-1 years",
        "min_experience_years": 0.0,
        "education_requirements": "B.Tech in Computer Science",
        "job_description": "Open to freshers and 0-1 years experience. Build REST APIs in FastAPI and SQL.",
    }
    result = evaluate_match(job, candidate, min_match_score=60.0, max_required_experience_years=1.0)
    assert result["is_fresher_eligible"] is True
    assert result["is_shortlisted"] is True
    assert result["match_score"] >= 60.0


def test_low_match_score_is_rejected():
    candidate = {
        "skills": ["python", "sql"],
        "education": ["B.Tech CS"],
        "total_experience_years": 0.0,
        "graduation_year": 2025,
        "preferred_roles": ["backend developer"],
    }
    job = {
        "company_name": "MobileCo",
        "job_title": "iOS Swift Developer",
        "required_skills": ["swift", "kotlin", "android", "flutter", "firebase"],
        "experience_text": "0-1 years",
        "min_experience_years": 0.0,
        "education_requirements": "Bachelor's",
        "job_description": "Fresher mobile developer needed.",
    }
    result = evaluate_match(job, candidate, min_match_score=60.0, max_required_experience_years=1.0)
    assert result["is_shortlisted"] is False
    assert result["eligibility_status"] == "rejected_low_score"


def test_official_link_verifier_never_marks_telegram_or_third_party_as_official():
    tg_res = verify_official_application_link(
        "Acme", "SDE Intern", "https://t.me/some_job_channel/123", skip_live_probe=True
    )
    assert tg_res["link_verified"] is False
    assert tg_res["official_apply_url"] == ""
    assert tg_res["link_verification_status"] == "third_party_only"

    ats_res = verify_official_application_link(
        "Stripe", "Software Engineer New Grad", "https://boards.greenhouse.io/stripe/jobs/12345", skip_live_probe=True
    )
    assert ats_res["link_verified"] is True
    assert ats_res["official_apply_url"] == "https://boards.greenhouse.io/stripe/jobs/12345"


def test_experience_bounds_extraction():
    lo, hi, _ = extract_experience_bounds("Looking for 0-1 years of experience.")
    assert lo == 0.0 and hi == 1.0

    lo2, hi2, _ = extract_experience_bounds("Minimum 3+ years of software experience required.")
    assert lo2 == 3.0


def test_pipeline_deduplication_and_daily_report(db_session, monkeypatch):
    from backend.app.config import get_settings
    monkeypatch.setenv("EMAIL_PROVIDER", "console")
    get_settings.cache_clear()
    db_session.add(
        CandidateProfile(
            full_name="Test Fresher",
            email="fresher@example.com",
            resume_filename="resume.pdf",
            skills=["python", "fastapi", "sql", "docker", "git"],
            education=["B.Tech Computer Science"],
            total_experience_years=0.0,
            graduation_year=2025,
            preferred_roles=["software engineer", "backend developer"],
            is_active=True,
        )
    )
    db_session.commit()

    html = """
    <html><head><title>Software Engineer - Acme</title></head>
    <body>
      <h1>Software Engineer</h1>
      <p>Company: Acme</p>
      <p>Location: Bengaluru</p>
      <p>Experience: 0-1 years (Freshers welcome)</p>
      <p>Required skills: Python, FastAPI, SQL, Docker, Git</p>
    </body></html>
    """

    payload1 = JobIngestIn(
        source_channel_id="ch1",
        source_channel_name="IT Jobs Channel 1",
        source_message_id="101",
        message_text="Acme is hiring Software Engineer! Apply: https://careers.acme.com/jobs/1",
        override_html=html,
    )
    payload2 = JobIngestIn(
        source_channel_id="ch2",
        source_channel_name="IT Jobs Channel 2",
        source_message_id="202",
        message_text="Hiring alert! Acme Software Engineer: https://careers.acme.com/jobs/1?utm_source=tg",
        override_html=html,
    )

    job1 = process_job_message(db_session, payload1, skip_live_network=True)
    job2 = process_job_message(db_session, payload2, skip_live_network=True)

    assert job1.is_duplicate is False
    assert job1.is_shortlisted is True
    assert job1.link_verified is True
    assert job2.is_duplicate is True
    assert job2.duplicate_of_id == job1.id

    report = generate_and_send_daily_report(db_session, hours_back=24)
    assert report.total_collected == 2
    assert report.total_duplicates == 1
    assert report.total_shortlisted == 1
    assert report.total_verified_links == 1
    assert report.email_status in ("console_logged", "sent")
