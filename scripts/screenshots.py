"""Take README screenshots of the demo flow at three viewports and report console errors.

Usage: start the app (uvicorn jobfit.server:app --port 8107), then
    python scripts/screenshots.py http://127.0.0.1:8107
Requires `pip install playwright && python -m playwright install chromium`.
"""

import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8107"
OUT = Path(__file__).resolve().parent.parent / "docs" / "screenshots"
VIEWPORTS = {"desktop": (1280, 900), "tablet": (768, 1024), "mobile": (375, 812)}


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    errors: list[str] = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for name, (w, h) in VIEWPORTS.items():
            page = browser.new_page(viewport={"width": w, "height": h})
            page.on("console", lambda m, n=name: errors.append(f"{n}: {m.text}") if m.type == "error" else None)
            page.on("pageerror", lambda e, n=name: errors.append(f"{n}: {e}"))
            page.goto(BASE, wait_until="networkidle")
            page.wait_for_function("document.querySelector('#llm-chip').textContent.includes('LLM:')")
            page.screenshot(path=str(OUT / f"{name}-home.png"), full_page=False)
            page.click("#demo")
            page.wait_for_selector("#results:not([hidden]) .match", timeout=30000)
            page.wait_for_timeout(700)
            page.evaluate("window.scrollTo(0, 0)")
            page.wait_for_timeout(200)
            page.screenshot(path=str(OUT / f"{name}-results.png"), full_page=True)
            page.close()
        browser.close()
    for e in errors:
        print("console error:", e)
    print(f"saved to {OUT}; console errors: {len(errors)}")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
