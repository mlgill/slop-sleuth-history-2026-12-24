# /// script
# requires-python = "==3.13.*"
# dependencies = []
# ///
"""Measure installed project environments via uv run --no-sync python."""

import hashlib
import json
import platform
import random
import resource
import statistics
import subprocess
import sys
from pathlib import Path
from time import perf_counter_ns

import slop_guard
from slop_guard import analyze_text

here = Path(__file__).resolve().parent
mode, corpus = sys.argv[1:]
if mode not in ("upstream", "sleuth", "viewer"):
    raise ValueError(mode)
if Path(slop_guard.__file__).resolve() != Path.cwd() / "src/slop_guard/__init__.py":
    raise RuntimeError("Unexpected checkout")
if subprocess.check_output(
    ["git", "status", "--porcelain", "--", "src", "pyproject.toml", "uv.lock"]
):
    raise RuntimeError("Uncommitted analyzer")
pages = json.loads(Path(corpus).read_text())
indices = random.Random(27).sample(range(9001), 64)
sample = [pages[i] for i in indices]
del pages
gold = json.loads((here / "gold.json").read_text())
audiences = ("casual", "professional-email", "leadership-update")
profiles = ["default"]
pipelines = {"default": None}
if mode != "upstream":
    from slop_guard.annotations import annotate
    from slop_guard.rules.presets import load_preset

    profiles.extend(["writing_quality", "all", *audiences])
    pipelines.update({name: load_preset(name) for name in profiles[1:]})


def evaluate(text: str, name: str) -> dict:
    """Return comparable legacy results for the shared default and configured rules."""
    return analyze_text(text, pipeline=pipelines[name])


def paired(name: str, item: dict) -> dict:
    """Count a target hit only for a literal match overlapping the gold range."""
    clean = evaluate(item["clean"], name)
    text, target = item["edited"], item["target"]
    assert text.count(target) == 1 and target not in item["clean"]
    start = text.index(target)
    end = start + len(target)
    edited = evaluate(text, name)
    hits = []
    for row in edited["violations"]:
        a, b = row["start"], row["end"]
        if a < end and b > start and text[a:b].casefold() == row["match"].casefold():
            hits.append([row["rule"], a, b])
    return dict(
        clean=[v["rule"] for v in clean["violations"]],
        hits=hits,
        scores=[r["score"] for r in (clean, edited)],
        density=[r["density"] for r in (clean, edited)],
        edited_rules=[v["rule"] for v in edited["violations"]],
    )


def summary(rows: list[dict]) -> dict:
    """Summarize clean alerts, target overlap and direction of paired change."""
    return dict(
        n=len(rows),
        clean_flags=sum(bool(r["clean"]) for r in rows),
        hits=sum(bool(r["hits"]) for r in rows),
        ties=sum(a == b for a, b in (r["scores"] for r in rows)),
        lower=sum(a > b for a, b in (r["scores"] for r in rows)),
        higher_density=sum(a < b for a, b in (r["density"] for r in rows)),
        mean_delta=round(
            statistics.mean(b - a for a, b in (r["scores"] for r in rows)), 2
        ),
    )


def markup(name: str) -> dict:
    """Check exact offsets after protected examples and repeated visible phrases."""
    target = "In order to"
    sentence = target + " check the tide, we walked back to the pier before lunch."
    cases = []
    for newline in ("\n", "\r\n"):
        for wrapper in (
            "`{}`",
            "```md\n{}\n```",
            "~~~\n{}\n~~~",
            "<code>{}</code>",
            "<pre>{}</pre>",
        ):
            prefix = (
                "👩🏽‍💻 cafe\u0301\n\n" + wrapper.format(target) + "\n\n"
            ).replace("\n", newline)
            text = prefix + sentence + newline * 2 + "**" + sentence + "**"
            report = annotate(text, preset=name)
            expected = [
                (i, i + len(target)) for i in (len(prefix), text.rindex(target))
            ]
            actual = [
                (r["start"], r["end"])
                for r in report["findings"]
                if r["rule"] == "verbose_phrase"
            ]
            a = text.index(target)
            b = a + len(target)
            cases.append(
                dict(
                    exact=[pair for pair in actual if pair[0] is not None] == expected,
                    unlocated=actual.count((None, None)),
                    excluded=any(
                        x["start"] <= a and x["end"] >= b for x in report["exclusions"]
                    ),
                    protected_hits=sum(
                        f["start"] is not None and f["start"] < b and f["end"] > a
                        for f in report["findings"]
                    ),
                    revision=report["text_sha256"]
                    == hashlib.sha256(text.encode()).hexdigest(),
                    unchanged=report["score"] == evaluate(text, name)["score"],
                )
            )
    return {k: sum(row[k] for row in cases) for k in cases[0]}


def boundaries(name: str) -> list:
    """Measure review and severity transitions with one stock verb in prose."""
    results = []
    for count in [9, 10, 19, 20, 49, 50, 100]:
        text = (
            "We utilize "
            + " ".join(f"item{i}" for i in range(count - 2))
            + " `utilize`"
        )
        r = annotate(text, preset=name)
        (p,) = r["paragraphs"]
        results.append(
            [
                count,
                r["word_count"],
                r["skipped"],
                bool(r["review_requirements"]),
                p["penalty"],
                p["density"],
                r["score"],
            ]
        )
    return results


def timing(fn) -> dict:
    """Time the same 60 warmed pages and separately measure traced allocations."""
    import tracemalloc

    for text in sample[:4]:
        fn(text)
    timings = []
    for text in sample[4:]:
        start = perf_counter_ns()
        value = fn(text)
        timings.append((perf_counter_ns() - start) / 1e6)
        del value
    tracemalloc.start()
    for text in sample[4:]:
        fn(text)
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    return dict(
        median_ms=round(statistics.median(timings), 3),
        p90_ms=round(statistics.quantiles(timings, n=10, method="inclusive")[8], 3),
        peak_python_bytes=peak,
    )


out = dict(
    revision=subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
    python=platform.python_version(),
    os=platform.platform(),
    timings={},
)
if mode == "viewer":
    from slop_sleuth_reader.marked import render

    out["timings"]["all_annotations"] = timing(
        lambda text: annotate(text, preset="all")
    )
    out["timings"]["marked_proof"] = timing(render)
else:
    out["pairs"] = {}
    out["summary"] = {}
    out["news"] = {}
    out["timings"]["default"] = timing(analyze_text)
    for name in profiles:
        pairs = [paired(name, item) for item in gold]
        out["pairs"][name] = pairs
        out["summary"][name] = {
            label: summary(
                [r for r, g in zip(pairs, gold, strict=True) if g["ambiguous"] == flag]
            )
            for flag, label in [(False, "clear"), (True, "ambiguous")]
        }
        before = [evaluate(text, name) for text in sample]
        after = [
            evaluate(
                "In order to check the date, we read the paper again.\n\n" + text, name
            )
            for text in sample
        ]
        out["news"][name] = dict(
            lower=sum(
                x["score"] > y["score"] for x, y in zip(before, after, strict=True)
            ),
            hits=sum(
                any(
                    v["start"] == 0 and v["end"] == 11 and v["rule"] == "verbose_phrase"
                    for v in row["violations"]
                )
                for row in after
            ),
            baseline_sha256=hashlib.sha256(
                json.dumps(
                    [
                        [
                            r["score"],
                            r["density"],
                            [
                                [v[k] for k in ("rule", "start", "end", "penalty")]
                                for v in r["violations"]
                            ],
                        ]
                        for r in before
                    ]
                ).encode()
            ).hexdigest(),
        )
    if mode == "sleuth":
        out["timings"]["all"] = timing(lambda text: evaluate(text, "all"))
        out["timings"]["email"] = timing(
            lambda text: evaluate(text, "professional-email")
        )
        out["markup"] = {
            name: markup(name) for name in ("writing_quality", "all", *audiences)
        }
        phrase = "We carried the red crate upstairs"
        out["repeat"] = {
            name: [
                sum(
                    f["rule"] == "phrase_reuse"
                    for f in annotate((phrase + ". ") * k, preset=name)["findings"]
                )
                for k in (2, 3)
            ]
            for name in audiences
        }
        out["boundaries"] = {name: boundaries(name) for name in audiences}
        out["summary"]["intended"] = {}
        for flag, label in [(False, "clear"), (True, "ambiguous")]:
            out["summary"]["intended"][label] = summary(
                [
                    out["pairs"][g["audience"]][i]
                    for i, g in enumerate(gold)
                    if g["ambiguous"] == flag
                ]
            )
out["process_peak_native_units"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
print(json.dumps(out, indent=2))
