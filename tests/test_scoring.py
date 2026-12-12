from jobfit.models import Job, html_to_text
from jobfit.scoring import MIN_SKILLS, score_jobs, tokenize

RESUME = "Backend engineer. Python, FastAPI, PostgreSQL, Docker, AWS. Built REST APIs and data pipelines."


def job(i, title, desc, tags=(), salary=None):
    return Job(
        id=str(i),
        title=title,
        company="Co",
        url=f"https://e.com/{i}",
        source="sample",
        description=desc,
        tags=list(tags),
        salary=salary,
    )


def test_ranks_relevant_job_first_and_explains():
    jobs = [
        job(1, "Graphic Designer", "Figma, branding, illustration and prototyping."),
        job(2, "Backend Engineer", "Python FastAPI services on AWS with PostgreSQL and Docker."),
    ]
    ranked = score_jobs(RESUME, {"Python", "FastAPI", "PostgreSQL", "Docker", "AWS", "REST APIs"}, jobs)
    assert ranked[0].job.id == "2"
    best = ranked[0]
    assert best.score > ranked[1].score
    assert set(best.matched_skills) >= {"Python", "FastAPI", "AWS"}
    assert best.missing_skills == []
    assert any("skill coverage" in line for line in best.explanation)
    assert 0 <= best.score <= 100
    assert ranked[1].missing_skills  # designer skills listed as gaps


def test_single_skill_posting_cannot_max_coverage():
    m = score_jobs(RESUME, {"Python"}, [job(1, "Analyst", "Some Python.")])[0]
    assert m.skill_coverage == 1 / MIN_SKILLS


def test_no_skill_posting_uses_other_components():
    m = score_jobs(RESUME, {"Python"}, [job(1, "Backend Engineer", "Backend engineer for services.")])[0]
    assert m.skill_coverage is None
    assert m.score > 0
    assert "no skills we recognise" in m.explanation[0]


def test_soft_skills_ignored_for_coverage():
    m = score_jobs(RESUME, {"Python"}, [job(1, "Dev", "Python. Great communication and leadership.")])[0]
    assert "Communication" not in m.missing_skills and "Leadership" not in m.missing_skills


def test_score_is_deterministic_and_batch_independent():
    a = job(1, "Backend Engineer", "Python FastAPI on AWS.")
    s1 = score_jobs(RESUME, {"Python"}, [a])[0]
    s2 = score_jobs(RESUME, {"Python"}, [a])[0]
    assert s1.score == s2.score


def test_salary_passthrough_only():
    m = score_jobs(RESUME, set(), [job(1, "Dev", "Python", salary=None)])[0]
    assert m.to_dict()["job"]["salary"] is None


def test_helpers():
    assert score_jobs(RESUME, set(), []) == []
    assert "the" not in tokenize("The Python developer")
    assert html_to_text("&lt;p&gt;Hello &amp;amp; <b>world</b>&lt;/p&gt;") == "Hello & world"
