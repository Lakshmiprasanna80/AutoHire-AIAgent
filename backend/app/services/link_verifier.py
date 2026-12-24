import re
from typing import Dict, Optional
from urllib.parse import urlparse
import httpx
from bs4 import BeautifulSoup
from backend.app.config import get_settings
from backend.app.services.jd_extractor import THIRD_PARTY_DOMAINS

# Trusted official ATS platforms where companies host their canonical application pages
OFFICIAL_ATS_DOMAINS = (
    "greenhouse.io",
    "lever.co",
    "myworkdayjobs.com",
    "workday.com",
    "ashbyhq.com",
    "smartrecruiters.com",
    "icims.com",
    "taleo.net",
    "jobvite.com",
    "bamboohr.com",
    "workable.com",
    "darwinbox.in",
    "keka.com",
    "successfactors.com",
    "oraclecloud.com",
)


def _extract_domain(url: str) -> str:
    if not url:
        return ""
    host = urlparse(url).netloc.lower()
    return host.replace("www.", "")


def _is_third_party(domain: str) -> bool:
    if not domain:
        return True
    return any(domain == tp or domain.endswith("." + tp) for tp in THIRD_PARTY_DOMAINS)


def _is_official_ats(domain: str) -> bool:
    return any(domain == ats or domain.endswith("." + ats) for ats in OFFICIAL_ATS_DOMAINS)


def _company_matches_domain(company_name: str, domain: str, url: str) -> bool:
    if not company_name or company_name.lower() == "unknown":
        return False
    tokens = [t for t in re.findall(r"[a-z0-9]+", company_name.lower()) if len(t) >= 3 and t not in ("inc", "ltd", "pvt", "llc", "corp", "india", "technologies", "software")]
    if not tokens:
        return False
    haystack = (domain + " " + url.lower())
    return any(tok in haystack for tok in tokens)


def _search_official_url_via_serper(company_name: str, job_title: str) -> Optional[str]:
    settings = get_settings()
    if not settings.SERPER_API_KEY or not company_name or company_name.lower() == "unknown":
        return None
    query = f'"{company_name}" "{job_title}" careers apply'
    try:
        with httpx.Client(timeout=12.0) as client:
            resp = client.post(
                "https://google.serper.dev/search",
                headers={"X-API-KEY": settings.SERPER_API_KEY, "Content-Type": "application/json"},
                json={"q": query, "num": 5},
            )
            resp.raise_for_status()
            results = resp.json().get("organic", [])
            for item in results:
                link = item.get("link", "")
                dom = _extract_domain(link)
                if not _is_third_party(dom) and (
                    _is_official_ats(dom) or _company_matches_domain(company_name, dom, link)
                ):
                    return link
    except Exception:
        return None
    return None


def _check_url_availability(url: str, job_title: str) -> Dict:
    settings = get_settings()
    try:
        with httpx.Client(
            timeout=settings.HTTP_TIMEOUT_SECONDS,
            follow_redirects=True,
            headers={"User-Agent": settings.USER_AGENT},
        ) as client:
            resp = client.get(url)
            status = resp.status_code
            if status >= 400:
                return {"available": False, "status": status, "title_match": False, "note": f"HTTP {status} returned."}
            text_sample = resp.text[:30000].lower()
            soup = BeautifulSoup(resp.text[:30000], "lxml")
            page_title = (soup.title.string or "").lower() if soup.title and soup.title.string else ""

            closed_phrases = ("job is no longer available", "position has been filled", "no longer accepting applications", "page not found", "404")
            if any(p in text_sample for p in closed_phrases):
                return {"available": False, "status": status, "title_match": False, "note": "Posting appears closed or expired."}

            title_tokens = [t for t in re.findall(r"[a-z0-9]+", (job_title or "").lower()) if len(t) >= 3]
            title_match = any(t in page_title or t in text_sample for t in title_tokens) if title_tokens else True
            return {"available": True, "status": status, "title_match": title_match, "note": "Application page reachable."}
    except Exception as exc:
        return {"available": False, "status": None, "title_match": False, "note": f"Could not reach URL: {exc}"}


def verify_official_application_link(
    company_name: str,
    job_title: str,
    resolved_url: str,
    skip_live_probe: bool = False,
) -> Dict:
    """
    Verifies whether the posting URL is an official company career page or trusted ATS link.
    Never marks a Telegram or third-party aggregator URL as official.
    """
    candidate_url = resolved_url or ""
    domain = _extract_domain(candidate_url)

    if _is_third_party(domain):
        # Attempt official career site lookup via Serper if configured
        found_url = _search_official_url_via_serper(company_name, job_title)
        if found_url:
            candidate_url = found_url
            domain = _extract_domain(found_url)
        else:
            return {
                "official_apply_url": "",
                "official_domain": "",
                "link_verified": False,
                "link_verification_status": "third_party_only",
                "link_verification_notes": (
                    f"Only third-party/Telegram link detected ({domain or 'none'}). "
                    "Official company application link could not be independently verified."
                ),
                "link_http_status": None,
            }

    is_official_domain = _is_official_ats(domain) or _company_matches_domain(company_name, domain, candidate_url)
    if not is_official_domain:
        return {
            "official_apply_url": "",
            "official_domain": domain,
            "link_verified": False,
            "link_verification_status": "unverified",
            "link_verification_notes": f"Domain '{domain}' could not be confirmed as official careers site for '{company_name}'.",
            "link_http_status": None,
        }

    if skip_live_probe:
        return {
            "official_apply_url": candidate_url,
            "official_domain": domain,
            "link_verified": True,
            "link_verification_status": "verified",
            "link_verification_notes": f"Matched official domain/ATS '{domain}' (live probe skipped).",
            "link_http_status": None,
        }

    probe = _check_url_availability(candidate_url, job_title)
    if probe["available"] and probe["title_match"]:
        return {
            "official_apply_url": candidate_url,
            "official_domain": domain,
            "link_verified": True,
            "link_verification_status": "verified",
            "link_verification_notes": f"Verified official careers/ATS link on '{domain}'. {probe['note']}",
            "link_http_status": probe["status"],
        }

    return {
        "official_apply_url": candidate_url if probe["available"] else "",
        "official_domain": domain,
        "link_verified": False,
        "link_verification_status": "unavailable" if not probe["available"] else "unverified",
        "link_verification_notes": probe["note"] if not probe["available"] else "Page reachable, but job title did not match posting content.",
        "link_http_status": probe["status"],
    }
