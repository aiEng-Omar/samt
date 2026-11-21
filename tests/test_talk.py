"""Every interactive command's body speaks through the `Talk` it is given.

Step 4 of the plan split each command that asks or prints
-- sync, pause and resume, setup, measure, seal, agents, next -- into the
typer command, which reads its flags, and a body that takes a `cli.Talk`:
the terminal's on the command line (`cli.at_terminal`), a pane's in the
window (`watch.Bridge`). The window shows what the terminal shows only if
no line and no question goes around it.

The proof, per command: run one of its real scenarios through the command
line with `at_terminal` replaced by a recording `Talk` that forwards every
line to the stream it names and every question to `setup.read_line`, and
records both -- a question as `input` writes it, its prompt on stdout. The
command's captured stdout and stderr must then equal the record, byte for
byte: a line printed around the `Talk` would be on the stream and not in
the record. The window's `Bridge.say` joins a line the way `print` does, so
the pane holds the same text (`test_watch`'s conversation tests).
"""

import io
import sys
from pathlib import Path

import pytest
from test_chat import ScriptedClient
from test_cli import use_client
from test_cli_agents import agents_run
from test_cli_next import next_run, planted_like
from test_proposer import KEY_ENV, sample_project
from test_seal import plant, shop  # noqa: F401 -- `shop` is a fixture
from typer.testing import CliRunner

import samt.cli
import samt.measure
import samt.setup
from samt import vault
from samt.cli import (
    EXIT_NO_REPORT,
    EXIT_OK,
    Talk,
    hooks_app,
    init_app,
    measure_app,
    pause_app,
    resume_app,
    seal_app,
    setup_app,
    sync_app,
)
from samt.proposer import MODEL_ENV
from samt.setup import read_line
from samt.sync import plan, write

runner = CliRunner()


class Recorder:
    """A `Talk` that does what the terminal's does and keeps a copy of
    each stream as the command wrote it."""

    def __init__(self) -> None:
        self.out = io.StringIO()
        self.err = io.StringIO()

    def say(self, *objects: object, sep: str | None = " ", end: str | None = "\n", file=None, flush: bool = False) -> None:
        text = (" " if sep is None else sep).join(str(each) for each in objects) + ("\n" if end is None else end)
        (self.err if file is sys.stderr else self.out).write(text)
        print(*objects, sep=sep, end=end, file=file, flush=flush)

    def ask(self, prompt: str) -> str:
        self.out.write(prompt)  # where `input` writes it
        return read_line(prompt)

    def talk(self) -> Talk:
        return Talk(ask=self.ask, say=self.say, ask_secret=lambda prompt: samt.setup.read_secret(prompt), tty=samt.setup.interactive())


@pytest.fixture
def recorded(monkeypatch) -> Recorder:
    recorder = Recorder()
    monkeypatch.setattr(samt.cli, "at_terminal", recorder.talk)
    return recorder


@pytest.fixture
def tty(monkeypatch):
    monkeypatch.setattr(samt.setup, "interactive", lambda: True)


@pytest.fixture
def keyed(monkeypatch):
    monkeypatch.setenv(KEY_ENV, "sk-or-test-not-a-real-key")
    monkeypatch.delenv(MODEL_ENV, raising=False)
    monkeypatch.setattr(samt.measure, "AGENTS_MEASURED", {})


def said_through_talk(result, recorder: Recorder) -> None:
    assert result.stdout == recorder.out.getvalue()
    assert result.stderr == recorder.err.getvalue()
    assert result.stdout or result.stderr  # the scenario said something


@pytest.fixture
def project(tmp_path: Path) -> Path:
    root, _, _ = sample_project(tmp_path / "one")
    return root


def test_sync_writes_and_says_through_talk(recorded: Recorder, project: Path):
    write(plan(project))
    (project / "src" / "app" / "extra.py").write_text("def extra():\n    return 1\n", encoding="utf-8")
    shown = runner.invoke(sync_app, [str(project), "--details"])
    assert shown.exit_code == 1
    said_through_talk(shown, recorded)


def test_sync_write_says_through_talk(recorded: Recorder, project: Path):
    write(plan(project))
    (project / "src" / "app" / "extra.py").write_text("def extra():\n    return 1\n", encoding="utf-8")
    result = runner.invoke(sync_app, [str(project), "--write"])
    assert result.exit_code == EXIT_OK
    said_through_talk(result, recorded)


def test_pause_says_through_talk(recorded: Recorder, project: Path):
    result = runner.invoke(pause_app, [str(project)])
    assert result.exit_code == EXIT_OK
    said_through_talk(result, recorded)


@pytest.mark.parametrize(
    "arguments",
    [["--install"], ["--install", "--agent", "codex"], ["--install", "--agent", "none"], ["--uninstall"]],
)
def test_hooks_install_and_uninstall_say_through_talk(recorded: Recorder, project: Path, arguments: list[str]):
    """Step 7 split `samt hooks --install` and `--uninstall` around a `Talk`;
    the command line asks nothing, as before."""
    import subprocess

    subprocess.run(["git", "init", "-q", str(project)], check=True)
    if arguments == ["--uninstall"]:
        assert runner.invoke(hooks_app, [str(project), "--install"]).exit_code == EXIT_OK
        recorded.out, recorded.err = io.StringIO(), io.StringIO()
    result = runner.invoke(hooks_app, [str(project), *arguments])
    assert result.exit_code == EXIT_OK
    said_through_talk(result, recorded)
    assert "?" not in recorded.out.getvalue()


def test_a_hooks_refusal_says_through_talk(recorded: Recorder, project: Path):
    import subprocess

    subprocess.run(["git", "init", "-q", str(project)], check=True)
    (project / ".git" / "hooks").mkdir(exist_ok=True)
    (project / ".git" / "hooks" / "pre-commit").write_bytes(b"#!/bin/sh\necho mine\n")
    result = runner.invoke(hooks_app, [str(project), "--install"])
    assert result.exit_code == EXIT_NO_REPORT
    said_through_talk(result, recorded)


def test_resume_asks_the_talk_whether_a_person_is_there(recorded: Recorder, project: Path, monkeypatch):
    monkeypatch.setattr(samt.setup, "interactive", lambda: False)
    refused = runner.invoke(resume_app, [str(project)])
    assert refused.exit_code == 2 and "resume needs a terminal" in refused.stderr
    said_through_talk(refused, recorded)


def test_resume_at_a_terminal_says_through_talk(monkeypatch, project: Path, tty):
    recorder = Recorder()
    monkeypatch.setattr(samt.cli, "at_terminal", recorder.talk)
    result = runner.invoke(resume_app, [str(project)])
    assert result.exit_code == EXIT_OK
    said_through_talk(result, recorder)


def test_setup_asks_and_says_through_talk(recorded: Recorder, project: Path, tty, monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-test-at-a-terminal")
    result = runner.invoke(setup_app, [str(project), "--mode", "automatic", "--run-tests", "--no-hooks"], input="\n2\n")
    assert result.exit_code == EXIT_OK, result.stderr
    said_through_talk(result, recorded)


def test_measure_asks_and_says_through_talk(recorded: Recorder, tmp_path: Path, monkeypatch, tty, keyed):
    from golden.test_golden import completion_for

    names = [
        name
        for name in samt.measure.goldens()
        if name not in samt.measure.EXCLUDED | {"detached", "hollow", "lost", "sealed"}
    ]
    use_client(monkeypatch, ScriptedClient(*(completion_for(name) for name in names)))
    result = runner.invoke(measure_app, [str(tmp_path), "--layer", "plain", "--runs", "1"], input="y\n")
    assert result.exit_code == EXIT_OK, result.stderr
    said_through_talk(result, recorded)


def test_measure_no_says_through_talk(recorded: Recorder, tmp_path: Path, monkeypatch, tty, keyed):
    result = runner.invoke(measure_app, [str(tmp_path), "--layer", "observe", "--runs", "1"], input="n\n")
    assert result.exit_code == EXIT_OK, result.stderr
    said_through_talk(result, recorded)


@pytest.mark.parametrize(
    ("arguments", "answer"),
    [(["--list"], ""), (["1.1", "--show"], ""), (["1.1", "--run"], ""), (["1.1", "--remove"], "\n"), (["1.1", "--remove"], "y\n")],
)
def test_seal_says_through_talk(recorded: Recorder, shop: Path, tty, arguments: list[str], answer: str):  # noqa: F811
    plant(shop)
    result = runner.invoke(seal_app, [str(shop), *arguments], input=answer)
    assert result.exit_code == EXIT_OK, result.stderr
    said_through_talk(result, recorded)
    if answer == "y\n":
        assert vault.read(shop)[0].tests == ()


def test_agents_ask_and_say_through_talk(recorded: Recorder, project: Path, monkeypatch, tty, keyed):
    result = agents_run(monkeypatch, project, "--details")
    assert result.exit_code == EXIT_OK, result.stderr
    said_through_talk(result, recorded)


def test_agents_no_says_through_talk(recorded: Recorder, project: Path, monkeypatch, tty, keyed):
    result = agents_run(monkeypatch, project, answer="n")
    assert result.exit_code == EXIT_OK, result.stderr
    said_through_talk(result, recorded)


@pytest.mark.parametrize("answers", ["y\na\na\n", "y\nd\n\n", "y\ne\nGo fix src/app/report.py.\n\n\n", "n\n"])
def test_next_asks_and_says_through_talk(recorded: Recorder, tmp_path: Path, monkeypatch, tty, keyed, answers: str):
    root = planted_like(tmp_path / "one")
    result = next_run(monkeypatch, root, "--details", answers=answers)
    assert result.exit_code == EXIT_OK, result.stderr
    said_through_talk(result, recorded)


@pytest.mark.parametrize(
    ("arguments", "code"),
    [([], 1), (["--details"], 1), (["--write"], EXIT_OK), (["--draft"], EXIT_NO_REPORT), (["--write", "--draft"], EXIT_NO_REPORT)],
)
def test_init_off_a_terminal_says_through_talk(recorded: Recorder, project: Path, arguments: list[str], code: int):
    (project / "FINAL_RESULT.md").unlink()
    (project / "PROJECT_STATE.md").unlink()
    result = runner.invoke(init_app, [str(project), *arguments])
    assert result.exit_code == code, result.stderr
    said_through_talk(result, recorded)


def test_init_with_nothing_to_create_says_through_talk(recorded: Recorder, project: Path, tty):
    (project / "CLAUDE.md").write_text("# rules\n", encoding="utf-8")
    result = runner.invoke(init_app, [str(project), "--write"], input="\n")
    assert result.exit_code == EXIT_OK, result.stderr
    assert "samt:agent" in (project / "CLAUDE.md").read_text(encoding="utf-8")
    said_through_talk(result, recorded)


def test_init_at_a_terminal_asks_and_says_through_talk(recorded: Recorder, tmp_path: Path, tty, keyed):
    # No to setup, no to the draft, which agent: the note to paste, and CLAUDE.md.
    result = runner.invoke(init_app, [str(tmp_path), "--write"], input="n\nn\n1 4\n")
    assert result.exit_code == EXIT_OK, result.stderr
    assert (tmp_path / "CLAUDE.md").is_file()
    said_through_talk(result, recorded)


def test_init_runs_setup_through_the_talk_it_was_given(recorded: Recorder, tmp_path: Path, tty, keyed):
    # Yes to setup, whose questions end here: every line of them through it too.
    result = runner.invoke(init_app, [str(tmp_path), "--write"], input="\n")
    assert result.exit_code == EXIT_OK, result.stderr
    said_through_talk(result, recorded)


@pytest.mark.parametrize("arguments", [["--write"], ["--write", "--draft"]])
def test_the_draft_asks_and_says_through_talk(recorded: Recorder, tmp_path: Path, monkeypatch, tty, keyed, arguments: list[str]):
    from test_draft import drafted, question

    use_client(monkeypatch, ScriptedClient(question(), drafted()))
    # No to setup; yes to the offer where one is made; the description, an
    # answer to its question, the review's yes; no note.
    offer = "y\n" if arguments == ["--write"] else ""
    result = runner.invoke(init_app, [str(tmp_path), *arguments], input=f"n\n{offer}a todo app\nweb only\ny\nnone\n")
    assert result.exit_code == EXIT_OK, result.stderr
    assert "Drafted by" in (tmp_path / "FINAL_RESULT.md").read_text(encoding="utf-8")
    said_through_talk(result, recorded)


def test_the_window_talk_is_a_person_at_a_terminal():
    """The window only exists at a terminal: its `Talk` says so, as the
    plan's split bodies take `tty=True` from the window."""
    from samt.watch import Bridge

    assert Bridge(app=None).talk().tty is True  # type: ignore[arg-type]


def test_the_window_talk_never_looks_at_the_console_for_a_line_waiting(monkeypatch):
    """`screen.paragraph` looks at the terminal's buffer for the rest of a
    paste. In the window that buffer is keys for the window: looked at, a key
    pressed there would be read as the next line of the answer. One Enter
    answers there (the plan, item 3)."""
    from samt import screen
    from samt.watch import Bridge

    monkeypatch.setattr(screen, "typed_ahead", lambda: True)
    prompts: list[str] = []
    typed = iter(["first", "second", ""])

    def ask(prompt: str) -> str:
        prompts.append(prompt)
        return next(typed)

    talk = Bridge(app=None).talk()  # type: ignore[arg-type]
    assert screen.paragraph(ask, talk.waiting) == "first"
    assert prompts == ["> "]
    # At a terminal the look is `screen.paragraph`'s own, as it was.
    assert samt.cli.at_terminal().waiting is None


def test_escape_while_a_paragraph_is_typed_is_not_an_answer_and_end_of_input_still_is():
    """`Cancelled` is an `EOFError`, so every other question reads it as one;
    only a paragraph tells them apart. A terminal's end of input still finishes
    what was typed, as a pipe relies on."""
    from samt import instructions, screen

    def typed(*lines, then):
        source = iter(lines)

        def ask(prompt: str) -> str:
            try:
                return next(source)
            except StopIteration:
                raise then from None

        return ask

    assert issubclass(screen.Cancelled, EOFError)

    def waits() -> bool:
        return True

    # The rest of a paste waiting: end of input after it finishes it ...
    assert screen.paragraph(typed("a todo app", then=EOFError()), waits) == "a todo app"
    # ... and Escape partway is no answer, nor at the first line.
    with pytest.raises(screen.Cancelled):
        screen.paragraph(typed("a todo app", then=screen.Cancelled()), waits)
    with pytest.raises(screen.Cancelled):
        screen.paragraph(typed(then=screen.Cancelled()))
    # `samt next`'s edit, stopped partway or at once: nothing typed.
    assert instructions.read_paragraph(typed("half", then=screen.Cancelled()), waits) == ""
    assert instructions.read_paragraph(typed(then=screen.Cancelled())) == ""


def test_samt_next_s_edit_reads_the_pane_s_waiting_never_the_terminal_s_buffer(monkeypatch):
    """Step 9 of the plan: in the window the console's
    buffer holds keys for the window, so `samt next`'s edit asks the pane's
    `Talk.waiting`, as the draft does -- one Enter answers there -- and the
    terminal keeps its own look."""
    from samt import instructions, screen
    from samt.watch import Bridge

    # A paste of two lines then Enter: waiting after each line of the paste,
    # nothing after it (an empty line with more waiting is kept since 2026-11-21).
    left = [True, True, False]
    monkeypatch.setattr(screen, "typed_ahead", lambda: left.pop(0) if left else False)
    prompts: list[str] = []
    typed = iter(["first", "second", ""])

    def ask(prompt: str) -> str:
        prompts.append(prompt)
        return next(typed)

    talk = Bridge(app=None).talk()  # type: ignore[arg-type]
    assert instructions.read_paragraph(ask, talk.waiting) == "first"
    assert prompts == ["> "]
    # With no `waiting`, the terminal's look: the rest of a paste is read unprompted.
    prompts.clear()
    typed = iter(["first", "second", ""])
    assert instructions.read_paragraph(ask) == "first\nsecond"
    assert prompts == ["> ", "", ""]
    # The body hands the edit its `Talk`'s.
    source = Path(samt.cli.__file__).read_text(encoding="utf-8")
    assert "read_paragraph(talk.ask, talk.waiting)" in source


# The questions as asked on a folder already set up: a folder not set up
# opens on the guide at a terminal (tests/test_guide.py).
pytestmark = pytest.mark.usefixtures("asked_as_before")
