"""Exercise the installed Marked command without opening an editor."""

import os
import subprocess
from pathlib import Path


def test_marked_previews_only_opted_in_stdin_without_running_markdown(
    tmp_path: Path,
) -> None:
    """The proof sheet cannot inject HTML or overwrite the editor's file."""
    path = tmp_path / "draft.sleuth.md"
    path.write_bytes(b"Different revision on disk")
    draft = b'In order to check the notes, we called the team again today.\r\n<img onerror="attack()">'

    def preview(file: Path) -> bytes:
        return subprocess.check_output(
            ["slop-sleuth-marked"],
            input=draft,
            env={**os.environ, "MARKED_PHASE": "PROCESS", "MARKED_PATH": str(file)},
        )

    html = preview(path)
    assert b"<mark " in html and b"In order to" in html
    assert b"<img" not in html and b"&lt;img" in html
    assert b"Different revision" not in html
    assert path.read_bytes() == b"Different revision on disk"
    assert preview(tmp_path / "ordinary.md").strip() == b"NOCUSTOM"
