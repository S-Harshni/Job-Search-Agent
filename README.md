# Jobfit: resume-to-job matching agent

![Python](https://img.shields.io/badge/Python-3.11%2B-3776ab?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-SSE-009688?logo=fastapi&logoColor=white)
![CI](https://github.com/S-Harshni/Job-Search-Agent/actions/workflows/ci.yml/badge.svg)

Portfolio: [s-harshni.github.io/S-Harshni](https://s-harshni.github.io/S-Harshni/)

Upload a resume (PDF, DOCX or text) or paste your profile. Jobfit fetches live postings from public job boards, scores every posting against your resume with an **explainable** formula, and streams each step of the work to the browser as it happens. It works with **no API keys at all**. An LLM and Bright Data are optional add-ons.

![Jobfit results, desktop](docs/screenshots/desktop-results.png)

| Home (desktop) | Tablet | Mobile |
|---|---|---|
| ![Home page at 1280 px](docs/screenshots/desktop-home.png) | ![Home page at 768 px](docs/screenshots/tablet-home.png) | ![Home page at 375 px](docs/screenshots/mobile-home.png) |

## Features

- **Resume in, ranked jobs out.** PDF (pypdf), DOCX (python-docx), TXT/MD, or pasted text. Files are read in memory and never stored. 5 MB limit; scanned PDFs get a clear "paste the text instead" message.
- **Key-free job sources.** [Remotive](https://remotive.com/api-documentation) (remote jobs) and [Arbeitnow](https://www.arbeitnow.com/blog/job-board-api) (EU and remote) public APIs. Each listing links back to its source and is credited, and responses are cached (Remotive for 6 h, Arbeitnow for 1 h) to stay within their usage terms.
- **Optional YC jobs** through Bright Data's official MCP server (`npx @brightdata/mcp`, tool `scrape_as_markdown`) when `BRIGHT_DATA_API_KEY` is set. Only public YC job pages are fetched. LinkedIn scraping was removed.
- **Explainable match score (0-100)**, computed in code:
  `50% skill coverage + 35% TF-IDF text similarity + 15% title fit`. Every card shows the three components, matched skills, missing skills, and plain-language reasons.
- **No invented numbers.** A salary appears only when the source API returns one (Remotive sometimes does; Arbeitnow has no salary field). The original "Match Score" and "Salary Range" that the LLM made up are gone.
- **Provider-agnostic LLM (optional).** Any OpenAI-compatible endpoint (Nebius, Groq, OpenAI, Ollama…). It is used only to (a) suggest extra skills, which are kept only if the exact phrase appears in your resume, and (b) write a short narrative from the computed matches. Without a key, a deterministic summary is used, and the UI says which one you got.
- **Real streaming progress.** `POST /api/match` returns `text/event-stream`. The pipeline is an async generator, and each event is sent as the work finishes (skills, each source as it returns, scoring, summary).
- **Demo mode**, clearly labelled: a fictional resume plus a bundled snapshot of fictional postings (example.com links). It makes no network calls to job boards.
- Custom dark UI (FastAPI + hand-written HTML/CSS/JS, no build step): keyboard-accessible tabs and file drop, visible focus, `prefers-reduced-motion` respected, responsive at 375, 768 and 1280 px.
- Hardening: security headers and a strict CSP, a per-IP rate limit on `/api/match`, http(s)-only links (scraped `javascript:` URLs are dropped), and no tracebacks sent to the client.

## Architecture

```mermaid
flowchart LR
  UI[Browser UI<br/>static/app.js] -- multipart POST --> API[FastAPI<br/>/api/match]
  API -- SSE events --> UI
  API --> R[resume.py<br/>PDF / DOCX / TXT]
  R --> S[skills.py<br/>taxonomy regex]
  S -. optional .-> L[llm.py<br/>OpenAI-compatible]
  S --> P[pipeline.py<br/>async generator]
  P --> RM[Remotive API]
  P --> AN[Arbeitnow API]
  P -. optional .-> YC[Bright Data MCP<br/>YC jobs]
  P -. demo .-> SM[sample_jobs.json]
  P --> SC[scoring.py<br/>skills + TF-IDF + title]
  SC --> SUM[summary<br/>LLM or deterministic]
```

| Module | Responsibility |
|---|---|
| `jobfit/resume.py` | File type detection, text extraction, friendly errors |
| `jobfit/skills.py` | ~120-skill taxonomy with aliases, boundary-aware matching (`C++`, `C#`, `Node.js`), domain classification |
| `jobfit/urls.py` | Deterministic YC role-URL mapping, `signup_job_id` to Work at a Startup rewriting, YC markdown parsing, URL safety. The original project used LLM agents for these. |
| `jobfit/scoring.py` | Pure-Python TF-IDF, cosine similarity, skill coverage, explanations |
| `jobfit/sources/*` | Remotive, Arbeitnow, YC via Bright Data MCP, sample snapshot |
| `jobfit/llm.py` | `/chat/completions` client (httpx), grounded skill extraction, summary and its fallback |
| `jobfit/pipeline.py` | Orchestration as a stream of progress events; one failing source doesn't stop the run |
| `jobfit/server.py` | FastAPI app, SSE endpoint, status, static UI |

### How the score works

- **Skill coverage**: the taxonomy skills found in the posting (soft skills excluded) that also appear in your resume, divided by the number the posting mentions. Postings that mention fewer than 4 skills count as 4, so one shared skill can't max out the component. If a posting names no recognisable skills, this weight moves to the other two components.
- **Text similarity**: TF-IDF cosine between your resume and the posting, divided by a fixed calibration constant (0.35) and capped at 1. Because the constant is fixed, a posting's score doesn't depend on which other postings were fetched.
- **Title fit**: the share of meaningful words in the job title that appear in your resume.

These weights are a transparent heuristic, not a trained model. They have not been validated against hiring outcomes.

## Setup

```bash
git clone https://github.com/S-Harshni/Job-Search-Agent.git
cd Job-Search-Agent
python3.11 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env            # optional, everything works without it
uvicorn jobfit.server:app --port 8000
# open http://localhost:8000 and click "Try the demo", or upload a resume
```

API docs are served at `/api/docs`.

### Environment variables

| Variable | Default | Purpose |
|---|---|---|
| `LLM_BASE_URL` | empty | OpenAI-compatible base URL, e.g. `https://api.groq.com/openai/v1`, `https://api.tokenfactory.nebius.com/v1`, `http://localhost:11434/v1` |
| `LLM_API_KEY` | empty | Key for that provider (not needed for a localhost Ollama) |
| `LLM_MODEL` | empty | Model id, e.g. `llama-3.3-70b-versatile` |
| `LLM_TIMEOUT` | `45` | Seconds per LLM call |
| `BRIGHT_DATA_API_KEY` | empty | Enables the YC source (also needs Node/`npx` on the server) |
| `BRIGHT_DATA_ZONE` | `mcp_unlocker` | Web Unlocker zone name (was hardcoded before) |
| `PUBLIC_SOURCES` | `remotive,arbeitnow` | Key-free sources to enable |

## Tests

```bash
pip install -r requirements-dev.txt
ruff check . && ruff format --check .
pytest -q          # 46 tests; LLM, MCP and HTTP sources are all mocked
```

The tests cover the skill matcher (including false positives such as "R&D" and "Go-to-market"), URL rewriting and the YC markdown parser, PDF/DOCX/TXT parsing and rejections, scoring behaviour, the Remotive and Arbeitnow parsers (with respx), the Bright Data source with a mocked MCP tool call, the LLM client (with httpx `MockTransport`: grounding, errors, prompt content), the pipeline event order and its fallbacks, and the API (SSE stream, validation, rate limit). CI runs lint, the tests on Python 3.11 and 3.12, and a server smoke test.

`scripts/screenshots.py` regenerates the screenshots with Playwright at three viewports and fails if the page logs console errors.

## Deployment

`render.yaml` is ready for Render's free tier (`uvicorn jobfit.server:app`, health check `/api/health`). It has not been deployed from this repo, so there is no live URL yet. Render's Python runtime may not include Node, so the YC/Bright Data source may need a Docker deploy. The other features don't need it.

## Limitations and what is unverified

- **The LLM path has only been tested against mocked responses.** No real provider call was made during this rebuild. Output quality depends on the model you pick.
- **The YC/Bright Data source is unverified end to end** (no key was available). The MCP call and parser are tested with mocked markdown; if YC's page markup differs, the parser may find fewer jobs. When it fails, the error appears in the progress feed and other sources still run.
- Remotive's public feed is delayed 24 h and returns a limited set per category. Arbeitnow's first page is 300 postings, many of them German-language.
- Skill extraction is taxonomy-based: skills outside the list are found only when an LLM is configured.
- The rate limiter and caches live in memory, per process.

## Credits

- Started from the **Job Finder Agent** in [Arindam200/awesome-ai-apps](https://github.com/Arindam200/awesome-ai-apps) by Arindam Majumder (MIT). The original's Streamlit UI, six-agent LLM chain, LinkedIn scraping and demo GIFs have been replaced. Its idea of domain-based YC role pages and `signup_job_id` link rewriting survives, now as deterministic code.
- Job data: [Remotive](https://remotive.com) and [Arbeitnow](https://www.arbeitnow.com) public APIs, and [Y Combinator](https://www.ycombinator.com/jobs) via [Bright Data](https://brightdata.com). Listings link back to their source.
- Fonts: Space Grotesk, Inter and JetBrains Mono (Google Fonts).

## License

MIT. See [LICENSE](LICENSE). The upstream copyright notice is kept.
