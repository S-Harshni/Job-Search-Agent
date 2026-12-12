"""Remotive public API (no key). Terms: link back to the Remotive job URL, credit
Remotive as the source, and fetch at most a few times a day, hence a 6 hour cache.
https://remotive.com/api-documentation
"""

from __future__ import annotations

import httpx

from ..models import Job, html_to_text
from ..urls import REMOTIVE_CATEGORIES, safe_url
from .base import USER_AGENT, SourceError, TTLCache

API = "https://remotive.com/api/remote-jobs"
_cache = TTLCache(6 * 3600)


async def fetch(domain: str, keywords: str = "", limit: int = 60, transport: httpx.AsyncBaseTransport | None = None) -> list[Job]:
    params: dict[str, str | int] = {"limit": limit}
    if keywords:
        params["search"] = keywords
    else:
        params["category"] = REMOTIVE_CATEGORIES.get(domain, "software-dev")
    key = repr(sorted(params.items()))
    cached = _cache.get(key)
    if cached is not None:
        return cached
    try:
        async with httpx.AsyncClient(timeout=20, transport=transport, headers={"User-Agent": USER_AGENT}) as client:
            resp = await client.get(API, params=params)
            resp.raise_for_status()
            data = resp.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise SourceError(f"Remotive unavailable ({exc.__class__.__name__})") from exc

    jobs: list[Job] = []
    for item in data.get("jobs", [])[:limit]:
        url = safe_url(item.get("url"))
        if not url or not item.get("title"):
            continue
        tags = item.get("tags") or []
        jobs.append(
            Job(
                id=f"remotive-{item.get('id')}",
                title=str(item["title"]).strip(),
                company=str(item.get("company_name") or "").strip(),
                url=url,
                source="remotive",
                location=str(item.get("candidate_required_location") or "Remote"),
                remote=True,
                job_type=str(item.get("job_type") or "").replace("_", " "),
                tags=[str(t) for t in tags if isinstance(t, str)][:15],
                description=html_to_text(item.get("description"))[:5000],
                salary=(str(item["salary"]).strip() or None) if item.get("salary") else None,
                posted_at=item.get("publication_date"),
            )
        )
    _cache.set(key, jobs)
    return jobs
