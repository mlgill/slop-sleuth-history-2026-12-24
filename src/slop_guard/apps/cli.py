"""CLI entry point for the ``sg`` prose linter.

Usage examples::

    # Lint files by name
    sg README.md docs/*.md

    # Lint inline text
    sg "This is some test text"

    # Lint from stdin
    cat essay.txt | sg -

    # Machine-readable JSON output
    sg -j report.md

    # Verbose: show individual violations
    sg -v draft.md

    # Score only
    sg -s draft.md

    # Use a custom JSONL rule config
    sg -c config.jsonl draft.md

    # Set exit code threshold (default: 0 = always exit 0 unless error)
    sg -t 60 draft.md   # exit 1 if any file scores below 60

    # Quiet mode: only print filenames that fail the threshold
    sg -q -t 60 docs/*.md
"""

import argparse
import json
import sys
from dataclasses import dataclass
from importlib import import_module
from pathlib import Path
from typing import Literal, TextIO, TypeAlias

from slop_guard.config import DEFAULT_HYPERPARAMETERS, Hyperparameters
from slop_guard.engine import analyze_text
from slop_guard.models import AnalysisPayload, SourceAnalysisPayload
from slop_guard.rules.pipeline import Pipeline
from slop_guard.rules.presets import PRESET_CHOICES, load_preset
from slop_guard.version import PACKAGE_VERSION

# ---------------------------------------------------------------------------
# Exit codes
# ---------------------------------------------------------------------------

EXIT_OK = 0
EXIT_THRESHOLD_FAILURE = 1
EXIT_ERROR = 2

# ---------------------------------------------------------------------------
# Band decorations for terminal output
# ---------------------------------------------------------------------------

_BAND_SYMBOLS: dict[str, str] = {
    "clean": ".",
    "light": "*",
    "moderate": "!",
    "heavy": "!!",
    "saturated": "!!!",
}

InputValue: TypeAlias = str | Path
ConfigLoadError: TypeAlias = OSError | UnicodeDecodeError


@dataclass(frozen=True)
class InputTarget:
    """Typed representation of a CLI input target."""

    kind: Literal["file", "stdin", "text"]
    value: InputValue
    display_label: str


class InputResolutionError(ValueError):
    """Raised when a CLI positional input cannot be resolved."""


def _format_score_line(
    label: str,
    result: AnalysisPayload | SourceAnalysisPayload,
    *,
    show_counts: bool = False,
) -> str:
    """Build a one-line summary for a single analyzed input."""
    score = result["score"]
    band = result["band"]
    wc = result["word_count"]
    sym = _BAND_SYMBOLS.get(band, "?")
    line = f"{label}: {score}/100 [{band}] ({wc} words) {sym}"
    if show_counts:
        active = {k: v for k, v in result["counts"].items() if v}
        if active:
            parts = " ".join(f"{k}={v}" for k, v in active.items())
            line += f"  ({parts})"
    return line


def _print_violations(
    result: AnalysisPayload | SourceAnalysisPayload,
    file: TextIO = sys.stdout,
) -> None:
    """Print individual violations grouped under the result."""
    for v in result["violations"]:
        rule = v["rule"]
        match = v["match"]
        penalty = v["penalty"]
        ctx = v["context"]
        print(f"  {rule}: {match} ({penalty})  {ctx}", file=file)


def _print_advice(
    result: AnalysisPayload | SourceAnalysisPayload,
    file: TextIO = sys.stdout,
) -> None:
    """Print deduped advice list."""
    for item in result["advice"]:
        print(f"  - {item}", file=file)


# ---------------------------------------------------------------------------
# Core analysis dispatch
# ---------------------------------------------------------------------------


def _analyze_text(
    text: str,
    source: str,
    hyperparameters: Hyperparameters,
    pipeline: Pipeline,
) -> SourceAnalysisPayload:
    """Run analysis and attach the source label."""
    result = analyze_text(text, hyperparameters=hyperparameters, pipeline=pipeline)
    payload = SourceAnalysisPayload(
        score=result["score"],
        band=result["band"],
        word_count=result["word_count"],
        violations=result["violations"],
        counts=result["counts"],
        total_penalty=result["total_penalty"],
        weighted_sum=result["weighted_sum"],
        density=result["density"],
        advice=result["advice"],
        review_requirements=result["review_requirements"],
        source=source,
    )
    if "category_counts" in result:
        payload["category_counts"] = result["category_counts"]
    return payload


def _analyze_file(
    path: Path,
    hyperparameters: Hyperparameters,
    pipeline: Pipeline,
) -> SourceAnalysisPayload:
    """Read a file and analyze its contents."""
    text = path.read_text(encoding="utf-8")
    return _analyze_text(text, str(path), hyperparameters, pipeline)


# ---------------------------------------------------------------------------
# Argument parsing
# ---------------------------------------------------------------------------


def _build_parser() -> argparse.ArgumentParser:
    """Construct the CLI argument parser."""
    p = argparse.ArgumentParser(
        prog="slop-sleuth" if Path(sys.argv[0]).stem == "slop-sleuth" else "sg",
        description="Prose linter for AI slop patterns.",
        epilog="Pass file paths, '-' for stdin, or quoted inline text.",
    )
    p.add_argument(
        "--version",
        action="version",
        version=PACKAGE_VERSION,
        help="Show package version and exit.",
    )
    p.add_argument(
        "inputs",
        nargs="+",
        metavar="INPUT",
        help="Inputs to lint: files, '-' for stdin, or quoted inline text.",
    )
    p.add_argument(
        "-j",
        "--json",
        action="store_true",
        default=False,
        help="Output results as JSON.",
    )
    p.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        default=False,
        help="Show individual violations and advice.",
    )
    p.add_argument(
        "-q",
        "--quiet",
        action="store_true",
        default=False,
        help="Only print sources that fail the threshold.",
    )
    p.add_argument(
        "-t",
        "--threshold",
        type=int,
        default=0,
        metavar="SCORE",
        help="Minimum passing score (0-100). Exit 1 if any input scores below this.",
    )
    p.add_argument(
        "-c",
        "--config",
        default=None,
        metavar="JSONL",
        help="Path to JSONL rule configuration. Defaults to packaged settings.",
    )
    p.add_argument(
        "--preset",
        default=None,
        choices=PRESET_CHOICES,
        help=(
            "Load a packaged rule preset by name: 'default' (ai_slop), "
            "'writing_quality', 'all', 'casual', 'professional-email', or "
            "'leadership-update'. Mutually exclusive with --config."
        ),
    )
    p.add_argument(
        "-s",
        "--score-only",
        action="store_true",
        default=False,
        help="Print score only.",
    )
    p.add_argument(
        "--counts",
        action="store_true",
        default=False,
        help="Show per-rule hit counts in the summary line.",
    )
    mode = p.add_mutually_exclusive_group()
    mode.add_argument(
        "--annotations",
        action="store_true",
        help="Print source-free annotation JSON for one UTF-8 file.",
    )
    mode.add_argument(
        "--viz",
        action="store_true",
        help="Preview one file with the optional [viz] reader.",
    )
    p.add_argument(
        "--watch", action="store_true", help="Refresh the preview on external edits."
    )
    p.add_argument(
        "--edit", action="store_true", help="Enable explicit saves in the preview."
    )
    p.add_argument(
        "--model", type=Path, help="Use local passage weights in the preview only."
    )
    return p


def _preview(args: argparse.Namespace) -> int:
    """Run the opt-in single-file modes without changing legacy input handling.

    Args:
        args: Parsed CLI options.

    Returns:
        Zero on success, or the normal threshold or input failure code.
    """
    if (
        len(args.inputs) != 1
        or args.inputs[0] == "-"
        or args.config is not None
        or args.json
        or args.quiet
        or args.verbose
        or args.score_only
        or args.counts
        or (args.viz and args.threshold)
    ):
        print(
            "Use one file and an optional --preset. Lint flags are separate (--annotations accepts -t).",
            file=sys.stderr,
        )
        return EXIT_ERROR
    path = Path(args.inputs[0])
    preset = args.preset if args.preset is not None else "default"
    try:
        if args.viz:
            try:
                viewer = import_module("slop_sleuth_reader.server")
            except ModuleNotFoundError as exc:
                if exc.name != "orjson":
                    raise
                print(
                    "Install Slop Sleuth with the [viz] extra from Git. See README.",
                    file=sys.stderr,
                )
                return EXIT_ERROR
            viewer.serve(
                path, watch=args.watch, edit=args.edit, preset=preset, model=args.model
            )
            return EXIT_OK

        from slop_guard.annotations import annotate

        if not path.is_file():
            raise ValueError("Expected a regular file.")
        report = annotate(path.read_bytes().decode("utf-8"), preset=preset)
        print(json.dumps(report, allow_nan=False))
        return EXIT_THRESHOLD_FAILURE if report["score"] < args.threshold else EXIT_OK
    except (OSError, ValueError, ImportError) as exc:
        print(
            "Preview unavailable. Check the file, encoding and [viz] installation."
            if args.viz
            else f"Annotation error: {exc}",
            file=sys.stderr,
        )
        return EXIT_ERROR


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------


def _is_inline_text_argument(value: str) -> bool:
    """Return whether a positional argument should be treated as inline text."""
    return any(ch.isspace() for ch in value)


def _path_points_to_existing_file(path: Path) -> bool:
    """Return whether ``path`` exists as a regular file.

    Args:
        path: Candidate filesystem path supplied on the CLI.

    Returns:
        ``True`` when the path can be stat'ed and resolves to a regular file.
        ``False`` when the path does not exist or the OS rejects the stat call,
        such as ``ENAMETOOLONG`` for long inline prose strings.
    """
    try:
        return path.is_file()
    except OSError:
        return False


def _resolve_inputs(args: argparse.Namespace) -> list[InputTarget]:
    """Resolve positional args into typed input targets.

    Raises:
        InputResolutionError: If any positional input is an empty string.
    """
    inputs: list[InputTarget] = []
    for index, raw in enumerate(args.inputs, start=1):
        if raw == "":
            raise InputResolutionError(
                f"input {index} is empty; pass non-empty inline text, a file path, or '-' for stdin"
            )
        if raw == "-":
            inputs.append(InputTarget(kind="stdin", value=raw, display_label="<stdin>"))
            continue
        candidate_path = Path(raw)
        if _path_points_to_existing_file(candidate_path):
            inputs.append(
                InputTarget(
                    kind="file",
                    value=candidate_path,
                    display_label=str(candidate_path),
                )
            )
            continue
        if _is_inline_text_argument(raw):
            inputs.append(
                InputTarget(kind="text", value=raw, display_label=f"<text:{index}>")
            )
            continue
        inputs.append(
            InputTarget(
                kind="file",
                value=candidate_path,
                display_label=str(candidate_path),
            )
        )
    return inputs


def _format_config_load_error(path: Path, exc: ConfigLoadError) -> str:
    """Render a stable user-facing config load error.

    Args:
        path: Config path passed to ``--config``.
        exc: Read-time error raised while resolving or opening the config.

    Returns:
        Stable ``<path>: <detail>`` text for CLI stderr output.
    """
    if isinstance(exc, FileNotFoundError):
        detail = "No such file"
    elif isinstance(exc, IsADirectoryError):
        detail = "Is a directory"
    elif isinstance(exc, UnicodeDecodeError):
        detail = "Invalid UTF-8"
    else:
        detail = exc.strerror or str(exc)
    return f"{path}: {detail}"


def _load_pipeline(config_path: str | None, preset: str | None) -> Pipeline:
    """Load the CLI rule pipeline with user-facing config path errors.

    Args:
        config_path: Optional JSONL rule configuration path from ``--config``.
        preset: Optional packaged preset name from ``--preset``.

    Returns:
        Loaded rule pipeline.

    Raises:
        TypeError: The JSONL config schema is invalid.
        ValueError: Both flags were supplied, the preset is unknown, or the
            config path or JSONL payload is invalid.
    """
    if config_path is not None and preset is not None:
        raise ValueError("--config and --preset are mutually exclusive.")

    if preset is not None:
        return load_preset(preset)

    if config_path is None:
        return Pipeline.from_jsonl()

    path = Path(config_path)
    try:
        return Pipeline.from_jsonl(str(path))
    except (OSError, UnicodeDecodeError) as exc:
        raise ValueError(_format_config_load_error(path, exc)) from exc


def _emit_result(
    display_label: str,
    result: SourceAnalysisPayload,
    args: argparse.Namespace,
) -> None:
    """Print one analyzed result immediately."""
    fails_threshold = args.threshold > 0 and result["score"] < args.threshold
    if args.quiet and not fails_threshold:
        return
    if args.score_only:
        print(result["score"], flush=True)
        return

    print(
        _format_score_line(display_label, result, show_counts=args.counts),
        flush=True,
    )
    if args.verbose:
        if result["violations"]:
            _print_violations(result)
        if result["advice"]:
            _print_advice(result)
        for requirement in result["review_requirements"]:
            print(f"  Pending semantic review: {requirement['reason']}")
            for criterion in requirement["criteria"]:
                print(f"  - {criterion['key']}: {criterion['instruction']}")


def cli_main(argv: list[str] | None = None) -> int:
    """Entry point for the ``sg`` command.

    Args:
        argv: Argument list (defaults to sys.argv[1:]).

    Returns:
        Exit code suitable for ``sys.exit``.
    """
    parser = _build_parser()
    args = parser.parse_args(argv)
    if not args.viz and (args.watch or args.edit or args.model is not None):
        parser.error("--watch, --edit and --model require --viz")
    if args.annotations or args.viz:
        return _preview(args)

    try:
        inputs = _resolve_inputs(args)
    except InputResolutionError as exc:
        print(f"sg: {exc}", file=sys.stderr)
        return EXIT_ERROR

    results: list[SourceAnalysisPayload] = []
    threshold_failed = False
    read_failed = False
    hp = DEFAULT_HYPERPARAMETERS
    try:
        pipeline = _load_pipeline(args.config, args.preset)
    except (OSError, TypeError, ValueError) as exc:
        print(f"sg: {exc}", file=sys.stderr)
        return EXIT_ERROR

    for target in inputs:
        if target.kind == "stdin":
            text = sys.stdin.read()
            result = _analyze_text(text, text, hp, pipeline)
        elif target.kind == "text":
            assert isinstance(target.value, str)
            result = _analyze_text(target.value, target.value, hp, pipeline)
        else:
            assert isinstance(target.value, Path)
            path = target.value
            if not path.is_file():
                print(f"sg: {path}: No such file", file=sys.stderr)
                read_failed = True
                continue
            try:
                result = _analyze_file(path, hp, pipeline)
            except (OSError, UnicodeDecodeError) as exc:
                print(f"sg: {path}: {exc}", file=sys.stderr)
                read_failed = True
                continue

        results.append(result)
        result["profile"] = (
            args.preset
            if args.preset is not None
            else ("custom" if args.config is not None else "default")
        )
        if args.threshold > 0 and result["score"] < args.threshold:
            threshold_failed = True

        if not args.json:
            _emit_result(target.display_label, result, args)

    if not results:
        return EXIT_ERROR

    # --- Output ---
    if args.json:
        out = results if len(results) > 1 else results[0]
        json.dump(out, sys.stdout, indent=2)
        sys.stdout.write("\n")

    # --- Exit code ---
    if read_failed:
        return EXIT_ERROR
    if threshold_failed:
        return EXIT_THRESHOLD_FAILURE

    return EXIT_OK


def main() -> None:
    """Thin wrapper that calls ``sys.exit`` with the CLI return code."""
    sys.exit(cli_main())
