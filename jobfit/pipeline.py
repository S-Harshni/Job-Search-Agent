"""The matching pipeline as an async generator of progress events.

Each event is a dict that the server forwards as a server-sent event the moment it is
produced, so the progress the UI shows is the work actually happening.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from . import llm as llm_mod
from .config import BrightDataSettings
from .models import Job
from .scoring import score_jobs
from .skills import classify_domain, extract_skills
from .sources import SourceError, arbeitnow, remotive, sample, yc_brightdata

Event = dict[str, Any]
SOURCE_LABELS = {
    "remotive": "Remotive",
    "arbeitnow": "Arbeitnow",
    "yc": "YC jobs (Bright Data)",
    "sample": "Sample snapshot",
}


@dataclass
class Options:
    sources: list[str]
    keywords: str = ""
    demo: bool = False
    top_n: int = 12
    remote_only: bool = False
    brightdata: BrightDataSettings | None = None
    # Injection points for tests.
    fetchers: dict[str, Callable[..., Awaitable[list[Job]]]] = field(default_factory=dict)


def stage(name: str, status: str, detail: str = "", **extra: Any) -> Event:
    return {"type": "stage", "stage": name, "status": status, "detail": detail, **extra}


async def _fetch_source(name: str, domain: str, opts: Options) -> list[Job]:
    if name in opts.fetchers:
        return await opts.fetchers[name](domain=domain, keywords=opts.keywords)
    if name == "remotive":
        return await remotive.fetch(domain, opts.keywords)
    if name == "arbeitnow":
        return await arbeitnow.fetch()
    if name == "yc":
        if opts.brightdata is None:
            raise SourceError("Bright Data is not configured")
        return await yc_brightdata.fetch(domain, opts.brightdata)
    if name == "sample":
        return sample.fetch()
    raise SourceError(f"Unknown source '{name}'")


def _keyword_filter(jobs: list[Job], keywords: str) -> list[Job]:
    terms = [t.lower() for t in keywords.split() if len(t) > 1]
    if not terms:
        return jobs
    return [j for j in jobs if any(t in j.text().lower() for t in terms)]


async def run(resume_text: str, opts: Options, client: llm_mod.LLMClient | None) -> AsyncIterator[Event]:
    started = time.perf_counter()
    use_llm = bool(client and client.enabled)

    # 1. Skills
    yield stage("skills", "start", "Extracting skills from your resume")
    counts = extract_skills(resume_text)
    skills = sorted(counts, key=lambda s: (-counts[s], s))
    llm_added: list[str] = []
    if use_llm:
        try:
            extra = await llm_mod.llm_extract_skills(client, resume_text)
            known = {s.lower() for s in skills}
            llm_added = [s for s in extra if s.lower() not in known]
        except llm_mod.LLMError as exc:
            yield stage("skills", "warn", f"LLM skill pass skipped: {exc}")
    domain, domain_scores = classify_domain(counts)
    profile = {
        "domain": domain,
        "domain_scores": domain_scores,
        "skills": skills,
        "skill_counts": counts,
        "llm_skills": llm_added,
        "words": len(resume_text.split()),
    }
    yield stage(
        "skills",
        "done",
        f"{len(skills)} taxonomy skills" + (f" + {len(llm_added)} from the LLM" if llm_added else "") + f" · domain: {domain}",
        profile=profile,
    )

    # 2. Sources, concurrently; report each as it finishes.
    names = ["sample"] if opts.demo else opts.sources
    yield stage("sources", "start", "Fetching postings from " + ", ".join(SOURCE_LABELS.get(n, n) for n in names))

    async def named(name: str) -> tuple[str, list[Job] | None, str]:
        try:
            return name, await _fetch_source(name, domain, opts), ""
        except SourceError as exc:
            return name, None, str(exc)
        except Exception as exc:  # defensive: one bad source must not kill the run
            return name, None, f"failed ({exc.__class__.__name__})"

    jobs: list[Job] = []
    for fut in asyncio.as_completed([named(n) for n in names]):
        name, result, error = await fut
        label = SOURCE_LABELS.get(name, name)
        if result is None:
            yield stage("source", "error", f"{label}: {error}", source=name, count=0)
            continue
        jobs.extend(result)
        yield stage("source", "done", f"{label}: {len(result)} postings", source=name, count=len(result))
    # Deduplicate by URL.
    seen: set[str] = set()
    unique = []
    for j in jobs:
        if j.url not in seen:
            seen.add(j.url)
            unique.append(j)
    filtered = _keyword_filter(unique, opts.keywords)
    if opts.remote_only:
        filtered = [j for j in filtered if j.remote]
    yield stage("sources", "done", f"{len(filtered)} postings to score", total=len(filtered))

    # 3. Scoring
    yield stage("score", "start", f"Scoring {len(filtered)} postings")
    resume_skillset = set(skills) | set(llm_added)
    # Regex + TF-IDF over a few hundred postings is CPU work; keep the event loop free.
    scored = await asyncio.to_thread(score_jobs, resume_text, resume_skillset, filtered)
    matches = [m.to_dict() for m in scored][: opts.top_n]
    yield stage("score", "done", f"Top {len(matches)} matches ranked", matches=matches)

    # 4. Summary
    yield stage("summary", "start", "Writing summary" + (" with the LLM" if use_llm else " (deterministic, no LLM configured)"))
    summary_mode = "deterministic"
    summary = ""
    if use_llm:
        try:
            summary = await llm_mod.llm_summary(client, profile, matches)
            summary_mode = "llm"
        except llm_mod.LLMError as exc:
            yield stage("summary", "warn", f"LLM summary failed, using deterministic summary: {exc}")
    if not summary:
        summary = llm_mod.fallback_summary(profile, matches)
    yield stage("summary", "done", "Summary ready", summary=summary, mode=summary_mode)

    yield {
        "type": "result",
        "demo": opts.demo,
        "profile": profile,
        "matches": matches,
        "summary": summary,
        "summary_mode": summary_mode,
        "elapsed_ms": round((time.perf_counter() - started) * 1000),
    }
