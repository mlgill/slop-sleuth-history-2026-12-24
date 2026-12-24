"""Render a read-only proof sheet for Marked's custom processor."""

import os
import sys
from html import escape

from slop_guard.annotations import annotate


def render(text: str) -> str:
    """Render escaped Markdown source and the rules at each verified interval.

    Args:
        text: The exact buffer Marked sent to the processor.

    Returns:
        A self-contained HTML fragment without scripts or external resources.
    """
    report = annotate(text, preset="all")
    if (
        report["schema_version"] != "1.0"
        or report["offset_unit"] != "unicode_codepoint"
    ):
        raise ValueError("Incompatible annotation contract")
    events: dict[int, list[tuple[int, bool]]] = {}
    notes = []
    for index, finding in enumerate(report["findings"]):
        location = ""
        if finding["start"] is None:
            location = " (unlocated)"
        else:
            events.setdefault(finding["start"], []).append((index, True))
            events.setdefault(finding["end"], []).append((index, False))
        notes.append(escape(finding["rule"] + location + " — " + finding["advice"]))

    active: dict[int, str] = {}
    parts = []
    offset = 0
    events.setdefault(len(text), [])
    for position in sorted(events):
        part = escape(text[offset:position])
        if active:
            title = " · ".join(active.values())
            part = f'<mark title="{title}">{part}</mark>'
        parts.append(part)
        for index, entering in events[position]:
            if entering:
                active[index] = notes[index]
            else:
                del active[index]
        offset = position

    score = (
        "Short draft · score skipped"
        if report["skipped"]
        else f"Rule score {report['score']}/100"
    )
    items = "".join(f"<li>{note}</li>" for note in notes)
    return (
        '<section class="sleuth"><h2>Slop Sleuth</h2>'
        f"<p>{score} · {len(notes)} findings</p>"
        '<div style="white-space:pre-wrap;overflow-wrap:anywhere">'
        + "".join(parts)
        + f"</div><ol>{items}</ol></section>"
    )


def main() -> None:
    """Read standard input only and return HTML for explicitly selected drafts."""
    if os.environ.get("MARKED_PHASE") != "PROCESS" or not (
        "MARKED_PATH" in os.environ and os.environ["MARKED_PATH"].endswith(".sleuth.md")
    ):
        print("NOCUSTOM")
        return
    sys.stdout.buffer.write(
        render(sys.stdin.buffer.read().decode("utf-8")).encode("utf-8")
    )
