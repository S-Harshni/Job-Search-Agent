"""Y Combinator jobs through Bright Data's official MCP server (optional, needs a key).

Starts ``npx -y @brightdata/mcp`` over stdio, calls its ``scrape_as_markdown`` tool
once on the YC role page for the profile's domain, and parses the markdown with
deterministic code (:func:`jobfit.urls.parse_yc_jobs_markdown`). No LLM involved.

Only public YC job pages are fetched. LinkedIn scraping from the original project has
been removed.
"""

from __future__ import annotations

import asyncio
import os
from collections.abc import Awaitable, Callable

from ..config import BrightDataSettings
from ..models import Job
from ..urls import parse_yc_jobs_markdown, yc_role_url
from .base import SourceError, TTLCache

ToolCaller = Callable[[str, dict], Awaitable[str]]
_cache = TTLCache(3600)
TOOL_NAME = "scrape_as_markdown"


async def _call_via_mcp(settings: BrightDataSettings, tool: str, args: dict) -> str:
    try:
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client
    except ImportError as exc:  # pragma: no cover - mcp is in requirements
        raise SourceError("The 'mcp' package is not installed") from exc

    params = StdioServerParameters(
        command="npx",
        args=["-y", "@brightdata/mcp"],
        env={
            "API_TOKEN": settings.api_key,
            "WEB_UNLOCKER_ZONE": settings.zone,
            "PATH": os.environ.get("PATH", ""),
            "HOME": os.environ.get("HOME", ""),
        },
    )
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            result = await session.call_tool(tool, args)
    if getattr(result, "isError", False):
        raise SourceError("Bright Data returned an error for the YC page")
    texts = [getattr(c, "text", "") for c in getattr(result, "content", []) or []]
    return "\n".join(t for t in texts if t)


async def fetch(
    domain: str,
    settings: BrightDataSettings,
    call_tool: ToolCaller | None = None,
    timeout: float = 90.0,
) -> list[Job]:
    if not settings.api_key:
        raise SourceError("BRIGHT_DATA_API_KEY is not set")
    url = yc_role_url(domain)
    cached = _cache.get(url)
    if cached is not None:
        return cached

    caller = call_tool or (lambda tool, args: _call_via_mcp(settings, tool, args))
    try:
        markdown = await asyncio.wait_for(caller(TOOL_NAME, {"url": url}), timeout=timeout)
    except asyncio.TimeoutError as exc:
        raise SourceError("Bright Data timed out") from exc
    except SourceError:
        raise
    except Exception as exc:  # MCP transport errors vary by version
        raise SourceError(f"Bright Data MCP failed ({exc.__class__.__name__})") from exc

    jobs = [
        Job(
            id=f"yc-{row['id']}",
            title=row["title"],
            company=row["company"],
            url=row["url"],
            source="yc",
            location="",
            description=row["title"],
        )
        for row in parse_yc_jobs_markdown(markdown)
    ]
    _cache.set(url, jobs)
    return jobs
