import json
import re
from typing import Any, Dict, List, Optional, Tuple
from backend.app.services.llm_client import call_llm_json

# Role synonym groups so related roles match even without identical job titles
ROLE_CLUSTERS = [
    {"software engineer", "software developer", "sde", "swe", "application developer", "programmer", "associate software engineer", "graduate engineer trainee", "get"},
    {"backend developer", "backend engineer", "python developer", "java developer", "api developer", "node.js developer", "node developer", "django developer", "fastapi developer"},
    {"frontend developer", "frontend engineer", "ui developer", "react developer", "angular developer", "web developer"},
    {"full stack developer", "full stack engineer", "fullstack developer", "mern developer", "mean developer", "software developer"},
    {"data analyst", "business analyst", "bi analyst", "analytics engineer"},
    {"data scientist", "machine learning engineer", "ml engineer", "ai engineer", "genai engineer", "nlp engineer"},
    {"qa engineer", "test engineer", "sdet", "automation engineer", "quality analyst"},
    {"devops engineer", "cloud engineer", "site reliability engineer", "sre", "platform engineer"},
    {"android developer", "ios developer", "mobile developer", "flutter developer", "react native developer"},
    {"intern", "internship", "software intern", "sde intern", "engineering intern", "trainee"},
]


def _normalize_skills(skills: List[str]) -> set:
    aliases = {
        "postgres": "postgresql",
        "nextjs": "next.js",
        "nodejs": "node.js",
        "golang": "go",
        "oops": "oop",
        "js": "javascript",
        "ts": "typescript",
    }
    normalized = set()
    for s in skills or []:
        clean = str(s).lower().strip()
        if clean:
            normalized.add(aliases.get(clean, clean))
    return normalized


def _role_relevance_score(job_title: str, preferred_roles: List[str]) -> float:
    title_l = (job_title or "").lower()
    if not title_l:
        return 50.0
    if not preferred_roles:
        return 60.0

    pref_l = [r.lower() for r in preferred_roles]
    # Direct substring match
    if any(r in title_l or title_l in r for r in pref_l):
        return 100.0

    # Cluster match (understands related roles like SDE <-> Software Developer <-> Backend)
    for cluster in ROLE_CLUSTERS:
        title_in = any(term in title_l for term in cluster)
        pref_in = any(any(term in r for term in cluster) for r in pref_l)
        if title_in and pref_in:
            return 90.0

    # General entry-level IT role fallback
    if any(k in title_l for k in ("software", "developer", "engineer", "analyst", "intern", "trainee", "sde", "programmer", "it ")):
        return 75.0
    return 35.0


def _education_score(job_edu: str, candidate_edu: List[Any]) -> float:
    if not job_edu or job_edu.lower() == "not specified":
        return 85.0
    job_l = job_edu.lower()
    cand_text = " ".join(str(e) for e in (candidate_edu or [])).lower()
    if not cand_text:
        return 60.0
    for degree_group in (("b.tech", "btech", "b.e", "be", "bachelor", "computer science", "engineering"), ("m.tech", "mtech", "mca", "m.sc", "master")):
        if any(d in job_l for d in degree_group) and any(d in cand_text for d in degree_group):
            return 95.0
    return 65.0


def _check_fresher_eligibility(
    job: Dict[str, Any],
    candidate: Dict[str, Any],
    max_required_experience_years: float = 1.0,
) -> Tuple[bool, str, str]:
    """
    Returns (is_eligible, eligibility_status, rejection_reason).
    Hard-rejects mandatory 2+ years experience regardless of skill match score.
    """
    min_exp = job.get("min_experience_years")
    cand_exp = float(candidate.get("total_experience_years") or 0.0)
    jd_lower = (job.get("job_description") or "").lower()
    title_lower = (job.get("job_title") or "").lower()

    # Check explicit senior/lead titles combined with experience
    if min_exp is not None and min_exp > max_required_experience_years and cand_exp < min_exp:
        return (
            False,
            "rejected_experience",
            f"Requires minimum {min_exp:g} years of experience (max allowed for fresher: {max_required_experience_years:g} yr).",
        )

    # Secondary safety regex check for "mandatory 2+ years" / "3+ years required"
    mandatory_exp_patterns = [
        r"(?:mandatory|minimum|at least|must have)\s+(\d+(?:\.\d+)?)\s*\+?\s*(?:years?|yrs?)",
        r"(\d+(?:\.\d+)?)\s*\+\s*(?:years?|yrs?)\s+(?:of\s+)?(?:professional|industry|relevant|software|hands-on)?\s*experience",
    ]
    for pat in mandatory_exp_patterns:
        for m in re.finditer(pat, jd_lower):
            yrs = float(m.group(1))
            if yrs > max_required_experience_years and cand_exp < yrs:
                return (
                    False,
                    "rejected_experience",
                    f"Mandatory requirement found: {m.group(0).strip()} (exceeds fresher threshold of {max_required_experience_years:g} yr).",
                )

    if any(w in title_lower for w in ("senior ", "staff ", "principal ", "lead ", "architect", "manager", "director")) and "intern" not in title_lower:
        if min_exp is None or min_exp > max_required_experience_years:
            return (
                False,
                "rejected_experience",
                f"Job title '{job.get('job_title')}' indicates a senior/leadership role not suited for freshers.",
            )

    # Graduation year check (only reject if explicit allowed list exists and candidate's year is known and absent)
    allowed_years = job.get("graduation_years_allowed") or []
    cand_grad_year: Optional[int] = candidate.get("graduation_year")
    if allowed_years and cand_grad_year and len(allowed_years) <= 6:
        # Only enforce when the posting explicitly mentions "batch" / "graduating" / "class of"
        if re.search(r"\b(batch|graduating|class of|passout|pass out)\b", jd_lower):
            if cand_grad_year not in allowed_years:
                return (
                    False,
                    "rejected_graduation_year",
                    f"Restricted to batch/graduation years {allowed_years}; candidate graduation year is {cand_grad_year}.",
                )

    return True, "eligible", ""


def evaluate_match(
    job: Dict[str, Any],
    candidate: Dict[str, Any],
    min_match_score: float = 60.0,
    max_required_experience_years: float = 1.0,
) -> Dict[str, Any]:
    """
    Compares job description with candidate profile.
    Mandatory fresher eligibility failures ALWAYS override the matching score.
    """
    is_eligible, eligibility_status, rejection_reason = _check_fresher_eligibility(
        job, candidate, max_required_experience_years=max_required_experience_years
    )

    cand_skills = _normalize_skills(candidate.get("skills", []))
    job_skills = _normalize_skills(job.get("required_skills", []))
    matched_skills = sorted(cand_skills & job_skills)
    missing_skills = sorted(job_skills - cand_skills)

    if job_skills:
        skill_score = round((len(matched_skills) / len(job_skills)) * 100.0, 1)
    else:
        skill_score = 65.0

    role_score = round(_role_relevance_score(job.get("job_title", ""), candidate.get("preferred_roles", [])), 1)
    edu_score = round(_education_score(job.get("education_requirements", ""), candidate.get("education", [])), 1)

    # Weighted composite score
    exp_component = 100.0 if is_eligible else 0.0
    heuristic_score = round(
        0.50 * skill_score + 0.25 * role_score + 0.15 * edu_score + 0.10 * exp_component,
        1,
    )

    match_reason = (
        f"Matched {len(matched_skills)}/{len(job_skills) or len(matched_skills)} key skills"
        + (f" ({', '.join(matched_skills[:6])})" if matched_skills else "")
        + f"; role relevance {role_score:.0f}%"
        + (f"; fresher-eligible ({job.get('experience_text', '0-1 yrs')})." if is_eligible else ".")
    )

    # Optional LLM refinement for richer explanation and semantic role/skill understanding
    system_prompt = (
        "You are an AI recruiter matching a fresher candidate against a job description. "
        "Return strict JSON with keys: "
        "match_score (number 0-100), "
        "skill_score (number 0-100), "
        "role_relevance_score (number 0-100), "
        "education_score (number 0-100), "
        "is_fresher_eligible (boolean), "
        "mandatory_failure_reason (string, empty if eligible), "
        "match_reason (concise 2-sentence explanation citing matching skills, related role relevance, and fresher eligibility). "
        "CRITICAL RULE: Reject (is_fresher_eligible=false) if mandatory experience is >= 2 years or if mandatory eligibility fails, even when skills match 100%."
    )
    user_prompt = json.dumps(
        {
            "candidate": {
                "skills": sorted(cand_skills),
                "education": candidate.get("education", []),
                "projects": candidate.get("projects", []),
                "total_experience_years": candidate.get("total_experience_years", 0.0),
                "graduation_year": candidate.get("graduation_year"),
                "preferred_roles": candidate.get("preferred_roles", []),
            },
            "job": {
                "company_name": job.get("company_name"),
                "job_title": job.get("job_title"),
                "required_skills": sorted(job_skills),
                "preferred_skills": job.get("preferred_skills", []),
                "mandatory_requirements": job.get("mandatory_requirements", []),
                "preferred_qualifications": job.get("preferred_qualifications", []),
                "experience_text": job.get("experience_text"),
                "min_experience_years": job.get("min_experience_years"),
                "education_requirements": job.get("education_requirements"),
                "description_excerpt": (job.get("job_description") or "")[:3000],
            },
        }
    )
    llm_res = call_llm_json(system_prompt, user_prompt)
    if llm_res:
        match_score = float(llm_res.get("match_score", heuristic_score))
        skill_score = float(llm_res.get("skill_score", skill_score))
        role_score = float(llm_res.get("role_relevance_score", role_score))
        edu_score = float(llm_res.get("education_score", edu_score))
        match_reason = llm_res.get("match_reason") or match_reason
        if is_eligible and llm_res.get("is_fresher_eligible") is False:
            is_eligible = False
            eligibility_status = "rejected_mandatory"
            rejection_reason = llm_res.get("mandatory_failure_reason") or "Failed mandatory eligibility requirement."
    else:
        match_score = heuristic_score

    # Enforce hard rules: mandatory eligibility failure overrides matching score
    is_shortlisted = False
    if not is_eligible:
        is_shortlisted = False
    elif match_score < min_match_score:
        eligibility_status = "rejected_low_score"
        rejection_reason = f"Match score {match_score:.1f}% is below the required threshold of {min_match_score:.0f}%."
        is_shortlisted = False
    else:
        eligibility_status = "eligible"
        rejection_reason = ""
        is_shortlisted = True

    return {
        "match_score": round(max(0.0, min(100.0, match_score)), 1),
        "skill_score": round(max(0.0, min(100.0, skill_score)), 1),
        "role_relevance_score": round(max(0.0, min(100.0, role_score)), 1),
        "education_score": round(max(0.0, min(100.0, edu_score)), 1),
        "eligibility_status": eligibility_status,
        "is_fresher_eligible": is_eligible,
        "is_shortlisted": is_shortlisted,
        "match_reason": match_reason,
        "rejection_reason": rejection_reason,
        "matched_skills": matched_skills,
        "missing_skills": missing_skills,
    }
