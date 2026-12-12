import json

import httpx
import pytest

from jobfit.config import LLMSettings
from jobfit.llm import LLMClient, LLMError, fallback_summary, grounded_skills, llm_extract_skills, llm_summary

SETTINGS = LLMSettings(base_url="https://llm.test/v1", api_key="test-key", model="test-model")


def mock_transport(content: str, status: int = 200, seen: list | None = None):
    def handler(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(request)
        return httpx.Response(status, json={"choices": [{"message": {"content": content}}]})

    return httpx.MockTransport(handler)


def test_settings_enabled_rules():
    assert SETTINGS.enabled
    assert not LLMSettings("", "", "").enabled
    assert not LLMSettings("https://api.groq.com/openai/v1", "", "m").enabled  # remote needs a key
    assert LLMSettings("http://localhost:11434/v1", "", "llama3.1").enabled  # Ollama doesn't


def test_grounded_skills_drops_invented():
    text = "Worked with Snowplow analytics and Looker dashboards."
    assert grounded_skills(["Snowplow", "Looker", "Kubernetes", 7, "x" * 80], text) == ["Snowplow", "Looker"]


@pytest.mark.asyncio
async def test_llm_extract_skills_is_grounded():
    seen: list = []
    client = LLMClient(SETTINGS, transport=mock_transport('Sure! {"skills": ["Looker", "Rust"]}', seen=seen))
    skills = await llm_extract_skills(client, "I build Looker dashboards.")
    assert skills == ["Looker"]
    req = seen[0]
    assert req.url == "https://llm.test/v1/chat/completions"
    assert req.headers["authorization"] == "Bearer test-key"
    assert json.loads(req.content)["model"] == "test-model"


@pytest.mark.asyncio
async def test_llm_errors_raise():
    client = LLMClient(SETTINGS, transport=mock_transport("", status=500))
    with pytest.raises(LLMError, match="500"):
        await client.chat([{"role": "user", "content": "hi"}])
    with pytest.raises(LLMError):
        await LLMClient(LLMSettings("", "", "")).chat([])


PROFILE = {"domain": "Software Engineering", "skills": ["Python", "Docker"]}
MATCHES = [
    {
        "job": {"title": "Backend Dev", "company": "Acme", "source": "remotive", "salary": None},
        "score": 80,
        "matched_skills": ["Python"],
        "missing_skills": ["Kafka"],
    },
    {
        "job": {"title": "Platform", "company": "", "source": "arbeitnow", "salary": None},
        "score": 50,
        "matched_skills": [],
        "missing_skills": ["Kafka", "Go"],
    },
]


@pytest.mark.asyncio
async def test_llm_summary_prompt_contains_only_given_facts():
    seen: list = []
    client = LLMClient(SETTINGS, transport=mock_transport("  A summary.  ", seen=seen))
    assert await llm_summary(client, PROFILE, MATCHES) == "A summary."
    body = json.loads(seen[0].content)
    assert "Never invent salaries" in body["messages"][0]["content"]
    assert "score 80/100" in body["messages"][1]["content"]
    assert "salary" not in body["messages"][1]["content"].split("Top matches")[1].lower()


def test_fallback_summary():
    text = fallback_summary(PROFILE, MATCHES)
    assert "Software Engineering" in text and "Backend Dev" in text and "Kafka (2 postings)" in text
    assert "No postings" in fallback_summary(PROFILE, [])
