"""`--details` on a command's result in the window (step 16 of
the plan).

The window never types the flag: a command run in a pane prints what it
prints without it, and hands the window beside it what `--details` would
have printed in its place (`cli.Talk.keep`). The pane keeps those lines
beneath the line they belong under -- a count line, marked `▸` once the run
ends -- and Enter opens them. These tests pin, in order: that the terminal's
bytes do not change; where a kept line goes (`watch.Talked.kept`) and how the
pane draws it (`watch.conversation_rows`); that what the window keeps for a
run is exactly what `--details` adds to it, command by command; and the keys,
on the Agents pane, the Report tab and the Home pane.
"""

import re
import sys
from collections import Counter
from pathlib import Path

import pytest
from test_chat import ScriptedClient
from test_cli import use_client
from test_cli_agents import agents_run
from test_cli_next import next_run, planted_like
from test_proposer import KEY_ENV, sample_project
from test_watch import (
    BALANCED,
    PALETTE,
    _questions_take_enter_at_once,  # noqa: F401 -- an autouse fixture
    agents_client,
    agents_keyed,  # noqa: F401 -- a fixture
    answer_setup,
    finished,
    frame,
    investigate_row,
    make_app,
    reached,
    run_agents_row,
    settle,
)
from typer.testing import CliRunner

import samt.cli
import samt.measure
import samt.setup
import samt.trust
import samt.views
import samt.watch
from samt.cli import EXIT_OK, Talk, app as check_app, init_app, measure_app
from samt.proposer import MODEL_ENV
from samt.report import MODEL_WROTE, render_text
from samt.screen import Breaks
from samt.setup import read_line
from samt.views import DETAILS_NOT_KEPT, KEPT_RUNS, flat, outline, wrote_keys
from samt.watch import FOLD_MARK, COUNT_ENTER, Talked, Tier, Transcript, conversation_rows, talk_lines

runner = CliRunner()


# --- the terminal: the same bytes, with the flag and without -------------------------


class Printed:
    """A `Talk` that keeps what it was told to print, in order, with or
    without a `keep` -- the terminal's has none."""

    def __init__(self, keeping: bool) -> None:
        self.out: list[str] = []
        self.kept: list[tuple[str, str]] = []
        self.keeping = keeping

    def say(self, *objects: object, sep: str | None = " ", end: str | None = "\n", file=None, flush: bool = False) -> None:
        self.out.append((" " if sep is None else sep).join(str(each) for each in objects) + ("\n" if end is None else end))

    def talk(self) -> Talk:
        return Talk(
            ask=lambda prompt: (self.out.append(prompt), "y")[1],
            say=self.say,
            ask_secret=lambda prompt: "",
            tty=True,
            keep=(lambda plain, full: self.kept.append((plain, full))) if self.keeping else None,
        )


def test_at_a_terminal_without_the_flag_only_the_plain_text_is_printed_and_nothing_is_kept():
    printed = Printed(keeping=False)
    talk = printed.talk()
    talk.either(False, "plain", "full", file=sys.stderr)
    talk.more(False).say("only under --details")
    talk.more(False).tell("only under --details too")
    assert talk.ask_either(False, "screen\nquestion? ", "screen\nmore\nquestion? ") == "y"
    assert printed.out == ["plain\n", "screen\nquestion? "]


def test_under_the_flag_the_full_text_is_printed_and_nothing_is_kept():
    printed = Printed(keeping=True)
    talk = printed.talk()
    talk.either(True, "plain", "full", file=sys.stderr)
    talk.more(True).say("only under --details")
    talk.ask_either(True, "screen\nquestion? ", "screen\nmore\nquestion? ")
    assert printed.out == ["full\n", "only under --details\n", "screen\nmore\nquestion? "]
    assert printed.kept == []


def test_in_the_window_the_plain_text_is_printed_and_the_full_kept_beside_it():
    printed = Printed(keeping=True)
    talk = printed.talk()
    talk.either(False, "plain", "full", kept="arranged", file=sys.stderr)
    talk.more(False).say("only under --details")
    talk.ask_either(False, "screen\nquestion? ", "screen\nmore\nquestion? ")
    # A screen asked as one prompt: its lines said, what --details adds kept,
    # then the question alone -- what `ask(plain)` shows in a pane.
    assert printed.out == ["plain\n", "screen\n", "question? "]
    assert printed.kept == [("plain\n", "arranged\n"), ("", "only under --details\n"), ("screen\n", "screen\nmore\n")]


# --- where a kept line goes, and how the pane draws it ---------------------------------


def talked(*lines: str) -> Talked:
    found = Talked(command="samt x")
    for line in lines:
        found.said(line + "\n")
    return found


def test_a_line_details_adds_is_kept_beneath_the_line_before_it():
    found = talked("title")
    found.said("  one\n  two\n")
    found.kept("  one\n  two\n", "  one\n  more\n  two\n  last\n")
    assert found.folds == {1: ("  more",), 2: ("  last",)}
    assert found.count_lines() == [1, 2]


def test_a_line_details_puts_in_another_s_place_is_kept_beneath_that_line():
    found = talked("Result")
    found.said("  --details shows each run.\n")
    found.kept("  --details shows each run.\n", "  run 1: fine\n  run 2: fine\n")
    assert found.folds == {1: ("  run 1: fine", "  run 2: fine")}


def test_with_nothing_said_a_kept_line_is_beneath_the_line_said_last_and_blocks_on_one_line_add_up():
    found = talked("The agents", "  conformance  read 1 file")
    found.kept("", "      conformance 1/5: read a.py\n")
    found.kept("", "      conformance 2/5: read b.py\n")
    assert found.folds == {1: ("      conformance 1/5: read a.py", "      conformance 2/5: read b.py")}


def test_a_count_line_opens_and_closes_and_the_chat_sees_what_is_open():
    found = talked("Result", "  4 of 5 files were read by no agent.", "  Recorded")
    found.kept("", "")  # nothing to keep keeps nothing
    found.folds = {1: ("  not read: 4 of 5",)}
    found.ended(0)
    assert found.selected == 1  # the last count line, nearest the result's end
    assert found.seen() == found.shown()
    found.toggled(1)
    assert found.seen() == ["samt x", "Result", "  4 of 5 files were read by no agent.", "  not read: 4 of 5", "  Recorded"]
    found.toggled(1)
    assert found.opened == set()


def test_the_mark_is_on_the_sentence_s_first_line_and_nothing_is_marked_while_it_runs():
    found = talked("Result")
    breaks = Breaks()
    breaks.broken.add(("  The checks: 1 Done line contradicted (2.1), 1 of 3 criteria not met (2.1);", "  phase 2 of 2"))
    found.breaks = breaks
    found.said("  The checks: 1 Done line contradicted (2.1), 1 of 3 criteria not met (2.1);\n  phase 2 of 2\n")
    found.folds = {2: ("Current phase: 2 of 2",)}
    assert [row.text for row in conversation_rows(found, 100)] == found.shown()  # running: nothing marked
    found.ended(0)
    rows = conversation_rows(found, 100)
    assert [row.text for row in rows] == [
        "samt x",
        "Result",
        f"{FOLD_MARK[False]} The checks: 1 Done line contradicted (2.1), 1 of 3 criteria not met (2.1);",
        "  phase 2 of 2",
    ]
    assert rows[2].count == 2 and rows[3].of == 2
    found.toggled(2)
    rows = conversation_rows(found, 100)
    assert rows[2].text.startswith(FOLD_MARK[True]) and rows[-1] == samt.watch.TalkRow("Current phase: 2 of 2", kept=True, of=2)
    # At a narrower width the sentence is one unit, marked once.
    narrow = conversation_rows(found, 50)
    assert sum(1 for row in narrow if row.count is not None) == 1


def test_only_a_count_line_after_the_last_answer_is_the_result_s():
    found = talked("screen", "  Cost:   at most $0.01")
    found.folds = {1: ("  how it was counted",)}
    found.asked("Send it? [y/N] ", False)
    found.answered("n")
    found.said("samt: not run; nothing spent" + chr(10))
    assert found.count_lines() == [1] and found.result_counts() == []
    found.folds[3] = ("  dropped by code: a finding",)
    assert found.result_counts() == [3]


def test_the_investigator_s_kept_lines_are_each_sentence_once():
    found = talked("screen", "  Cost:   at most $0.01")
    found.folds = {1: ("  a note", "  a note"), 2: ("  deep 1/5: read a.py",)}
    found.said("again\n")
    assert found.kept_lines() == ["a note", "deep 1/5: read a.py"]


# --- what the window keeps is what --details adds --------------------------------------


class Window:
    """A command's body run as the window runs it -- every line and question
    into a `Talked`, what `--details` would add kept beside it -- or, with
    `details`, as the terminal runs it under the flag, into a `Talked` too, so
    the two runs are read the same way (`Bridge`'s order: a line, then what
    is kept beside it)."""

    def __init__(self, keeping: bool) -> None:
        self.talked = Talked(command="samt")
        self.keeping = keeping

    def say(self, *objects: object, sep: str | None = " ", end: str | None = "\n", file=None, flush: bool = False) -> None:
        self.talked.said((" " if sep is None else sep).join(str(each) for each in objects) + ("\n" if end is None else end))

    def ask(self, prompt: str) -> str:
        self.talked.asked(prompt, False)
        try:
            answer = read_line("")
        except EOFError:
            self.talked.answered(None)
            raise
        self.talked.answered(answer)
        return answer

    def talk(self) -> Talk:
        return Talk(
            ask=self.ask,
            say=self.say,
            ask_secret=lambda prompt: "",
            tty=True,
            keep=self.talked.kept if self.keeping else None,
        )


def _same(lines, roots: list[Path]) -> list[str]:
    """Two runs in two folders, seconds apart: each folder's path, every
    digest and every digit taken out of what names a moment or a file."""
    out = []
    for line in lines:
        for root in roots:
            line = line.replace(str(root), "<root>")
        line = re.sub(r"[0-9a-f]{12,}", "<id>", line)
        out.append(re.sub("[0-9]", "0", line))
    return out


def kept_against_details(monkeypatch, tmp_path: Path, run) -> tuple[Counter, Counter]:
    """`run(root)` twice, each in its own folder and config directory: under
    `--details` at a terminal, and as the window runs it. Returns what
    `--details` adds to the window's lines, and what the window kept."""
    shown: dict[bool, Talked] = {}
    roots: list[Path] = []
    for keeping in (False, True):
        where = tmp_path / ("window" if keeping else "terminal")
        monkeypatch.setattr(samt.trust, "config_dir", lambda where=where: where / "config")
        window = Window(keeping)
        monkeypatch.setattr(samt.cli, "at_terminal", window.talk)
        run(where, details=not keeping)
        roots.append(where)  # the project and the config directory are under it
        shown[keeping] = window.talked
    window = shown[True]
    assert window.folds, "the window kept nothing"
    full = Counter(_same(shown[False].lines, roots))
    plain = Counter(_same(window.lines, roots))
    kept = Counter(_same([line for at in window.count_lines() for line in window.folds[at]], roots))
    return full - plain, kept


@pytest.fixture
def at_a_terminal(monkeypatch):
    monkeypatch.setattr(samt.setup, "interactive", lambda: True)
    monkeypatch.setenv(KEY_ENV, "sk-or-test-not-a-real-key")
    monkeypatch.delenv(MODEL_ENV, raising=False)
    monkeypatch.setattr(samt.measure, "AGENTS_MEASURED", {})


def test_the_agents_run_keeps_exactly_what_details_adds(monkeypatch, tmp_path: Path, at_a_terminal):
    def run(where: Path, details: bool) -> Path:
        root, _, _ = sample_project(where / "shop")
        result = agents_run(monkeypatch, root, *(["--details"] if details else []))
        assert result.exit_code == EXIT_OK, result.stderr
        return root

    added, kept = kept_against_details(monkeypatch, tmp_path, run)
    assert added == kept
    # The report, the rounds, the files listed, the unread block among them.
    assert any(line.startswith("Phase 0 -- ") for line in kept) and any("conformance 0/0:" in line for line in kept)
    assert any("not read: of 0 files listed" in line for line in kept)


def test_samt_next_keeps_exactly_what_details_adds(monkeypatch, tmp_path: Path, at_a_terminal):
    def run(where: Path, details: bool) -> Path:
        root = planted_like(where / "shop")
        result = next_run(monkeypatch, root, *(["--details"] if details else []), answers="y\na\nd\n")
        assert result.exit_code == EXIT_OK, result.stderr
        return root

    added, kept = kept_against_details(monkeypatch, tmp_path, run)
    assert added == kept
    assert any("stored in <root>" in line or "stored in" in line for line in kept)


def test_samt_measure_keeps_exactly_what_details_adds(monkeypatch, tmp_path: Path, at_a_terminal):
    from golden.test_golden import completion_for

    names = [name for name in samt.measure.goldens() if name not in samt.measure.EXCLUDED | {"detached", "hollow", "lost", "sealed"}]

    def run(where: Path, details: bool) -> Path:
        where.mkdir(parents=True)
        use_client(monkeypatch, ScriptedClient(*(completion_for(name) for name in names)))
        result = runner.invoke(measure_app, [str(where), "--layer", "plain", "--runs", "1", *(["--details"] if details else [])], input="y\n")
        assert result.exit_code == EXIT_OK, result.stderr
        return where

    added, kept = kept_against_details(monkeypatch, tmp_path, run)
    assert added == kept
    assert any(line.strip().startswith("the checks, run 0:") for line in kept)


def test_the_investigator_keeps_exactly_what_details_adds(monkeypatch, tmp_path: Path, at_a_terminal):
    from test_cli_deep import OBSERVING

    def run(where: Path, details: bool) -> Path:
        root, _, _ = sample_project(where / "shop")
        use_client(monkeypatch, ScriptedClient(*OBSERVING))
        result = runner.invoke(check_app, [str(root), "--deep", "--observe", "--timeout", "5", *(["--details"] if details else [])])
        assert result.exit_code == 1, result.stderr
        return root

    added, kept = kept_against_details(monkeypatch, tmp_path, run)
    # The report is the Phases pane's, opened claim by claim (below), and the
    # command line prints it on stdout here: the rest is what was kept.
    report = Counter(line for line in added if "the model wrote: " in line or line.strip().startswith("claim: "))
    assert added - report == kept
    assert any("deep 0/0:" in line for line in kept)


@pytest.mark.usefixtures("asked_as_before")  # the offer as asked on a folder already set up
def test_the_draft_s_offer_keeps_exactly_what_details_adds(monkeypatch, tmp_path: Path, at_a_terminal):
    from test_draft import drafted, question

    def run(where: Path, details: bool) -> Path:
        where.mkdir(parents=True)
        use_client(monkeypatch, ScriptedClient(question(), drafted()))
        result = runner.invoke(
            init_app, [str(where), "--write", *(["--details"] if details else [])], input="n\ny\na todo app\nweb only\ny\nnone\n"
        )
        assert result.exit_code == EXIT_OK, result.stderr
        return where

    shown: dict[bool, Talked] = {}
    for keeping in (False, True):
        where = tmp_path / ("window" if keeping else "terminal")
        monkeypatch.setattr(samt.trust, "config_dir", lambda where=where: where / "config")
        window = Window(keeping)
        monkeypatch.setattr(samt.cli, "at_terminal", window.talk)
        run(where / "notes", details=not keeping)
        shown[keeping] = window.talked
    roots = [tmp_path / "terminal", tmp_path / "window"]
    full = Counter(_same(shown[False].lines, roots))
    plain = Counter(_same(shown[True].lines, roots))
    kept = Counter(_same([line for at in shown[True].count_lines() for line in shown[True].folds[at]], roots))
    assert kept and full - plain == kept
    # The offer's question is still asked on its own line, after its screen.
    assert any(line.startswith("Draft FINAL_RESULT.md now? Enter is no [y/N] y") for line in shown[True].lines)


def test_samt_sync_write_keeps_nothing_since_details_adds_nothing_to_it(tmp_path: Path):
    from test_watch import behind_on_disk

    from samt.cli import sync_body

    root, _, _ = sample_project(tmp_path / "p")
    behind_on_disk(root)
    window = Window(keeping=True)
    samt.cli.converse(lambda talk: sync_body(root, write=True, details=False, talk=talk), window.talk())
    assert window.talked.lines and window.talked.folds == {}


# --- the keys: the Agents pane ---------------------------------------------------------


@pytest.mark.anyio
@pytest.mark.parametrize("size", [(100, 30), (80, 24)])
async def test_after_the_agents_run_focus_is_on_its_count_lines_and_enter_opens_each(tmp_path: Path, monkeypatch, agents_keyed, size):
    root, _, _ = sample_project(tmp_path / "b")
    agents_client(monkeypatch)
    app, calls, _ = make_app(root, typed_timeout=5)
    async with app.run_test(size=size) as pilot:
        await settle(app, pilot, lambda: finished(app, Tier.LOOK) == 1)
        await run_agents_row(app, pilot)
        await reached(app, pilot, lambda: app.session.waiting is not None)
        await answer_setup(app, pilot, ["y"], screen="agents")
        talked = app.session.talks["agents"]
        counts = talked.count_lines()
        assert counts and talked.selected == counts[-1]
        # Focus on the result's count lines, the last marked, the keys said.
        await reached(app, pilot, lambda: isinstance(app.focused, Transcript))
        assert samt.watch.hints(app.session, counting=True).startswith(COUNT_ENTER)
        await reached(app, pilot, lambda: COUNT_ENTER in frame(app)[0].replace("\n", " ") or COUNT_ENTER.split("  ")[0] in frame(app)[0])
        colours = frame(app)[1]
        # ↑ walks back through the count lines; at the first it scrolls instead.
        for at in reversed(counts[:-1]):
            await pilot.press("up")
            assert talked.selected == at
        await pilot.press("up")
        assert talked.selected == counts[0]
        # Enter opens what --details would have printed there; it is on screen.
        await pilot.press("enter")
        await pilot.pause(0.2)
        assert talked.opened == {counts[0]}
        rows = [row.split("│", 1)[-1] for row in frame(app)[0].splitlines()]
        first = talked.folds[counts[0]][0].strip()
        assert any(first[:40] in row for row in rows), "\n".join(rows)
        assert FOLD_MARK[True] in "".join(rows)
        colours |= frame(app)[1]
        # The chat is handed what is open, as the pane shows it.
        assert first in " ".join(talk_lines(app.session, "agents"))
        await pilot.press("enter")
        assert talked.opened == set()
        # ↓ to the last -- and once more, which scrolls -- then the report
        # beneath the checks' line, opened in view.
        for _ in counts:
            await pilot.press("down")
        assert talked.selected == counts[-1]
        await pilot.press("enter")
        await pilot.pause(0.2)
        rows = frame(app)[0]
        assert "Current phase:" in rows and talked.opened == {counts[-1]}
        colours |= frame(app)[1]
        # Escape: back to the sidebar, as from any pane.
        await pilot.press("escape")
        assert app.focused is app.query_one("#sidebar")
    assert colours <= PALETTE, sorted(colours - PALETTE)
    assert calls == []


@pytest.mark.anyio
async def test_a_stored_result_from_before_the_window_says_its_details_were_not_kept(tmp_path: Path, monkeypatch, agents_keyed):
    from test_watch import pane_lines

    root, _, _ = sample_project(tmp_path / "b")
    agents_client(monkeypatch)
    assert agents_run(monkeypatch, root).exit_code == EXIT_OK  # stored at a terminal, then the window opens
    agents_client(monkeypatch)
    app, calls, _ = make_app(root, typed_timeout=5)
    async with app.run_test(size=(100, 30)) as pilot:
        await settle(app, pilot, lambda: finished(app, Tier.LOOK) == 1)
        assert DETAILS_NOT_KEPT in pane_lines(app.session, "agents")
        await run_agents_row(app, pilot)
        await reached(app, pilot, lambda: app.session.waiting is not None)
        await answer_setup(app, pilot, ["y"], screen="agents")
        await reached(app, pilot, lambda: isinstance(app.focused, Transcript))
        # This window's run has its count lines: the line is not said.
        assert DETAILS_NOT_KEPT not in pane_lines(app.session, "agents")


# --- the keys: the Report tab ---------------------------------------------------------


def test_the_outline_opens_each_claim_s_sentence_and_all_open_is_the_report_under_details(tmp_path: Path):
    from test_watch import judged

    from test_watch import CLAIMS

    root, _, _ = sample_project(tmp_path / "shop")
    # One claim whose sentence is the model's own, beside code's words.
    claims = [CLAIMS[0].model_copy(update={"statement": "the model's own sentence about the claim"}), *CLAIMS[1:]]
    report = judged(root, claims).report
    keys = wrote_keys(report)
    assert keys
    def once(lines: list[str]) -> list[str]:
        # The window says each failed check's wording once under its claim
        # (2026-11-21); the report printed both checks of one missing file.
        return [line for at, line in enumerate(lines) if not (at and line.lstrip().startswith("- ") and line == lines[at - 1])]

    plain = once(render_text(report).splitlines())
    full = once(render_text(report, details=True).splitlines())
    body = lambda nodes: flat(nodes)  # noqa: E731
    assert body(outline(report, None)) == plain[plain.index(next(line for line in plain if line.startswith("Phase "))) :]
    opened = body(outline(report, None, keys))
    assert opened == [line for line in full[full.index(next(line for line in full if line.startswith("Phase "))) :] if not line.strip().startswith("claim: ")]
    one = sorted(keys)[0]
    assert sum(MODEL_WROTE in line for line in body(outline(report, None, {one}))) == 1


@pytest.mark.anyio
async def test_after_the_investigator_its_kept_lines_open_from_a_third_row_and_a_claim_opens_its_sentence(tmp_path: Path, monkeypatch):
    from test_cli_deep import OBSERVING

    root, _, _ = sample_project(tmp_path / "b")
    use_client(monkeypatch, ScriptedClient(*OBSERVING))
    app, calls, _ = make_app(root, typed_timeout=5)
    async with app.run_test(size=(100, 40)) as pilot:
        await settle(app, pilot, lambda: finished(app, Tier.LOOK) == 1)
        await investigate_row(app, pilot)
        await reached(app, pilot, lambda: app.session.waiting is not None)
        await answer_setup(app, pilot, ["y"], screen="report")
        rows = app.query_one("#report-rows")
        await reached(app, pilot, lambda: len(rows.children) == 3)
        talked = app.session.talks["report"]
        row = rows.children[2].todo
        assert row.runs == KEPT_RUNS and row.words.startswith(FOLD_MARK[False]) and row.more == ()
        rows.focus()
        rows.index = 2
        await pilot.press("enter")
        await reached(app, pilot, lambda: rows.children[2].todo.more == tuple(talked.kept_lines()))
        assert rows.children[2].todo.words.startswith(FOLD_MARK[True])
        assert any("deep 1/5:" in line for line in talked.kept_lines())
        colours = frame(app)[1]
        # Enter on a claim's verdict line opens the model's sentence beneath it.
        outline_widget = app.query_one("#lines")
        outline_widget.focus()
        keys = wrote_keys(app.session.report)
        [line] = [at for at, tree_line in enumerate(outline_widget._tree_lines) if tree_line.path[-1].data == sorted(keys)[-1]][:1]
        outline_widget.cursor_line = line
        await pilot.press("enter")
        await pilot.pause(0.2)
        labels = [tree_line.path[-1].label.plain for tree_line in outline_widget._tree_lines]
        assert sum(label.startswith(MODEL_WROTE) for label in labels) == 1
        assert outline_widget.cursor_node.data == sorted(keys)[-1]
        colours |= frame(app)[1]
        await pilot.press("enter")
        await pilot.pause(0.2)
        assert not any(tree_line.path[-1].label.plain.startswith(MODEL_WROTE) for tree_line in outline_widget._tree_lines)
        # A check since: the run on screen is another, and the row goes.
        await pilot.press("C")
        await settle(app, pilot, lambda: app.session.runs == 2)
        await reached(app, pilot, lambda: len(rows.children) == 2)
    assert colours <= PALETTE, sorted(colours - PALETTE)
