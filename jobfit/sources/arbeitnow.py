"""Arbeitnow free job board API (no key). Terms: don't abuse it, link back to the
site, non-commercial use. We fetch one page (up to 300 postings) and cache it for an
hour, which matches how often the feed updates. https://www.arbeitnow.com/blog/job-board-api
"""

from __future__ import annotations

from datetime import datetime, timezone

import httpx

from ..models import Job, html_to_text
from ..urls import safe_url
from .base import USER_AGENT, SourceError, TTLCache

API = "https://www.arbeitnow.com/api/job-board-api"
_cache = TTLCache(3600)


async def fetch(transport: httpx.AsyncBaseTransport | None = None) -> list[Job]:
    cached = _cache.get("page1")
    if cached is not None:
        return cached
    try:
        async with httpx.AsyncClient(timeout=20, transport=transport, headers={"User-Agent": USER_AGENT}) as client:
            resp = await client.get(API)
            resp.raise_for_status()
            data = resp.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise SourceError(f"Arbeitnow unavailable ({exc.__class__.__name__})") from exc

    jobs: list[Job] = []
    for item in data.get("data", []):
        url = safe_url(item.get("url"))
        if not url or not item.get("title"):
            continue
        created = item.get("created_at")
        posted = None
        if isinstance(created, (int, float)):
            posted = datetime.fromtimestamp(created, tz=timezone.utc).isoformat()
        jobs.append(
            Job(
                id=f"arbeitnow-{item.get('slug')}",
                title=str(item["title"]).strip(),
                company=str(item.get("company_name") or "").strip(),
                url=url,
                source="arbeitnow",
                location=str(item.get("location") or ""),
                remote=bool(item.get("remote")),
                job_type=", ".join(str(t) for t in item.get("job_types") or []),
                tags=[str(t) for t in item.get("tags") or []][:15],
                description=html_to_text(item.get("description"))[:5000],
                salary=None,  # the API has no salary field
                posted_at=posted,
            )
        )
    _cache.set("page1", jobs)
    return jobs
