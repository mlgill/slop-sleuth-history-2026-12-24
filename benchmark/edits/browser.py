# /// script
# requires-python = "==3.13.*"
# dependencies = ["playwright==1.63.0"]
# ///
"""Time a warm browser opening local, synthetic, read-only previews."""

import json
import statistics
import tempfile
from pathlib import Path
from time import perf_counter_ns

from playwright.sync_api import sync_playwright

from slop_sleuth_reader.server import session

gold = json.loads(Path(__file__).with_name("gold.json").read_text())
timings = []
with (
    tempfile.TemporaryDirectory() as tmp,
    sync_playwright() as pw,
    pw.chromium.launch() as browser,
):
    draft = Path(tmp).resolve() / "example.md"
    for index, row in enumerate([gold[0], *gold]):
        text = row["edited"]
        draft.write_bytes(text.encode())
        with session(draft, watch=False, edit=False, preset="all", model=None) as url:
            page = browser.new_page()
            start = perf_counter_ns()
            page.goto(url)
            page.locator("main:not([hidden]) #source").wait_for()
            elapsed = perf_counter_ns() - start
            assert page.locator("#source").text_content() == text
            assert draft.read_bytes() == text.encode()
            page.close()
        if index:
            timings.append(elapsed / 1e6)
    print(
        json.dumps(
            dict(
                chromium=browser.version,
                n=len(timings),
                median_ms=round(statistics.median(timings), 3),
                p90_ms=round(
                    statistics.quantiles(timings, n=10, method="inclusive")[8], 3
                ),
            )
        )
    )
