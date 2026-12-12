"""Provider-agnostic LLM helper (any OpenAI-compatible /chat/completions endpoint).

Used for two things only:

1. Adding skills the taxonomy missed. Suggestions are kept only if the exact phrase
   appears in the resume, so the model can't invent skills.
2. Writing a short narrative summary from the already-computed matches.

When no provider is configured, :func:`fallback_summary` produces a deterministic
summary instead and the app says so.
"""

from __future__ import annotations

import json
import logging
import re
from typing import Any

import httpx

from .config import LLMSettings

log = logging.getLogger(__name__)


class LLMError(RuntimeError):
    pass


class LLMClient:
    def __init__(self, settings: LLMSettings, transport: httpx.AsyncBaseTransport | None = None):
        self.settings = settings
        self._transport = transport

    @property
    def enabled(self) -> bool:
        return self.settings.enabled

    async def chat(self, messages: list[dict[str, str]], *, max_tokens: int = 700, temperature: float = 0.2) -> str:
        if not self.enabled:
            raise LLMError("No LLM provider configured")
        headers = {"Content-Type": "application/json"}
        if self.settings.api_key:
            headers["Authorization"] = f"Bearer {self.settings.api_key}"
        payload = {
            "model": self.settings.model,
            "messages": messages,
            "max_tokens": max_tokens,
            "temperature": temperature,
        }
        try:
            async with httpx.AsyncClient(timeout=self.settings.timeout, transport=self._transport) as client:
                resp = await client.post(f"{self.settings.base_url}/chat/completions", json=payload, headers=headers)
        except httpx.HTTPError as exc:
            raise LLMError(f"LLM request failed: {exc.__class__.__name__}") from exc
        if resp.status_code != 200:
            raise LLMError(f"LLM provider returned HTTP {resp.status_code}")
        try:
            return resp.json()["choices"][0]["message"]["content"] or ""
        except (KeyError, IndexError, ValueError, TypeError) as exc:
            raise LLMError("Unexpected LLM response shape") from exc


_JSON_BLOCK = re.compile(r"\{.*\}|\[.*\]", re.S)


def _parse_json(text: str) -> Any:
    m = _JSON_BLOCK.search(text or "")
    if not m:
        raise ValueError("no JSON found")
    return json.loads(m.group(0))


def grounded_skills(candidates: list[Any], resume_text: str, limit: int = 40) -> list[str]:
    """Keep only short candidate strings that literally appear in the resume."""
    lowered = resume_text.lower()
    out: list[str] = []
    seen: set[str] = set()
    for c in candidates:
        if not isinstance(c, str):
            continue
        c = c.strip()
        key = c.lower()
        if not (1 < len(c) <= 40) or key in seen:
            continue
        if re.search(rf"(?<![a-z0-9]){re.escape(key)}(?![a-z0-9])", lowered):
            out.append(c)
            seen.add(key)
        if len(out) >= limit:
            break
    return out


async def llm_extract_skills(client: LLMClient, resume_text: str) -> list[str]:
    content = await client.chat(
        [
            {
                "role": "system",
                "content": "You extract professional skills from resumes. Reply with JSON only: "
                '{"skills": ["..."]}. Use the exact wording from the resume. Do not add skills '
                "that are not written in the text. At most 30 items.",
            },
            {"role": "user", "content": resume_text[:12000]},
        ],
        max_tokens=400,
        temperature=0.0,
    )
    try:
        data = _parse_json(content)
    except (ValueError, json.JSONDecodeError):
        return []
    items = data.get("skills", []) if isinstance(data, dict) else data
    return grounded_skills(items if isinstance(items, list) else [], resume_text)


def _match_lines(matches: list[dict[str, Any]], n: int = 5) -> str:
    lines = []
    for m in matches[:n]:
        job = m["job"]
        salary = f"; salary listed by source: {job['salary']}" if job.get("salary") else ""
        lines.append(
            f"- {job['title']} at {job['company'] or 'unknown company'} ({job['source']}), score {m['score']}/100; "
            f"matched: {', '.join(m['matched_skills'][:8]) or 'none'}; "
            f"missing: {', '.join(m['missing_skills'][:6]) or 'none'}{salary}"
        )
    return "\n".join(lines)


async def llm_summary(client: LLMClient, profile: dict[str, Any], matches: list[dict[str, Any]]) -> str:
    facts = (
        f"Primary domain (from skill counts): {profile['domain']}\n"
        f"Skills found in resume: {', '.join(profile['skills'][:30])}\n"
        f"Top matches (scores computed by code):\n{_match_lines(matches)}"
    )
    return (
        await client.chat(
            [
                {
                    "role": "system",
                    "content": "You are a concise career assistant. Write 3 short paragraphs in plain "
                    "markdown (no headings): what the profile is strongest at, which of the listed "
                    "matches fit best and why, and the 2-3 most valuable skills to add, chosen only "
                    "from the 'missing' lists. Use only the facts given. Never invent salaries, "
                    "scores, companies or skills. Do not restate numbers other than the given scores.",
                },
                {"role": "user", "content": facts},
            ],
            max_tokens=450,
        )
    ).strip()


def fallback_summary(profile: dict[str, Any], matches: list[dict[str, Any]]) -> str:
    """Deterministic summary used when no LLM is configured (or the call fails)."""
    skills = profile["skills"]
    parts = [
        f"Your resume reads most strongly as **{profile['domain']}**, based on {len(skills)} recognised "
        f"skills" + (f", led by {', '.join(skills[:5])}." if skills else ".")
    ]
    if matches:
        best = matches[0]
        job = best["job"]
        parts.append(
            f"The closest match is **{job['title']}** at {job['company'] or 'an unnamed company'} "
            f"with a score of {best['score']}/100"
            + (f", sharing {', '.join(best['matched_skills'][:4])}." if best["matched_skills"] else ".")
        )
        gaps: dict[str, int] = {}
        for m in matches[:10]:
            for s in m["missing_skills"]:
                gaps[s] = gaps.get(s, 0) + 1
        top_gaps = sorted(gaps.items(), key=lambda kv: (-kv[1], kv[0]))[:3]
        if top_gaps:
            parts.append(
                "Skills that appear most often in your top matches but not in your resume: "
                + ", ".join(f"{name} ({count} postings)" for name, count in top_gaps)
                + "."
            )
    else:
        parts.append("No postings were found for these sources. Try another source or broaden your keywords.")
    return "\n\n".join(parts)
