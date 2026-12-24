import re
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse
import httpx
from bs4 import BeautifulSoup
from backend.app.config import get_settings
from backend.app.services.llm_client import call_llm_json
from backend.app.services.resume_parser import KNOWN_SKILLS

URL_REGEX = re.compile(r"https?://[^\s<>\"'\)\]]+")

EXPERIENCE_RANGE_RE = re.compile(
    r"(\d+(?:\.\d+)?)\s*(?:-|–|to)\s*(\d+(?:\.\d+)?)\s*\+?\s*(?:years?|yrs?)",
    re.IGNORECASE,
)
EXPERIENCE_MIN_RE = re.compile(
    r"(?:minimum|at\s+least|min\.?|requires?|required)?\s*(\d+(?:\.\d+)?)\s*\+?\s*(?:years?|yrs?)(?:\s+of)?(?:\s+relevant|\s+professional|\s+software|\s+industry|\s+work)?\s*experience",
    re.IGNORECASE,
)
FRESHER_RE = re.compile(
    r"\b(fresher|freshers|new\s*grad|new\s*graduate|entry[\s-]level|0\s*[-–to]+\s*1\s*(?:year|yr)|no\s+experience\s+required|campus\s+hire|graduate\s+engineer\s+trainee)\b",
    re.IGNORECASE,
)
GRAD_YEAR_RE = re.compile(r"\b(202[2-9]|2030)\b")

THIRD_PARTY_DOMAINS = (
    "t.me", "telegram.me", "bit.ly", "tinyurl.com", "lnkd.in", "linktr.ee",
    "freshersworld.com", "naukri.com", "indeed.com", "glassdoor.com",
    "internshala.com", "unstop.com", "cutshort.io", "instahyre.com",
    "foundit.in", "shine.com", "timesjobs.com", "jobs.shine.com",
    "linkedin.com", "youtu.be", "youtube.com", "medium.com",
)


def extract_urls(text: str) -> List[str]:
    if not text:
        return []
    raw_urls = URL_REGEX.findall(text)
    cleaned = []
    for u in raw_urls:
        u = u.rstrip(".,;:!?")
        if u not in cleaned:
            cleaned.append(u)
    return cleaned


def pick_best_job_url(urls: List[str]) -> str:
    if not urls:
        return ""
    for u in urls:
        host = urlparse(u).netloc.lower()
        if not any(host.endswith(tp) for tp in ("t.me", "telegram.me", "youtube.com", "youtu.be")):
            return u
    return urls[0]


def fetch_page_following_redirects(url: str) -> Tuple[str, str, Optional[int], str]:
    """
    Returns (resolved_url, html_text, status_code, fetch_status).
    fetch_status is 'fetched' or 'failed'.
    """
    if not url:
        return "", "", None, "fallback_message"

    settings = get_settings()
    headers = {"User-Agent": settings.USER_AGENT, "Accept-Language": "en-US,en;q=0.9"}
    try:
        with httpx.Client(
            timeout=settings.HTTP_TIMEOUT_SECONDS,
            follow_redirects=True,
            max_redirects=8,
            headers=headers,
        ) as client:
            resp = client.get(url)
            resolved = str(resp.url)
            content_type = resp.headers.get("content-type", "").lower()
            if resp.status_code >= 400:
                return resolved, "", resp.status_code, "failed"
            if "text/html" not in content_type and "application/xhtml" not in content_type:
                return resolved, "", resp.status_code, "failed"
            return resolved, resp.text, resp.status_code, "fetched"
    except Exception:
        return url, "", None, "failed"


def clean_html_to_text(html: str) -> Tuple[str, str]:
    soup = BeautifulSoup(html, "lxml")
    title_tag = soup.find("title")
    page_title = title_tag.get_text(" ", strip=True) if title_tag else ""
    for tag in soup(["script", "style", "noscript", "svg", "footer", "nav", "header"]):
        tag.decompose()
    text = soup.get_text("\n", strip=True)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return page_title, text


def extract_experience_bounds(text: str) -> Tuple[Optional[float], Optional[float], str]:
    """
    Extracts (min_years, max_years, human_readable_text) from job description text.
    """
    range_match = EXPERIENCE_RANGE_RE.search(text)
    if range_match:
        lo = float(range_match.group(1))
        hi = float(range_match.group(2))
        return lo, hi, range_match.group(0).strip()

    min_match = EXPERIENCE_MIN_RE.search(text)
    if min_match:
        lo = float(min_match.group(1))
        return lo, None, min_match.group(0).strip()

    if FRESHER_RE.search(text):
        return 0.0, 1.0, "Fresher / 0-1 years"

    return None, None, "Not specified"


def _extract_skills(text: str) -> List[str]:
    lower = text.lower()
    found = []
    for skill in KNOWN_SKILLS:
        pattern = r"(?<![a-zA-Z0-9])" + re.escape(skill) + r"(?![a-zA-Z0-9])"
        if re.search(pattern, lower):
            found.append(skill)
    return sorted(set(found))


def _extract_lines_matching(text: str, keywords: Tuple[str, ...], limit: int = 6) -> List[str]:
    results = []
    for line in text.splitlines():
        clean = line.strip(" -•*\t")
        if 12 <= len(clean) <= 220 and any(k in clean.lower() for k in keywords):
            results.append(clean)
            if len(results) >= limit:
                break
    return results


def _guess_company_and_title(page_title: str, raw_text: str, resolved_url: str) -> Tuple[str, str]:
    company = ""
    title = ""

    # Common patterns in Telegram messages: "Company: Acme" / "Role: SDE"
    c_match = re.search(r"(?:company|organization|employer)\s*[:\-]\s*([^\n|]{2,80})", raw_text, re.IGNORECASE)
    if c_match:
        company = c_match.group(1).strip()
    t_match = re.search(r"(?:role|position|job\s*title|opening\s*for|hiring\s*for)\s*[:\-]\s*([^\n|]{2,100})", raw_text, re.IGNORECASE)
    if t_match:
        title = t_match.group(1).strip()

    if page_title:
        parts = re.split(r"\s+[\-|–|@|:]\s+", page_title)
        if not title and parts:
            title = parts[0].strip()[:120]
        if not company and len(parts) >= 2:
            candidate = parts[1].strip()
            if candidate.lower() not in ("careers", "jobs", "apply", "linkedin", "indeed", "naukri"):
                company = candidate[:100]

    if not company and resolved_url:
        host = urlparse(resolved_url).netloc.lower().replace("www.", "")
        if host and not any(host.endswith(tp) for tp in THIRD_PARTY_DOMAINS):
            domain_root = host.split(".")[0]
            if domain_root not in ("careers", "jobs", "apply", "boards", "greenhouse", "lever"):
                company = domain_root.replace("-", " ").title()

    return company or "Unknown", title or "Software Role"


def _guess_location(text: str) -> str:
    m = re.search(r"(?:location|work\s*location|job\s*location)\s*[:\-]\s*([^\n|]{2,80})", text, re.IGNORECASE)
    if m:
        return m.group(1).strip()
    for city in ("Bengaluru", "Bangalore", "Hyderabad", "Pune", "Mumbai", "Chennai", "Noida", "Gurugram", "Gurgaon", "Delhi", "Remote", "India", "Hybrid"):
        if re.search(r"\b" + re.escape(city) + r"\b", text, re.IGNORECASE):
            return city
    return "Not specified"


def _guess_education(text: str) -> str:
    m = re.search(r"(?:education|qualification|degree|eligibility)\s*[:\-]\s*([^\n]{3,160})", text, re.IGNORECASE)
    if m:
        return m.group(1).strip()
    if re.search(r"\b(b\.?tech|b\.?e|computer science|mca|m\.?tech|bachelor)\b", text, re.IGNORECASE):
        return "B.Tech / B.E / Bachelor's in CS or related field"
    return "Not specified"


def extract_job_details(
    message_text: str,
    resolved_url: str = "",
    page_title: str = "",
    jd_text: str = "",
) -> Dict[str, Any]:
    """
    Combines scraped job description (primary) and Telegram message (fallback/context)
    to extract structured job fields. Uses LLM when configured, else deterministic extraction.
    """
    combined_for_parsing = (jd_text + "\n\n" + message_text).strip() if jd_text else message_text.strip()
    primary_text = jd_text.strip() if len(jd_text.strip()) >= 120 else message_text.strip()

    company, title = _guess_company_and_title(page_title, combined_for_parsing, resolved_url)
    min_exp, max_exp, exp_text = extract_experience_bounds(primary_text)
    skills = _extract_skills(primary_text)
    mandatory_reqs = _extract_lines_matching(
        primary_text,
        ("must have", "mandatory", "required", "minimum", "years of experience", "bachelor", "b.tech", "degree"),
    )
    preferred_reqs = _extract_lines_matching(
        primary_text,
        ("preferred", "nice to have", "plus", "bonus", "good to have", "desired"),
    )
    grad_years = sorted({int(y) for y in GRAD_YEAR_RE.findall(primary_text)})

    heuristic = {
        "company_name": company,
        "job_title": title,
        "location": _guess_location(combined_for_parsing),
        "job_description": primary_text[:10000],
        "required_skills": skills,
        "preferred_skills": [],
        "mandatory_requirements": mandatory_reqs,
        "preferred_qualifications": preferred_reqs,
        "education_requirements": _guess_education(primary_text),
        "experience_text": exp_text,
        "min_experience_years": min_exp,
        "max_experience_years": max_exp,
        "graduation_years_allowed": grad_years,
    }

    system_prompt = (
        "Extract structured job posting fields as JSON with keys: "
        "company_name (string), job_title (string), location (string), "
        "required_skills (list of lowercase strings), preferred_skills (list of lowercase strings), "
        "mandatory_requirements (list of strings), preferred_qualifications (list of strings), "
        "education_requirements (string), experience_text (string), "
        "min_experience_years (float or null), max_experience_years (float or null), "
        "graduation_years_allowed (list of ints). "
        "Carefully distinguish mandatory requirements from preferred/nice-to-have qualifications."
    )
    llm_result = call_llm_json(system_prompt, f"URL: {resolved_url}\nTITLE: {page_title}\n\nTEXT:\n{primary_text[:12000]}")
    if not llm_result:
        return heuristic

    merged_skills = sorted(
        set(heuristic["required_skills"]) | {str(s).lower().strip() for s in llm_result.get("required_skills", []) if s}
    )
    return {
        "company_name": llm_result.get("company_name") or heuristic["company_name"],
        "job_title": llm_result.get("job_title") or heuristic["job_title"],
        "location": llm_result.get("location") or heuristic["location"],
        "job_description": primary_text[:10000],
        "required_skills": merged_skills,
        "preferred_skills": [str(s).lower().strip() for s in llm_result.get("preferred_skills", []) if s],
        "mandatory_requirements": llm_result.get("mandatory_requirements") or heuristic["mandatory_requirements"],
        "preferred_qualifications": llm_result.get("preferred_qualifications") or heuristic["preferred_qualifications"],
        "education_requirements": llm_result.get("education_requirements") or heuristic["education_requirements"],
        "experience_text": llm_result.get("experience_text") or heuristic["experience_text"],
        "min_experience_years": llm_result.get("min_experience_years", heuristic["min_experience_years"]),
        "max_experience_years": llm_result.get("max_experience_years", heuristic["max_experience_years"]),
        "graduation_years_allowed": llm_result.get("graduation_years_allowed") or heuristic["graduation_years_allowed"],
    }
