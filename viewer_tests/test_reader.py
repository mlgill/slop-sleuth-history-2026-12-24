"""Exercise the browser, local transport and file boundary with synthetic drafts."""

import os
import stat
import subprocess
import sys
import webbrowser
from hashlib import sha256
from pathlib import Path
from urllib.parse import unquote, urlsplit

import pytest
from playwright.sync_api import expect, sync_playwright

from slop_guard.annotations import annotate
from slop_guard.apps.cli import cli_main
from slop_sleuth_reader.document import Conflict, open_document
from slop_sleuth_reader.server import session


@pytest.mark.skipif(sys.platform != "darwin", reason="Finder lock")
def test_locked_draft_leaves_no_hidden_copy_of_edits(tmp_path: Path) -> None:
    """A Finder lock must prevent staging a second copy of private text."""
    draft = tmp_path.resolve() / "locked.md"
    draft.write_bytes(b"Original")
    with open_document(draft, True) as document:
        revision = document.read().revision
        os.chflags(draft, stat.UF_IMMUTABLE)
        try:
            with pytest.raises(Conflict):
                document.save(revision, "Private edit")
            assert draft.read_bytes() == b"Original"
            assert list(draft.parent.iterdir()) == [draft]
        finally:
            os.chflags(draft, 0)


def test_watch_edit_conflict_and_exact_text(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify the real reader updates and protects competing edits."""
    draft = tmp_path.resolve() / "Draft & <b> #1 🔍.md"
    draft.write_bytes(Path("examples/ferry.md").read_bytes())
    model = draft.with_name("rank.json")
    model.write_bytes(b'{"weights":{"ferry":3},"threshold":2}')
    model.with_suffix(".json.sha256").write_text(
        sha256(model.read_bytes()).hexdigest() + "  rank.json\n"
    )
    expected = annotate(draft.read_text(), preset="all")["score"]
    second = (
        "🔍 cafe\u0301 in order to check the plan we ran five more tests.\r\n\r\n"
        "<img src=https://invalid.invalid onerror=alert(1)>\r\n"
        "```\r\nin order to\r\n```\r\n"
    )

    def exercise(url: str) -> bool:
        """Open the launch URL in an isolated headless browser."""
        launch = urlsplit(url)
        assert launch.scheme == "file" and not launch.fragment
        page_file = Path(unquote(launch.path))
        assert page_file.stat().st_mode & 0o077 == 0
        assert page_file.parent.stat().st_mode & 0o077 == 0
        if sys.platform == "linux":
            assert page_file.parent.parent == Path.home()
        with sync_playwright() as pw, pw.chromium.launch() as browser:
            page = browser.new_page(viewport={"width": 1210, "height": 810})
            requests: list[str] = []
            page.on("request", lambda request: requests.append(request.url))
            page.goto(url)
            source = page.locator("#source")
            expect(source).to_contain_text("missing ferry")
            expect(page.locator("#mode")).to_have_text(
                f"Live updates from: {draft.name}"
            )
            assert not page_file.parent.exists()
            assert urlsplit(page.url).hostname == "127.0.0.1" and "#" not in page.url
            signal = page.locator("#signal")
            expect(signal).to_contain_text("raw 3,")
            expect(signal).not_to_contain_text("EcoGPT")
            expect(page.locator("#score")).to_have_text(f"{expected}/100")
            replacement = draft.with_suffix(".new")
            draft.rename(replacement)
            expect(page.get_by_role("status")).to_contain_text("Cannot read")
            expect(page.locator("#mode")).to_have_text("Updates interrupted")
            replacement.rename(draft)
            expect(page.get_by_role("status")).to_have_text("Ready to edit")
            expect(page.locator("#mode")).to_have_text(
                f"Live updates from: {draft.name}"
            )
            draft.chmod(0o400)
            expect(page.get_by_role("button", name="Edit", exact=True)).to_be_hidden()
            replacement.write_bytes(second.encode())
            replacement.chmod(0o640)
            group = replacement.stat().st_gid
            if sys.platform == "darwin":
                subprocess.run(
                    ["/usr/bin/xattr", "-w", "org.example.note", "ferry", replacement],
                    check=True,
                )
            replacement.replace(draft)
            expect(source).to_contain_text("cafe\u0301")
            assert source.text_content() == second
            expect(page.locator("#signal")).to_contain_text("Skipped")
            expect(page.locator("#rate")).to_contain_text("Fewer than 20 words")
            assert source.locator("mark").all_text_contents().count("in order to") == 1
            assert source.locator("img").count() == 0
            assert all(
                item == url or urlsplit(item).netloc == urlsplit(page.url).netloc
                for item in requests
            )
            editor = page.get_by_label("Edit draft")
            page.get_by_role("button", name="Edit", exact=True).click()
            expect(page.locator("#mode")).to_have_text(f"Editing: {draft.name}")
            editor.fill(editor.input_value() + "New line.\n")
            assert draft.read_bytes() == second.encode()
            page.get_by_role("button", name="Save").click()
            expect(page.get_by_role("status")).to_have_text("Saved")
            assert draft.read_bytes() == (second + "New line.\r\n").encode()
            assert (
                draft.stat().st_gid == group and draft.stat().st_mode & 0o777 == 0o640
            )
            if sys.platform == "darwin":
                assert (
                    subprocess.check_output(
                        ["/usr/bin/xattr", "-p", "org.example.note", draft]
                    ).strip()
                    == b"ferry"
                )
            page.get_by_role("button", name="Edit", exact=True).click()
            editor.fill("Keep this edit.")
            draft.write_bytes(b"Another editor saved this.")
            save = page.get_by_role("button", name="Save")
            if save.is_enabled():
                save.click()
            expect(page.get_by_role("status")).to_contain_text("File changed")
            expect(editor).to_have_value("Keep this edit.")
            assert draft.read_bytes() == b"Another editor saved this."
        raise KeyboardInterrupt

    monkeypatch.setattr(webbrowser, "open_new_tab", exercise)
    assert (
        cli_main(
            [
                "--viz",
                "--watch",
                "--edit",
                "--model",
                str(model),
                "--preset",
                "all",
                str(draft),
            ]
        )
        == 0
    )


def test_private_read_only_session_rejects_other_files_and_writes(
    tmp_path: Path,
) -> None:
    """Reject cross-site requests, guessed paths, writes and swapped symlinks."""
    draft = tmp_path.resolve() / "draft.md"
    draft.write_bytes(b"Private draft.")
    other = draft.with_name("other.md")
    other.write_bytes(b"Private neighbor.")
    with (
        session(draft, watch=False, edit=False, preset="default", model=None) as url,
        sync_playwright() as pw,
    ):
        link = (
            Path(unquote(urlsplit(url).path)).read_text().split("url=")[1].split('"')[0]
        )
        origin, token = link.split("/#")
        headers = {"Origin": origin, "Authorization": "Bearer " + token}
        client = pw.request.new_context(base_url=origin)
        data = {"revision": ""}
        assert client.post("/read", data=data, headers={"Origin": origin}).status == 403
        assert (
            client.post(
                "/read",
                data=data,
                headers={**headers, "Origin": "https://invalid.invalid"},
            ).status
            == 403
        )
        assert client.get("/other.md", headers=headers).status == 404
        snapshot = client.post("/read", data=data, headers=headers).json()
        revision = snapshot["report"]["text_sha256"]
        write = {"revision": revision, "text": "Overwritten"}
        assert client.post("/save", data=write, headers=headers).status == 403
        assert draft.read_bytes() == b"Private draft."
        draft.unlink()
        draft.symlink_to(other)
        response = client.post("/read", data=data, headers=headers)
        assert response.status == 400 and not response.body()
        assert other.read_bytes() == b"Private neighbor."


def test_collapsed_blocks_show_metrics_and_open_directly_to_exact_matches(
    tmp_path: Path,
) -> None:
    """Readers can inspect adjoining words, an overlap and a document-wide penalty."""
    draft = tmp_path.resolve() / "review.md"
    text = (
        "# Crucial news\n🔍 cafe\u0301 holistic seamless paradigm shift.\n\nCrucial.\n\n"
        "The ferry returned to the pier at noon on Monday and the crew carried "
        "the last crate to the station.\n\nGo! Wait! Again! Now! Yes!\n\n"
        "Crucial update\n===\n- Crucial\n\n| Plan |\n| --- |\n| Crucial |\n\n"
        "```sh\n# Crucial\n```\n\n~~~sh\n\n# Crucial\nmake\n~~~\n\n"
        "```example``` stays inline.\n\nCrucial change.\n\n"
        "> One\n\n# Next\n\n| Plan |\n| --- |\n| done |\n\n> Two\n\n"
        "robust " + "word " * 60
    )
    # CR-only lines leave this inline code span in a prose block.
    text = text.replace("\n", "\r")
    draft.write_bytes(text.encode())
    report = annotate(text, preset="all")
    with (
        session(draft, watch=False, edit=False, preset="all", model=None) as url,
        sync_playwright() as pw,
        pw.chromium.launch() as browser,
    ):
        page = browser.new_page(viewport={"width": 320, "height": 800})
        page.goto(url)
        expect(page.locator("#score")).to_have_text(f"{report['score']}/100")
        expect(page.locator("#mode")).to_have_text("Snapshot of: review.md")
        raw = sum(abs(item["penalty"]) for item in report["findings"])
        expect(page.locator("#points")).to_have_text(str(raw))
        expect(page.locator("#rate")).to_have_text(
            f"{100 * raw / report['word_count']:.1f}"
        )
        expect(page.locator("#count")).to_contain_text(str(len(report["findings"])))
        expect(page.locator("#profile")).to_have_text("Profile: All rules")
        expect(page.locator("aside details[open]")).to_have_count(0)
        expect(
            page.locator("aside details details, #review details, #guidance > *")
        ).to_have_count(0)
        expect(page.locator("#profile")).to_be_visible()
        expect(
            page.locator("#profile").locator("xpath=ancestor::details")
        ).to_have_count(0)
        summaries = page.locator("#findings > details > summary")
        expect(summaries.locator("b")).to_have_text(
            [
                "Heading 1",
                "Paragraph 1",
                "Paragraph 2",
                "Heading 2",
                "List 1",
                "Table 1",
                "Code 2",
                "Paragraph 6",
                "Paragraph 7",
            ]
        )
        full = summaries.filter(has_text="Paragraph 7")
        expect(full).to_have_accessible_name(
            "Paragraph 7 61 words Penalty points: 2 Per 100 words: 3.3"
        )
        for metric in full.locator("b, span").all():
            expect(metric).to_be_visible()
        short = summaries.filter(has_text="Paragraph 2")
        expect(short).to_contain_text("Penalty points: 2")
        expect(short).to_contain_text("Fewer than 20 words*")
        expect(page.locator("#threshold")).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        wide = page.locator("#count + #findings > details:first-child")
        expect(wide.locator("summary")).to_have_text("Document-wide")
        wide.locator("summary").press("Space")
        expect(wide).to_contain_text("Exclamation density")
        group = page.locator("#findings > details", has_text="paradigm shift")
        summary = group.locator("summary")
        summary.press("Enter")
        expect(group.locator(":scope > button")).to_have_count(5)
        expect(group.locator(":scope > :not(summary,button)")).to_have_count(0)
        expect(group.locator("q").last).to_be_visible()
        page.keyboard.press("Tab")
        expect(group.locator("button").first).to_be_focused()
        summary.press("Space")
        overlap = page.locator("mark", has_text="paradigm")
        overlap.press("Enter")
        expect(group.locator(".selected")).to_be_focused()
        expect(group.locator(".selected")).to_contain_text("Slop word")
        overlap.click()
        expect(group.locator(".selected")).to_contain_text("Cliche phrase")
        group.locator(".selected").click()
        selected = page.locator("#source .selected")
        assert "".join(selected.all_text_contents()) == "paradigm shift"
        group.locator("button", has_text="seamless").click()
        expect(selected).to_have_text("seamless")
        overlap.press("Space")
        group.locator(".selected").press("Enter")
        expect(selected).to_have_text("paradigm")
        assert page.locator("#source").text_content() == text


def test_theme_survives_relaunch_without_losing_edits_or_saving_draft(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    draft = tmp_path.resolve() / "theme.md"
    original = "The boat returned to the pier. " * 10
    draft.write_text(original)
    with sync_playwright() as pw, pw.chromium.launch() as browser:
        monkeypatch.setenv("HOME", str(tmp_path.resolve()))
        page = browser.new_page(color_scheme="light")
        theme = page.get_by_role("combobox", name="Theme")
        root = page.locator("html")
        with session(
            draft, watch=True, edit=True, preset="professional-email", model=None
        ) as url:
            page.goto(url)
            expect(page.locator("#profile")).to_have_text("Profile: Professional email")
            expect(page.locator("#guidance li").first).to_be_visible()
            expect(page.locator("aside details details")).to_have_count(0)
            expect(page.locator("#guidance li")).to_have_count(6)
            expect(page.locator("#guidance")).to_contain_text(
                "Pending contextual review"
            )
            page.get_by_text("Full rubric").press("Space")
            expect(page.locator("#guidance details p").last).to_contain_text(
                "recipient"
            )
            page.locator("#edit").click()
            editor = page.get_by_label("Edit draft")
            editor.fill("Unsaved text")
            expect(theme).to_have_value("system")
            light = "rgb(250, 251, 249)"
            dark = "rgb(45, 43, 37)"
            expect(root).to_have_css("background-color", light)
            page.emulate_media(color_scheme="dark")
            expect(root).to_have_css("background-color", dark)
            with page.expect_response("**/theme") as saved:
                theme.select_option("dark")
            assert saved.value.ok
            page.emulate_media(color_scheme="light")
            expect(root).to_have_css("background-color", dark)
            expect(page.locator("article")).to_have_css(
                "background-color", "rgb(49, 48, 43)"
            )
            page.emulate_media(color_scheme="dark")
            with page.expect_response("**/theme") as saved:
                theme.select_option("light")
            assert saved.value.ok
            expect(root).to_have_css("background-color", light)
            # Allow either keyword order for the opt-out from automatic darkening.
            scheme = root.evaluate("e => getComputedStyle(e).colorScheme")
            assert "only" in scheme.split()
            expect(root).to_have_css("color", "rgb(35, 55, 50)")
            expect(page.locator("article")).to_have_css(
                "background-color", "rgb(255, 255, 255)"
            )
            expect(editor).to_have_value("Unsaved text")
            assert draft.read_text() == original
            page.reload()
            expect(theme).to_have_value("light")
            expect(page.locator("main")).to_be_hidden()
        draft.write_text("Original")
        with session(draft, watch=True, edit=False, preset="all", model=None) as url:
            page.goto(url)
            expect(page.locator("#source")).to_have_text("Original")
            expect(page.locator("#rate")).to_have_text("Skipped")
            expect(theme).to_have_value("light")
            expect(root).to_have_css("background-color", light)


def test_read_only_draft_in_preference_location_is_never_replaced(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    draft = tmp_path.resolve() / ".config/slop-sleuth-viz/theme"
    draft.parent.mkdir(parents=True)
    draft.write_text("Private draft")
    alias = draft.with_name("Theme")
    with sync_playwright() as pw, pw.chromium.launch() as browser:
        monkeypatch.setenv("HOME", str(tmp_path.resolve()))
        with session(
            alias if alias.exists() else draft,
            watch=False,
            edit=False,
            preset="all",
            model=None,
        ) as url:
            page = browser.new_page()
            page.goto(url)
            expect(page.locator("#source")).to_have_text("Private draft")
            page.get_by_role("combobox", name="Theme").select_option("dark")
            expect(page.get_by_role("alert")).to_be_visible()
            assert draft.read_text() == "Private draft"


def test_small_penalty_is_not_announced_as_no_penalties(tmp_path: Path) -> None:
    """A nonzero rate can round to zero on a long draft."""
    draft = tmp_path.resolve() / "long.md"
    draft.write_text("Crucial. " + "word " * 5000)
    with (
        session(
            draft, watch=False, edit=False, preset="writing_quality", model=None
        ) as url,
        sync_playwright() as pw,
        pw.chromium.launch() as browser,
    ):
        page = browser.new_page()
        page.goto(url)
        expect(page.locator("#points")).to_have_text("2")
        expect(page.locator("#rate")).to_have_text("0.0")
        expect(page.locator("#rate").get_by_role("img")).to_have_accessible_name(
            "Below 10 points per 100 words"
        )
