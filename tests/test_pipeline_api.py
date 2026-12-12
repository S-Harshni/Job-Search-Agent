import json

import httpx
import pytest
from fastapi.testclient import TestClient

from jobfit import pipeline, server
from jobfit.config import LLMSettings
from jobfit.llm import LLMClient
from jobfit.models import Job
from jobfit.sources import SourceError
from jobfit.sources.sample import sample_resume


async def _collect(gen):
    return [e async for e in gen]


@pytest.mark.asyncio
async def test_demo_pipeline_event_order():
    events = await _collect(pipeline.run(sample_resume(), pipeline.Options(sources=[], demo=True), None))
    stages = [(e.get("stage"), e.get("status")) for e in events if e["type"] == "stage"]
    assert stages[0] == ("skills", "start")
    assert ("source", "done") in stages
    assert stages[-1] == ("summary", "done")
    result = events[-1]
    assert result["type"] == "result" and result["demo"] is True
    assert result["summary_mode"] == "deterministic"
    scores = [m["score"] for m in result["matches"]]
    assert scores == sorted(scores, reverse=True)
    assert result["matches"][0]["job"]["title"] == "Backend Engineer (Python)"


@pytest.mark.asyncio
async def test_failing_source_does_not_stop_run_and_filters_apply():
    async def ok(**_):
        return [
            Job(id="1", title="Python Dev", company="A", url="https://a/1", source="remotive", description="python", remote=True),
            Job(id="2", title="Java Dev", company="B", url="https://a/2", source="remotive", description="java", remote=False),
            Job(id="3", title="Python Dev dup", company="A", url="https://a/1", source="remotive", description="python"),
        ]

    async def bad(**_):
        raise SourceError("down")

    opts = pipeline.Options(
        sources=["remotive", "arbeitnow"], keywords="python", remote_only=True, fetchers={"remotive": ok, "arbeitnow": bad}
    )
    events = await _collect(pipeline.run("Python developer with Django experience and more text.", opts, None))
    errors = [e for e in events if e.get("status") == "error"]
    assert errors and "down" in errors[0]["detail"]
    assert [m["job"]["id"] for m in events[-1]["matches"]] == ["1"]


@pytest.mark.asyncio
async def test_pipeline_uses_mocked_llm():
    def handler(request):
        body = json.loads(request.content)
        content = '{"skills": ["Looker"]}' if "extract" in body["messages"][0]["content"] else "LLM narrative."
        return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})

    client = LLMClient(LLMSettings("https://llm.test/v1", "k", "m"), transport=httpx.MockTransport(handler))
    events = await _collect(
        pipeline.run(sample_resume() + " Looker dashboards.", pipeline.Options(sources=[], demo=True), client)
    )
    result = events[-1]
    assert result["profile"]["llm_skills"] == ["Looker"]
    assert result["summary"] == "LLM narrative." and result["summary_mode"] == "llm"


@pytest.mark.asyncio
async def test_pipeline_falls_back_when_llm_fails():
    client = LLMClient(LLMSettings("https://llm.test/v1", "k", "m"), transport=httpx.MockTransport(lambda r: httpx.Response(502)))
    events = await _collect(pipeline.run(sample_resume(), pipeline.Options(sources=[], demo=True), client))
    assert any(e.get("status") == "warn" for e in events)
    assert events[-1]["summary_mode"] == "deterministic"


def _events(resp):
    return [json.loads(line[5:]) for line in resp.text.splitlines() if line.startswith("data:")]


@pytest.fixture
def client():
    server._hits.clear()
    return TestClient(server.app)


def test_status_and_pages(client):
    s = client.get("/api/status").json()
    assert s["llm"]["enabled"] is False
    assert s["sources"]["yc"] is False and s["yc_reason"]
    r = client.get("/")
    assert r.status_code == 200 and "Jobfit" in r.text
    assert r.headers["x-content-type-options"] == "nosniff"
    assert client.get("/static/app.js").status_code == 200
    assert "fictional" in client.get("/api/sample-resume").json()["text"].lower()


def test_match_demo_streams_sse(client):
    resp = client.post("/api/match", data={"demo": "true"})
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/event-stream")
    events = _events(resp)
    assert events[0]["type"] == "meta" and events[0]["demo"] is True
    assert events[-1]["type"] == "result" and len(events[-1]["matches"]) > 0


def test_match_validation(client):
    assert client.post("/api/match", data={}).status_code == 400
    r = client.post("/api/match", files={"resume": ("cv.exe", b"MZ" * 50, "application/octet-stream")})
    assert r.status_code == 400 and "Unsupported" in r.json()["error"]
    r = client.post("/api/match", data={"text": "Python developer with ten years of experience.", "sources": "yc"})
    assert r.status_code == 400  # YC not configured


def test_match_upload_live_sources_mocked(client, monkeypatch):
    async def fake_fetch(domain, keywords=""):
        return [
            Job(id="1", title="Python Developer", company="A", url="https://a/1", source="remotive", description="Python Django")
        ]

    monkeypatch.setattr(pipeline.remotive, "fetch", fake_fetch)
    resp = client.post(
        "/api/match",
        files={"resume": ("cv.txt", b"Python developer, Django and PostgreSQL, five years of experience.", "text/plain")},
        data={"sources": "remotive"},
    )
    result = _events(resp)[-1]
    assert result["matches"][0]["job"]["source"] == "remotive"
    assert result["demo"] is False


def test_rate_limit(client):
    for _ in range(server._RATE_MAX):
        client.post("/api/match", data={})
    assert client.post("/api/match", data={}).status_code == 429
