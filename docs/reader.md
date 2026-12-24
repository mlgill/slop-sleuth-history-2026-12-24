# Slop Sleuth reader

Review a local Markdown draft in your browser. Click an underline for advice, or choose a finding to jump back to the passage. A double line means several rules overlap. Click again to cycle through them. Expand a passage to see each rule, penalty and exact jump target. The reader groups overlaps and nearby related wording within a paragraph without highlighting the gaps. Findings without a reliable location stay in the sidebar.

## Install from source

Use a fresh environment in a checkout of this repository. The base wheel includes the UI files. The `viz` extra installs orjson for encoding local responses. The CLI and MCP server load no reader code during ordinary linting. Playwright is only for development.

```sh
uv venv --python 3.13
uv pip install '.[viz]'
source .venv/bin/activate
slop-sleuth --viz --preset all examples/ferry.md
slop-sleuth --viz --watch draft.md
slop-sleuth --viz --watch --edit draft.md
```

If you used the separate slop-sleuth-viz distribution, keep that environment for rollback. Never install the two distributions together. They both own the Marked script. In a fresh environment run `uv pip check`, preview the example and point launchers at this environment’s executables. If the packages already overlap, rebuild in a clean directory. Removing one package in place can remove the other’s command.

Choose a trusted browser via BROWSER if the launcher cannot open. Keep the sandbox enabled. Reloading clears the session key. Close the tab and press Ctrl+C to end the session.

## Appearance

Choose **System**, **Light** or **Dark** in the header. System follows live OS changes and is the initial setting. The reader saves only that choice in `~/.config/slop-sleuth-viz/theme` for future launches on this machine, including from read-only previews. If saving fails the current tab keeps the change. Reload clears access to the draft and discards unsaved edits. Copy your work before reloading or closing the tab. Use a modern browser supporting CSS `light-dark()`.

## Read the results

**Overall** shows the analyzer’s rule score for the whole draft. Higher is better. Raw penalty points add the magnitudes of all findings, including document-wide checks and findings without an exact location. The raw rate divides those points by the draft word count and multiplies by 100. Lower is better for both. The score uses the analyzer’s own weighting. The reader omits rates below 20 words because they vary too much in short passages.

Expand a group and choose its word count and penalty summary to jump to the source. Only body paragraphs get numbers. The reader recognizes common top-level Markdown headings (including underlined titles), lists, quotes and pipe tables. Nested or ambiguous markup can group differently from a Markdown renderer. Each block counts penalties that start there. Expand a related group and choose **Show together** to see just the matching words, or choose one finding for its exact range. Blocks without matches appear at the end of the list. These display groups leave the analyzer’s original ranges and score intact.

The score dot follows the analyzer’s bands (green for clean, amber for light or moderate, red for heavy or saturated). Raw points use green for zero and amber for any penalty. The rate uses green for zero, amber below 10 and red from 10 points per 100 words. Gray indicates an unavailable value. Each dot has a text description.

Expand **Profile** for the saved style guidance and full rubric when available. Audience presets use the same guidance for every draft, even below the threshold for requesting human review. These prompts do not affect the score. The header shows the file name and whether the reader is watching, showing a snapshot or editing.

The reader checks the exact UTF-8 revision and slices by Unicode code point. Markdown, code and embedded HTML remain literal text. Backtick spans and paired HTML code and pre tags have exclusion ranges. Tilde fences can receive marks. See [optional integrations](integrations.md) for Marked and the separate local model signal.

## Keep edits local

- The reader binds to a random IPv4 loopback port. The browser opens a temporary owner-only HTML file so other accounts cannot see the key in process arguments. On Linux the file lives in a private, temporary directory directly under your home directory so browsers with an isolated /tmp can open it. The server removes this file on the first authenticated read or normal shutdown. The launch link carries a private key in its fragment. The page removes it from the address bar and keeps it in memory. Use a trusted browser and keep that link private. The app loads no external assets, sends no telemetry and writes no drafts to browser storage.
- Use macOS or Linux and a UTF-8 file you own, up to 1 MiB. Use a physical path without symbolic links or hard links. On macOS, use `/private/tmp` instead of the `/tmp` symlink. The companion needs POSIX file descriptors and locks. Windows users can run the core CLI independently.
- Watch checks the selected file once per second. It follows ordinary atomic editor replacements within the same directory. It never accepts paths from the page.
- Only `--edit` exposes Save. Use a directory you own without group or public write access. Files with mixed line endings stay read-only. Save preserves uniform LF, CRLF or CR, stages a replacement beside the original and retains basic permission bits. The Mac version copies ACLs and extended attributes using fcopyfile. Files with Mac flags, including Finder locks, stay read-only. Linux saves require matching SELinux labels. Other Linux extended attributes or POSIX ACLs keep the file read-only. Read-only previews need no attribute checks. Save stops if the staged file has different ownership, group or mode. Atomic replacement changes inode identity and may change creation time. The first line break in a single-line file uses LF.
- Save checks the disk revision again before atomic replacement. Concurrent companion saves take a directory lock. An unrelated editor can still write between the last check and replacement. Finish external edits before saving here. On conflict, copy your unsaved text before choosing Cancel. Reopen the merged draft in your editor.

## Verify

```sh
uv sync --locked --extra viz --group viewer-test
uv run --no-sync playwright install chromium --only-shell
uv run --no-sync pytest viewer_tests
```

## Credits and upstream

The deterministic rules and annotation contract come from Slop Sleuth, based on [Eric Tramel’s Slop Guard](https://github.com/eric-tramel/slop-guard) under MIT. [Slop Sans by Context](https://github.com/context-dot-dev/slopsans) inspired the separate underlines and passage signal. This companion ships its own browser interface and no third-party model weights or fonts. No endorsement is implied.

[EcoGPT](https://ecogpt.com) supplied [DualDet-v3-9B](https://huggingface.co/ecogpt/dualdet-v3-9b), the teacher behind the Slop Sans passage scorer. See [credits, model limits and license links](integrations.md#local-passage-experiment).
