# Read a draft with annotations

Use `slop_guard.annotations.annotate` to turn a draft into a list of suggested
edits. Pass the original text, including any carriage returns. For a file,
`read_bytes` keeps the original line endings.

```python
from pathlib import Path
from slop_guard.annotations import annotate

text = Path("draft.md").read_bytes().decode("utf-8")
report = annotate(text, preset="professional-email")
for item in report["findings"]:
    if item["start"] is not None:
        print(text[item["start"]:item["end"]], item["advice"])
```

The report omits the path, source, excerpts and quoted advice. A hash can
still identify a known draft. Keep reports local. The example prints excerpts
from the original text to your terminal.

## Match the revision before drawing

Schema `1.0` adds a separate report alongside the existing CLI and MCP output.
Check `schema_version` and ignore extra fields within the same major version.
Compare `preset`, `analyzer_version` and `text_sha256` before applying a cached
report. Discard a result if the draft or selected preset changed.

`text_sha256` is the lowercase hexadecimal SHA-256 digest of the exact UTF-8
source. No Unicode or newline normalization occurs. A BOM counts as U+FEFF.
All ranges use `offset_unit: "unicode_codepoint"`. They start at zero and
exclude the end, as in Python slices. CRLF counts as two code points. A
decomposed accent counts separately. An emoji can contain several code points.

JavaScript indexes strings by UTF-16 code units. Build this table once per
revision, before converting any line endings for a textarea.

```js
const utf16 = [0];
for (const point of text) utf16.push(utf16.at(-1) + point.length);
const slice = (start, end) => text.slice(utf16[start], utf16[end]);
```

Render plain text. Keep marks within grapheme boundaries, for example by
checking both boundaries against `Intl.Segmenter` before drawing. Split
overlaps at each distinct boundary and retain all active findings per segment.

## Interpret the report

- `preset` names the packaged rule set. It defaults to `default`.
  `score` and `word_count` come from the standard engine on that exact string.
  If `skipped` is true, the draft fell below the ten-word threshold.
  Hide the score. `review_requirements` lists pending contextual checks.
- Each entry in `findings` gives a `rule`, `category`, signed `penalty`
  and general `advice`. `span_source` is `explicit` for a rule-supplied range
  or `resolved` for one literal hit with matching surrounding context.
  An `unlocated` finding has null `start` and `end`. Keep it in the list.
  Never underline an approximate match or an entire document as a fallback.
- `exclusions` contains protected `start` and `end` ranges from the engine's
  backtick code and paired HTML code/pre masks. These cover a subset of
  Markdown. Tilde fences can still receive marks. Legacy rules can count patterns in code. The reader skips those
  marks. Choose an audience profile to mask code before scoring too.
- `paragraphs` groups consecutive nonblank lines after masking. Each entry
  gives `start`, `end`, prose `word_count`, and `penalty`, the sum of the
  absolute penalties of recorded findings that start in the paragraph.
  `density` is that sum per 100 words rounded to two decimals. It is null
  below 20 words. This display cutoff limits swings in short passages.
  Rule caps, unlocated findings and concentration weights mean these totals
  cannot reconstruct the document score.
