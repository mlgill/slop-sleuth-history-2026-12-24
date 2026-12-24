"""Serve a local, authenticated annotation session."""

import json
import secrets
import sys
import tempfile
import threading
import webbrowser
from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import orjson

from slop_guard.annotations import annotate
from slop_guard.config import DEFAULT_HYPERPARAMETERS
from slop_guard.scoring import band_for_score

from .document import LIMIT, Conflict, open_document
from .presentation import blocks, guidance

ASSETS = {
    "/": ("index.html", "text/html"),
    "/reader.js": ("reader.js", "text/javascript"),
    "/reader.css": ("reader.css", "text/css"),
}


class LocalServer(ThreadingHTTPServer):
    """Drop unexpected transport errors without logging drafts or paths."""

    def handle_error(self, request: Any, client_address: Any) -> None:
        """Close the failed request without emitting a traceback."""


THEMES = ("system", "light", "dark")


def read_theme(path: Path) -> str:
    """Use the OS appearance until a valid choice is saved."""
    try:
        if not path.is_file() or path.is_symlink():
            return "system"
        with path.open("rb") as stream:
            choice = stream.read(7).decode("ascii")
        if choice in THEMES:
            return choice
    except (OSError, UnicodeError):
        pass
    return "system"


def save_theme(path: Path, choice: str) -> None:
    """Atomically store only an appearance choice across random reader ports."""
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as temp:
        try:
            temp.write(choice.encode("ascii"))
            temp.close()
            Path(temp.name).replace(path)
        finally:
            Path(temp.name).unlink(missing_ok=True)


@contextmanager
def session(
    path: Path, *, watch: bool, edit: bool, preset: str, model: Path | None
) -> Iterator[str]:
    """Start a single-document session and yield its private launch URL."""
    preference = Path.home() / ".config/slop-sleuth-viz/theme"
    token = secrets.token_urlsafe(32)
    lock = threading.Lock()
    active = True

    class Handler(BaseHTTPRequestHandler):
        """Serve fixed resources and two authenticated actions."""

        def log_message(self, format: str, *args: Any) -> None:
            """Suppress access logs."""

        def reply(
            self, status: int, data: bytes = b"", mime: str = "text/plain"
        ) -> None:
            """Send a non-cacheable response with local-only asset policy."""
            self.send_response(status)
            self.send_header("Content-Type", mime + "; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Cross-Origin-Resource-Policy", "same-origin")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'none'; script-src 'self'; style-src 'self'; "
                "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
            )
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self) -> None:
            """Serve only the local UI, with no document data."""
            if self.headers.get_all("Host") != [host] or self.path not in ASSETS:
                return self.reply(404)
            name, mime = ASSETS[self.path]
            data = (Path(__file__).parent / "ui" / name).read_bytes()
            if self.path == "/":
                data = data.replace(b"THEME", read_theme(preference).encode("ascii"), 1)
            self.reply(200, data, mime)

        def do_POST(self) -> None:
            """Authenticate same-origin JSON requests before reading any file."""
            if (
                self.headers.get_all("Host") != [host]
                or self.headers.get_all("Origin") != [origin]
                or self.headers.get_all("Content-Type") != ["application/json"]
                or len(self.headers.get_all("Authorization", [])) != 1
                or not secrets.compare_digest(
                    self.headers["Authorization"].encode(), ("Bearer " + token).encode()
                )
                or self.path not in ("/read", "/save", "/theme")
                or (self.path == "/save" and not edit)
            ):
                return self.reply(403)
            try:
                size = int(self.headers["Content-Length"])
                if not 0 < size <= LIMIT * 6 + 200:
                    return self.reply(413)
                body = json.loads(self.rfile.read(size).decode())
                if self.path == "/theme":
                    if body not in THEMES:
                        return self.reply(400)
                    with lock:
                        if not active:
                            return self.reply(410)
                        if preference.is_symlink() or (
                            preference.exists()
                            and (not preference.is_file() or preference.samefile(path))
                        ):
                            return self.reply(409)
                        save_theme(preference, body)
                    return self.reply(204)
                if not isinstance(body, dict) or not isinstance(body["revision"], str):
                    return self.reply(400)
                with lock:
                    if not active:
                        return self.reply(410)
                    launch_files.close()
                    if self.path == "/save":
                        if not isinstance(body["text"], str):
                            return self.reply(400)
                        current = document.save(body["revision"], body["text"])
                    else:
                        current = document.read()
                    editable = current.can_replace and current.newline is not None
                    if (
                        self.path == "/read"
                        and body["revision"] == current.revision
                        and body.get("edit") is editable
                    ):
                        return self.reply(204)
                report = annotate(current.text, preset=preset)
                if (
                    report["schema_version"] != "1.0"
                    or report["text_sha256"] != current.revision
                ):
                    return self.reply(500)
                signal = None
                if model is not None:
                    from .signal import predict

                    signal = predict(current.text, model)
                payload = dict(
                    text=current.text,
                    report=report,
                    basename=document.name,
                    blocks=blocks(current.text, report),
                    band=band_for_score(report["score"], DEFAULT_HYPERPARAMETERS),
                    guidance=guidance(preset),
                    watch=watch,
                    edit=editable,
                    signal=signal,
                )
                self.reply(200, orjson.dumps(payload), "application/json")
            except Conflict:
                self.reply(409)
            except (OSError, ValueError, TypeError, KeyError, RecursionError):
                self.reply(400)

    with (
        open_document(path, edit) as document,
        ExitStack() as launch_files,
        LocalServer(("127.0.0.1", 0), Handler) as server,
    ):
        host = "127.0.0.1:" + str(server.server_port)
        origin = "http://" + host
        # Confined Linux browsers can have their own /tmp namespace.
        directory = launch_files.enter_context(
            tempfile.TemporaryDirectory(
                prefix="Sleuth-", dir=Path.home() if sys.platform == "linux" else None
            )
        )
        # Pass only a private file URL to the browser, never the bearer key.
        with tempfile.NamedTemporaryFile(
            dir=directory, suffix=".html", mode="w", encoding="ascii", delete=False
        ) as page:
            page.write(
                '<!doctype html><meta name="referrer" content="no-referrer">'
                f'<meta http-equiv="refresh" content="0;url={origin}/#{token}">'
            )
            link = Path(page.name).absolute().as_uri()
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield link
        finally:
            with lock:
                active = False
            server.shutdown()
            thread.join()


def serve(
    path: Path, *, watch: bool, edit: bool, preset: str, model: Path | None
) -> None:
    """Open a private tab until the operator presses Ctrl+C.

    Args:
        path: Single local UTF-8 draft.
        watch: Refresh the view when the file changes.
        edit: Permit explicit saves.
        preset: Core rule preset.
        model: Optional local weights file.
    """
    try:
        with session(path, watch=watch, edit=edit, preset=preset, model=model) as url:
            print("Slop Sleuth is running locally. Press Ctrl+C to stop.")
            if not webbrowser.open_new_tab(url):
                raise ValueError("Could not launch a local browser.")
            threading.Event().wait()
    except KeyboardInterrupt:
        return
    except (OSError, UnicodeError, Conflict):
        raise ValueError("Choose a stable UTF-8 draft without symlinks.") from None
