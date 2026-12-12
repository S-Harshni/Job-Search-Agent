"""FastAPI app: JSON status endpoints, the streaming /api/match endpoint, and the static UI."""

from __future__ import annotations

import json
import logging
import time
from collections import defaultdict, deque
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from . import __version__, pipeline
from .config import brightdata_settings, enabled_public_sources, llm_settings
from .llm import LLMClient
from .resume import MAX_BYTES, ResumeError, clean_pasted, read_resume
from .sources.sample import sample_resume

log = logging.getLogger("jobfit")
STATIC = Path(__file__).resolve().parent.parent / "static"
VALID_SOURCES = ("remotive", "arbeitnow", "yc")

app = FastAPI(title="Jobfit Agent", version=__version__, docs_url="/api/docs", redoc_url=None)


# --- tiny per-IP rate limit for the expensive endpoint -------------------------
_RATE_WINDOW, _RATE_MAX = 60.0, 12
_hits: dict[str, deque[float]] = defaultdict(deque)


def _rate_limited(ip: str) -> bool:
    now = time.monotonic()
    q = _hits[ip]
    while q and now - q[0] > _RATE_WINDOW:
        q.popleft()
    if len(q) >= _RATE_MAX:
        return True
    q.append(now)
    return False


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault(
        "Content-Security-Policy",
        "default-src 'self'; img-src 'self' data:; style-src 'self' https://fonts.googleapis.com; "
        "font-src https://fonts.gstatic.com; connect-src 'self'; script-src 'self'; frame-ancestors 'none'",
    )
    return response


@app.get("/api/health")
def health() -> dict:
    return {"ok": True, "version": __version__}


@app.get("/api/status")
def status() -> dict:
    llm = llm_settings()
    bd = brightdata_settings()
    public = enabled_public_sources()
    return {
        "llm": {
            "enabled": llm.enabled,
            "model": llm.model if llm.enabled else None,
            "provider": llm.provider if llm.enabled else None,
        },
        "sources": {
            "remotive": "remotive" in public,
            "arbeitnow": "arbeitnow" in public,
            "yc": bd.enabled,
        },
        "yc_reason": None if bd.enabled else ("BRIGHT_DATA_API_KEY not set" if not bd.api_key else "npx not found on server"),
    }


@app.get("/api/sample-resume")
def get_sample_resume() -> dict:
    return {"text": sample_resume(), "note": "Fictional resume bundled for demo mode."}


def _sse(event: dict) -> str:
    return f"event: {event['type']}\ndata: {json.dumps(event, ensure_ascii=False)}\n\n"


@app.post("/api/match")
async def match(
    request: Request,
    resume: UploadFile | None = File(default=None),
    text: str = Form(default=""),
    sources: str = Form(default="remotive,arbeitnow"),
    keywords: str = Form(default=""),
    demo: bool = Form(default=False),
    remote_only: bool = Form(default=False),
):
    ip = request.client.host if request.client else "unknown"
    if _rate_limited(ip):
        return JSONResponse({"error": "Too many requests. Please wait a minute."}, status_code=429)

    try:
        if demo:
            resume_text = clean_pasted(text) if text.strip() else sample_resume()
        elif resume is not None and resume.filename:
            data = await resume.read(MAX_BYTES + 1)
            resume_text = read_resume(resume.filename, data)
        elif text.strip():
            resume_text = clean_pasted(text)
        else:
            raise ResumeError("Upload a resume or paste your profile text.")
    except ResumeError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)

    keywords = " ".join(keywords.split())[:80]
    status_now = status()["sources"]
    requested = [s.strip().lower() for s in sources.split(",") if s.strip()]
    chosen = [s for s in requested if s in VALID_SOURCES and status_now.get(s)]
    if not demo and not chosen:
        raise HTTPException(status_code=400, detail="Pick at least one available job source.")

    opts = pipeline.Options(
        sources=chosen,
        keywords=keywords,
        demo=demo,
        remote_only=remote_only,
        brightdata=brightdata_settings(),
    )
    client = LLMClient(llm_settings())

    async def stream():
        yield _sse(
            {
                "type": "meta",
                "demo": demo,
                "sources": ["sample"] if demo else chosen,
                "llm": client.enabled,
                "chars": len(resume_text),
            }
        )
        try:
            async for event in pipeline.run(resume_text, opts, client):
                yield _sse(event)
        except Exception:  # never leak a traceback to the client
            log.exception("pipeline failed")
            yield _sse({"type": "error", "detail": "Something went wrong while matching. Please try again."})

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.get("/", include_in_schema=False)
def index() -> FileResponse:
    return FileResponse(STATIC / "index.html")


app.mount("/static", StaticFiles(directory=STATIC), name="static")
