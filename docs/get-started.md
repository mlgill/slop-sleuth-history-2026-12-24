---
icon: lucide/rocket
---

# Get started

Slop Sleuth works as a command-line linter and as an MCP server for coding agents. The fastest way to try it is to run the CLI once with `uvx`.

## Run once

```bash
uvx --from git+https://github.com/mlgill/slop-sleuth@main sg README.md
```

That command selects `mlgill/slop-sleuth`, runs the linter, and exits without installing a long-lived tool. Install Slop Sleuth from Git. It has no PyPI release. Replace `@main` with a full commit SHA for a fixed revision.

## Install the CLI

For a fresh install, use a `uv` tool. If you have Slop Guard, skip to
[Move from Slop Guard](#move-from-slop-guard).

```bash
uv tool install --from git+https://github.com/mlgill/slop-sleuth@main slop-sleuth
sg README.md
```

You can pin a specific revision when reproducibility matters:

```bash
uv tool install --from 'git+https://github.com/mlgill/slop-sleuth@<full-commit-sha>' slop-sleuth
```

For a desktop MCP client, `uv tool dir --bin` reports the directory containing the installed executable. Configure its absolute `slop-guard` path as the command. See [Agents](agents.md) for launch arguments and connection checks.

## Move from Slop Guard

The distribution changed names. An old `uv tool upgrade slop-guard` cannot
perform the migration. A normal install alongside it would collide with four
commands. On macOS or Linux, stage the new tool separately.

```sh
root="$HOME/.local/share/slop-sleuth"
UV_TOOL_DIR="$root/tools" UV_TOOL_BIN_DIR="$root/bin" \
  uv tool install --from git+https://github.com/mlgill/slop-sleuth@main slop-sleuth
"$root/bin/slop-sleuth" --version
"$root/bin/slop-guard" --version
export PATH="$root/bin:$PATH"
```

This changes command selection in the current shell. Old absolute paths still
work. Update your MCP command to the new absolute `bin/slop-guard` path
after checking the tool. Keep the server ID and arguments. To roll back,
restore the old command and open a fresh shell. On Windows, use separate
`UV_TOOL_DIR` and `UV_TOOL_BIN_DIR` environment variables and select the
new executable directory in your shell.

## Gate prose in CI

Use a threshold when you want prose checks to fail the build:

```bash
sg -t 60 README.md docs/**/*.md
```

Add `-v` to inspect individual hits, or `-j` when you want JSON output for scripts.

## Pick a rule preset

Slop Sleuth ships three named presets. The default (`ai_slop`) targets model-generated tells. Pass `--preset writing_quality` for opinionated style checks, or `--preset all` to run both pipelines together.

Run the default `ai_slop` preset:

```bash
sg README.md
```

Run the `writing_quality` preset:

```bash
sg --preset writing_quality README.md
```

Run both presets in one pass:

```bash
sg --preset all README.md
```

When the active pipeline includes any non-default preset, each violation in the JSON output carries a `category` field set to the preset that registered the rule, and the result includes `category_counts` aggregating violations per category. The default-only `ai_slop` output omits both fields and matches the pre-preset release schema.

## Work from source

From a local checkout, `uv run` exposes the same entry points without publishing a package first:

```bash
uv run sg README.md
uv run slop-guard
uv run sg-fit --help
```

If you are working on this repository's documentation site, these project targets cover the Zensical workflow:

```bash
make docs-serve
make docs-build
make docs-check
```
