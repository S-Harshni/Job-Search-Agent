import httpx
import pytest
import respx

from jobfit.config import BrightDataSettings
from jobfit.sources import SourceError, arbeitnow, remotive, sample, yc_brightdata

REMOTIVE_PAYLOAD = {
    "jobs": [
        {
            "id": 1,
            "url": "https://remotive.com/remote-jobs/software-dev/x-1",
            "title": "Python Dev",
            "company_name": "Acme",
            "tags": ["python", "django"],
            "job_type": "full_time",
            "candidate_required_location": "Worldwide",
            "salary": "$80k",
            "description": "<p>Python &amp; Django</p>",
            "publication_date": "2026-12-01T00:00:00",
        },
        {"id": 2, "url": "javascript:alert(1)", "title": "Bad link", "company_name": "Evil"},
        {"id": 3, "url": "https://remotive.com/remote-jobs/x-3", "title": "No salary", "company_name": "B", "salary": ""},
    ]
}


@pytest.mark.asyncio
@respx.mock
async def test_remotive_parses_and_caches():
    route = respx.get(remotive.API).mock(return_value=httpx.Response(200, json=REMOTIVE_PAYLOAD))
    jobs = await remotive.fetch("Software Engineering")
    assert [j.title for j in jobs] == ["Python Dev", "No salary"]  # unsafe URL dropped
    assert jobs[0].salary == "$80k" and jobs[1].salary is None
    assert jobs[0].description == "Python & Django"
    assert jobs[0].job_type == "full time" and jobs[0].remote is True
    assert route.calls[0].request.url.params["category"] == "software-dev"
    await remotive.fetch("Software Engineering")
    assert route.call_count == 1  # cached


@pytest.mark.asyncio
@respx.mock
async def test_remotive_keywords_use_search():
    route = respx.get(remotive.API).mock(return_value=httpx.Response(200, json={"jobs": []}))
    await remotive.fetch("Design", keywords="figma")
    assert route.calls[0].request.url.params["search"] == "figma"


@pytest.mark.asyncio
@respx.mock
async def test_remotive_error_is_source_error():
    respx.get(remotive.API).mock(return_value=httpx.Response(503))
    with pytest.raises(SourceError, match="Remotive"):
        await remotive.fetch("Software Engineering")


@pytest.mark.asyncio
@respx.mock
async def test_arbeitnow_never_sets_salary():
    respx.get(arbeitnow.API).mock(
        return_value=httpx.Response(
            200,
            json={
                "data": [
                    {
                        "slug": "a",
                        "title": "Backend (m/w/d)",
                        "company_name": "GmbH",
                        "url": "https://www.arbeitnow.com/jobs/a",
                        "remote": True,
                        "tags": ["Python"],
                        "job_types": ["full time"],
                        "location": "Berlin",
                        "description": "&lt;p&gt;Python&lt;/p&gt;",
                        "created_at": 1765000000,
                    },
                ]
            },
        )
    )
    jobs = await arbeitnow.fetch()
    assert jobs[0].salary is None and jobs[0].remote is True
    assert jobs[0].description == "Python"
    assert jobs[0].posted_at.startswith("2025")


def test_sample_snapshot_is_labelled():
    jobs = sample.fetch()
    assert len(jobs) >= 10
    assert all(j.source == "sample" and j.url.startswith("https://example.com/") for j in jobs)
    assert "fictional" in sample.sample_resume().lower()


@pytest.mark.asyncio
async def test_yc_via_mocked_mcp_tool():
    calls = []

    async def fake_call(tool, args):
        calls.append((tool, args))
        return "[Founding Engineer](https://www.ycombinator.com/companies/foo-bar/jobs/Xy9-founding-engineer)"

    settings = BrightDataSettings(api_key="test", zone="mcp_unlocker")
    jobs = await yc_brightdata.fetch("Design", settings, call_tool=fake_call)
    assert calls == [("scrape_as_markdown", {"url": "https://www.ycombinator.com/jobs/role/designer"})]
    assert jobs[0].company == "Foo Bar" and jobs[0].source == "yc"


@pytest.mark.asyncio
async def test_yc_requires_key_and_wraps_errors():
    with pytest.raises(SourceError, match="BRIGHT_DATA_API_KEY"):
        await yc_brightdata.fetch("Design", BrightDataSettings(api_key="", zone="z"))

    async def boom(tool, args):
        raise ConnectionError("x")

    with pytest.raises(SourceError, match="ConnectionError"):
        await yc_brightdata.fetch("Sales", BrightDataSettings(api_key="k", zone="z"), call_tool=boom)
