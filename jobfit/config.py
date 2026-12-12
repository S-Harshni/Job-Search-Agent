"""Settings read from the environment (and an optional .env file)."""

from __future__ import annotations

import os
import shutil
from dataclasses import dataclass
from urllib.parse import urlparse

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:  # pragma: no cover - dotenv is a listed dependency
    pass


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


@dataclass(frozen=True)
class LLMSettings:
    base_url: str
    api_key: str
    model: str
    timeout: float = 45.0

    @property
    def enabled(self) -> bool:
        if not (self.base_url and self.model):
            return False
        host = urlparse(self.base_url).hostname or ""
        # Local servers such as Ollama don't need a key.
        return bool(self.api_key) or host in {"localhost", "127.0.0.1", "::1", "ollama"}

    @property
    def provider(self) -> str:
        return urlparse(self.base_url).hostname or "not configured"


@dataclass(frozen=True)
class BrightDataSettings:
    api_key: str
    zone: str

    @property
    def enabled(self) -> bool:
        return bool(self.api_key) and shutil.which("npx") is not None


def llm_settings() -> LLMSettings:
    return LLMSettings(
        base_url=_env("LLM_BASE_URL").rstrip("/"),
        api_key=_env("LLM_API_KEY"),
        model=_env("LLM_MODEL"),
        timeout=float(_env("LLM_TIMEOUT", "45") or 45),
    )


def brightdata_settings() -> BrightDataSettings:
    return BrightDataSettings(
        api_key=_env("BRIGHT_DATA_API_KEY"),
        zone=_env("BRIGHT_DATA_ZONE", "mcp_unlocker") or "mcp_unlocker",
    )


def enabled_public_sources() -> set[str]:
    raw = _env("PUBLIC_SOURCES", "remotive,arbeitnow")
    return {s.strip().lower() for s in raw.split(",") if s.strip()}
