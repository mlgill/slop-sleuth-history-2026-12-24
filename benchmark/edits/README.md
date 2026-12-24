# What changed for an editor?

The [newspaper replay](../README.md) checks compatibility. Here we ask how often an edit gets a useful warning, where it lands, how sensitive the score is to length and what a preview costs. No experiment measures authorship.

## Scope and comparison

We compared Eric W. Tramel’s [current main](https://github.com/eric-tramel/slop-guard/tree/7ef2113c52f1b4765287f90ac0741b2051d66fcb) on December 24, 2026 with Slop Sleuth at `fa0d18e15f5ecc8f4a66a978c4b8d9ee52aa63d1`. Only the defaults have directly comparable settings. The other rows describe features exclusive to this checkout.

| Area | Shared baseline | Additions under evaluation |
| --- | --- | --- |
| Rules | 24 defaults and density scoring | 14 writing rules covering words, sentence patterns, length, punctuation, emoji and headings. Category counts, separate writing_quality and combined all presets |
| Audience | Packaged pipeline and contrastive fitting | Three prose-only configurations with different penalties, repetition thresholds, phrase inventory and review instructions. Saved configurations retain masking during fitting |
| Location | Best-effort legacy offsets | Source-free revision-bound annotations, explicit or unique-context ranges, null for uncertainty, exclusions and paragraph penalties |
| Workflow | CLI, Python API and stdio tools | Per-call profile selection, absolute-path option, mixed batch failure status, report-only Stop hook, legacy aliases and Git install |
| Review | Text diagnostics | Optional watch and edit, paragraph groups, overlap selection, whole-document findings, theme preference and Marked proof sheet |

The [notices](../../THIRD_PARTY_NOTICES.md) credit earlier work on hooks and review guidance. These comparisons concern the pinned main branch. They do not claim priority over open contributions. We did not evaluate learned weights, fitting quality or the accuracy of a human or agent performing semantic review.

## Blind editing task

An independent GPT-6.3 Astra reviewer created the [30 synthetic pairs](gold.json) before scoring. It had no access to code or results. Each audience has ten pairs with a clean draft, one local change, target substring, rationale and ambiguity flag. The labels are a model’s editorial judgments. They lack independent human validation. All pairs are short enough to miss the 50-word review threshold.

A hit requires a legacy violation whose literal match equals the reported slice ignoring case and overlaps the labeled span. That is a proxy for a useful warning. An unrelated rule can overlap an unchanged word inside the label. Whole-document advice gets no credit. We inspected the five clear hits from all. They cover a stock ending, exaggerated praise, passive wording, jargon and a stock lead-in. Each appears on changed wording.

| Preset | Clear hits / 24 | Misses | Clean drafts flagged / 24 | Lower score / 24 | Mean score change | Ambiguous hits / 6 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Upstream default | 2 | 22 | 1 | 2 | −8.17 | 1 |
| Slop Sleuth default | 2 | 22 | 1 | 2 | −8.17 | 1 |
| writing_quality | 3 | 21 | 0 | 3 | −11.38 | 0 |
| all | 5 | 19 | 1 | 5 | −19.54 | 1 |
| Each audience profile | 0 | 24 | 0 | 0 | 0 | 0 |

The false positive under this rubric was the courier email in pair 16. Two rules flagged one clean draft. The broader preset still missed “reconfirm again” and “the third consecutive month in a row”. All three audience profiles also missed every clear edit when restricted to their intended audiences. The ambiguous cases stay separate. None of their clean versions triggered an alert.

Every drop in the clear set coincided with increased weighted density. The other scores tied. The small, purposive sample gives little support for generalizing the three additional catches. Many sentences use different wording from the rule lists. No thresholds were tuned on these examples.

## A positive control on public text

We drew 64 pages without replacement using CPython’s `random.Random(27).sample(range(9001), 64)` on the [same CC0 newspaper shard](../README.md#inputs-and-limits). This reuses Pierre-Carl Langlais’s data and Tramel’s choice of corpus. We compared each original to a copy prefixed with “In order to check the date, we read the paper again.” and a blank line.

Both defaults returned identical baseline digests over scores, density and ordered rule, offset and penalty tuples. Neither includes the verbose phrase rule. All five additional presets located the inserted phrase at [0, 11) on every page. Casual scored 62 copies lower. Each other additional preset scored all 64 lower. The added words also change the denominator. This is one repeated known trigger in different contexts. The original newspaper pages have no editorial labels.

## Markup and calibration

Ten constructed documents combine LF or CRLF with inline backticks, backtick fences, tilde fences, code elements or pre elements. Each begins with joined emoji and a decomposed accent. The same trigger appears once in code and twice in prose, including bold text. Each of the five additional presets returned the exact two visible ranges and excluded the code in eight cases. Tilde fences failed in both newline styles. They produced an extra mark in code. In supported cases, writing_quality and all still counted the code phrase as an unlocated penalty. The audience profiles skipped it. All 50 reports preserved the input digest and agreed with their own analyzer scores.

We also counted one “utilize” in prose and a second inside inline code. All three audience profiles skipped nine words, applied a penalty at ten, first showed paragraph density at twenty and requested contextual review at fifty. At 20 words the raw points per 100 words were 5 for casual and 10 for both professional profiles. At 100 words those rates fell to 1 and 2. The corresponding scores rose from 14 to 67 and from 2 to 45. Even a single match can dominate a short draft. The score has no probability interpretation.

With two copies of “We carried the red crate upstairs”, leadership flagged reuse and the other two profiles did not. At three copies all three flagged reuse. This probes one phrase. The [profile tests](../../tests/test_writing_profiles.py) check additional semantics. [Stdio checks](../../tests/test_mcp_stdio.py) cover per-call isolation and file access. The installed [reader suite](../../viewer_tests/) checks exact jumps, keyboard use, watch and save conflicts and Marked escaping.

## Cost on one Mac

| Operation | Median ms | p90 ms | Peak traced bytes |
| --- | ---: | ---: | ---: |
| Upstream default | 11.411 | 19.013 | 4,302,765 |
| Slop Sleuth default | 11.300 | 19.057 | 4,303,404 |
| professional-email | 14.602 | 21.756 | 4,123,391 |
| all | 23.742 | 36.412 | 4,308,293 |
| all annotations | 24.360 | 38.652 | 4,319,546 |
| Marked HTML including all annotations | 24.303 | 37.612 | 4,323,306 |

We warmed each operation on the first four sampled pages and timed the other 60 once in order with perf_counter_ns. Imports and disk reads of the newspaper are outside the interval. Analyzer calls reuse loaded pipelines. Annotations include preset loading. A separate pass with tracemalloc records peak traced Python allocations across 60 calls. This excludes the browser and most native allocations. The JSON process peak includes loading all 9,001 pages. It cannot isolate the cost of the reader. Timing order, caches and background work varied. Small differences are inconclusive.

In a separate headless Chromium run, opening a preview took a median 79.266 ms and p90 81.507 ms. We opened the 30 edited drafts once each after one warmup, using all rules. Each session had a fresh page. The timer ran from navigation of the private launch file to Playwright observing visible source. This includes loopback requests, analysis, rendering and automation latency. It excludes browser, page and server startup. All 30 rendered strings and on-disk byte sequences matched the inputs. Percentiles use inclusive interpolation.

## Reproduce

Run `sh benchmark/edits/replay.sh` from a current checkout. It prints a temporary directory, downloads the [pinned shard](../README.md#inputs-and-limits), verifies its digest and installs the locked analyzers and Chromium for the browser measurement. It leaves JSON files for each project with per-pair scores, weighted densities, clean flags and target hits in fixture order. The viewer and browser files contain timings. The [recorded summary](results.json) covers every preset. Inspect the [individual all results](pairs.json) for the 30 paired scores, clean alerts and exact hit ranges. The measured source predates a label correction for user-supplied weights. No measurement loads weights. The boundary rows give requested and observed words, skipped and pending review flags, paragraph points, rate and score.

We used an Apple M2 Max with 96 GiB RAM, macOS 27.2.1 arm64, uv 0.14.0, CPython 3.13.17, MCP 1.26.0, orjson 3.13.0, Playwright 1.63.0 and Chromium 153.0.8010.12. Extraction used Python 3.10.15, PyArrow 17.0.0 and NumPy 1.26.4. The hash seed was zero for the analyzer processes. Expect runtime variation.
