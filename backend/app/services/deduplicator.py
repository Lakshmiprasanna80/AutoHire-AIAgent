import hashlib
import re
from difflib import SequenceMatcher
from typing import Optional
from sqlalchemy.orm import Session
from backend.app.models import JobPosting


def normalize_text(value: str) -> str:
    value = (value or "").lower().strip()
    value = re.sub(r"[^a-z0-9\s]", " ", value)
    value = re.sub(r"\s+", " ", value)
    return value.strip()


def build_dedupe_key(company_name: str, job_title: str, location: str, resolved_url: str = "") -> str:
    c = normalize_text(company_name)
    t = normalize_text(job_title)
    loc = normalize_text(location)
    if c and c != "unknown" and t and t != "unknown role":
        seed = f"{c}|{t}|{loc}"
    elif resolved_url:
        seed = resolved_url.split("?")[0].rstrip("/").lower()
    else:
        seed = f"{c}|{t}|{loc}"
    return hashlib.sha256(seed.encode("utf-8")).hexdigest()[:32]


def find_duplicate_job(
    db: Session,
    dedupe_key: str,
    company_name: str,
    job_title: str,
    resolved_url: str = "",
) -> Optional[JobPosting]:
    # 1. Exact dedupe key match
    existing = (
        db.query(JobPosting)
        .filter(JobPosting.dedupe_key == dedupe_key, JobPosting.is_duplicate == False)  # noqa: E712
        .first()
    )
    if existing:
        return existing

    # 2. Same normalized URL match (strip tracking query params)
    if resolved_url:
        clean_url = resolved_url.split("?")[0].rstrip("/").lower()
        if len(clean_url) > 15:
            candidates = (
                db.query(JobPosting)
                .filter(JobPosting.is_duplicate == False, JobPosting.resolved_url != "")  # noqa: E712
                .order_by(JobPosting.collected_at.desc())
                .limit(200)
                .all()
            )
            for job in candidates:
                other_url = (job.resolved_url or "").split("?")[0].rstrip("/").lower()
                if other_url and other_url == clean_url:
                    return job

    # 3. Fuzzy company + title similarity across recent non-duplicate postings
    norm_c = normalize_text(company_name)
    norm_t = normalize_text(job_title)
    if norm_c and norm_c != "unknown" and norm_t and norm_t != "unknown role":
        recent = (
            db.query(JobPosting)
            .filter(JobPosting.is_duplicate == False)  # noqa: E712
            .order_by(JobPosting.collected_at.desc())
            .limit(200)
            .all()
        )
        for job in recent:
            jc = normalize_text(job.company_name)
            jt = normalize_text(job.job_title)
            if not jc or not jt:
                continue
            c_sim = SequenceMatcher(None, norm_c, jc).ratio()
            t_sim = SequenceMatcher(None, norm_t, jt).ratio()
            if c_sim >= 0.90 and t_sim >= 0.85:
                return job

    return None
