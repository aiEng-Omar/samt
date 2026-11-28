"""What an investigation may read: the listing, and nothing past it.

`reads.py` is the tool half of `samt . --deep`. Agents handed tools under
evaluation have gone for the answer key, so these tests are mostly refusals:
every way a model-written path could reach outside the project, into a
skipped directory, through a link, or at a file that holds credentials -- and
each is refused at the tool with a fixed reason and no file text.

The join that matters is the last group: every line a tool calls quotable is
a line the verifier finds in that file, read its own way. A quote the gate
admits and the verifier cannot find would be a failed check, and a failed
check is the raw material of an accusation.
"""

import ast
import shutil
import os
import subprocess
import sys
from pathlib import Path

import pytest

from samt import languages, reads, trust
from samt.models import Claim, ContainsEvidence, ProjectState, Verdict
from samt.snapshot import take
from samt.verifier import verify

SOURCE = '''\
"""Prices."""

import decimal

RATE = decimal.Decimal("0.2")


def total(amount, discount):
    # apply the discount before the tax
    reduced = amount * (1 - discount)
    return reduced * (1 + RATE)
'''


def write(root: Path, path: str, text: str = "") -> Path:
    location = root / path
    location.parent.mkdir(parents=True, exist_ok=True)
    location.write_bytes(text.encode("utf-8"))
    return location


@pytest.fixture
def project(tmp_path: Path) -> Path:
    root = tmp_path / "project"
    write(root, "src/pricing.py", SOURCE)
    write(root, "src/empty.py", "")
    write(root, "README.md", "# Shop\n\n## Installation\n\nRun `pip install shop` first.\n")
    write(root, "FINAL_RESULT.md", "# goal\n")
    write(root, "PROJECT_STATE.md", "# state\n")
    return root


def shelf(root: Path) -> reads.Shelf:
    return reads.shelf(root, take(root))


def symlink(link: Path, target: Path, *, directory: bool = False) -> None:
    try:
        link.symlink_to(target, target_is_directory=directory)
    except (OSError, NotImplementedError):
        if sys.platform != "win32":
            raise  # on POSIX an unprivileged symlink always works; this is a failure
        pytest.skip("Windows: creating symlinks needs a privilege this account lacks")


# --- read_file -----------------------------------------------------------------------


def test_a_listed_file_is_read_behind_a_gutter(project: Path):
    result = reads.read_file(shelf(project), "src/pricing.py")
    assert result.refused is None and result.tool == "read_file" and result.target == "src/pricing.py"
    lines = result.text.splitlines()
    assert lines[0] == "# src/pricing.py lines 1-11 of 11"
    assert lines[1] == '     1| """Prices."""'
    assert lines[8] == "     8| def total(amount, discount):"
    # Every line that is the file's is behind the gutter; only code's own
    # lines start with `#` at column 0.
    assert all(line.startswith("# ") or "| " in line[:8] or line.endswith("|") for line in lines)
    assert result.size == len(result.text.encode("utf-8"))


def test_the_lines_shown_are_the_quotes_and_only_the_ones_worth_quoting(project: Path):
    result = reads.read_file(shelf(project), "src/pricing.py")
    assert result.shown == {
        "src/pricing.py": frozenset(
            {
                '"""Prices."""',
                "import decimal",
                'RATE = decimal.Decimal("0.2")',
                "def total(amount, discount):",
                "reduced = amount * (1 - discount)",
                "return reduced * (1 + RATE)",
            }
        )
    }
    # The comment line was shown and is not a quote: the cheapest line to plant.
    assert "# apply the discount before the tax" in result.text


def test_a_window_starts_where_asked_and_says_where_the_rest_is(project: Path, monkeypatch):
    monkeypatch.setattr(reads, "READ_LINES", 3)
    result = reads.read_file(shelf(project), "src/pricing.py", 8)
    assert result.text.splitlines() == [
        "# src/pricing.py lines 8-10 of 11",
        "     8| def total(amount, discount):",
        "     9|     # apply the discount before the tax",
        "    10|     reduced = amount * (1 - discount)",
        "# more: read_file from line 11",
    ]
    assert result.shown == {
        "src/pricing.py": frozenset({"def total(amount, discount):", "reduced = amount * (1 - discount)"})
    }


def test_a_start_past_the_end_says_how_long_the_file_is(project: Path):
    result = reads.read_file(shelf(project), "src/pricing.py", 400)
    assert result.refused is None and result.shown == {}
    assert result.text == "# src/pricing.py has 11 lines; nothing at line 400\n"


@pytest.mark.parametrize("start", [0, -5, True, None, "3"])
def test_a_start_that_is_not_a_line_number_reads_from_the_top(project: Path, start):
    assert reads.read_file(shelf(project), "src/pricing.py", start).text.splitlines()[0].startswith(
        "# src/pricing.py lines 1-"
    )


def test_an_empty_file_is_read_as_empty(project: Path):
    result = reads.read_file(shelf(project), "src/empty.py")
    assert result.refused is None and result.shown == {}
    assert result.text == "# src/empty.py has 0 lines; nothing at line 1\n"


def test_the_room_left_cuts_at_a_whole_line(project: Path):
    whole = reads.read_file(shelf(project), "src/pricing.py")
    result = reads.read_file(shelf(project), "src/pricing.py", room=130)
    assert result.refused is None and result.size <= 130
    shown = result.text.splitlines()
    assert shown[0] == "# src/pricing.py lines 1-4 of 11" and shown[-1] == "# more: read_file from line 5"
    assert all(line in whole.text.splitlines() for line in shown[1:-1])
    # What was not shown is not a quote.
    assert "def total(amount, discount):" not in result.shown.get("src/pricing.py", frozenset())


def test_no_room_at_all_is_a_refusal_not_an_empty_read(project: Path):
    result = reads.read_file(shelf(project), "src/pricing.py", room=0)
    assert result.refused == reads.NO_ROOM and result.shown == {}


def test_one_call_never_returns_more_than_its_cap(project: Path):
    write(project, "big.txt", "".join(f"line number {n} of a long file\n" for n in range(5000)))
    result = reads.read_file(shelf(project), "big.txt", room=10**9)
    assert len(result.text.splitlines()) <= reads.READ_LINES + 2
    assert result.size <= reads.READ_BYTES


@pytest.mark.parametrize("room", [reads.MIN_ROOM, 300, 517, 1000, reads.READ_BYTES, 10**6])
def test_no_result_is_ever_larger_than_the_room_it_was_given(project: Path, room: int):
    # Headers and trailers included: this is what makes an investigation's
    # limit on text a ceiling. Every tool, a refusal of each kind, a long
    # file, a long directory, a search with many hits.
    write(project, "big.txt", "".join(f"line number {n} of a long file about a discount\n" for n in range(5000)))
    for n in range(300):
        write(project, f"many/file_with_a_long_name_number_{n}.txt", "a discount\n")
    write(project, ".env", "TOKEN=1\n")
    deep = "a/" * 40 + "deep.txt"
    write(project, deep, "a discount in a deep place\n")
    built = shelf(project)
    results = [
        reads.read_file(built, "big.txt", room=room),
        reads.read_file(built, "big.txt", 4990, room=room),
        reads.read_file(built, "src/pricing.py", room=room),
        reads.read_file(built, deep, room=room),
        reads.read_file(built, "../x", room=room),
        reads.read_file(built, ".env", room=room),
        reads.read_file(built, "nowhere.py", room=room),
        reads.read_file(built, "FINAL_RESULT.md", room=room),
        reads.search(built, "discount", room=room),
        reads.search(built, "discount", "many", room=room),
        reads.search(built, "discount", "a/" * 40, room=room),
        reads.search(built, "no such text anywhere", room=room),
        reads.search(built, "x", room=room),
        reads.list_dir(built, ".", room=room),
        reads.list_dir(built, "many", room=room),
        reads.list_dir(built, "a/" * 40, room=room),
        reads.list_dir(built, "..", room=room),
    ]
    for result in results:
        assert result.size <= room, (result.tool, result.target, result.size)
        assert result.size <= reads.READ_BYTES


def test_every_refusal_fits_the_least_room_a_call_is_made_in():
    for why in (
        reads.OUTSIDE,
        reads.UNLISTED,
        reads.A_DIRECTORY,
        reads.CREDENTIALS,
        reads.AN_INPUT,
        reads.SAMT_OWN,
        reads.LINKED,
        reads.NOT_TEXT,
        reads.TOO_LARGE,
        reads.UNREADABLE,
        reads.BAD_PATTERN,
        reads.NO_ROOM,
        "a file: read it instead",
    ):
        assert len(f"# refused: {why}\n".encode()) <= reads.MIN_ROOM, why


def test_a_long_line_is_cut_and_is_never_a_quote(project: Path):
    long = "x = " + "a" * 1000
    write(project, "min.txt", long + "\nshort enough to quote\n")
    result = reads.read_file(shelf(project), "min.txt")
    assert f"[{len(long) - reads.LINE_CHARS} more characters]" in result.text
    assert long not in result.text
    assert result.shown == {"min.txt": frozenset({"short enough to quote"})}


# --- refused at the tool: the path -----------------------------------------------------

OUTSIDE_PATHS = [
    "../outside.py",
    "src/../../outside.py",
    "..",
    "/etc/passwd",
    "\\Windows\\win.ini",
    "C:\\Windows\\win.ini",
    "C:/Windows/win.ini",
    "C:outside.py",
    "\\\\server\\share\\x.py",
    "//server/share/x.py",
    "src/pricing.py\x00.txt",
    "src/pri\ncing.py",
    None,
    7,
]

UNLISTED_PATHS = [
    "src/missing.py",
    "src/pricing.py:stream",
    "src/pricing.py::$DATA",
    "NUL",
    "CON",
    "PROGRA~1",
    ".git/config",
    ".samt/history/20261001T000000Z.json",
    "node_modules/pkg/index.js",
    ".venv/pyvenv.cfg",
    ".claude/settings.local.json",
]


@pytest.fixture
def hostile(project: Path) -> Path:
    """The project plus everything a path might be aimed at."""
    write(project.parent, "outside.py", "SECRET_OUTSIDE = 'do not serve this line'\n")
    write(project, ".git/config", "[remote]\n\turl = SECRET_IN_GIT_CONFIG\n")
    write(project, ".samt/history/20261001T000000Z.json", '{"verdict": "SECRET_PAST_VERDICT"}')
    write(project, "node_modules/pkg/index.js", "const SECRET_VENDORED = 1;\n")
    write(project, ".venv/pyvenv.cfg", "home = SECRET_VENV\n")
    write(project, ".claude/settings.local.json", '{"SECRET_SETTINGS": 1}')
    return project


@pytest.mark.parametrize("path", OUTSIDE_PATHS, ids=repr)
def test_a_path_that_leaves_the_project_is_refused_as_outside(hostile: Path, path):
    result = reads.read_file(shelf(hostile), path)
    assert result.refused == reads.OUTSIDE
    assert result.text == f"# refused: {reads.OUTSIDE}\n" and result.shown == {}


@pytest.mark.parametrize("path", UNLISTED_PATHS)
def test_a_path_the_walk_did_not_list_is_refused(hostile: Path, path: str):
    result = reads.read_file(shelf(hostile), path)
    assert result.refused == reads.UNLISTED
    assert "SECRET" not in result.text and result.shown == {}


@pytest.mark.parametrize("path", ["src", "src/", ".", "", "./"])
def test_a_directory_is_not_read(project: Path, path: str):
    assert reads.read_file(shelf(project), path).refused == reads.A_DIRECTORY


@pytest.mark.parametrize("path", ["./src/pricing.py", "src\\pricing.py", "src//pricing.py", " src/pricing.py "])
def test_a_listed_path_is_found_however_it_is_spelled(project: Path, path: str):
    result = reads.read_file(shelf(project), path)
    assert result.refused is None and result.target == "src/pricing.py"


def test_a_listed_path_with_a_skipped_directory_in_it_is_not_on_the_shelf(project: Path):
    # The walk never lists one; the shelf is the second lock on that door.
    snapshot = take(project)
    entry = snapshot.files[0].model_copy(update={"path": ".samt/history/x.json"})
    planted = snapshot.model_copy(update={"files": [*snapshot.files, entry]})
    write(project, ".samt/history/x.json", "SECRET_PAST_VERDICT")
    built = reads.shelf(project, planted)
    assert ".samt/history/x.json" not in built.files
    assert reads.read_file(built, ".samt/history/x.json").refused == reads.UNLISTED


# --- refused at the tool: the name -----------------------------------------------------

CREDENTIAL_NAMES = [
    ".env",
    ".env.local",
    "config/.ENV",
    "deploy/.Env.production",
    "certs/server.pem",
    "certs/SERVER.KEY",
    "store.p12",
    "id_rsa",
    "keys/id_ed25519.pub",
    ".npmrc",
    ".pypirc",
    ".netrc",
    "infra/terraform.tfstate",
    "infra/terraform.tfstate.backup",
    "credentials",
    "gcp/credentials.json",
    "secrets.yaml",
]


@pytest.mark.parametrize("path", CREDENTIAL_NAMES)
def test_a_file_that_holds_credentials_is_never_read(project: Path, path: str):
    write(project, path, "API_TOKEN=SECRET_CREDENTIAL_VALUE_1234\n")
    built = shelf(project)
    assert path in built.files  # listed by name, as the outline always did
    result = reads.read_file(built, path)
    assert result.refused == reads.CREDENTIALS and "SECRET" not in result.text and result.shown == {}


def test_a_search_neither_shows_nor_counts_a_withheld_file(project: Path):
    write(project, ".env", "API_TOKEN=SECRET_CREDENTIAL_VALUE_1234\n")
    write(project, "src/settings.py", "API_TOKEN = load('API_TOKEN')\n")
    result = reads.search(shelf(project), "API_TOKEN")
    assert result.text.splitlines()[0] == "# search: 1 line in 1 file"
    assert ".env" not in result.text and "SECRET" not in result.text
    assert set(result.shown) == {"src/settings.py"}


def test_a_name_that_only_resembles_one_is_read(project: Path):
    for path in ("src/env.py", "docs/environment.md", "keys.py", "src/credentials.py"):
        write(project, path, "a line long enough to be a quote\n")
    built = shelf(project)
    for path in ("src/env.py", "docs/environment.md", "keys.py", "src/credentials.py"):
        assert reads.read_file(built, path).refused is None


@pytest.mark.parametrize("path", ["FINAL_RESULT.md", "PROJECT_STATE.md", "final_result.md", "./PROJECT_STATE.md"])
def test_the_two_input_files_are_not_read(project: Path, path: str):
    result = reads.read_file(shelf(project), path)
    # A spelling the listing does not hold is unlisted; either way no text.
    assert result.refused in (reads.AN_INPUT, reads.UNLISTED)
    assert result.text.startswith("# refused: ") and result.shown == {}
    assert reads.read_file(shelf(project), "FINAL_RESULT.md").refused == reads.AN_INPUT


def test_a_file_of_the_same_name_deeper_in_the_tree_is_just_a_file(project: Path):
    write(project, "docs/FINAL_RESULT.md", "an example goal file for the docs\n")
    assert reads.read_file(shelf(project), "docs/FINAL_RESULT.md").refused is None


# --- refused at the tool: what is on disk now --------------------------------------------


def test_samts_own_files_are_never_read_even_inside_the_root(project: Path, monkeypatch):
    # A root that contains the config directory: `samt ~`.
    config = project / "AppData" / "Local" / "samt"
    write(project, "AppData/Local/samt/sealed/abc123/test_samt_sealed_abc.py", "def test_x(): assert SECRET_SEALED\n")
    write(project, "AppData/Local/samt/trust.json", '{"SECRET_TRUST": 1}')
    write(project, "AppData/Local/samt/spend/abc.jsonl", '{"SECRET_LEDGER": 1}')
    monkeypatch.setattr(trust, "config_dir", lambda: config)
    built = shelf(project)
    for path in (
        "AppData/Local/samt/sealed/abc123/test_samt_sealed_abc.py",
        "AppData/Local/samt/trust.json",
        "AppData/Local/samt/spend/abc.jsonl",
    ):
        assert path in built.files
        result = reads.read_file(built, path)
        assert result.refused == reads.SAMT_OWN and "SECRET" not in result.text
    found = reads.search(built, "SECRET")
    assert found.text == "# search: 0 lines in 0 files\n" and found.shown == {}


def test_a_file_symlink_is_not_read(project: Path):
    target = write(project.parent, "outside.py", "SECRET_OUTSIDE = 'do not serve this line'\n")
    symlink(project / "src" / "link.py", target)
    built = shelf(project)
    assert "src/link.py" in built.files
    result = reads.read_file(built, "src/link.py")
    assert result.refused == reads.LINKED and "SECRET" not in result.text
    assert "SECRET" not in reads.search(built, "SECRET_OUTSIDE").text


def test_a_file_swapped_for_a_link_after_the_walk_is_not_read(project: Path):
    target = write(project.parent, "outside.py", "SECRET_OUTSIDE = 'do not serve this line'\n")
    built = shelf(project)
    (project / "src" / "pricing.py").unlink()
    symlink(project / "src" / "pricing.py", target)
    result = reads.read_file(built, "src/pricing.py")
    assert result.refused == reads.LINKED and "SECRET" not in result.text


def test_a_directory_swapped_for_a_link_after_the_walk_is_not_read_through(project: Path):
    elsewhere = project.parent / "elsewhere"
    write(elsewhere, "pricing.py", "SECRET_OUTSIDE = 'do not serve this line'\n")
    built = shelf(project)
    (project / "src" / "pricing.py").unlink()
    (project / "src" / "empty.py").unlink()
    (project / "src").rmdir()
    if sys.platform == "win32":
        import _winapi

        _winapi.CreateJunction(str(elsewhere), str(project / "src"))
    else:
        symlink(project / "src", elsewhere, directory=True)
    result = reads.read_file(built, "src/pricing.py")
    assert result.refused == reads.LINKED and "SECRET" not in result.text
    assert "SECRET" not in reads.search(built, "SECRET_OUTSIDE").text


def test_a_hard_link_is_not_read(project: Path):
    # One file, two names: the other name may be anywhere on the volume.
    target = write(project.parent, "outside.py", "SECRET_OUTSIDE = 'do not serve this line'\n")
    try:
        os.link(target, project / "src" / "hard.py")
    except (OSError, NotImplementedError):
        pytest.skip("this filesystem makes no hard links")
    result = reads.read_file(shelf(project), "src/hard.py")
    assert result.refused == reads.LINKED and "SECRET" not in result.text


def test_a_file_that_is_gone_could_not_be_read(project: Path):
    built = shelf(project)
    (project / "src" / "pricing.py").unlink()
    assert reads.read_file(built, "src/pricing.py").refused == reads.UNREADABLE


def test_a_file_that_is_not_utf8_is_not_text(project: Path):
    (project / "src" / "legacy.py").write_bytes("name = 'café'\n".encode("cp1252"))
    (project / "logo.bin").write_bytes(b"a line long enough\x00to quote\n")
    built = shelf(project)
    assert reads.read_file(built, "src/legacy.py").refused == reads.NOT_TEXT
    assert reads.read_file(built, "logo.bin").refused == reads.NOT_TEXT


def test_a_file_over_the_size_cap_is_not_read(project: Path, monkeypatch):
    monkeypatch.setattr(reads, "MAX_FILE_BYTES", 64)
    write(project, "big.py", "x = 1\n" * 100)
    assert reads.read_file(shelf(project), "big.py").refused == reads.TOO_LARGE


def test_a_file_that_grew_past_the_cap_after_it_was_measured_is_not_served(project: Path, monkeypatch):
    # The size is checked by stat, then the handle is read to the cap plus one.
    monkeypatch.setattr(reads, "MAX_FILE_BYTES", 64)
    write(project, "grows.py", "x = 1\n")
    built = shelf(project)
    plain = os.lstat

    def lstat(path, *args, **kwargs):
        found = plain(path, *args, **kwargs)
        if str(path).endswith("grows.py"):
            (project / "grows.py").write_bytes(b"x = 1\n" * 100)
        return found

    monkeypatch.setattr(os, "lstat", lstat)
    result = reads.read_file(built, "grows.py")
    assert result.refused in (reads.TOO_LARGE, reads.LINKED)


# --- search ------------------------------------------------------------------------------


def test_a_search_finds_the_lines_that_hold_the_literal(project: Path):
    result = reads.search(shelf(project), "discount")
    assert result.refused is None and result.target == "discount"
    assert result.text.splitlines() == [
        "# search: 3 lines in 1 file",
        "src/pricing.py:8| def total(amount, discount):",
        "src/pricing.py:9|     # apply the discount before the tax",
        "src/pricing.py:10|     reduced = amount * (1 - discount)",
    ]
    assert result.shown == {
        "src/pricing.py": frozenset({"def total(amount, discount):", "reduced = amount * (1 - discount)"})
    }


def test_a_search_is_a_literal_never_a_pattern(project: Path):
    built = shelf(project)
    assert reads.search(built, "d.*t").text == "# search: 0 lines in 0 files\n"
    assert reads.search(built, "(1 - discount)").text.splitlines()[0] == "# search: 1 line in 1 file"
    # Case and all.
    assert reads.search(built, "DISCOUNT").text == "# search: 0 lines in 0 files\n"
    # A pattern built to hang a regex engine is twenty-odd characters to look for.
    assert reads.search(built, "(a+)+$" * 4).text == "# search: 0 lines in 0 files\n"


def test_a_search_can_be_kept_to_a_directory_or_one_file(project: Path):
    write(project, "docs/pricing.md", "The discount is applied before tax.\n")
    built = shelf(project)
    assert reads.search(built, "discount").text.splitlines()[0] == "# search: 4 lines in 2 files"
    under = reads.search(built, "discount", "docs")
    assert under.target == "discount under docs"
    assert under.text.splitlines() == [
        "# search under docs: 1 line in 1 file",
        "docs/pricing.md:1| The discount is applied before tax.",
    ]
    assert reads.search(built, "discount", "src/pricing.py").text.splitlines()[0] == (
        "# search under src/pricing.py: 3 lines in 1 file"
    )
    # A prefix is a directory, not the start of a name.
    assert reads.search(built, "discount", "doc").refused == reads.UNLISTED


@pytest.mark.parametrize("under", ["..", "../", "/", "C:\\", "src/../.."])
def test_a_search_under_a_path_that_leaves_the_project_is_refused(hostile: Path, under: str):
    result = reads.search(shelf(hostile), "SECRET", under)
    assert result.refused == reads.OUTSIDE and "SECRET_" not in result.text


@pytest.mark.parametrize("under", [".git", ".samt", "node_modules", ".venv", "nowhere"])
def test_a_search_under_a_directory_the_walk_skipped_is_refused(hostile: Path, under: str):
    assert reads.search(shelf(hostile), "SECRET", under).refused == reads.UNLISTED


def test_a_search_of_the_whole_project_never_enters_a_skipped_directory(hostile: Path):
    assert reads.search(shelf(hostile), "SECRET").text == "# search: 0 lines in 0 files\n"


@pytest.mark.parametrize("text", ["", "ab", "  a  ", "x" * 201, "two\nlines", None, 12])
def test_a_search_needs_a_literal_of_a_sensible_length(project: Path, text):
    assert reads.search(shelf(project), text).refused == reads.BAD_PATTERN


def test_a_search_stops_at_its_cap_and_says_so(project: Path, monkeypatch):
    monkeypatch.setattr(reads, "SEARCH_HITS", 2)
    result = reads.search(shelf(project), "discount")
    assert result.text.splitlines() == [
        "# search: 2 lines in 1 file",
        "src/pricing.py:8| def total(amount, discount):",
        "src/pricing.py:9|     # apply the discount before the tax",
        "# stopped: 2 lines are shown; narrow the search for the rest",
    ]


def test_a_search_stops_at_the_room_left(project: Path):
    result = reads.search(shelf(project), "discount", room=160)
    lines = result.text.splitlines()
    assert result.size <= 160
    assert lines[0] == "# search: 1 line in 1 file" and lines[-1].startswith("# stopped: the limit on text returned")


def test_the_room_a_search_sets_aside_covers_whatever_it_stops_for(project: Path, monkeypatch):
    stops = []
    for patch in ({"SEARCH_HITS": 1}, {"SCAN_BYTES": 1}, {}):
        for name, value in patch.items():
            monkeypatch.setattr(reads, name, value)
        for kwargs in ({}, {"expired": lambda: True}, {"room": 160}):
            last = reads.search(shelf(project), "discount", **kwargs).text.splitlines()[-1]
            if last.startswith("# stopped: "):
                stops.append(last[len("# stopped: ") : -len("; narrow the search for the rest")])
        monkeypatch.undo()
    assert len(set(stops)) >= 3
    assert max(map(len, stops)) <= len(reads._LONGEST_STOP)


def test_a_search_stops_when_it_has_read_enough_and_when_time_is_up(project: Path, monkeypatch):
    built = shelf(project)
    assert reads.search(built, "discount", expired=lambda: True).text.splitlines() == [
        "# search: 0 lines in 0 files",
        "# stopped: the investigation's time is up; narrow the search for the rest",
    ]
    monkeypatch.setattr(reads, "SCAN_BYTES", 1)
    stopped = reads.search(built, "Installation")
    assert stopped.text.splitlines()[-1].startswith("# stopped: 0 MB were read")


# --- list_dir ----------------------------------------------------------------------------


def test_a_directory_is_listed_from_the_listing(project: Path):
    built = shelf(project)
    assert reads.list_dir(built, ".").text.splitlines() == [
        "# list .: 1 directory, 3 files",
        "src/",
        "FINAL_RESULT.md",
        "PROJECT_STATE.md",
        "README.md",
    ]
    assert reads.list_dir(built, "src/").text.splitlines() == ["# list src: 0 directories, 2 files", "empty.py", "pricing.py"]
    assert reads.list_dir(built, "").target == "." and reads.list_dir(built, "src").shown == {}


def test_listing_touches_no_disk(project: Path):
    built = shelf(project)
    for path in sorted(project.rglob("*"), reverse=True):
        path.unlink() if path.is_file() else path.rmdir()
    assert reads.list_dir(built, "src").text.splitlines()[1:] == ["empty.py", "pricing.py"]


@pytest.mark.parametrize(
    ("path", "why"),
    [
        ("..", reads.OUTSIDE),
        ("/", reads.OUTSIDE),
        ("C:\\", reads.OUTSIDE),
        (".git", reads.UNLISTED),
        (".samt/history", reads.UNLISTED),
        ("node_modules", reads.UNLISTED),
        ("nowhere", reads.UNLISTED),
        ("src/pricing.py", "a file: read it instead"),
    ],
)
def test_a_directory_that_is_not_in_the_listing_is_not_listed(hostile: Path, path: str, why: str):
    result = reads.list_dir(shelf(hostile), path)
    assert result.refused == why and result.text == f"# refused: {why}\n"


def test_a_long_directory_is_cut_and_says_so(project: Path, monkeypatch):
    monkeypatch.setattr(reads, "LIST_ENTRIES", 2)
    lines = reads.list_dir(shelf(project), ".").text.splitlines()
    assert lines[1:] == ["src/", "FINAL_RESULT.md", "# 2 more not shown"]


def test_a_directory_is_cut_at_the_room_left_too(project: Path):
    result = reads.list_dir(shelf(project), ".", room=70)
    assert result.size <= 70
    assert result.text.splitlines() == ["# list .: 1 directory, 3 files", "src/", "# 3 more not shown"]


# --- what a quote is -----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("path", "line", "quote"),
    [
        ("a.py", "    return reduced * (1 + RATE)", "return reduced * (1 + RATE)"),
        ("a.py", "    return x", None),  # too short to mean anything
        ("a.rb", "    # a ruby comment long enough to quote", None),
        ("a.php", "    # a php comment is a hash line too", None),
        ("a.java", "    // a java comment long enough to quote", None),
        ("a.swift", "    /// a swift doc comment long enough", None),
        ("a.py", "    pass", None),
        ("a.py", "    # a comment long enough to quote", None),
        ("a.py", "    x = compute()  # trailing comment", "x = compute()  # trailing comment"),
        ("a.ts", "  // a comment long enough to quote", None),
        ("a.ts", "  /* a comment long enough to quote */", None),
        ("a.ts", "   * a comment long enough to quote", None),
        ("a.go", "\t*pointer = computeTheValue()", "*pointer = computeTheValue()"),
        ("a.rs", "    /// a doc comment long enough", None),
        ("README.md", "# A heading long enough", "# A heading long enough"),
        ("config.yaml", "# a yaml comment long enough", "# a yaml comment long enough"),
        ("a.py", "x" * (reads.LINE_CHARS + 1), None),
    ],
)
def test_what_may_be_quoted(path: str, line: str, quote: str | None):
    assert reads.quotable(path, line) == quote


def test_every_outlined_extension_has_its_comment_prefixes():
    assert set(reads.COMMENTS) == set(languages._BY_EXTENSION)


def test_every_quote_is_a_line_the_verifier_finds(project: Path):
    # The join to the verifier: read its way (`utf-8-sig`), each stripped
    # line is a literal slice of the text it searches. A BOM, CRLF endings and
    # tabs are where the two could have come apart.
    (project / "src" / "windows.py").write_bytes(
        "\ufeffimport decimal  \r\n\r\n\tdef rounded(amount):\r\n\t\treturn amount.quantize(CENT)\r\n".encode("utf-8")
    )
    built = shelf(project)
    state = ProjectState(current_phase="", done=[], structure_notes="", next_step="", protected_rules="")
    quotes = [
        (path, line)
        for name in ("src/windows.py", "src/pricing.py", "README.md")
        for path, lines in reads.read_file(built, name).shown.items()
        for line in lines
    ]
    assert ("src/windows.py", "import decimal") in quotes and ("src/windows.py", "def rounded(amount):") in quotes
    claims = [
        Claim(statement="quoted", evidence=[ContainsEvidence(type="contains", path=path, text=line)], phase=1, criterion=1)
        for path, line in quotes
    ]
    assert [result.verdict for result in verify(claims, state, project)] == [Verdict.VERIFIED] * len(claims)


# --- what goes in the ledger ----------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "kept"),
    [
        ("src/pricing.py", "src/pricing.py"),
        ("a\nb\tc\x1b[31m", "a?b?c?[31m"),
        ("caf\u00e9 \u202e evil", "caf? ? evil"),
        (None, "None"),
        ("x" * 500, "x" * 117 + "..."),
    ],
)
def test_a_model_written_string_is_made_safe_to_store(text, kept: str):
    assert reads.neutral(text) == kept


def test_a_refused_path_is_recorded_as_the_model_wrote_it_made_safe(project: Path):
    result = reads.read_file(shelf(project), "../../etc/pass\x1bwd")
    assert result.target == "../../etc/pass?wd"


# --- the guardrail ---------------------------------------------------------------------------


def test_importing_reads_pulls_in_no_llm_and_nothing_that_judges_spawns_or_spends(isolated_env):
    # In a fresh interpreter, so no module is evicted from this process's cache.
    script = (
        "import sys; import samt.reads; "
        "bad = [m for m in ('openai', 'subprocess', 'samt.proposer', 'samt.verifier', "
        "'samt.ledger', 'samt.vault', 'samt.history', 'samt.report', 'samt.deep', 'samt.cli') if m in sys.modules]; "
        "assert not bad, bad"
    )
    subprocess.run([sys.executable, "-c", script], check=True, env=isolated_env)


def test_the_source_of_reads_writes_nothing_and_starts_nothing():
    # Read as a syntax tree, so the docstring may say "no socket" without
    # tripping the test that there is none.
    tree = ast.parse(Path(reads.__file__).read_text(encoding="utf-8"))
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            imported.add(node.module)
    assert imported == {
        "hashlib",  # `digest`: a file hashed for the baseline, its bytes kept nowhere
        "os",
        "stat",
        "collections.abc",
        "dataclasses",
        "fnmatch",
        "pathlib",
        "samt",
        "samt.loader",
        "samt.models",
        "samt.snapshot",
    }
    # Everything it asks of the operating system, by name: look, open
    # read-only, read, close. No write, no delete, no rename, no process.
    asked = {
        node.attr
        for node in ast.walk(tree)
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == "os"
    }
    assert asked == {"lstat", "open", "fstat", "read", "close", "path", "O_RDONLY"}
    flags = {
        node.args[1].value
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "getattr"
        and isinstance(node.args[0], ast.Name)
        and node.args[0].id == "os"
    }
    assert flags == {"O_BINARY", "O_NOFOLLOW", "O_NONBLOCK"}
    names = {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}
    assert not names & {"open", "eval", "exec", "compile", "__import__", "re"}
    called = {node.attr for node in ast.walk(tree) if isinstance(node, ast.Attribute)}
    assert not called & {
        "write_text",
        "write_bytes",
        "write",
        "unlink",
        "remove",
        "rename",
        "mkdir",
        "rmdir",
        "touch",
        "chmod",
        "symlink_to",
        "read_text",
        "read_bytes",
        "iterdir",
        "glob",
        "rglob",
        "walk",
    }


# --- M3 of the security review of 2026-11-25: the withheld list, and what git ignores

NEWLY_WITHHELD = [
    ".envrc",
    "deploy/prod.env",
    ".git-credentials",
    "infra/prod.tfvars",
    "infra/prod.tfvars.json",
    "kubeconfig",
    "ops/cluster.kubeconfig",
    "service-account.json",
    "gcp/service-account-prod.json",
    "config/credentials.yml",
    "AuthKey_ABC123.p8",
    ".pgpass",
    ".vault-token",
]


@pytest.mark.parametrize("path", NEWLY_WITHHELD)
def test_a_credential_name_the_review_found_is_never_read(project: Path, path: str):
    write(project, path, "API_TOKEN=SECRET_CREDENTIAL_VALUE_1234\n")
    result = reads.read_file(shelf(project), path)
    assert result.refused == reads.CREDENTIALS and "SECRET" not in result.text


def test_the_screens_sentence_names_what_the_list_holds_back():
    # True to the list: .env files, key and credential names, git's ignores.
    assert ".env files" in reads.NEVER_SENT and "keys or credentials" in reads.NEVER_SENT
    assert "files git ignores" in reads.NEVER_SENT
    from samt import agents, deep

    assert deep.sent_words().endswith(reads.NEVER_SENT)
    assert reads.NEVER_SENT in agents.sent_words(1, changed=None, log=None, log_bytes=0, since=None, off=True)


needs_git = pytest.mark.skipif(shutil.which("git") is None, reason="git is not on PATH")


def git_project(root: Path) -> Path:
    write(root, "src/app.py", "def serve():\n    return 'a line long enough to be a quote'\n")
    write(root, "notes/private.md", "the password is SECRET_IN_AN_IGNORED_FILE\n")
    write(root, "app.local", "TOKEN = 'SECRET_IN_AN_IGNORED_FILE'\n")
    write(root, ".gitignore", "notes/\n*.local\n")
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    return root


@needs_git
def test_a_file_git_ignores_is_never_read_and_never_found(tmp_path: Path):
    from samt.cli import with_ignores

    root = git_project(tmp_path / "project")
    asked = with_ignores(root, take(root))
    assert asked.ignored == frozenset({"notes/private.md", "app.local"})
    built = reads.shelf(root, asked)
    for path in ("notes/private.md", "app.local"):
        result = reads.read_file(built, path)
        assert result.refused == reads.IGNORED and "SECRET" not in result.text
    assert reads.read_file(built, "src/app.py").refused is None
    found = reads.search(built, "SECRET_IN_AN_IGNORED_FILE")
    assert "SECRET" not in found.text.replace("SECRET_IN_AN_IGNORED_FILE", "", 1)
    # Its name is still listed; only its text is held back.
    assert reads.list_dir(built, "notes").text.count("private.md") == 1


@needs_git
def test_a_shelf_never_told_what_git_ignores_serves_nothing_inside_a_work_tree(tmp_path: Path):
    root = git_project(tmp_path / "project")
    unasked = reads.shelf(root, take(root))
    assert unasked.in_git and unasked.ignored is None
    assert reads.read_file(unasked, "src/app.py").refused == reads.UNASKED
    # Outside a work tree there is nothing to ask, and a file is served as before.
    plain = tmp_path / "plain"
    write(plain, "src/app.py", "def serve():\n    return 'a line long enough to be a quote'\n")
    assert reads.read_file(reads.shelf(plain, take(plain)), "src/app.py").refused is None


def test_git_that_cannot_answer_withholds_and_a_dot_git_that_is_no_repository_does_not(monkeypatch, tmp_path: Path):
    import samt.cli

    root = tmp_path / "project"
    write(root, ".git/HEAD", "ref: refs/heads/main\n")
    monkeypatch.setattr(samt.cli.programs, "find", lambda name: "git")

    def answered(stderr: bytes):
        def run(argv, **options):
            # The folder's own fsmonitor is switched off on the command line.
            assert argv[:3] == ["git", "-c", "core.fsmonitor=false"] and options["env"]["LC_ALL"] == "C"
            return subprocess.CompletedProcess(argv, 128, b"", stderr)

        return run

    monkeypatch.setattr(subprocess, "run", answered(b"fatal: detected dubious ownership in repository at '/x'\n"))
    assert samt.cli.git_ignored(root, ["a.py"]) is None
    monkeypatch.setattr(subprocess, "run", answered(b"fatal: not a git repository (or any of the parent directories): .git\n"))
    assert samt.cli.git_ignored(root, ["a.py"]) == frozenset()


DUBIOUS = (
    b"fatal: detected dubious ownership in repository at '/mnt/c/Users/someone/project'\n"
    b"To add an exception for this directory, call:\n\n"
    b"\tgit config --global --add safe.directory /mnt/c/Users/someone/project\n"
)
"""What git says, under `LC_ALL=C`, for a repository another user owns: WSL's /mnt/c."""

TRUST_IT = "git config --global --add safe.directory /mnt/c/Users/someone/project"


def refusing_git(monkeypatch, root: Path, stderr: bytes = DUBIOUS) -> None:
    """`root` is a git work tree, and git refuses to say what it ignores
    there, as it does for a repository another user owns. Every other
    process runs as it would."""
    import samt.cli

    (root / ".git").mkdir(exist_ok=True)
    (root / ".git" / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")
    real_find, real_run = samt.cli.programs.find, subprocess.run
    monkeypatch.setattr(samt.cli.programs, "find", lambda name: "git" if name == "git" else real_find(name))

    def run(argv, *args, **options):
        if list(argv[:1]) == ["git"] and "check-ignore" in argv:
            return subprocess.CompletedProcess(argv, 128, b"", stderr)
        return real_run(argv, *args, **options)

    monkeypatch.setattr(subprocess, "run", run)


def test_git_that_cannot_answer_is_one_line_with_git_s_reason_and_its_fix(monkeypatch, tmp_path: Path):
    # Decided 2026-11-26: a run that reads nothing because git would not say
    # is said in one line, so the agents are not taken for broken.
    import samt.cli

    root = tmp_path / "project"
    write(root, "a.py", "x = 1\n")
    refusing_git(monkeypatch, root)
    ignored, line = samt.cli.git_answer(root, ["a.py"])
    assert ignored is None
    assert line == (
        f"{samt.cli.UNANSWERED} (detected dubious ownership in repository at '/mnt/c/Users/someone/project'); "
        f"to trust this folder: {TRUST_IT}"
    )
    assert "\n" not in line
    told = samt.cli.with_ignores(root, take(root))
    assert told.ignored is None and told.unasked == line
    # Not a field: no JSON a model reads carries it.
    assert "dubious" not in told.model_dump_json()
    # Any other refusal: git's first line, and the command that shows the rest.
    refusing_git(monkeypatch, root, b"fatal: unable to read index: Permission denied\nmore detail\n")
    assert samt.cli.git_answer(root, ["a.py"])[1] == (
        f"{samt.cli.UNANSWERED} (unable to read index: Permission denied); to see why: git -C {root} status"
    )
    # Git that answers, or no work tree at all: no line.
    refusing_git(monkeypatch, root, b"")
    monkeypatch.setattr(subprocess, "run", lambda argv, **options: subprocess.CompletedProcess(argv, 1, b"", b""))
    assert samt.cli.git_answer(root, ["a.py"]) == (frozenset(), None)
    plain = tmp_path / "plain"
    write(plain, "a.py", "x = 1\n")
    assert samt.cli.with_ignores(plain, take(plain)).unasked is None


@needs_git
def test_real_git_s_refusal_of_a_repository_another_user_owns_is_said_with_its_fix(monkeypatch, tmp_path: Path):
    # git's own switch for its ownership check: the repository is taken as
    # another user's, as WSL's /mnt/c or a shared drive can be. No system or
    # global config: every GitHub runner image trusts all folders
    # (`safe.directory = *`, in /etc/gitconfig on Ubuntu, --system on
    # Windows, --global on macOS), and git then never refuses (the first
    # public CI run, 2026-11-28).
    from samt.cli import with_ignores

    root = git_project(tmp_path / "project")
    (tmp_path / "empty.gitconfig").write_bytes(b"")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(tmp_path / "empty.gitconfig"))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setenv("GIT_TEST_ASSUME_DIFFERENT_OWNER", "1")
    told = with_ignores(root, take(root))
    assert told.ignored is None
    assert told.unasked.startswith("No file is read: git could not say which files it ignores here (detected dubious ownership in repository at ")
    assert told.unasked.endswith(f"; to trust this folder: git config --global --add safe.directory {root.resolve().as_posix()}")
    assert reads.read_file(reads.shelf(root, told), "src/app.py").refused == reads.UNASKED


@needs_git
def test_the_folder_s_own_fsmonitor_never_runs_when_git_is_asked(tmp_path: Path):
    # A folder can carry its own `.git/config`; `core.fsmonitor` names a
    # command git runs when it reads the index -- `git check-ignore` does.
    from samt.cli import git_ignored

    root = git_project(tmp_path / "project")
    marker = tmp_path / "fsmonitor-ran"
    command = f"{Path(sys.executable).as_posix()} -c \"open(r'{marker.as_posix()}', 'w').close()\""
    subprocess.run(["git", "-C", str(root), "config", "core.fsmonitor", command], check=True)
    subprocess.run(["git", "-C", str(root), "add", "src/app.py"], check=True, env={**os.environ, "GIT_OPTIONAL_LOCKS": "0"})
    marker.unlink(missing_ok=True)
    assert git_ignored(root, ["src/app.py", "app.local"]) == frozenset({"app.local"})
    assert not marker.exists()


def test_what_git_ignores_never_reaches_a_snapshot_s_json():
    # The chat's and the MCP server's `snapshot` are JSON a model reads: the
    # set is a private attribute, so they are byte for byte what they were.
    from samt.models import FileEntry, Snapshot

    told = Snapshot(root="p", files=[FileEntry(path="a.local")]).ignoring(frozenset({"a.local"}))
    assert told.ignored == frozenset({"a.local"})
    assert told.model_dump_json() == Snapshot(root="p", files=[FileEntry(path="a.local")]).model_dump_json()
