import hashlib
import io
import re
from typing import Any, Dict, List, Optional
from pypdf import PdfReader
from backend.app.services.llm_client import call_llm_json

KNOWN_SKILLS = [
    # Languages
    "python", "java", "javascript", "typescript", "c++", "c#", "c", "go", "golang", "rust",
    "kotlin", "swift", "php", "ruby", "scala", "r", "sql", "bash", "shell", "html", "css",
    # Web / Backend / Frontend
    "react", "next.js", "nextjs", "angular", "vue", "node.js", "nodejs", "express",
    "fastapi", "django", "flask", "spring boot", "spring", "rest api", "graphql",
    "tailwindcss", "bootstrap", "redux", "microservices",
    # Data / AI / ML
    "machine learning", "deep learning", "nlp", "tensorflow", "pytorch", "scikit-learn",
    "pandas", "numpy", "data structures", "algorithms", "dsa", "oop", "oops", "llm",
    "langchain", "rag", "opencv", "power bi", "tableau", "spark", "kafka",
    # Databases
    "postgresql", "postgres", "mysql", "mongodb", "redis", "sqlite", "oracle", "firebase",
    "dynamodb", "elasticsearch",
    # Cloud / DevOps / Tools
    "aws", "azure", "gcp", "docker", "kubernetes", "git", "github", "gitlab", "ci/cd",
    "linux", "jenkins", "terraform", "postman", "jira", "android", "flutter", "react native",
    "selenium", "playwright", "pytest", "junit",
]

ROLE_KEYWORDS = [
    "software engineer", "software developer", "sde", "backend developer", "frontend developer",
    "full stack developer", "web developer", "python developer", "java developer",
    "data analyst", "data scientist", "machine learning engineer", "ai engineer",
    "devops engineer", "qa engineer", "test engineer", "android developer",
    "mobile developer", "cloud engineer", "intern", "graduate engineer trainee",
]


def extract_text_from_pdf(pdf_bytes: bytes) -> str:
    reader = PdfReader(io.BytesIO(pdf_bytes))
    pages = []
    for page in reader.pages:
        try:
            text = page.extract_text() or ""
            pages.append(text)
        except Exception:
            continue
    return "\n".join(pages).strip()


def compute_sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _extract_skills(text: str) -> List[str]:
    lower = text.lower()
    found = []
    for skill in KNOWN_SKILLS:
        pattern = r"(?<![a-zA-Z0-9])" + re.escape(skill) + r"(?![a-zA-Z0-9])"
        if re.search(pattern, lower):
            found.append(skill)
    return sorted(set(found))


def _extract_email(text: str) -> str:
    match = re.search(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", text)
    return match.group(0) if match else ""


def _extract_graduation_year(text: str) -> Optional[int]:
    years = re.findall(r"\b(20[1-3][0-9])\b", text)
    if not years:
        return None
    # Prefer years mentioned near education/graduation terms
    edu_match = re.search(
        r"(?:graduat|batch|class of|b\.?tech|b\.?e|m\.?tech|m\.?c\.?a|b\.?sc|bca|computer science|engineering)[^\n]{0,80}(20[1-3][0-9])",
        text,
        re.IGNORECASE,
    )
    if edu_match:
        return int(edu_match.group(1))
    # Fallback to most recent year <= 2030
    int_years = [int(y) for y in years if 2018 <= int(y) <= 2030]
    return max(int_years) if int_years else None


def _extract_section_lines(text: str, headers: List[str], stop_headers: List[str]) -> List[str]:
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    capture = False
    collected: List[str] = []
    for line in lines:
        low = line.lower().strip(":")
        if any(low == h or low.startswith(h + " ") for h in headers) and len(line) < 40:
            capture = True
            continue
        if capture and any(low == s or low.startswith(s + " ") for s in stop_headers) and len(line) < 40:
            break
        if capture:
            collected.append(line)
            if len(collected) >= 12:
                break
    return collected


def _extract_name(text: str) -> str:
    for line in text.splitlines():
        clean = line.strip()
        if not clean:
            continue
        if "@" in clean or "http" in clean or any(ch.isdigit() for ch in clean):
            continue
        words = clean.split()
        if 1 <= len(words) <= 4 and len(clean) <= 50:
            return clean
    return "Candidate"


def _heuristic_parse(text: str) -> Dict[str, Any]:
    all_headers = [
        "education", "academic", "projects", "personal projects", "experience",
        "work experience", "internships", "skills", "technical skills",
        "certifications", "achievements", "summary", "objective",
    ]
    education = _extract_section_lines(text, ["education", "academic"], all_headers)
    projects = _extract_section_lines(text, ["projects", "personal projects"], all_headers)
    experience = _extract_section_lines(text, ["experience", "work experience", "internships"], all_headers)

    lower = text.lower()
    exp_years = 0.0
    if "fresher" in lower or not experience:
        exp_years = 0.0
    else:
        exp_match = re.search(r"(\d+(?:\.\d+)?)\s*\+?\s*years?\s+of\s+experience", lower)
        if exp_match:
            exp_years = float(exp_match.group(1))

    preferred_roles = [role for role in ROLE_KEYWORDS if role in lower]
    if not preferred_roles:
        preferred_roles = ["software engineer", "software developer", "sde", "intern"]

    return {
        "full_name": _extract_name(text),
        "email": _extract_email(text),
        "skills": _extract_skills(text),
        "education": education,
        "projects": projects,
        "experience": experience,
        "total_experience_years": exp_years,
        "graduation_year": _extract_graduation_year(text),
        "preferred_roles": preferred_roles,
    }


def parse_resume_text(raw_text: str) -> Dict[str, Any]:
    """
    Uses LLM extraction when configured, otherwise falls back cleanly to heuristic parsing.
    Always merges detected technical skills so none are missed.
    """
    heuristic = _heuristic_parse(raw_text)

    system_prompt = (
        "You are an expert technical resume parser. Extract structured candidate details as JSON with keys: "
        "full_name (string), email (string), skills (list of lowercase strings), education (list of strings), "
        "projects (list of strings), experience (list of strings), total_experience_years (float, 0.0 for fresher/student), "
        "graduation_year (int or null), preferred_roles (list of strings). Only include factual information present in the resume."
    )
    llm_result = call_llm_json(system_prompt, raw_text[:12000])
    if not llm_result:
        return heuristic

    merged_skills = sorted(
        set(heuristic["skills"]) | {str(s).lower().strip() for s in llm_result.get("skills", []) if s}
    )
    return {
        "full_name": llm_result.get("full_name") or heuristic["full_name"],
        "email": llm_result.get("email") or heuristic["email"],
        "skills": merged_skills,
        "education": llm_result.get("education") or heuristic["education"],
        "projects": llm_result.get("projects") or heuristic["projects"],
        "experience": llm_result.get("experience") or heuristic["experience"],
        "total_experience_years": float(llm_result.get("total_experience_years", heuristic["total_experience_years"]) or 0.0),
        "graduation_year": llm_result.get("graduation_year") or heuristic["graduation_year"],
        "preferred_roles": llm_result.get("preferred_roles") or heuristic["preferred_roles"],
    }
