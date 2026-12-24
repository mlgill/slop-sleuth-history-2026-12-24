# Slop Sleuth

![A tiny detective inspecting a paragraph](docs/assets/sleuth.svg)

[![CI](https://github.com/mlgill/slop-sleuth/actions/workflows/ci.yml/badge.svg)](https://github.com/mlgill/slop-sleuth/actions/workflows/ci.yml)
[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![CLI and MCP](https://img.shields.io/badge/interfaces-CLI%20%7C%20MCP%20%7C%20Hook-0A66C2)](#mcp-tools-and-audience-profiles)
[![Hosts](https://img.shields.io/badge/hosts-Claude%20Code%20%7C%20Codex-6E56CF)](#add-to-your-agent)
[![Upstream Docs](https://img.shields.io/badge/upstream%20docs-GitHub%20Pages-0f706f?logo=githubpages&logoColor=white)](https://eric-tramel.github.io/slop-guard/docs/)
[![License: MIT](https://img.shields.io/badge/license-MIT-lightgrey)](./LICENSE)

Slop Sleuth checks English prose locally. It points to phrases worth a second look, explains the rule behind each finding and scores the whole document. A high score means the rules found fewer problems. It tells you nothing about who wrote the text.

Slop Sleuth is an independent project based on Eric W. Tramel’s slop-guard. See the [credits](#credits) for the project’s origins and contributors.

## Quick start

Use Python 3.11+ and [uv](https://docs.astral.sh/uv/). Install from Git. Slop Sleuth has no PyPI release.

**Already using Slop Guard?** Both tools install the same four legacy commands.
Follow the [side-by-side migration](docs/get-started.md#move-from-slop-guard)
to keep your working MCP launchers. For a fresh installation, run

```bash
uv tool install --from git+https://github.com/mlgill/slop-sleuth@main slop-sleuth
slop-sleuth README.md
sg --preset leadership-update -v status.md
sg -t 60 docs/*.md
```

For repeatable setups, replace `@main` with `@<full-commit-sha>`. You can also run a single command without installing persistently via `uvx --from git+https://github.com/mlgill/slop-sleuth@main sg README.md`.

## Local annotations and preview

```sh
slop-sleuth --annotations --preset professional-email draft.md
```

[Annotation JSON](docs/annotations.md) omits the draft, its path and excerpts. The revision hash covers the original bytes, including line endings. Keep reports private. Legacy `sg -j` output can include source text and paths. Existing `slop_guard` imports, `sg`, `sg-fit`, `sg-hook` and the `slop-guard` MCP command still work.

Install the [optional local reader](docs/reader.md) in a fresh environment. Keep an older two-package installation separate. Both versions supply the same Marked command.

```sh
uv venv --python 3.13 .reader
uv pip install --python .reader/bin/python 'slop-sleuth[viz] @ git+https://github.com/mlgill/slop-sleuth@main'
.reader/bin/slop-sleuth --viz --watch draft.md
```

The reader groups related findings by paragraph and shows the source beside them. Watch mode follows external changes. Add `--edit` for explicit saves. See [Marked and local model options](docs/integrations.md). CLI and MCP checks use neither the browser nor a model.

## Add to your agent

Register the local stdio MCP server with Claude Code or Codex. Append `--preset writing_quality`, `--preset all`, `--preset casual`, or `-c /path/to/config.jsonl` if you want a non-default startup rule set.

Claude Code (CLI or `.mcp.json`):

```bash
claude mcp add slop-guard -- uvx --from git+https://github.com/mlgill/slop-sleuth@main slop-guard
```

```json
{
  "mcpServers": {
    "slop-guard": {
      "command": "uvx",
      "args": ["--from", "git+https://github.com/mlgill/slop-sleuth@main", "slop-guard"]
    }
  }
}
```

Codex (CLI or `~/.codex/config.toml`):

```bash
codex mcp add slop-guard -- uvx --from git+https://github.com/mlgill/slop-sleuth@main slop-guard
```

```toml
[mcp_servers.slop-guard]
command = "uvx"
args = ["--from", "git+https://github.com/mlgill/slop-sleuth@main", "slop-guard"]
```

To launch an installed binary directly without `uvx` on every startup, run `uv tool dir --bin` and point the client `command` at the absolute `slop-guard` path (avoid `~` in desktop client configs). For plugin launchers whose working directory differs from the caller workspace, pass `--require-absolute-paths`. See [docs/agents.md](./docs/agents.md) for dual-preset configurations.

## How the pipeline works

```mermaid
flowchart TD
    A["Input text, stdin, or file path"] --> B["Select preset or custom JSONL config"]
    B --> C{"prose_only header set?"}
    C -->|"Yes (audience profiles)"| D["Strip Markdown and HTML code blocks"]
    C -->|"No (default / writing_quality / all)"| E["Tokenize full document"]
    D --> F["Run lexical + structural + passage analyzers"]
    E --> F
    F --> G["Apply concentration multiplier and exp(-lambda * density) decay"]
    G --> H{"Audience profile and >= 50 prose words?"}
    H -->|"Yes"| I["Attach pending semantic review_requirements"]
    H -->|"No"| J["Return score, band, violations + advice"]
    I --> J
    J --> K["CLI exit gate (sg) / MCP tool payload (slop-guard) / Stop hook (sg-hook)"]
```

Texts under 10 words return `100` (`clean`). Longer passages score via `score = 100 * exp(-lambda * density)`, where `density` is the weighted penalty sum per 1,000 words. Repeated tics in concentration-weighted categories (contrast pairs, setup-resolution, pithy fragments) incur a higher penalty than isolated hits.

## MCP tools and audience profiles

The MCP server exposes two read-only tools over stdio, both accepting an optional per-call `profile` argument that overrides the startup preset for that call only:

| Tool | Signature | Behavior |
| :--- | :--- | :--- |
| `check_slop` | `(text, profile=None)` | Analyzes an inline string and returns structured results with matches and source context. |
| `check_slop_file` | `(file_path, profile=None)` | Reads UTF-8 text from disk and runs the same analysis. File errors can include paths. Enforces absolute paths when `--require-absolute-paths` is active. |

Keep MCP responses private. For reports without excerpts, use `--annotations`.

Available presets (`--preset` in CLI/MCP/hook or `profile` per MCP call):

| Preset | Scope | Notes |
| :--- | :--- | :--- |
| `default` | Original 24 AI-slop rules | Lexical clichés, assistant tone, weasel words, Markdown overuse, rhythm, phrase reuse. |
| `writing_quality` | Opinionated prose style rules | Flags style-only issues with explicit `category` tagging. |
| `all` | `default` + `writing_quality` | Combined rule set with per-category counts. |
| `casual` | Brief, warm personal drafts | `-1` pattern penalty; strips code blocks; emits semantic `review_requirements` at 50+ prose words. |
| `professional-email` | Direct external or team emails | `-2` pattern penalty; checks clear request/next steps; emits semantic `review_requirements` at 50+ prose words. |
| `leadership-update` | Concise status and decision updates | `-2` pattern penalty; tighter repeated-phrase threshold (2 hits of 6–8 words); checks outcome framing and evidence. |

A clean numeric score under an audience profile means no configured pattern triggered; any returned `review_requirements` remain pending semantic review for the writing agent. See [docs/writing-profiles.md](./docs/writing-profiles.md) for rule details and the optional non-blocking `sg-hook` Stop-event adapter.

## CLI reference (`sg`)

```text
sg [OPTIONS] INPUT [INPUT ...]
```

Each `INPUT` can be a file path, `-` for stdin, or a quoted inline string. Mixed batch runs evaluate valid inputs while propagating file/read errors through the exit code.

| Flag | Purpose |
| :--- | :--- |
| `--preset NAME` | Load one of the six packaged presets (`default`, `writing_quality`, `all`, `casual`, `professional-email`, `leadership-update`). Mutually exclusive with `--config`. |
| `-c`, `--config JSONL` | Load a custom JSONL rule configuration file. |
| `-t`, `--threshold SCORE` | Minimum passing score (0–100). Exits `1` when any input falls below `SCORE`. |
| `-v`, `--verbose` | Print individual violations with character offsets and advice. |
| `-j`, `--json` | Emit JSON including `source` (raw inline/stdin string or file path). |
| `-q`, `--quiet` | Print only inputs that fail `--threshold`. |
| `-s`, `--score-only` | Print numeric scores only. |
| `--counts` | Append per-rule hit counts to the summary line. |

Exit codes: `0` when all inputs pass (or no threshold is set), `1` when any input scores below `--threshold`, and `2` on input/config errors.

<details>
<summary><strong>CLI examples and output schema</strong></summary>

```bash
# Summary line per file
sg draft.md
# => draft.md: 72/100 [light] (1843 words) *

# Inline text and stdin
sg "This is some test text"
echo "Latency dropped from 180 ms to 95 ms." | sg -

# JSON scripting and CI gate
sg -j report.md | jq '.score'
sg -q -t 60 docs/*.md

# Custom JSONL rules
sg -c /path/to/config.jsonl draft.md
```

CLI `--json` output and MCP tool responses share this schema (MCP omits `source`, and `violations[].type` is always `"Violation"`):

```text
source               CLI JSON only; raw inline/stdin text or full file path
score                0-100 integer
band                 "clean" | "light" | "moderate" | "heavy" | "saturated"
word_count           integer
violations           array of {type, rule, match, context, penalty, start, end}
counts               per-category violation counts
total_penalty        sum of all penalty values
weighted_sum         after concentration multiplier
density              weighted_sum per 1000 words
advice               deduplicated advice strings
profile              selected preset name, or "custom" for startup --config
review_requirements  pending semantic criteria (empty for legacy presets)
```

</details>

## Scoring bands and rule coverage

| Score | Band | Typical interpretation |
| :--- | :--- | :--- |
| 80–100 | `clean` | Minimal or zero formulaic markers detected. |
| 60–79 | `light` | Minor tics; usually quick spot edits. |
| 40–59 | `moderate` | Noticeable structural or lexical repetition. |
| 20–39 | `heavy` | Dense formulaic phrasing; needs a focused rewrite. |
| 0–19 | `saturated` | Severe AI-template markers throughout. |

The default rule set checks stock hype vocabulary, boilerplate phrases, assistant tone markers, unattributed weasel phrasing, AI self-disclosure, placeholders, bullet/blockquote/horizontal-rule density, mid-sentence keyword bolding, sentence rhythm, em-dash or colon overuse, contrast and setup-resolution tells, pithy fragments, repeated 4–8 word phrases, copula chains, extreme sentence length, aphoristic closers, and uneven paragraph cadence.

## Fit custom rule configs (`sg-fit`)

Fit a custom JSONL rule configuration from positive target examples (`.jsonl` rows with `{"text": "..."}` or plain `.txt`/`.md` files) and optional negative examples:

```bash
sg-fit data.jsonl rules.fitted.jsonl
sg-fit --output rules.fitted.jsonl --negative-dataset bad.jsonl **/*.md
```

Supported flags: `--init JSONL` (seed from a custom config instead of packaged defaults), `--negative-dataset INPUT [...]` (repeatable; rows normalized to label `0`), `--no-calibration` (skip contrastive penalty calibration on large corpora), and `--output JSONL` (required for multiple training inputs).

## Development and verification

From a local checkout, run the tools directly via `uv run` (`uv run sg`, `uv run slop-guard`, `uv run sg-fit`). The tracked `.mcp.json` launches `uv run slop-guard` against the local checkout with no machine-specific paths.

After installing or upgrading the MCP server, verify `--help` lists `--preset`, reconnect your client, and call both `check_slop` and `check_slop_file` on a short sample to confirm structured output validation.

```bash
make sync          # Install project and dev dependencies with uv
make check         # Ruff format/lint, ty type check, pytest with >=80% branch coverage
make docs-check    # Build Zensical docs and lint README.md + docs/*.md at threshold 60
make verify-wheel  # Build sdist/wheel and verify slop_guard/py.typed is packaged
```

CI runs `make check` across Python 3.11, 3.12, and 3.13, `make docs-check`, and `make verify-wheel` on every pull request.

## Benchmark snapshot

On December 24, 2026, we ran Slop Sleuth and Eric W. Tramel’s slop-guard on the same 9,001 public-domain newspaper pages. The default scores matched on every page, with a median of 90. Neither project showed a consistent speed advantage. The charts show Slop Sleuth’s results.

![Distribution of Slop Sleuth default scores across 9,001 newspaper pages](benchmark/output/score_histogram.white.png)

![Default score against word count for each newspaper page](benchmark/output/score_vs_length_scatter.white.png)

We also timed each default rule on 128 of those pages. The chart highlights the four slowest rules in the longest group of pages.

![Median time per rule in milliseconds for eight groups of increasing page length](benchmark/output/rule_compute_time_curves.png)

See the [results and reproduction steps](benchmark/README.md) for the comparison, all six presets, timing limits and [recorded data](benchmark/results).

### How often do the rules catch a style edit?

The [paired editing benchmark](benchmark/edits/README.md) uses 24 clear synthetic edits and six debatable ones. Both defaults flagged wording in two clear edits. The broader `all` preset flagged five and missed nineteen. Each flagged one clean counterpart. The audience profiles caught none of the clear edits. See the examples and limits before choosing a preset.

## Repository history

See the [issue and pull request map](HISTORY.md) for the original GitHub fork. Code history and license notices remain here.

## Credits

Slop Sleuth builds on [Eric W. Tramel’s slop-guard](https://github.com/eric-tramel/slop-guard) and its contributors. It retains the rule engine, command line, Python API, MCP server and [MIT license](LICENSE). [Third-party notices](THIRD_PARTY_NOTICES.md) trace the semantic review work to Sam Havens and the report-only hook to Eric Tramel. Tramel also designed the newspaper and per-rule benchmarks. Slop Sleuth adds audience profiles and a revision-aware annotation format.

[Slop Sans by Context.dev](https://github.com/context-dot-dev/slopsans/blob/5773ac559bea48bc2d12abc88c2ef1474c092f9d/DESIGN.md) inspired the idea of keeping passage signals separate from underlined phrases. Its detector work draws on [DualDet-v3-9B](https://huggingface.co/ecogpt/dualdet-v3-9b) by [EcoGPT](https://ecogpt.com) ([attribution terms](https://github.com/context-dot-dev/slopsans/blob/main/dist/EcoGPT-LICENSE.txt)). Its [notices](https://github.com/context-dot-dev/slopsans/blob/main/dist/ThirdPartyNotices.txt) cover [MiniLM](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2) (Apache 2.0) and [ONNX Runtime](https://github.com/microsoft/onnxruntime) (MIT). The [font has its own OFL](https://github.com/context-dot-dev/slopsans/blob/main/dist/OFL.txt). Slop Sleuth ships none of that code, data, model or font material. No endorsement is implied.

### License and acknowledgements

Distributed under the [MIT License](./LICENSE). See [THIRD_PARTY_NOTICES.md](./THIRD_PARTY_NOTICES.md) for upstream PR attributions.

- [@secemp9](https://x.com/secemp9) for the original [anti-slop rubric](https://github.com/secemp9/rubrics/blob/main/special_ones/anti_slop_rubric.xml) and inspiration.
- [@myainotez](https://x.com/myainotez) for contributions and helpful discussions.
