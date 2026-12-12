import pytest

from jobfit.sources import arbeitnow, remotive, yc_brightdata


@pytest.fixture(autouse=True)
def _clean_env_and_caches(monkeypatch):
    for var in ("LLM_BASE_URL", "LLM_API_KEY", "LLM_MODEL", "BRIGHT_DATA_API_KEY", "PUBLIC_SOURCES"):
        monkeypatch.delenv(var, raising=False)
    remotive._cache.clear()
    arbeitnow._cache.clear()
    yc_brightdata._cache.clear()
    yield
