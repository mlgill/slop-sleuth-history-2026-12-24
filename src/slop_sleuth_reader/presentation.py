"""Reader-only source blocks and saved summaries for the bundled profiles."""

import re
from collections.abc import Iterator
from typing import Any

from slop_guard.document import word_count
from slop_guard.rules.passage.substantial_prose_style import SubstantialProseStyleRule
from slop_guard.rules.presets import load_preset

_SHARED = {
    "plain_language": "Use familiar words and keep useful technical terms.",
    "direct_and_connected": "Lead with the point and connect it to the evidence.",
    "facts_and_uncertainty": "Check facts, numbers and links. Say what remains uncertain.",
    "natural_structure": "Let the ideas guide the structure and rhythm.",
    "revision": "Read each suggestion in context and preserve the intended meaning.",
}
_AUDIENCE = {
    "professional-email": "Make the request or next step clear early. Keep the tone warm and professional.",
    "casual": "Write briefly in your own voice. Use contractions when they sound natural.",
    "leadership-update": "Start with outcomes and status by topic. Explain the impact and any decision needed.",
}


def guidance(preset: str) -> dict[str, list[str]] | None:
    """Pair a saved summary with its actual packaged rubric, even for short drafts."""
    if preset in _AUDIENCE:
        for rule in load_preset(preset).rules:
            if isinstance(rule, SubstantialProseStyleRule):
                criteria = rule.config.semantic_criteria
                if [c["key"] for c in criteria] == [*_SHARED, "audience"]:
                    return {
                        "summary": [_AUDIENCE[preset], *_SHARED.values()],
                        "rubric": [c["instruction"] for c in criteria],
                    }
    return None


def _ranges(
    text: str, paragraphs: list[dict[str, Any]]
) -> Iterator[tuple[str, int, int]]:
    """Split analyzer spans at common top-level Markdown boundaries."""
    # Paired backtick fences are normally absent from the analyzer spans.
    # Tilde fences can still contain findings and cross blank lines.
    fence = ""
    for paragraph in paragraphs:
        start, end = paragraph["start"], paragraph["end"]
        lines = list(re.compile(r"[^\r\n]+").finditer(text, start, end))
        kind = "Paragraph"
        first = start
        for i, line in enumerate(lines):
            value = line[0]
            if fence:
                new = "Code"
                if value.strip().startswith(fence) and not value.strip().strip(
                    fence[0]
                ):
                    fence = ""
            elif opening := re.match(r"^ {0,3}(~{3,}|`{3,})", value):
                fence = opening[1]
                new = "Code"
            elif re.match(r"^\ufeff? {0,3}#{1,6}(?:[ \t]|$)", value):
                new = "Heading"
            elif re.match(r"^ {0,3}(?:[-+*]|1[.)])[ \t]+", value) or (
                (not i or kind != "Paragraph")
                and re.match(r"^ {0,3}\d{1,9}[.)][ \t]+", value)
            ):
                new = "List"
            elif re.match(r"^ {0,3}>", value):
                new = "Quote"
            elif "|" in value and (
                kind == "Table"
                or i + 1 < len(lines)
                and "|" in lines[i + 1][0]
                and re.fullmatch(
                    r"\|?\s*:?-+:?\s*(?:\|\s*:?-+:?\s*)*\|?", lines[i + 1][0].strip()
                )
            ):
                new = "Table"
            elif (
                i
                and kind == "Paragraph"
                and re.fullmatch(r" {0,3}(?:=+|-+)[ \t]*", value)
            ):
                kind = "Heading"
                continue
            elif re.fullmatch(r" {0,3}(?:-{3,}|\*{3,}|_{3,})[ \t]*", value):
                new = "Divider"
            elif kind == "List" and value.startswith((" ", "\t")):
                new = "List"
            else:
                new = "Paragraph"
            if i and (kind != new or new == "Heading"):
                yield kind, first, lines[i - 1].end()
                first = line.start()
            kind = new
        yield kind, first, end


def blocks(text: str, report: dict[str, Any]) -> list[dict[str, Any]]:
    """Keep analyzer ranges intact and attribute each local penalty by start."""
    masked = list(text)
    for exclusion in report["exclusions"]:
        left, right = exclusion["start"], exclusion["end"]
        masked[left:right] = " " * (right - left)
    prose = "".join(masked)
    hits = sorted(
        (item["start"], abs(item["penalty"]))
        for item in report["findings"]
        if item["start"] is not None
    )
    result = []
    index = 0
    for kind, start, end in _ranges(text, report["paragraphs"]):
        words = word_count(prose[start:end])
        penalty = 0
        while index < len(hits) and hits[index][0] < end:
            if hits[index][0] >= start:
                penalty += hits[index][1]
            index += 1
        result.append(
            dict(
                kind=kind,
                start=start,
                end=end,
                word_count=words,
                penalty=penalty,
                density=round(100 * penalty / words, 2) if words >= 20 else None,
            )
        )
    return result
