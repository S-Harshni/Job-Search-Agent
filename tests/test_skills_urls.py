from jobfit.skills import classify_domain, extract_skills
from jobfit.urls import parse_yc_jobs_markdown, safe_url, yc_direct_url, yc_role_url


def test_extract_handles_symbols_and_aliases():
    text = "Built services in C++ and C#, a Node.js API, React.js UI, k8s on AWS. Postgres."
    skills = extract_skills(text)
    for name in ("C++", "C#", "Node.js", "React", "Kubernetes", "AWS", "PostgreSQL"):
        assert name in skills, name


def test_extract_avoids_false_positives():
    skills = extract_skills("R&D lead. Go-to-market plan. We rest on weekends. go home.")
    assert "R" not in skills
    assert "Go" not in skills
    assert "REST APIs" not in skills


def test_extract_counts_occurrences():
    assert extract_skills("Python, python and PYTHON")["Python"] == 3


def test_classify_domain():
    domain, scores = classify_domain(extract_skills("Figma, UX research, prototyping, design systems"))
    assert domain == "Design"
    assert classify_domain({})[0] == "Software Engineering"
    assert scores["Design"] >= 4


def test_yc_role_url_mapping():
    assert yc_role_url("Design").endswith("/role/designer")
    assert yc_role_url("Unknown") == "https://www.ycombinator.com/jobs"


def test_yc_direct_url_rewrites_signup_links():
    url = "https://account.ycombinator.com/authenticate?continue=x&signup_job_id=75187"
    assert yc_direct_url(url) == "https://www.workatastartup.com/jobs/75187"
    assert yc_direct_url("https://example.com/a") == "https://example.com/a"
    assert yc_direct_url("javascript:alert(1)") is None


def test_safe_url():
    assert safe_url("https://x.io/job") == "https://x.io/job"
    assert safe_url("/relative") is None
    assert safe_url("data:text/html,hi") is None
    assert safe_url(None) is None


def test_parse_yc_markdown():
    md = """
    [Senior Backend Engineer](https://www.ycombinator.com/companies/acme-robotics/jobs/AbC123-senior-backend-engineer)
    [Apply](https://account.ycombinator.com/authenticate?signup_job_id=999)
    [Designer](https://account.ycombinator.com/authenticate?signup_job_id=42)
    [About](https://www.ycombinator.com/about)
    [Senior Backend Engineer](https://www.ycombinator.com/companies/acme-robotics/jobs/AbC123-senior-backend-engineer)
    """
    jobs = parse_yc_jobs_markdown(md)
    assert [j["id"] for j in jobs] == ["AbC123", "42"]
    assert jobs[0]["company"] == "Acme Robotics"
    assert jobs[1]["url"] == "https://www.workatastartup.com/jobs/42"
