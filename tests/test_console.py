"""The prompts at a real console: keys typed, never scripted strings.

A scripted `ask` cannot show an Enter that answers two questions: that
happens between the console and the reader, where no unit test of the
reader's callers can see it. The three Windows trials of 2026-10-12 that
ended `samt init --write`'s draft in silence were first read as that; they
were Enter pressed at the description prompt without typing, and typed
text was read. The console test stays, for the leak it would catch, and
the empty answer is pinned below. Here one child process
runs the real reader (`setup.read_line`) and the real description
(`draft.describe`) with a real console on stdin -- a pseudo-terminal on
POSIX, a ConPTY on Windows through pywinpty -- and the test types what a
person types: an answer and Enter once the prompt is on screen, then the
next. Every prompt must get its own line, and an empty first line of the
description must be asked again once.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from samt.draft import AGAIN as AGAIN_LINES
from samt.draft import DESCRIBE as DESCRIBE_LINES

AGAIN, DESCRIBE = AGAIN_LINES[0], DESCRIBE_LINES[0]
"""The first line of each: what the console is waited on."""

CHILD = """\
from samt.draft import describe
from samt.setup import read_line

answer = read_line("Draft? [y/N] ")
description = describe(read_line, print)
print("RESULT", repr((answer, description)), flush=True)
"""

WAIT = 60.0
"""Seconds a prompt may take to appear: the child imports the package."""

CONTROL = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b\][^\x07]*\x07|\x1b[=>]")
"""What a console adds to the text: cursor moves, modes, the window title."""


class Console:
    """A child at a real console: what it printed, and the keys typed to it."""

    def __init__(self, argv: list[str], cwd: Path) -> None:
        self.chunks: list[str] = []
        self._posix = os.name != "nt"
        if self._posix:
            import pty

            self.master, slave = pty.openpty()
            self.proc = subprocess.Popen(
                argv, cwd=cwd, stdin=slave, stdout=slave, stderr=slave, close_fds=True, start_new_session=True
            )
            os.close(slave)
        else:
            from winpty import PtyProcess

            self.pty = PtyProcess.spawn(argv, cwd=str(cwd), dimensions=(50, 200))
        self._reader = threading.Thread(target=self._pump, daemon=True)
        self._reader.start()

    def _pump(self) -> None:
        while True:
            try:
                if self._posix:
                    data = os.read(self.master, 4096)
                    if not data:
                        return
                    self.chunks.append(data.decode("utf-8", "replace"))
                else:
                    self.chunks.append(self.pty.read(4096))
            except (OSError, EOFError):
                return
            except Exception:  # noqa: BLE001 -- pywinpty raises its own at end of output
                return

    def type(self, keys: str) -> None:
        """Keys as a person types them: Enter is a carriage return."""
        if self._posix:
            os.write(self.master, keys.encode())
        else:
            self.pty.write(keys)

    def text(self) -> str:
        return CONTROL.sub("", "".join(self.chunks))

    def wait_for(self, needle: str, *, count: int = 1) -> None:
        end = time.monotonic() + WAIT
        while time.monotonic() < end:
            if self.text().count(needle) >= count:
                return
            time.sleep(0.05)
        pytest.fail(f"{needle!r} (x{count}) never appeared; the console shows:\n{self.text()}")

    def close(self) -> None:
        if self._posix:
            try:
                self.proc.wait(timeout=WAIT)
            except subprocess.TimeoutExpired:
                self.proc.kill()
            os.close(self.master)
        else:
            end = time.monotonic() + WAIT
            while self.pty.isalive() and time.monotonic() < end:
                time.sleep(0.05)
            if self.pty.isalive():
                self.pty.terminate(force=True)


@pytest.fixture
def console(tmp_path: Path):
    """The child script at a real console, or a skip where none can be made."""
    if os.name == "nt":
        pytest.importorskip("winpty")
    else:
        pytest.importorskip("pty")
    script = tmp_path / "child.py"
    script.write_text(CHILD, encoding="utf-8")
    opened: list[Console] = []

    def start() -> Console:
        started = Console([sys.executable, str(script)], tmp_path)
        opened.append(started)
        return started

    yield start
    for each in opened:
        each.close()


def test_each_prompt_gets_its_own_line(console):
    # y and Enter at the offer, then the description typed: each its own line.
    child = console()
    child.wait_for("Draft? [y/N] ")
    child.type("y\r")
    child.wait_for("> ")
    child.type("a todo app\r")
    child.wait_for("a todo app")
    child.type("\r")
    child.wait_for("RESULT")
    assert "RESULT ('y', 'a todo app')" in child.text()
    assert AGAIN not in child.text()


def test_an_empty_first_line_is_asked_again_once_and_the_second_ends_it(console):
    child = console()
    child.wait_for("Draft? [y/N] ")
    child.type("y\r")
    child.wait_for("> ")
    child.type("\r")
    child.wait_for(AGAIN)
    child.type("a todo app\r")
    child.wait_for("a todo app")
    child.type("\r")
    child.wait_for("RESULT")
    assert "RESULT ('y', 'a todo app')" in child.text()
    assert child.text().count(AGAIN) == 1

    twice = console()
    twice.wait_for("Draft? [y/N] ")
    twice.type("y\r")
    twice.wait_for("> ")
    twice.type("\r")
    twice.wait_for(AGAIN)
    twice.type("\r")
    twice.wait_for("RESULT")
    assert "RESULT ('y', '')" in twice.text()
    assert twice.text().count(DESCRIBE) == 1


def test_keys_typed_ahead_of_the_prompts_still_land_one_line_each(console):
    # Every Enter already in the console's buffer when the next read starts:
    # the harshest shape of the leak the one reader exists to rule out.
    child = console()
    child.wait_for("Draft? [y/N] ")
    child.type("y\ra todo app\r\r")
    child.wait_for("RESULT")
    assert "RESULT ('y', 'a todo app')" in child.text()
    assert AGAIN not in child.text()
