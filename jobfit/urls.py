"""Deterministic URL handling.

The original project asked an LLM to map a domain to a YC jobs URL and to rewrite
``signup_job_id`` links. Both are pure string operations, done here in code.
"""

from __future__ import annotations

import re
from urllib.parse import parse_qs, urlparse

YC_BASE = "https://www.ycombinator.com/jobs"

YC_ROLE_URLS: dict[str, str] = {
    "Software Engineering": f"{YC_BASE}/role/software-engineer",
    "Data & ML": f"{YC_BASE}/role/science",
    "DevOps & Infrastructure": f"{YC_BASE}/role/software-engineer",
    "Design": f"{YC_BASE}/role/designer",
    "Product Management": f"{YC_BASE}/role/product-manager",
    "Recruiting & HR": f"{YC_BASE}/role/recruiting-hr",
    "Sales": f"{YC_BASE}/role/sales-manager",
    "Marketing": f"{YC_BASE}/role/marketing",
}

# Remotive's public category slugs (https://remotive.com/api/remote-jobs/categories).
REMOTIVE_CATEGORIES: dict[str, str] = {
    "Software Engineering": "software-dev",
    "Data & ML": "data",
    "DevOps & Infrastructure": "devops",
    "Design": "design",
    "Product Management": "product",
    "Recruiting & HR": "hr",
    "Sales": "sales",
    "Marketing": "marketing",
}

_ALLOWED_SCHEMES = {"http", "https"}


def yc_role_url(domain: str) -> str:
    return YC_ROLE_URLS.get(domain, YC_BASE)


def safe_url(url: str | None) -> str | None:
    """Return ``url`` if it is an absolute http(s) URL, else ``None``.

    Guards the UI against ``javascript:`` and relative links scraped from pages.
    """
    if not url:
        return None
    url = url.strip()
    parsed = urlparse(url)
    if parsed.scheme.lower() not in _ALLOWED_SCHEMES or not parsed.netloc:
        return None
    return url


def yc_direct_url(url: str | None) -> str | None:
    """Turn a YC sign-up/auth link into the direct Work at a Startup job URL.

    ``...?signup_job_id=75187`` -> ``https://www.workatastartup.com/jobs/75187``.
    Other safe URLs are returned unchanged.
    """
    url = safe_url(url)
    if url is None:
        return None
    query = parse_qs(urlparse(url).query)
    job_id = (query.get("signup_job_id") or [None])[0]
    if job_id and job_id.isdigit():
        return f"https://www.workatastartup.com/jobs/{job_id}"
    return url


_MD_LINK = re.compile(r"\[([^\]\n]{2,200})\]\((https?://[^)\s]+)\)")
_YC_JOB_PATH = re.compile(r"^/companies/([a-z0-9\-]+)/jobs/([A-Za-z0-9]+)(?:-[a-z0-9\-]*)?/?$")


def _company_from_slug(slug: str) -> str:
    return " ".join(part.capitalize() for part in slug.split("-") if part)


def parse_yc_jobs_markdown(markdown: str, limit: int = 30) -> list[dict[str, str]]:
    """Extract job postings from the markdown of a YC jobs page.

    Recognises links of the form ``/companies/<company>/jobs/<id>-<slug>`` and
    ``...signup_job_id=<id>`` links. Returns dicts with id, title, company, url.
    """
    jobs: dict[str, dict[str, str]] = {}
    for title, href in _MD_LINK.findall(markdown or ""):
        parsed = urlparse(href)
        host = parsed.netloc.lower()
        title = title.strip().strip("*").strip()
        if not title or title.lower() in {"apply", "view job", "see all jobs"}:
            continue
        m = _YC_JOB_PATH.match(parsed.path) if host.endswith("ycombinator.com") else None
        if m:
            company_slug, job_id = m.groups()
            jobs.setdefault(
                job_id,
                {
                    "id": job_id,
                    "title": title,
                    "company": _company_from_slug(company_slug),
                    "url": f"https://www.ycombinator.com{parsed.path}",
                },
            )
            continue
        direct = yc_direct_url(href)
        if direct and direct.startswith("https://www.workatastartup.com/jobs/"):
            job_id = direct.rsplit("/", 1)[-1]
            jobs.setdefault(job_id, {"id": job_id, "title": title, "company": "", "url": direct})
        if len(jobs) >= limit:
            break
    return list(jobs.values())[:limit]
