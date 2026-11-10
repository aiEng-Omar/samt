"""The short help (step 2 of the plan, item 6).

`samt --help`, `samt -h` and `samt help` print one short screen in
`screen.py`'s shape that names every command `main` dispatches; `samt check
--help` keeps the check's full text. Until then `samt --help` printed the
check's ninety lines and named no other command, and `samt help` read
`help` as a folder.
"""

import ast
import inspect
import sys

import pytest
from typer.testing import CliRunner

import samt.cli
from samt import screen
from samt.cli import app, main, short_help

runner = CliRunner()


def dispatched() -> list[str]:
    """Every first word `main` sends to a command of its own, read from its
    source: `sys.argv[1:2] == ["<name>"]`."""
    tree = ast.parse(inspect.getsource(main).lstrip())
    names = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Compare) and isinstance(node.comparators[0], ast.List):
            values = [each.value for each in node.comparators[0].elts if isinstance(each, ast.Constant)]
            if len(values) == 1 and not values[0].startswith("-") and values[0] != "help":
                names.append(values[0])
    return names


def printed(monkeypatch, capsys, *argv: str) -> str:
    monkeypatch.setattr(sys, "argv", ["samt", *argv])
    main()
    return capsys.readouterr().out


@pytest.mark.parametrize("asked", [["--help"], ["-h"], ["help"]])
def test_samt_help_dash_h_and_help_print_the_same_short_screen(monkeypatch, capsys, asked):
    assert printed(monkeypatch, capsys, *asked) == short_help()


def test_the_short_help_fits_25_lines_and_80_columns_and_keeps_the_screens_shape():
    lines = short_help().splitlines()
    assert len(lines) < 25
    assert all(len(line) <= screen.WIDTH for line in lines)
    assert lines[0].startswith("samt: ")
    for line in lines[1:]:
        assert line == "" or line.startswith(screen.INDENT) or line in ("Start", "Every day", "More"), line
        assert not screen.banned(line), line


def test_every_command_main_dispatches_is_named_and_no_demo_exists():
    names = dispatched()
    assert {"agents", "next", "check", "init", "setup", "watch", "mcp", "measure"} <= set(names)
    words = set(short_help().replace("·", " ").split())
    for name in names:
        assert name in words, name
    assert "demo" not in names and "demo" not in words
    assert not hasattr(samt.cli, "demo_app")


def test_samt_check_help_keeps_the_checks_full_text():
    text = runner.invoke(app, ["--help"], terminal_width=100).output
    assert "--deep" in text and "--observe" in text and "Exit codes" in text
    assert len(text.splitlines()) > 40
