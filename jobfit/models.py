"""Plain data types shared across the pipeline."""

from __future__ import annotations

import html
import re
from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class Job:
    id: str
    title: str
    company: str
    url: str
    source: str  # "remotive" | "arbeitnow" | "yc" | "sample"
    location: str = ""
    remote: bool | None = None
    job_type: str = ""
    tags: list[str] = field(default_factory=list)
    description: str = ""
    # Only ever set from a field the source itself provides. Never inferred.
    salary: str | None = None
    posted_at: str | None = None

    def text(self) -> str:
        return " ".join([self.title, self.title, " ".join(self.tags), self.description])

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["description"] = self.description[:600]
        return d


_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")


def html_to_text(raw: str | None) -> str:
    """Strip tags from (possibly double-escaped) HTML and collapse whitespace."""
    if not raw:
        return ""
    text = html.unescape(raw)
    text = re.sub(r"(?i)<\s*(br|/p|/li|/h\d|/div)\s*/?>", "\n", text)
    text = _TAG_RE.sub(" ", text)
    text = html.unescape(text)
    return _WS_RE.sub(" ", text).strip()
