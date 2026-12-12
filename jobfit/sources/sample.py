"""Bundled demo data: a fictional resume and a fixed set of fictional postings."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from ..models import Job

DATA = Path(__file__).resolve().parent.parent / "data"


@lru_cache(maxsize=1)
def sample_resume() -> str:
    return (DATA / "sample_resume.txt").read_text(encoding="utf-8")


def fetch() -> list[Job]:
    raw = json.loads((DATA / "sample_jobs.json").read_text(encoding="utf-8"))
    return [Job(source="sample", **item) for item in raw["jobs"]]
