"""The style rules of docs/boundaries/screens.md, pinned offline.

One file for the rules (the plan, Part 5): every screen a
command prints is captured here with scripted answers and replayed
fixtures, and the rules are asserted over all of them from one list. A
command's screen joins `SCREENS` when its conversion lands (Part 4, steps
3 to 8); until then the rules hold over what step 2 converted -- the two
refusals every paid door prints, the not-set-up message and the no-key
message -- and over `screen.py`'s own rendering. Two scans ratchet the
words that may not come back: the count of each internal word in the
source's string literals, and the count of `warning:` strings outside
`screen.py`, each pinned at today's number and allowed only to fall.
"""

import ast
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

import samt.cli
import samt.setup
from samt import screen
from samt.cli import (
    EXIT_NO_REPORT,
    agents_app,
    app,
    doctor_app,
    history_app,
    hooks_app,
    init_app,
    measure_app,
    mcp_app,
    next_app,
    seal_app,
    setup_app,
    sync_app,
    watch_app,
)
from samt.proposer import KEY_ENV
from test_cli import declared_options, plain
from test_proposer import sample_project

runner = CliRunner()

SRC = Path(samt.cli.__file__).parent


@pytest.fixture(autouse=True)
def _offline(monkeypatch):
    """No key and a terminal; no fake client stands where the SDK's would,
    so a door that reached `make_client` with a key would be the real one
    refusing. Every screen here is a refusal before anything is sent."""
    monkeypatch.delenv(KEY_ENV, raising=False)
    monkeypatch.setattr(samt.setup, "interactive", lambda: True)


@pytest.fixture
def planted(tmp_path: Path) -> Path:
    root, _, _ = sample_project(tmp_path)
    return root


def draft_project(tmp_path: Path) -> Path:
    """A folder with code and neither input file, for `samt init --write --draft`."""
    root = tmp_path / "fresh"
    (root / "src").mkdir(parents=True, exist_ok=True)
    (root / "src" / "app.py").write_bytes(b"def main():\n    pass\n")
    return root


# --- the screens converted so far: the two refusals, on every paid door -------------------

NO_KEY = "samt: no key for OpenRouter: none in the environment and none stored"
NOT_SET_UP = "samt: this folder is not set up for samt: run `samt setup {root}`"
FOUND = "  a key for Google Gemini is in the environment; no model is chosen for this folder"


def run_door(monkeypatch, name: str, root: Path) -> Any:
    """One paid command on `root`, refused before its first question."""
    if name == "samt .":
        return runner.invoke(app, [str(root)])
    if name == "samt . --deep":
        return runner.invoke(app, [str(root), "--deep"])
    if name == "samt agents":
        return runner.invoke(agents_app, [str(root)], input="y\n")
    if name == "samt next":
        return runner.invoke(next_app, [str(root)], input="y\n")
    if name == "samt measure":
        return runner.invoke(measure_app, [str(root)], input="y\n")
    if name == "samt seal":
        return runner.invoke(seal_app, [str(root), "1.1"])
    if name == "samt init --write --draft":
        return runner.invoke(init_app, [str(draft_project(root.parent)), "--write", "--draft"], input="a todo app\n\ny\n")
    raise AssertionError(name)


DOORS = ("samt .", "samt . --deep", "samt agents", "samt next", "samt measure", "samt seal", "samt init --write --draft")


@pytest.mark.parametrize("name", DOORS)
def test_no_key_anywhere_is_the_same_two_lines_on_every_paid_door(monkeypatch, planted: Path, name: str):
    # Decided 2026-10-21 with step 2: the first screen most new users see.
    # No `calling` line, one plain line saying what is missing, one line
    # saying the command that fixes it -- the shape of the not-set-up message.
    result = run_door(monkeypatch, name, planted)
    assert result.exit_code == EXIT_NO_REPORT, result.stderr
    lines = result.stderr.splitlines()
    root = draft_project(planted.parent) if name.startswith("samt init") else planted
    assert lines[0] == NO_KEY
    assert lines[1] == f"  run `samt setup {root}` at a terminal to store one, or set {KEY_ENV}"
    # Line prefixes, never a bare substring: tmp_path carries the test's name.
    assert len(lines) == 2 and not any(line.startswith(("samt: calling", "samt: note:")) for line in lines)
    assert_shape(lines[:2])


@pytest.mark.parametrize("name", [door for door in DOORS if not door.startswith("samt init")])
def test_a_key_for_another_program_is_the_same_two_lines_on_every_paid_door(monkeypatch, planted: Path, name: str):
    # Rule 7's test: a folder with no trust entry and no resolvable model --
    # GEMINI_API_KEY exported for Gemini CLI, nothing stored, no setup -- and
    # the first stderr line is identical across the commands. `samt init
    # --write --draft` prints the same two lines after the files it creates
    # (test_draft pins that the scaffold is kept), so it is not in this list.
    monkeypatch.setenv("GEMINI_API_KEY", "gm-test")
    result = run_door(monkeypatch, name, planted)
    assert result.exit_code == EXIT_NO_REPORT, result.stderr
    lines = result.stderr.splitlines()
    assert lines[0] == NOT_SET_UP.format(root=planted)
    assert lines[1] == FOUND
    assert "calling" not in result.stderr and "(no model" not in result.stderr
    assert_shape(lines[:2])


def test_the_draft_prints_the_not_set_up_lines_too(monkeypatch, tmp_path: Path):
    monkeypatch.setenv("GEMINI_API_KEY", "gm-test")
    root = draft_project(tmp_path)
    result = runner.invoke(init_app, [str(root), "--write", "--draft"], input="a todo app\n\ny\n")
    assert result.exit_code == EXIT_NO_REPORT, result.stderr
    lines = result.stderr.splitlines()
    at = lines.index(NOT_SET_UP.format(root=root))
    assert lines[at + 1] == FOUND
    assert_shape(lines[at : at + 2])


def assert_shape(lines: list[str]) -> None:
    """Rule 1 for a refusal: the prefix on the first line and on no other,
    every other line a body line indented two spaces; rule 10's width; rule
    8's words."""
    assert screen.prefixed(lines) == [lines[0]]
    assert all(line.startswith(screen.INDENT) and not line.startswith(screen.PREFIX) for line in lines[1:])
    assert [line for line in lines if screen.overwide(line)] == []
    assert [(line, screen.banned(line)) for line in lines if screen.banned(line)] == []


# --- the table of shared messages (rule 7) --------------------------------------------


def test_said_holds_the_plans_messages_and_fills_them():
    assert set(screen.SAID) == {"not_set_up", "no_key", "needs_terminal", "paused", "not_run", "nothing_to_do"}
    assert screen.said("not_set_up", root="C:/proj") == "this folder is not set up for samt: run `samt setup C:/proj`"
    assert screen.said("no_key", provider="OpenRouter", root="C:/proj", variable="OPENROUTER_API_KEY") == (
        "no key for OpenRouter: none in the environment and none stored\n"
        "  run `samt setup C:/proj` at a terminal to store one, or set OPENROUTER_API_KEY"
    )
    assert screen.said("needs_terminal", command="agents") == (
        "samt agents spends money and asks first, so it needs a person at a terminal"
    )
    assert screen.said("paused") == "paused: nothing automatic runs until `samt resume`"
    assert screen.said("not_run") == "not run; nothing spent"
    assert screen.said("nothing_to_do", file="PROJECT_STATE.md") == "PROJECT_STATE.md: nothing to do"
    with pytest.raises(KeyError):
        screen.said("no such situation")
    for text in screen.SAID.values():
        assert screen.banned(text) == [] and not text.startswith(screen.PREFIX)


def test_a_warning_is_the_prefix_and_the_text_and_the_registry_is_clean():
    assert screen.warning("x could not be read") == "samt: warning: x could not be read"
    for text in screen.WARNINGS:
        assert screen.banned(text) == [] and not text.startswith(screen.PREFIX)


# --- the screen's shape (rules 1, 3 and 5) --------------------------------------------


def test_a_screen_is_a_title_four_items_and_the_question_last():
    # The `samt .` mockup of the plan, Part 2, rendered from its
    # four items: the labels in one column, the text and its continuation
    # aligned under it, the title at column 0, the question last.
    shown = screen.Screen(
        "samt .: checks FINAL_RESULT.md against the disk",
        items=(
            screen.Item("Does", "proposes evidence for 3 criteria, 1 model call; code judges it"),
            screen.Item("Model", "openai/gpt-6-luna (the measured default) on OpenRouter (https://openrouter.ai/api/v1)"),
            screen.Item("Sent", "the file tree and symbol names, never file contents"),
            screen.Item("Cost", "under a cent, priced by the provider; today $0.00 so far"),
        ),
        question="Send this to OpenRouter? [y/N]",
    )
    assert shown.lines() == (
        "samt .: checks FINAL_RESULT.md against the disk",
        "  Does:   proposes evidence for 3 criteria, 1 model call; code judges it",
        "  Model:  openai/gpt-6-luna (the measured default) on OpenRouter",
        "          (https://openrouter.ai/api/v1)",
        "  Sent:   the file tree and symbol names, never file contents",
        "  Cost:   under a cent, priced by the provider; today $0.00 so far",
        "Send this to OpenRouter? [y/N]",
    )
    assert shown.render() == "\n".join(shown.lines())
    assert screen.LABELS == ("Does", "Model", "Sent", "Cost") and screen.COLUMN == 10
    assert all(not screen.overwide(line) for line in shown.lines())
    assert screen.prefixed(shown.lines()) == []


def test_a_screen_without_a_question_and_a_section_wrap_their_body():
    long = "the part samt keeps: 5 files in 1 directory (was 4), 2 .py (was 1), src/ now 2 files, and nothing else changed"
    shown = screen.Screen("samt sync would update PROJECT_STATE.md (nothing written; pass --write)", body=(long,))
    lines = shown.lines()
    assert lines[0].startswith("samt sync would") and len(lines) == 3
    assert all(line.startswith("  ") and len(line) <= screen.WIDTH for line in lines[1:])
    assert " ".join(line.strip() for line in lines[1:]) == long
    result = screen.Section("Result", ("1 Done line in PROJECT_STATE.md is contradicted by the disk (2.1).", "Phase 2 of 2; 2 of 3 criteria met."))
    assert result.lines() == (
        "Result",
        "  1 Done line in PROJECT_STATE.md is contradicted by the disk (2.1).",
        "  Phase 2 of 2; 2 of 3 criteria met.",
    )
    assert result.render() == "\n".join(result.lines())


# --- width (rule 10) -----------------------------------------------------------------------


def test_the_width_rule_excuses_one_whole_path_or_model_id_and_nothing_else():
    assert not screen.overwide("x" * screen.WIDTH)
    assert screen.overwide("word " * 20)  # 100 columns of short words: break between them
    path = "C:\\Users\\someone\\AppData\\Local\\Temp\\pytest-of-someone\\pytest-1819\\test_a_long_name0"
    assert not screen.overwide(f"  run `samt setup {path}` at a terminal to store one, or set OPENROUTER_API_KEY")
    assert not screen.overwide(f"samt: calling {'a' * 90}: 1 model call")
    assert screen.overwide(f"  {path} and then enough further words after it that the rest of the line, alone, is too wide")
    assert screen.wrap("a b", first="samt: ") == ["samt: a b"]
    assert screen.wrap("x" * 100) == ["  " + "x" * 100]  # a long word stays whole


# --- numbers, money and dates (rule 9) ----------------------------------------------------


def test_numbers_money_and_moments_read_as_the_plan_says():
    assert screen.count(74445) == "74,445" and screen.count(12) == "12"
    assert screen.money(0.157096) == "$0.16" and screen.money(1.9) == "$1.90" and screen.money(0.0) == "$0.00"
    assert screen.money(0.0009) == "under a cent" and screen.money(0.0049) == "under a cent"
    assert screen.moment("2026-10-21T09:15:02Z") == "2026-10-21 09:15Z"
    assert screen.plural(1, "attempt") == "1 attempt" and screen.plural(2, "attempt") == "2 attempts"
    assert screen.plural(1200, "file") == "1,200 files" and screen.plural(0, "entry", "entries") == "0 entries"


# --- the user's words (rule 8) -------------------------------------------------------------


def test_banned_finds_whole_words_only():
    assert screen.banned("the judge's row of the providers table") == ["row"]
    assert screen.banned("an arrow, rows, a paired line, a repair, outstanding, the gatekeeper") == []
    assert screen.banned("the pair cleared the bar; its standing; past the gate") == ["pair", "standing", "gate"]
    assert screen.banned("P1 says so; the checks' 0; off a terminal") == ["the checks'", "P1", "off a terminal"]
    assert screen.banned("gpt-p1 is a model id") == []
    assert set(screen.NEVER_ON_SCREEN) >= {"pair", "standing", "row", "gate", "derived block", "sealed read rule", "the checks'", "P1", "destination", "off a terminal", "proven error", "raised error"}


def literals(tree: ast.AST) -> list[str]:
    """Every string literal that is not a docstring: an f-string's constant
    parts included, a module's, class's, function's or constant's doc not --
    a docstring is read by a developer, never printed."""
    docs = {
        id(node.value)
        for node in ast.walk(tree)
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str)
    }
    return [
        node.value
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docs
    ]


SOURCE_WORDS_TODAY = {"derived block": 5, "sealed read rule": 1, "the checks'": 4, "off a terminal": 1}
"""The internal words that appear in no prompt a model reads, counted in
the source's string literals on 2026-10-21 (step 2). Each conversion
lowers its number; none may rise."""

WARNING_STRINGS_TODAY = 25
"""`warning:` strings outside `screen.py` on 2026-10-21: every one a
print site that becomes `screen.warning` as its command is converted."""


def test_no_new_line_brings_an_internal_word_back_into_the_source():
    counts = {word: 0 for word in SOURCE_WORDS_TODAY}
    warnings = 0
    for path in sorted(SRC.glob("*.py")):
        if path.name == "screen.py":
            continue
        texts = literals(ast.parse(path.read_text(encoding="utf-8")))
        for word in counts:
            counts[word] += sum(text.lower().count(word) for text in texts)
        warnings += sum(text.count("warning:") for text in texts)
    for word, today in SOURCE_WORDS_TODAY.items():
        assert counts[word] <= today, (word, counts[word], "lower the pin when a conversion removes one; never raise it")
    assert warnings <= WARNING_STRINGS_TODAY, (warnings, "a new warning is printed through screen.warning")


HELP_WORDS_TODAY: dict[str, tuple[str, ...]] = {
    "samt": (),
    "samt agents": ("row", "the checks'"),
    "samt next": ("the checks'",),
    "samt measure": ("pair", "standing", "row", "destination"),
    "samt init": ("derived block", "off a terminal"),
    "samt sync": (),
    "samt doctor": (),
    "samt history": ("row",),
    "samt hooks": (),
    "samt setup": ("standing", "off a terminal"),
    "samt watch": (),
    "samt seal": (),
    "samt mcp": (),
}
"""The internal words in each command's `--help` on 2026-10-21 (rule 12).
A conversion empties its command's row; a row never grows."""

APPS = {
    "samt": app,
    "samt agents": agents_app,
    "samt next": next_app,
    "samt measure": measure_app,
    "samt init": init_app,
    "samt sync": sync_app,
    "samt doctor": doctor_app,
    "samt history": history_app,
    "samt hooks": hooks_app,
    "samt setup": setup_app,
    "samt watch": watch_app,
    "samt seal": seal_app,
    "samt mcp": mcp_app,
}


@pytest.mark.parametrize("name", sorted(APPS))
def test_no_internal_word_reaches_a_help_text_beyond_todays(name: str):
    text = plain(runner.invoke(APPS[name], ["--help"]).output)
    assert set(screen.banned(text)) <= set(HELP_WORDS_TODAY[name]), (name, screen.banned(text))


# --- `--details` (rule 4) --------------------------------------------------------------------


def test_details_is_one_visible_flag_on_the_six_commands_and_nowhere_else():
    # Decided 2026-10-21 (question 3): the flag is `--details`, on `samt .`,
    # `samt agents`, `samt next`, `samt measure`, `samt init` and `samt sync`.
    # Plumbed now; a command's screen reads it once that screen is converted.
    six = {"samt", "samt agents", "samt next", "samt measure", "samt init", "samt sync"}
    for name, each in APPS.items():
        assert declared_options(each).get("--details") is (True if name in six else None), name
    help_text = plain(runner.invoke(app, ["--help"]).output)
    assert "--details" in help_text and "folds away" in help_text
    assert screen.banned(samt.cli.DetailsOption.__metadata__[0].help) == []
