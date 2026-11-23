"""`samt --version` (step 5 of the plan, Q15).

A stranger's first command after an install is often `--version`, and a bug
report needs it. It prints `samt <version>` from the installed metadata and
exits 0; it reads no project, calls no model, writes nothing, and plain
`samt --version` at a terminal never opens the window. The package job in
CI runs the same from the installed wheel.
"""

from __future__ import annotations

import sys
import tomllib
from importlib import metadata
from pathlib import Path

import pytest

import samt.cli
from samt import history
from samt.cli import main

ROOT = Path(__file__).resolve().parents[1]
VERSION = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]


@pytest.fixture
def nothing_else(monkeypatch, tmp_path):
    """An empty folder as the working directory, and every door `--version`
    must not reach shut: the check's body, the window."""

    def shut(*args, **kwargs):
        raise AssertionError("--version reached a command's body")

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(samt.cli, "check_body", shut)
    monkeypatch.setattr(samt.cli, "watch_app", shut)
    monkeypatch.setattr(samt.cli.setup_module, "interactive", lambda: True)
    return tmp_path


def versioned(monkeypatch, capsys, *argv: str) -> str:
    monkeypatch.setattr(sys, "argv", ["samt", *argv])
    with pytest.raises(SystemExit) as exit_info:
        main()
    assert exit_info.value.code in (0, None)
    return capsys.readouterr().out


def test_samt_version_prints_the_installed_version_and_exits_0(monkeypatch, capsys, nothing_else):
    assert history.version() == VERSION
    assert versioned(monkeypatch, capsys, "--version") == f"samt {VERSION}\n"


@pytest.mark.parametrize(
    "argv",
    [["check", "--version"], [".", "--version"], ["--json", "--deep", "--version"], ["no-such-folder", "--version"]],
)
def test_every_spelling_of_the_check_says_the_version_before_reading_anything(monkeypatch, capsys, nothing_else, argv):
    assert versioned(monkeypatch, capsys, *argv) == f"samt {VERSION}\n"


def test_version_at_a_terminal_opens_no_window_and_writes_nothing(monkeypatch, capsys, nothing_else):
    versioned(monkeypatch, capsys, "--version")
    assert list(nothing_else.iterdir()) == []


def test_a_checkout_run_in_place_says_unknown(monkeypatch, capsys, nothing_else):
    def absent(name):
        raise metadata.PackageNotFoundError(name)

    monkeypatch.setattr(history.metadata, "version", absent)
    assert versioned(monkeypatch, capsys, "--version") == "samt unknown\n"
