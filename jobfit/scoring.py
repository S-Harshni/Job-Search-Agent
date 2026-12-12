"""Explainable match scoring: skill overlap + TF-IDF cosine similarity + title relevance.

score = 100 * (0.50 * skill_coverage + 0.35 * text_similarity + 0.15 * title_relevance)

* ``skill_coverage``  share of the job's taxonomy skills (excluding soft skills) that the
  resume also contains. Postings that mention fewer than ``MIN_SKILLS`` skills are
  treated as mentioning ``MIN_SKILLS``, so one shared skill can't max out the
  component. If a job lists no recognisable skills, its weight is redistributed to
  the other two components.
* ``text_similarity`` cosine similarity of TF-IDF vectors (resume vs. job text), divided
  by ``SIM_CALIBRATION`` and capped at 1. Raw cosines between a resume and a job ad
  rarely exceed ~0.35, so this keeps the component on a 0-1 scale. It is a fixed
  constant, so a job's score doesn't depend on which other jobs were fetched.
* ``title_relevance`` share of meaningful words in the job title found in the resume.

All three parts and the matched / missing skills are returned so the UI can explain
every score.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass, field
from typing import Any

from .models import Job
from .skills import extract_skills, skill_by_name

W_SKILLS, W_SIM, W_TITLE = 0.50, 0.35, 0.15
SIM_CALIBRATION = 0.35
MIN_SKILLS = 4

STOPWORDS = frozenset(
    """a about above after again against all am an and any are as at be because been before
    being below between both but by can could did do does doing down during each few for from
    further had has have having he her here hers herself him himself his how i if in into is it
    its itself just me more most my myself no nor not now of off on once only or other our ours
    ourselves out over own same she should so some such than that the their theirs them
    themselves then there these they this those through to too under until up very was we were
    what when where which while who whom why will with would you your yours yourself yourselves
    us also etc via per within across including include includes work working job role team
    company new looking candidate candidates experience years year strong ability skills
    knowledge plus great good well using use help join opportunity responsibilities
    requirements required preferred must able based apply position""".split()
)

_TOKEN = re.compile(r"[a-z][a-z0-9+#.]*[a-z0-9+#]|[a-z]")


def tokenize(text: str) -> list[str]:
    return [t for t in _TOKEN.findall(text.lower()) if t not in STOPWORDS and len(t) > 1]


def _tfidf(docs: list[list[str]]) -> list[dict[str, float]]:
    n = len(docs)
    df: Counter[str] = Counter()
    for doc in docs:
        df.update(set(doc))
    vectors = []
    for doc in docs:
        tf = Counter(doc)
        vec = {term: (1 + math.log(count)) * (math.log((1 + n) / (1 + df[term])) + 1) for term, count in tf.items()}
        norm = math.sqrt(sum(v * v for v in vec.values())) or 1.0
        vectors.append({t: v / norm for t, v in vec.items()})
    return vectors


def cosine(a: dict[str, float], b: dict[str, float]) -> float:
    if len(a) > len(b):
        a, b = b, a
    return sum(v * b.get(t, 0.0) for t, v in a.items())


@dataclass
class Match:
    job: Job
    score: int
    skill_coverage: float | None
    text_similarity: float
    title_relevance: float
    matched_skills: list[str] = field(default_factory=list)
    missing_skills: list[str] = field(default_factory=list)
    explanation: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "job": self.job.to_dict(),
            "score": self.score,
            "components": {
                "skill_coverage": None if self.skill_coverage is None else round(self.skill_coverage, 3),
                "text_similarity": round(self.text_similarity, 3),
                "title_relevance": round(self.title_relevance, 3),
            },
            "matched_skills": self.matched_skills,
            "missing_skills": self.missing_skills,
            "explanation": self.explanation,
        }


def _hard_skills(skills: dict[str, int] | set[str]) -> set[str]:
    out = set()
    for name in skills:
        s = skill_by_name(name)
        if s is None or s.category != "soft":
            out.add(name)
    return out


def score_jobs(resume_text: str, resume_skills: set[str], jobs: list[Job]) -> list[Match]:
    """Score every job against the resume, best first."""
    if not jobs:
        return []
    resume_tokens = tokenize(resume_text)
    vectors = _tfidf([resume_tokens] + [tokenize(j.text()) for j in jobs])
    resume_vec, job_vecs = vectors[0], vectors[1:]
    resume_vocab = set(resume_tokens)
    have = _hard_skills(resume_skills)
    resume_lower = {s.lower() for s in have}

    matches: list[Match] = []
    for job, vec in zip(jobs, job_vecs, strict=True):
        job_skills = _hard_skills(extract_skills(" ".join([job.title, " ".join(job.tags), job.description])))
        matched = sorted(s for s in job_skills if s.lower() in resume_lower)
        missing = sorted(job_skills - set(matched))
        coverage = len(matched) / max(len(job_skills), MIN_SKILLS) if job_skills else None

        raw_sim = cosine(resume_vec, vec)
        sim = min(1.0, raw_sim / SIM_CALIBRATION)

        title_terms = set(tokenize(job.title))
        title_rel = len(title_terms & resume_vocab) / len(title_terms) if title_terms else 0.0

        if coverage is None:
            value = (W_SIM * sim + W_TITLE * title_rel) / (W_SIM + W_TITLE)
        else:
            value = W_SKILLS * coverage + W_SIM * sim + W_TITLE * title_rel
        score = round(100 * max(0.0, min(1.0, value)))

        explanation = []
        if coverage is None:
            explanation.append("The posting lists no skills we recognise, so the score uses text similarity and title only.")
        else:
            explanation.append(
                f"You have {len(matched)} of the {len(job_skills)} skills this posting mentions"
                + (f" (counted as {MIN_SKILLS}, the minimum)" if len(job_skills) < MIN_SKILLS else "")
                + f": skill coverage {round(coverage * 100)}%."
            )
        explanation.append(f"Resume and posting text similarity: {round(sim * 100)}% (TF-IDF cosine {raw_sim:.2f}).")
        if title_terms:
            explanation.append(f"{round(title_rel * 100)}% of the job title's key words appear in your resume.")
        if missing:
            explanation.append("Not found in your resume: " + ", ".join(missing[:6]) + ("…" if len(missing) > 6 else "") + ".")

        matches.append(Match(job, score, coverage, sim, title_rel, matched, missing, explanation))
    matches.sort(key=lambda m: (m.score, m.text_similarity), reverse=True)
    return matches
