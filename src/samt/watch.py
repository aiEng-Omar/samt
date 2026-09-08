"""`samt watch [ROOT]`: the report, kept current, on one screen.

A full-screen view of what `samt .` prints, open beside the terminal where a
coding agent works: the phases, each criterion's state, the verdict counts,
the CONTRADICTED banner where it cannot be missed, whether PROJECT_STATE.md is
behind the disk, and when the last run was. It refreshes when files change,
never on a timer, and it refreshes only what is free unless asked otherwise.

Three tiers, each with its price stated:

- **check** — free. Runs when a relevant file changed (after a short quiet
  period) or on `c`: the two input files are re-read, the disk re-walked, the
  state file's stale check redone. And, once a full run exists in this
  session, the verifier is asked to *look again*: `cli.recheck` re-judges the
  last proposal's claims against the disk as it is now. No model is involved;
  it is still the verifier's word. A file the agent just created turns
  UNVERIFIED into VERIFIED; a Done line the agent just wrote naming a path a
  failing claim names turns it CONTRADICTED. It can only say less than a fresh
  proposal would — it cannot claim anything the model never saw — and the
  header says which it is showing.
- **run** — one model call. Only on `r`, or once at launch with `--run`.
  Nothing else calls the model: not a save, not a commit, not a timer. The
  header counts the runs so the cost is visible.
- **chat** — at least one model call, at most `chat.MAX_CALLS`, and only on
  Enter in the field `/` focuses. A model narrates the verdicts already on
  screen over `chat.py`'s five tools (the MCP server's, served from the
  session's own data); it issues none, and it cannot start a run. The price
  is in the field's placeholder before it is paid, the status line while it
  is being paid, and the header's count after.
- The check is skipped when nothing observable changed (same inputs, same
  snapshot), so a re-check whose tests wrote an artifact converges instead of
  cycling, and it is refused when the goal file changed (claims point at
  criteria by number): then the verdicts are labelled stale until `r`.

What this module never does: it computes no verdict, no tag and no "met" —
every line of report content is `report.py`'s, turned into styled text by
pattern; it writes nothing but the `.samt/history/` entry a completed full run
leaves behind (`cli.record`, on the worker thread — a free check, a question
and a failed run write nothing, and no verdict on screen ever comes from
there); it reads `--run-tests` from the launch command line only, captured
once like `server.py` does. The pipeline stays
synchronous: one thread worker at a time runs it, and file-system events cross
into the app only through `call_from_thread`. A watcher that cannot start
(inotify limit, a network share) is a note in the footer; `c` and `r` still
work. This is the only module that imports Textual or watchdog, and `cli.py`
imports it lazily, so `samt .` never pays for either.

`Session` is the whole state and is plain Python: every transition is a method
that returns which tier, if any, to start next, so the rules above are tested
without a terminal. `WatchApp` is the thin shell that runs them.

`t` swaps the body for the file tree (`tree.py`): the snapshot's files with
the report's verdicts placed beside the ones the claims' evidence names,
directories folded to counts, a file no claim named tagged `[unexamined]`.
The same session data, joined on the path — the tree computes no verdict and
writes nothing, and the report body it hides is not touched.

`d` swaps it for the distance view (`views.py`): the phases as a timeline
with the report's labels, each phase's criteria counted by the report's tag —
met, not met, unexamined — and a three-segment bar for the current phase, no
percentage. Every number is a count of a word the report printed; the width
of the bar is the window's and nothing else about the view is.
"""

from __future__ import annotations

import os
import re
import traceback
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field, replace
from datetime import datetime
from enum import Enum
from functools import partial
from pathlib import Path

from rich.console import Group, RenderableType
from rich.table import Table
from rich.text import Text
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Vertical, VerticalScroll
from textual.events import Resize
from textual.timer import Timer
from textual.widgets import Input, Static, Tree
from textual.widgets.tree import TreeNode
from textual.worker import Worker, WorkerState
from watchdog.events import (
    FileCreatedEvent,
    FileDeletedEvent,
    FileModifiedEvent,
    FileMovedEvent,
    FileSystemEvent,
    FileSystemEventHandler,
)
from watchdog.observers import Observer

from samt.chat import MAX_CALLS, ChatView, Turn, exchanges
from samt.chat import ask as chat_ask
from samt.cli import GoalChanged, Run, full_run, recheck, record
from samt.loader import PROJECT_STATE, LoaderError, load
from samt.models import Inputs, Snapshot, Verdict
from samt.proposer import ProposerError
from samt.report import (
    COMMAND_NOT_CLAIMED,
    DROPPED,
    MET,
    NOT_MET,
    NOT_PROPOSED,
    NOT_RUN,
    PLACEHOLDER_TAG,
    contradiction_lines,
    goal_lines,
    header_lines,
    phase_lines,
)
from samt.snapshot import SnapshotError, skipped, take
from samt.sync import STALE, Pointer, pointer, stale
from samt.tree import Built, Dir, Part
from samt.tree import build as build_tree
from samt.views import COLUMNS_MIN, Line, Row, contradictions, distance, state

DEBOUNCE = 0.3
"""Seconds of quiet after the last file event before one check runs."""

DERIVED = ("distance", "state", "contradictions")
"""The screens `views.py` draws, each behind its own key (`d`, `s`, `!`);
`Session.screen` holds one of these, `report` or `tree`."""


class Tier(Enum):
    CHECK = "check"
    """Free: inputs, disk, stale check, and the verifier's second look."""

    RUN = "run"
    """One model call."""

    CHAT = "chat"
    """One question answered: at least one model call, at most `chat.MAX_CALLS`."""


# --- the session: plain state, plain transitions --------------------------------


@dataclass(frozen=True)
class View:
    """What a check needs to know about the session, copied so the thread never
    reads the live object."""

    run: Run | None
    inputs: Inputs | None
    snapshot: Snapshot | None


@dataclass(frozen=True)
class Checked:
    """What one free check found."""

    at: datetime
    inputs: Inputs | None
    problem: str | None
    """Why the inputs or the disk could not be read; None when they could."""

    snapshot: Snapshot | None
    behind: bool
    pointer: Pointer | None
    run: Run | None
    """The verifier's second look, when there was one."""

    goal_changed: bool


@dataclass
class Session:
    """Everything the screen shows, and the rules for what runs next."""

    root: Path
    run_tests: bool
    notes: tuple[str, ...] = ()
    """Said once at launch (a `.env` problem); shown until the first run."""

    runs: int = 0
    run: Run | None = None
    run_at: datetime | None = None
    rechecked_at: datetime | None = None
    checked_at: datetime | None = None
    inputs: Inputs | None = None
    snapshot: Snapshot | None = None
    behind: bool = False
    pointer: Pointer | None = None
    problem: str | None = None
    goal_changed: bool = False
    note: str | None = None
    """The last thing that went wrong: a provider failure, a goal that changed."""

    busy: Tier | None = None
    dirty: bool = False
    """A change arrived while busy; one more check follows."""

    run_pending: bool = False
    """`--run`: the model call is made after the first free check."""

    watching: str | None = None
    """None while the watcher runs; otherwise why it does not."""

    changed_at: datetime | None = None
    changes: int = 0
    crashes: list[str] = field(default_factory=list)
    """Tracebacks of bugs, printed to stderr once the screen is released."""

    transcript: tuple[tuple[str, str], ...] = ()
    """The chat as shown: ("you" | "samt" | "error" | "info", text) per line."""

    chat_calls: int = 0
    """Model calls the chat has spent this session; the header counts them."""

    chat_pending: str | None = None
    """The question being answered, or queued until the busy tier finishes."""

    chat_call_now: int = 0
    """Which model call of the turn is in flight; 0 outside a turn."""

    screen: str = "report"
    """What the body shows: the report, the file tree behind `t`, or one of
    `DERIVED` behind its key. Display state only — no tier reads it, and
    nothing a verdict depends on does."""

    @property
    def report(self):
        return None if self.run is None else self.run.report

    def view(self) -> View:
        return View(run=self.run, inputs=self.inputs, snapshot=self.snapshot)

    def chat_view(self, timeout: float) -> ChatView:
        """What one chat turn may read, frozen so the thread never touches the
        live session. `run_tests` is the launch flag, captured here as it was
        for the pipeline — nothing typed in the chat can change it."""
        return ChatView(
            root=self.root,
            run_tests=self.run_tests,
            timeout=timeout,
            run=self.run,
            run_at=self.run_at,
            rechecked_at=self.rechecked_at,
            inputs=self.inputs,
            snapshot=self.snapshot,
            goal_changed=self.goal_changed,
            behind=self.behind,
            problem=self.problem,
        )

    def on_change(self, at: datetime | None = None) -> Tier | None:
        """A relevant file changed."""
        self.changes += 1
        self.changed_at = at or datetime.now()
        return self.on_check_requested()

    def on_check_requested(self) -> Tier | None:
        """`c`, or the debounce firing: check now, or right after what is running."""
        if self.busy is not None:
            self.dirty = True
            return None
        return Tier.CHECK

    def on_run_requested(self) -> Tier | None:
        """`r`: one model call — unless one is already in flight, then nothing.
        Never a second concurrent run, and never a queued one."""
        if self.busy is not None:
            self.note = f"busy ({self.busy.value}); press r again when it is done"
            return None
        return Tier.RUN

    def on_ask(self, question: str) -> Tier | None:
        """Enter in the chat field: one question queued at most, answered when
        nothing else is running — against the verdicts as they are then."""
        question = question.strip()
        if not question:
            return None
        if self.chat_pending is not None:
            self.transcript += (("info", "one question at a time; wait for the answer"),)
            return None
        self.transcript += (("you", question),)
        self.chat_pending = question
        return None if self.busy is not None else Tier.CHAT

    def on_toggle_tree(self) -> None:
        """`t`: the tree, or back to the report. Starts nothing."""
        self.screen = "report" if self.screen == "tree" else "tree"

    def on_show(self, screen: str) -> None:
        """A derived view's key: that view, or back to the report when it is
        already showing. Starts nothing."""
        if screen not in DERIVED:
            raise ValueError(f"not a derived view: {screen!r}")
        self.screen = "report" if self.screen == screen else screen

    def on_started(self, tier: Tier) -> None:
        self.busy = tier

    def on_check_done(self, checked: Checked) -> None:
        self.checked_at = checked.at
        self.changes = 0
        self.pointer = checked.pointer
        self.behind = checked.behind
        self.problem = checked.problem
        if checked.inputs is not None:
            self.inputs = checked.inputs
        if checked.snapshot is not None:
            self.snapshot = checked.snapshot
        self.goal_changed = checked.goal_changed
        if checked.run is not None:
            self.run = checked.run
            self.rechecked_at = checked.at
            self._report_updated(checked.at)

    def on_run_done(self, run: Run, at: datetime | None = None) -> None:
        self.runs += 1
        self.run = run
        self.run_at = at or datetime.now()
        self.rechecked_at = None
        self.inputs = run.inputs
        self.goal_changed = False
        self.problem = None
        self.note = None
        self.notes = ()
        self._report_updated(self.run_at)

    def _report_updated(self, at: datetime | None) -> None:
        """A dim line in the transcript: the answers above it were made
        against an older report. Never two in a row, never in an empty chat."""
        if not self.transcript:
            return
        kind, text = self.transcript[-1]
        if kind == "info" and text.startswith("-- report updated"):
            return
        self.transcript += (("info", f"-- report updated {_clock(at)} --"),)

    def on_chat_done(self, turn: Turn) -> None:
        """The turn is over either way; what it spent is counted either way."""
        self.chat_pending = None
        self.chat_calls += turn.calls
        self.chat_call_now = 0
        if turn.error is None:
            self.transcript += (("samt", turn.answer or ""),)
        else:
            self.transcript += (("error", turn.error),)

    def on_error(self, tier: Tier, error: BaseException) -> None:
        """An outcome is a note and the last report stays; a bug is kept for
        stderr and the window keeps working — nothing ends the session but q."""
        if tier is Tier.CHAT:
            # `ask` returns its failures as a `Turn`, so this is a bug — and a
            # pending question must not re-fire it forever from `after`.
            self.chat_pending = None
            self.chat_call_now = 0
        if isinstance(error, (LoaderError, SnapshotError, ProposerError, GoalChanged)):
            self.note = f"{tier.value}: {error}"
        else:
            self.crashes.append("".join(traceback.format_exception(error)))
            self.note = f"{tier.value}: internal error, this is a bug in Samt (details on stderr after q)"

    def after(self, tier: Tier) -> Tier | None:
        """What follows a finished tier: the launch run, a check the busy
        period held back, a queued question, or nothing. The question comes
        last on purpose — it is answered against the freshest verdicts."""
        self.busy = None
        if self.run_pending:
            self.run_pending = False
            return Tier.RUN
        if self.dirty:
            self.dirty = False
            return Tier.CHECK
        if self.chat_pending is not None:
            return Tier.CHAT
        return None


def check(
    view: View,
    root: Path,
    *,
    run_tests: bool,
    timeout: float,
    recheck: Callable[..., Run] = recheck,
) -> Checked:
    """The free tier, on a worker thread: never raises, never calls a model."""
    at = datetime.now()
    point = pointer(root)
    try:
        inputs = load(root)
    except LoaderError as exc:
        return Checked(at, None, str(exc), None, False, point, None, False)
    behind = stale(root)
    try:
        snapshot = take(root)
    except SnapshotError as exc:
        return Checked(at, inputs, str(exc), None, behind, point, None, False)

    run = None
    goal_changed = False
    if view.run is not None:
        if inputs.phases != view.run.inputs.phases:
            goal_changed = True
        elif inputs != view.inputs or snapshot != view.snapshot:
            try:
                run = recheck(view.run, root, run_tests=run_tests, timeout=timeout)
            except GoalChanged:
                goal_changed = True
    return Checked(at, inputs, None, snapshot, behind, point, run, goal_changed)


# --- the watcher ------------------------------------------------------------------

FILE_EVENTS: list[type[FileSystemEvent]] = [
    FileCreatedEvent,
    FileModifiedEvent,
    FileDeletedEvent,
    FileMovedEvent,
]
"""The only events subscribed. Not directory events (a timestamp is not a
change), and not opened/closed events, which watchdog's inotify mask includes
and which the snapshot's own reads would raise — a check that triggers the
next check, forever."""


def relevant(root: Path, path: str) -> bool:
    """A change the snapshot would see: nothing under a directory the walk
    skips (`.git`, `.venv`, `node_modules`, ...). PROJECT_STATE.md and
    FINAL_RESULT.md are ordinary files here and always relevant."""
    try:
        parts = Path(path).relative_to(root).parts
    except ValueError:
        parts = Path(path).parts
    return not any(skipped(part) for part in parts[:-1])


class EchoGuard:
    """Drops a 'modified' event whose file has the mtime it had last time.

    On volumes that record last access, reading a file — which the check does
    to every file — raises a modified event of its own. Creates, deletes and
    moves always pass; a file that vanished before it could be stat'ed passes.
    Touched from the watcher thread only.
    """

    def __init__(self) -> None:
        self._seen: dict[str, int] = {}

    def changed(self, path: str, event_type: str) -> bool:
        if event_type != "modified":
            self._seen.pop(path, None)
            return True
        try:
            mtime = os.stat(path).st_mtime_ns
        except OSError:
            return True
        if self._seen.get(path) == mtime:
            return False
        self._seen[path] = mtime
        return True


class _Handler(FileSystemEventHandler):
    def __init__(self, root: Path, notify: Callable[[], None]) -> None:
        self._root = root
        self._notify = notify
        self._guard = EchoGuard()

    def on_any_event(self, event: FileSystemEvent) -> None:
        if event.is_directory:
            return
        paths = [os.fsdecode(event.src_path)]
        if event.dest_path:
            paths.append(os.fsdecode(event.dest_path))
        if not any(relevant(self._root, path) for path in paths):
            return
        if not self._guard.changed(paths[0], event.event_type):
            return
        self._notify()


class Watcher:
    """One recursive subscription on the project root, filtered in Python.

    Cannot start? That is a note, never an error: the window works without it
    (`c` re-checks by hand). On Linux one recursive watch is one inotify watch
    per directory, `.venv` included, and a huge tree can exhaust the budget —
    the note names that, and the fix is the user's (`max_user_watches`).
    """

    def __init__(
        self,
        root: Path,
        notify: Callable[[], None],
        observer_factory: Callable[[], object] = Observer,
    ) -> None:
        self._root = Path(root).resolve()
        self._notify = notify
        self._observer = observer_factory()
        self._started = False

    def start(self) -> str | None:
        """None when watching; otherwise why not."""
        try:
            self._observer.schedule(  # type: ignore[attr-defined]
                _Handler(self._root, self._notify),
                str(self._root),
                recursive=True,
                event_filter=FILE_EVENTS,
            )
            self._observer.start()  # type: ignore[attr-defined]
        except Exception as exc:  # noqa: BLE001 — a watcher that fails is a note
            return f"not watching ({exc}); c re-checks by hand"
        self._started = True
        return None

    def stop(self) -> None:
        if not self._started:
            return
        self._started = False
        self._observer.stop()  # type: ignore[attr-defined]
        self._observer.join(timeout=2)  # type: ignore[attr-defined]


# --- lines to text: colour added, nothing substituted ----------------------------
#
# Every pattern anchors to report.py's grammar, never to its vocabulary. A
# verdict is painted where report.py *puts* a verdict — the claim column, the
# summary count, the banner — and never where a criterion merely says the word,
# which most of this repo's own criteria do ("the planted false claim reported
# as CONTRADICTED"). Painting those would be the display shouting a verdict
# about a line of the goal that nobody has judged. The same rule covers the
# criterion tags and the phase labels: position, not words.
#
# Where a pattern has a group, only the group is painted — an anchor is context,
# not something to colour.

_ALARM = "bold reverse red"
"""Bold and reverse as well as red: NO_COLOR strips the colour and keeps both."""

_VERDICT_STYLE = {
    Verdict.VERIFIED: "green",
    Verdict.UNVERIFIED: "yellow",
    Verdict.CONTRADICTED: _ALARM,
}
"""One style per verdict. A test paints every member of `Verdict` in the claim
column, so a fourth verdict would arrive unpainted and fail there."""

_CLAIM_COLUMN = " " * 8
"""What report.py indents a claim's verdict by: `f"        {verdict:<12}  {statement}"`."""

_STYLES: tuple[tuple[re.Pattern[str], str], ...] = (
    # The banner: whole lines, every word report.py's own.
    (re.compile(r"^!!!.*$"), _ALARM),
    # One claim's verdict, at the column report.py puts it in — not the same
    # word inside the statement printed beside it.
    *(
        (re.compile(rf"^{_CLAIM_COLUMN}({verdict.value})(?= |$)"), style)
        for verdict, style in _VERDICT_STYLE.items()
    ),
    # The count that is absent unless there was one, at the end of the summary.
    (re.compile(r"^Verified \d+ +Unverified \d+ +(CONTRADICTED \d+)$"), _ALARM),
    # A criterion's tag, between its number and its text. Coverage tags are
    # dim where nothing happened and yellow where the model tried and failed.
    (re.compile(rf"^  \d+\.\d+ ({re.escape(MET)})"), "green"),
    (re.compile(rf"^  \d+\.\d+ ({re.escape(NOT_MET)})"), "yellow"),
    (re.compile(rf"^  \d+\.\d+ ({re.escape(NOT_PROPOSED)})"), "dim"),
    (re.compile(rf"^  \d+\.\d+ ({re.escape(PLACEHOLDER_TAG)})"), "dim"),
    (re.compile(rf"^  \d+\.\d+ ({re.escape(DROPPED)})"), "yellow"),
    (re.compile(rf"^  \d+\.\d+ ({re.escape(COMMAND_NOT_CLAIMED)})"), "yellow"),
    (re.compile(rf"^  \d+\.\d+ ({re.escape(NOT_RUN)})"), "dim"),
    # What this run did not look at: a tool failure, said in the tool's voice.
    (re.compile(r"^(Not proposed|Dropped):"), "bold yellow"),
    # A phase's label, at the end of its heading.
    (re.compile(r"^Phase \d+ -- .*(\[complete\])$"), "green"),
    (re.compile(r"^Phase \d+ -- .*(\[current\])$"), "bold"),
    (re.compile(r"^Phase \d+ -- .*(\[later\])$"), "dim"),
    (re.compile(r"^Phase \d+ -- "), "bold"),
    (re.compile(r"^(Current phase|Goal reached|Next):"), "bold"),
    # This window's own header lines, which report.py has no words in.
    (re.compile(r"^samt watch .*(BEHIND THE DISK)"), "bold reverse yellow"),
    (re.compile(r"^goal changed .*$"), "bold yellow"),
)


def paint(line: str) -> Text:
    """One report line as styled text. `Text(line)` parses nothing — `[met]` is
    a tag in Textual's markup and a user's criterion may contain anything — so
    `paint(line).plain == line` always; styles are laid over matched spans."""
    text = Text(line)
    for pattern, style in _STYLES:
        for match in pattern.finditer(line):
            start, end = match.span(1 if pattern.groups else 0)
            text.stylize(style, start, end)
    return text


def painted(lines: Iterable[str]) -> Text:
    return Text("\n").join(paint(line) for line in lines)


_PART_STYLE: dict[str, str] = {
    **{verdict.value: style for verdict, style in _VERDICT_STYLE.items()},
    "unexamined": "dim",
    "note": "dim",
    "criterion": "bold",
    "detail": "yellow",
    # The distance view: a bucket's colour is its tag's colour on the report
    # screen, a phase label's is its label's there.
    "met": "green",
    "not_met": "yellow",
    "phase": "bold",
    "complete": "green",
    "current": "bold",
    "later": "dim",
    # The state and contradiction views: a Done line's words are plain, the
    # path both sides of a contradiction name is bold, the tag on a line the
    # join cannot reach is dim like the tree's `[unexamined]`.
    "gap": "bold",
    "names_no_file": "dim",
}
"""How the tree's and the views' label parts are styled, by kind
(`tree.Part`). The verdict kinds take the claim column's styles, so a verdict
is the same colour on every screen; a kind not listed is left as it is."""


def label_text(parts: Iterable[Part]) -> Text:
    """A tree label from its parts: each run appended as plain text with its
    kind's style, nothing parsed as markup, so the label's text is the parts'."""
    text = Text()
    for run, kind in parts:
        text.append(run, style=_PART_STYLE.get(kind))
    return text


def _clock(at: datetime | None) -> str:
    return "--:--:--" if at is None else at.strftime("%H:%M:%S")


def header(session: Session) -> list[str]:
    """Where things stand, in the display's own words, then `report.py`'s."""
    root = session.root.resolve().name or str(session.root)
    state = "BEHIND THE DISK (samt sync --write)" if session.behind else "in step with the disk"
    lines = [f"samt watch  {root}   {PROJECT_STATE} {state}"]
    chat = ""
    if session.chat_calls:
        chat = f"   {session.chat_calls} chat model call{'' if session.chat_calls == 1 else 's'}"
    if session.run is None:
        lines.append(
            f"no full run yet this session -- r runs one (one model call)   "
            f"checked {_clock(session.checked_at)}" + chat
        )
        if session.pointer is not None:
            point = session.pointer
            unmet = f"; first unmet {point.first_unmet}" if point.first_unmet else ""
            lines.append(
                f"{PROJECT_STATE}'s last run: as of {point.as_of} -- "
                f"heading toward {point.heading}{unmet}"
            )
    else:
        when = f"full run {_clock(session.run_at)}"
        if session.rechecked_at is not None:
            when += f" -- verifier looked again {_clock(session.rechecked_at)}"
        plural = "" if session.runs == 1 else "s"
        lines.append(
            f"{session.runs} full run{plural} this session (one model call each)   {when}" + chat
        )
    if session.goal_changed:
        lines.append("goal changed since the last run -- the verdicts below are against the old goal; press r")
    for note in session.notes:
        lines.append(f"note: {note}")
    if session.problem:
        lines.append(f"cannot read the project: {session.problem}")
    if session.note:
        lines.append(session.note)
    if session.report is not None:
        lines.append("")
        lines.extend(header_lines(session.report))
    return lines


def banner(session: Session) -> list[str]:
    """Every contradiction, `report.py`'s lines; empty when there is none."""
    report = session.report
    if report is None or not report.contradictions:
        return []
    return contradiction_lines(report.contradictions)


def body(session: Session) -> list[str]:
    """The phases with their verdicts; before any run, the goal as written."""
    report = session.report
    if report is not None:
        lines: list[str] = []
        for phase in report.phases:
            if lines:
                lines.append("")
            lines.extend(phase_lines(phase, current=phase.number == report.current_phase))
        return lines
    if session.inputs is not None:
        return goal_lines(session.inputs.phases)
    return []


def status(session: Session) -> list[str]:
    parts = []
    if session.busy is Tier.RUN:
        parts.append("running (model call)...")
    elif session.busy is Tier.CHECK:
        parts.append("checking...")
    elif session.busy is Tier.CHAT:
        parts.append(f"answering (model call {session.chat_call_now or 1})...")
    if session.chat_pending is not None and session.busy is not Tier.CHAT:
        parts.append("question queued")
    parts.append("watching" if session.watching is None else session.watching)
    if session.changed_at is not None:
        plural = "" if session.changes == 1 else "s"
        pending = f" ({session.changes} change{plural} pending)" if session.changes else ""
        parts.append(f"last change {_clock(session.changed_at)}{pending}")
    if session.run is not None:
        dropped = [line for line in session.run.warnings if line != STALE]
        if dropped:
            parts.append(f"{len(dropped)} proposer warning{'' if len(dropped) == 1 else 's'}")
    if session.run_tests:
        parts.append("--run-tests: each check runs the goal's test commands")
    return ["  ".join(parts)]


def transcript_text(session: Session) -> Text:
    """The chat as styled lines. Assembled from `Text(str)` parts only, so
    nothing a person or a model typed is ever parsed as markup."""
    lines: list[Text] = []
    for kind, text in session.transcript:
        if kind == "you":
            line = Text("you> ", style="bold")
            line.append(Text(text))
        elif kind == "error":
            line = Text("error: " + text, style="yellow")
        elif kind == "info":
            line = Text(text, style="dim")
        else:
            line = Text(text)
        lines.append(line)
    return Text("\n").join(lines)


HINTS = (
    "r run (one model call)   c check   t tree   d distance   s state   "
    "! contradictions   / ask   q quit"
)

ASK_PLACEHOLDER = f"ask about the project -- 1 model call, up to {MAX_CALLS} with lookups"
"""The price, stated where it is read before it is paid."""


# --- the app ------------------------------------------------------------------------


class WatchApp(App[None]):
    """The shell: widgets, keys, one worker at a time, and the debounce."""

    CSS = """
    #header { dock: top; height: auto; padding: 0 1; background: $panel; }
    #banner { dock: top; height: auto; max-height: 40%; overflow-y: auto;
              padding: 0 1; display: none; }
    #banner.-shown { display: block; }
    #body { height: 1fr; min-height: 1; padding: 0 1; }
    #body.-hidden { display: none; }
    #treeview { display: none; height: 1fr; min-height: 1; padding: 0 1; }
    #treeview.-shown { display: block; }
    #legend { height: auto; text-style: dim; }
    #tree { height: 1fr; padding: 0; }
    #derived { display: none; height: 1fr; min-height: 1; padding: 0 1; }
    #derived.-shown { display: block; }
    #bottom { dock: bottom; height: auto; padding: 0 1; background: $panel; }
    #chat { display: none; height: auto; max-height: 40vh; }
    #chat.-shown { display: block; }
    #ask { border: none; height: 1; padding: 0 1; background: $panel; }
    Screen.-narrow #hints { display: none; }
    """
    BINDINGS = [
        Binding("r", "run", "Run (one model call)"),
        Binding("c", "check", "Check"),
        Binding("t", "tree", "Tree"),
        Binding("d", "distance", "Distance"),
        Binding("s", "state", "State"),
        Binding("exclamation_mark", "contradictions", "Contradictions"),
        Binding("slash", "ask", "Ask"),
        Binding("escape", "back", "Back", show=False),
        Binding("q", "quit", "Quit"),
    ]
    HORIZONTAL_BREAKPOINTS = [(0, "-narrow"), (60, "-wide")]

    def __init__(
        self,
        root: Path,
        *,
        run_tests: bool,
        timeout: float,
        run_at_launch: bool = False,
        notes: Iterable[str] = (),
        debounce: float = DEBOUNCE,
        full_run: Callable[..., Run] = full_run,
        recheck: Callable[..., Run] = recheck,
        ask: Callable[..., Turn] = chat_ask,
        record: Callable[..., tuple[str, ...]] = record,
        watcher_factory: Callable[[Path, Callable[[], None]], Watcher] = Watcher,
    ) -> None:
        super().__init__()
        self.session = Session(
            root=Path(root),
            run_tests=run_tests,
            notes=tuple(notes),
            run_pending=run_at_launch,
        )
        self._timeout = timeout
        self._debounce_delay = debounce
        self._full_run = full_run
        self._recheck = recheck
        self._ask = ask
        self._record = record
        self._watcher = watcher_factory(Path(root), self._changed_from_thread)
        self._debounce: Timer | None = None
        self._built: Built | None = None
        """The tree as last built, so a render that changes nothing rebuilds nothing."""

    # -- layout --

    def compose(self) -> ComposeResult:
        yield Static(id="header")
        yield Static(id="banner")
        with VerticalScroll(id="body"):
            yield Static(id="lines")
        # The second screen, shown in the body's place while `t` is on.
        with Vertical(id="treeview"):
            yield Static(id="legend", markup=False)
            yield Tree("", id="tree")
        # The derived views, one at a time, in the body's place while one is on.
        with VerticalScroll(id="derived"):
            yield Static(id="view")
        # The bottom dock: the chat above the status, the field beneath both.
        with Vertical(id="bottom"):
            with VerticalScroll(id="chat"):
                yield Static(id="transcript")
            yield Static(id="status")
            yield Input(id="ask", placeholder=ASK_PLACEHOLDER)
            yield Static(HINTS, id="hints", markup=False)

    def on_mount(self) -> None:
        self.session.watching = self._watcher.start()
        self.query_one("#body").focus()
        self._render()
        self._start(Tier.CHECK)

    def close(self) -> None:
        """Stop the watcher; safe to call twice, and before mount."""
        self._watcher.stop()

    # -- events in --

    def _changed_from_thread(self) -> None:
        """The watcher's thread → the app's loop. Before the loop exists or
        after it ended there is nobody to tell; that is fine."""
        try:
            self.call_from_thread(self._changed)
        except RuntimeError:
            pass

    def _chat_progress_from_thread(self, n: int) -> None:
        """The turn's thread → the app's loop: model call `n` is being made,
        so the status line can price the turn while it happens."""
        try:
            self.call_from_thread(self._chat_progress, n)
        except RuntimeError:
            pass

    def _chat_progress(self, n: int) -> None:
        self.session.chat_call_now = n
        self._render()

    def _changed(self) -> None:
        if self._debounce is not None:
            self._debounce.stop()
        self._debounce = self.set_timer(self._debounce_delay, self._fire)

    def _fire(self) -> None:
        self._debounce = None
        self._start(self.session.on_change())
        self._render()

    def action_run(self) -> None:
        self._start(self.session.on_run_requested())
        self._render()

    def action_check(self) -> None:
        self._start(self.session.on_check_requested())
        self._render()

    def action_ask(self) -> None:
        self.query_one("#ask", Input).focus()

    def action_tree(self) -> None:
        self.session.on_toggle_tree()
        self._render()
        self._focus_screen()

    def action_distance(self) -> None:
        self._show("distance")

    def action_state(self) -> None:
        self._show("state")

    def action_contradictions(self) -> None:
        self._show("contradictions")

    def _show(self, screen: str) -> None:
        self.session.on_show(screen)
        self._render()
        self._focus_screen()

    def action_back(self) -> None:
        """Escape: out of the field; then from any other screen back to the report."""
        if self.query_one("#ask", Input).has_focus:
            self._focus_screen()
            return
        if self.session.screen == "tree":
            self.session.on_toggle_tree()
            self._render()
        elif self.session.screen in DERIVED:
            self.session.on_show(self.session.screen)
            self._render()
        self._focus_screen()

    def on_resize(self, event: Resize) -> None:
        """The bar's width is the window's; nothing else on any screen is. The
        event's size is the new one; `self.size` still holds the old."""
        if self.session.screen in DERIVED:
            self._render_view(event.size.width)

    def _focus_screen(self) -> None:
        if self.session.screen == "tree":
            self.query_one("#tree", Tree).focus()
        elif self.session.screen in DERIVED:
            self.query_one("#derived").focus()
        else:
            self.query_one("#body").focus()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        if event.input.id != "ask":
            return
        event.input.clear()
        self._start(self.session.on_ask(event.value))
        self._render()

    def action_quit(self) -> None:
        self.close()
        self.exit()

    # -- one worker at a time --

    def _start(self, tier: Tier | None) -> None:
        if tier is None:
            return
        self.session.on_started(tier)
        root = self.session.root
        if tier is Tier.CHECK:
            work = partial(
                check,
                self.session.view(),
                root,
                run_tests=self.session.run_tests,
                timeout=self._timeout,
                recheck=self._recheck,
            )
        elif tier is Tier.CHAT:
            work = partial(
                self._ask,
                self.session.chat_pending or "",
                exchanges(self.session.transcript),
                self.session.chat_view(self._timeout),
                progress=self._chat_progress_from_thread,
            )
        else:
            # `Run.warnings` keeps what `warn` is told; the screen reads it there.
            work = partial(
                self._run_and_record,
                root,
                run_tests=self.session.run_tests,
                timeout=self._timeout,
                warn=lambda line: None,
            )
        # No `exclusive`: cancelling a thread worker is cooperative, so it would
        # orphan a model call or a running test command, not stop it. `busy`
        # is the gate. `exit_on_error=False`: a failed run is a note, not the
        # end of the window.
        self.run_worker(work, name=tier.value, group="pipeline", thread=True, exit_on_error=False)
        self._render()

    def _run_and_record(self, root: Path, **kwargs) -> Run:
        """A full run, then its entry in `.samt/history/`.

        On the worker thread, where the rest of the pipeline's disk work already
        is, and only after the run succeeded: a run that raised has no report to
        record. Anything the write has to say joins `Run.warnings`, which the
        footer already shows, so a history that could not be written is visible
        without becoming an outcome. `Session` never learns the entry exists —
        it holds state, not files.
        """
        run = self._full_run(root, **kwargs)
        lines = self._record(
            root, run, source="watch", run_tests=self.session.run_tests
        )
        return replace(run, warnings=(*run.warnings, *lines)) if lines else run

    def on_worker_state_changed(self, event: Worker.StateChanged) -> None:
        if event.worker.group != "pipeline":
            return
        tier = Tier(event.worker.name)
        if event.state is WorkerState.SUCCESS:
            if tier is Tier.CHECK:
                self.session.on_check_done(event.worker.result)
            elif tier is Tier.CHAT:
                self.session.on_chat_done(event.worker.result)
            else:
                self.session.on_run_done(event.worker.result)
        elif event.state is WorkerState.ERROR:
            self.session.on_error(tier, event.worker.error)
        elif event.state is not WorkerState.CANCELLED:
            return  # pending, running
        following = self.session.after(tier)
        self._render()
        self._start(following)

    # -- the screen --

    def _render(self) -> None:
        self.query_one("#header", Static).update(painted(header(self.session)))
        shout = banner(self.session)
        banner_widget = self.query_one("#banner", Static)
        banner_widget.set_class(bool(shout), "-shown")
        banner_widget.update(painted(shout))
        self.query_one("#lines", Static).update(painted(body(self.session)))
        chat = self.query_one("#chat", VerticalScroll)
        chat.set_class(bool(self.session.transcript), "-shown")
        self.query_one("#transcript", Static).update(transcript_text(self.session))
        chat.scroll_end(animate=False)
        self.query_one("#status", Static).update(painted(status(self.session)))
        screen = self.session.screen
        self.query_one("#body").set_class(screen != "report", "-hidden")
        self.query_one("#treeview").set_class(screen == "tree", "-shown")
        self.query_one("#derived").set_class(screen in DERIVED, "-shown")
        if screen == "tree":
            self._render_tree()
        elif screen in DERIVED:
            self._render_view()

    # -- the derived views --
    #
    # `views.py` lines from `Session.report` and `Session.inputs`, styled by
    # part kind like the tree's labels. The width is the only thing the window
    # adds, and it decides how many cells the bar gets, never a number on it.

    def _render_view(self, width: int | None = None) -> None:
        width = (self.size.width if width is None else width) - 2  # the container's padding
        session = self.session
        screen = session.screen
        if screen == "distance":
            lines = distance(session.report, session.inputs, width)
            self.query_one("#view", Static).update(_lines_text(lines))
            return
        judged = None if session.run is None else session.run.inputs
        if screen == "state":
            header, rows = state(session.report, judged, session.inputs)
        else:
            header, rows = contradictions(session.report, judged or session.inputs)
        self.query_one("#view", Static).update(laid_out(header, rows, width))

    # -- the tree screen --
    #
    # Built from `Session.snapshot` and `Session.report` by `tree.build`, and
    # nothing else: the same two objects the header and the body read. Rebuilt
    # only when that build differs from the last, with what the reader opened
    # or closed by hand carried over, so a refresh keeps their place.

    def _render_tree(self) -> None:
        built = build_tree(self.session.snapshot, self.session.report)
        if built == self._built:
            return
        widget = self.query_one("#tree", Tree)
        opened, closed, cursor = self._tree_state(widget)
        self._built = built
        self.query_one("#legend", Static).update("\n".join(built.legend))
        widget.reset(label_text(built.root.parts()), ("dir", ""))
        nodes: dict[tuple[str, str], TreeNode] = {("dir", ""): widget.root}
        _grow(widget.root, built.root, opened, closed, nodes)
        widget.root.expand()
        if cursor in nodes:
            widget.move_cursor(nodes[cursor])

    def _tree_state(
        self, widget: Tree
    ) -> tuple[set[tuple[str, str]], set[tuple[str, str]], tuple[str, str] | None]:
        """What the reader changed by hand, relative to the last build's defaults:
        directories opened that default closed, closed that default open, files
        opened to their claims — and where the cursor is."""
        opened: set[tuple[str, str]] = set()
        closed: set[tuple[str, str]] = set()
        if self._built is None:
            return opened, closed, None
        defaults = {("dir", d.path): d.expanded_by_default for d in self._built.root.walk()}

        def walk(node: TreeNode) -> None:
            key = node.data
            if node.parent is not None and key is not None and node.allow_expand:
                default = defaults.get(key, False)
                if node.is_expanded and not default:
                    opened.add(key)
                if not node.is_expanded and default:
                    closed.add(key)
            for child in node.children:
                walk(child)

        walk(widget.root)
        cursor = widget.cursor_node.data if widget.cursor_node is not None else None
        return opened, closed, cursor


def _grow(
    parent: TreeNode,
    node: Dir,
    opened: set[tuple[str, str]],
    closed: set[tuple[str, str]],
    nodes: dict[tuple[str, str], TreeNode],
) -> None:
    """One directory's children as tree nodes, in `tree.py`'s order. A file with
    marks opens to one line per claim (the verdict, the criterion, the
    statement) and, under a claim, the verifier's detail for every check on
    that file that did not pass."""
    for sub in node.dirs:
        key = ("dir", sub.path)
        expand = (sub.expanded_by_default and key not in closed) or key in opened
        child = parent.add(label_text(sub.parts()), data=key, expand=expand)
        nodes[key] = child
        _grow(child, sub, opened, closed, nodes)
    for file in node.files:
        key = ("file", file.path)
        if not file.marks:
            nodes[key] = parent.add_leaf(label_text(file.parts()), data=key)
            continue
        child = parent.add(label_text(file.parts()), data=key, expand=key in opened)
        nodes[key] = child
        for mark in file.marks:
            if not mark.failed:
                child.add_leaf(label_text(mark.parts()))
                continue
            claim = child.add(label_text(mark.parts()), expand=True)
            for detail in mark.failed:
                claim.add_leaf(label_text(((f"- {detail}", "detail"),)))


def _lines_text(lines: Iterable[Line]) -> Text:
    return Text("\n").join(label_text(line) for line in lines)


def laid_out(header: Iterable[Line], rows: Iterable[Row], width: int) -> RenderableType:
    """A two-sided view for the screen: the header, then every row with its
    left side beside its right in two equal columns when the window is
    `views.COLUMNS_MIN` wide or wider, and left above right (the right
    indented, as `views.rows_text` stacks them) when it is not. The words are
    the view's; only their placement is decided here."""
    parts: list[RenderableType] = [_lines_text(header)]
    rows = list(rows)
    if not rows:
        return Group(*parts)
    if width >= COLUMNS_MIN:
        table = Table.grid(expand=True, padding=(0, 2, 0, 0))
        table.add_column(ratio=1)
        table.add_column(ratio=1)
        for left, right in rows:
            table.add_row(Text(""), Text(""))
            table.add_row(_lines_text(left), _lines_text(right))
        parts.append(table)
        return Group(*parts)
    for left, right in rows:
        parts.append(Text(""))
        parts.append(_lines_text(left))
        parts.append(
            Text("\n").join(Text("    ").append_text(label_text(line)) for line in right)
        )
    return Group(*parts)
