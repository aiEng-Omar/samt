"""`samt watch` shows verdicts; these tests check it cannot make one, cannot
spend money on its own, and cannot write.

Three layers, cheapest first. `Session` is plain state, so the rules — a
change while busy waits, `r` while busy is ignored, `--run` fires once after
the first check — are asserted without a terminal. `check` runs against a
real sample project with hand-built claims, so "the verifier looked again" is
the real verifier looking. The app tests drive Textual headless with the
model, the watcher and the clock replaced by fakes; the fake run's call list
is the proof that no file event ever reaches the model.

No test here holds credentials, and none imports the SDK's network path: a
missed seam fails on `OPENROUTER_API_KEY` being absent, never by dialling out.
"""

import io
import os
import re
import subprocess
import sys
import threading
from datetime import datetime
from pathlib import Path

import pytest
from rich.console import Console
from textual.widgets import Input, Static, Tree
from typer.testing import CliRunner

import samt.cli
import samt.watch
from samt.chat import MAX_CALLS, Turn
from samt.cli import EXIT_NO_REPORT, GoalChanged, Run, main, watch_app
from samt.loader import PROJECT_STATE, REPORT_BEGIN, REPORT_END, load
from samt.models import Claim, Verdict
from samt.proposer import KEY_ENV, Proposed, ProposerError
from samt.report import HEADLINE, build, goal_lines, phase_lines
from samt.snapshot import take
from samt.tree import UNEXAMINED
from samt.tree import build as build_tree
from samt.views import NO_RUN, cells_for, contradictions, distance, rows_text, state, text
from samt.verifier import verify
from samt.watch import (
    _VERDICT_STYLE,
    ASK_PLACEHOLDER,
    FILE_EVENTS,
    HINTS,
    Checked,
    EchoGuard,
    Session,
    Tier,
    View,
    WatchApp,
    Watcher,
    banner,
    body,
    check,
    header,
    label_text,
    laid_out,
    paint,
    relevant,
    status,
    transcript_text,
)
from test_cli import CLAIMS as WIRE_CLAIMS
from test_cli import declared_options, plain
from test_proposer import PLANTED, sample_project, write

REPO = Path(__file__).resolve().parents[1]
VERDICT_WORD = re.compile(r"b(CONTRADICTED|UNVERIFIED|VERIFIED)b")

GOLDEN_TEXT = sorted((REPO / "tests" / "golden" / "expected").glob("*.txt"))

CLAIMS = [Claim(**claim) for claim in WIRE_CLAIMS]
"""The three hand-built claims from test_cli: one VERIFIED on the sample
project, one CONTRADICTED (the planted lie), one UNVERIFIED (README)."""


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture(autouse=True)
def _offline(monkeypatch):
    monkeypatch.delenv(KEY_ENV, raising=False)


@pytest.fixture
def planted(tmp_path: Path) -> Path:
    root, _, _ = sample_project(tmp_path)
    return root


def judged(root: Path, claims: list[Claim] = CLAIMS) -> Run:
    """A `Run` the verifier built from hand-written claims: no proposer anywhere."""
    inputs = load(root)
    results = verify(claims, inputs.state, root, None)
    proposed = Proposed(claims=claims, pruned=[], rejected=[])
    return Run(inputs=inputs, proposed=proposed, report=build(results, inputs), warnings=())


def never(*args, **kwargs):
    raise AssertionError("the model must not be called here")


def tree(root: Path) -> dict[str, tuple[int, int]]:
    return {
        str(path.relative_to(root)): (path.stat().st_size, path.stat().st_mtime_ns)
        for path in root.rglob("*")
        if path.is_file() and "__pycache__" not in path.parts
    }


# --- the session: rules without a terminal ----------------------------------------


def session(**overrides) -> Session:
    return Session(**{"root": Path("."), "run_tests": False, **overrides})


def test_a_change_while_idle_starts_a_check():
    s = session()
    assert s.on_change() is Tier.CHECK
    assert s.changes == 1 and s.changed_at is not None


def test_a_change_while_busy_marks_dirty_and_starts_nothing():
    s = session()
    s.on_started(Tier.RUN)
    assert s.on_change() is None
    assert s.dirty


def test_n_changes_during_a_run_collapse_to_one_check_after():
    s = session()
    s.on_started(Tier.RUN)
    for _ in range(5):
        s.on_change()
    assert s.after(Tier.RUN) is Tier.CHECK
    assert s.busy is None and not s.dirty
    assert s.after(Tier.CHECK) is None


def test_r_while_busy_is_ignored_and_says_so():
    s = session()
    s.on_started(Tier.CHECK)
    assert s.on_run_requested() is None
    assert "busy" in (s.note or "")
    assert not s.dirty and not s.run_pending


def test_r_while_idle_is_one_run():
    assert session().on_run_requested() is Tier.RUN


def test_the_launch_run_fires_once_after_the_first_check():
    s = session(run_pending=True)
    s.on_started(Tier.CHECK)
    assert s.after(Tier.CHECK) is Tier.RUN
    s.on_started(Tier.RUN)
    assert s.after(Tier.RUN) is None


def test_a_full_run_counts_and_clears_the_stale_goal_flag(planted: Path):
    s = session(goal_changed=True, note="old", problem="old")
    s.on_run_done(judged(planted), datetime(2026, 8, 31, 14, 2))
    assert s.runs == 1 and s.run_at == datetime(2026, 8, 31, 14, 2)
    assert not s.goal_changed and s.note is None and s.problem is None
    assert s.inputs == s.run.inputs


def test_a_check_with_a_second_look_replaces_the_report(planted: Path):
    s = session()
    first = judged(planted)
    s.on_run_done(first)
    at = datetime(2026, 8, 31, 14, 31)
    again = judged(planted)
    s.on_check_done(Checked(at, first.inputs, None, None, True, None, again, False))
    assert s.run is again and s.rechecked_at == at and s.behind


def test_a_problem_keeps_the_last_report_and_shows_it(planted: Path):
    s = session()
    run = judged(planted)
    s.on_run_done(run)
    s.on_check_done(Checked(datetime.now(), None, "FINAL_RESULT.md is missing", None, False, None, None, False))
    assert s.run is run
    assert "FINAL_RESULT.md is missing" in "\n".join(header(s))


def test_an_outcome_is_a_note_and_a_bug_is_kept_for_stderr():
    s = session()
    s.on_error(Tier.RUN, ProposerError("no credentials"))
    assert s.note == "run: no credentials" and s.crashes == []
    s.on_error(Tier.CHECK, RuntimeError("boom"))
    assert len(s.crashes) == 1 and "boom" in s.crashes[0]
    assert "bug" in s.note


# --- check: the free tier, on a real project ---------------------------------------


def test_before_any_run_a_check_reads_the_goal_and_never_looks_again(planted: Path):
    checked = check(View(None, None, None), planted, run_tests=False, timeout=5, recheck=never)
    assert checked.problem is None and checked.run is None and not checked.goal_changed
    assert [p.title.split()[-1] for p in checked.inputs.phases] == ["model", "Report"]
    assert checked.snapshot is not None and checked.behind is False


def test_after_a_run_the_verifier_looks_again_and_the_disk_decides(planted: Path, monkeypatch):
    monkeypatch.setattr(samt.cli, "propose", never)
    run = judged(planted)
    assert run.report.contradicted == 1

    write(planted, PLANTED, "def render():\n    pass\n")
    checked = check(View(run, run.inputs, None), planted, run_tests=False, timeout=5)
    assert checked.run is not None
    assert checked.run.report.contradicted == 0 and checked.run.report.verified == 2
    assert checked.run.proposed is run.proposed  # the same claims, judged again

    (planted / PLANTED).unlink()
    checked = check(View(checked.run, checked.inputs, checked.snapshot), planted, run_tests=False, timeout=5)
    assert checked.run.report.contradicted == 1


def test_nothing_observable_changed_means_no_second_look(planted: Path):
    run = judged(planted)
    view = View(run, load(planted), take(planted))
    checked = check(view, planted, run_tests=False, timeout=5, recheck=never)
    assert checked.run is None and not checked.goal_changed


def test_a_goal_change_marks_the_verdicts_stale_and_skips_the_second_look(planted: Path):
    run = judged(planted)
    goal = (planted / "FINAL_RESULT.md").read_text(encoding="utf-8")
    write(planted, "FINAL_RESULT.md", goal.replace("defines def render", "defines def draw"))
    checked = check(View(run, run.inputs, take(planted)), planted, run_tests=False, timeout=5, recheck=never)
    assert checked.goal_changed and checked.run is None
    assert checked.inputs.phases != run.inputs.phases


def test_a_done_line_added_since_the_proposal_is_judged_without_a_model(planted: Path, monkeypatch):
    monkeypatch.setattr(samt.cli, "propose", never)
    run = judged(planted)
    state = (planted / PROJECT_STATE).read_text(encoding="utf-8")
    write(planted, PROJECT_STATE, state.replace("## Done\n", "## Done\n- README.md documents the report command\n"))
    checked = check(View(run, run.inputs, take(planted)), planted, run_tests=False, timeout=5)
    assert checked.run.report.contradicted == 2  # README's claim now has an accuser


def test_an_unreadable_input_is_a_problem_not_an_exception(planted: Path):
    (planted / "FINAL_RESULT.md").unlink()
    checked = check(View(None, None, None), planted, run_tests=False, timeout=5, recheck=never)
    assert checked.inputs is None and "FINAL_RESULT.md" in checked.problem


# --- the watcher -------------------------------------------------------------------


class FakeObserver:
    def __init__(self, fail: Exception | None = None) -> None:
        self.scheduled: list[tuple] = []
        self.started = self.stopped = False
        self.joined: float | None = None
        self.fail = fail

    def schedule(self, handler, path, *, recursive=False, event_filter=None):
        self.scheduled.append((handler, path, recursive, event_filter))

    def start(self):
        if self.fail is not None:
            raise self.fail
        self.started = True

    def stop(self):
        self.stopped = True

    def join(self, timeout=None):
        self.joined = timeout


class Event:
    def __init__(self, src_path, event_type="modified", is_directory=False, dest_path=""):
        self.src_path = str(src_path)
        self.event_type = event_type
        self.is_directory = is_directory
        self.dest_path = str(dest_path) if dest_path else ""


def watching(root: Path, notify=lambda: None) -> tuple[Watcher, FakeObserver]:
    observer = FakeObserver()
    return Watcher(root, notify, observer_factory=lambda: observer), observer


@pytest.mark.parametrize(
    "path, expected",
    [
        (".git/HEAD", False),
        (".git/refs/heads/main", False),
        (".venv/Lib/site-packages/x.py", False),
        # The window's own history entry must not wake the window that wrote it.
        (".samt/history/20260906T140322Z.json", False),
        (".samt/.gitignore", False),
        ("node_modules/a/b.js", False),
        ("src/app/node_modules/x.js", False),
        ("PROJECT_STATE.md", True),
        ("FINAL_RESULT.md", True),
        ("src/app/models.py", True),
        ("build", True),  # a *file* named like a skipped directory
    ],
)
def test_relevant_follows_the_snapshots_skip_list(tmp_path: Path, path: str, expected: bool):
    assert relevant(tmp_path, str(tmp_path / path)) is expected


def test_the_schedule_is_one_recursive_watch_filtered_to_file_events(tmp_path: Path):
    watcher, observer = watching(tmp_path)
    assert watcher.start() is None
    (handler, path, recursive, event_filter), = observer.scheduled
    assert path == str(tmp_path.resolve()) and recursive is True
    assert event_filter == FILE_EVENTS
    assert observer.started


def test_events_under_skipped_directories_and_directory_events_never_notify(tmp_path: Path):
    calls = []
    watcher, observer = watching(tmp_path, lambda: calls.append(1))
    watcher.start()
    handler = observer.scheduled[0][0]
    root = tmp_path.resolve()
    handler.on_any_event(Event(root / ".git" / "index", "created"))
    handler.on_any_event(Event(root / ".venv" / "x.py", "created"))
    handler.on_any_event(Event(root / "src", "modified", is_directory=True))
    assert calls == []
    handler.on_any_event(Event(root / "src" / "app" / "models.py", "created"))
    handler.on_any_event(Event(root / PROJECT_STATE, "deleted"))
    handler.on_any_event(Event(root / ".git" / "x", "moved", dest_path=root / "README.md"))
    assert calls == [1, 1, 1]


def test_a_modified_event_with_the_same_mtime_is_an_echo(tmp_path: Path):
    path = tmp_path / "a.py"
    path.write_text("x", encoding="utf-8")
    guard = EchoGuard()
    assert guard.changed(str(path), "modified")
    assert not guard.changed(str(path), "modified")  # our own read, or a second event
    os.utime(path, ns=(path.stat().st_atime_ns, path.stat().st_mtime_ns + 1_000_000))
    assert guard.changed(str(path), "modified")
    assert guard.changed(str(path), "created")  # never an echo
    assert guard.changed(str(tmp_path / "gone.py"), "modified")  # vanished: a change


def test_a_watcher_that_cannot_start_is_a_note(tmp_path: Path):
    observer = FakeObserver(fail=OSError(28, "inotify watch limit reached"))
    watcher = Watcher(tmp_path, lambda: None, observer_factory=lambda: observer)
    note = watcher.start()
    assert note is not None and "not watching" in note and "inotify" in note and "c re-checks" in note
    watcher.stop()  # nothing started, nothing to join
    assert not observer.stopped


def test_stop_stops_and_joins_with_a_timeout(tmp_path: Path):
    watcher, observer = watching(tmp_path)
    watcher.start()
    watcher.stop()
    watcher.stop()
    assert observer.stopped and observer.joined == 2


def test_a_notification_before_the_app_runs_is_swallowed(planted: Path):
    app = WatchApp(planted, run_tests=False, timeout=5, watcher_factory=lambda r, n: watching(r, n)[0])
    app._changed_from_thread()  # the loop does not exist yet: RuntimeError inside, nothing outside


# --- lines to text -------------------------------------------------------------------


@pytest.mark.parametrize("expected", GOLDEN_TEXT, ids=lambda path: path.stem)
def test_paint_preserves_every_golden_line_verbatim(expected: Path):
    for line in expected.read_text(encoding="utf-8").splitlines():
        assert paint(line).plain == line


def test_paint_parses_no_markup_in_user_text():
    line = "  2.1 [met] the [bold]title[/bold] has [brackets] and [/]"
    assert paint(line).plain == line


def test_the_contradicted_style_survives_a_monochrome_terminal():
    styles = {str(span.style) for span in paint(HEADLINE).spans}
    assert any("reverse" in style and "bold" in style for style in styles)
    verified_styles = {str(span.style) for span in paint("        VERIFIED      x").spans}
    unverified_styles = {str(span.style) for span in paint("        UNVERIFIED    x").spans}
    assert "green" in "".join(verified_styles) and "green" not in "".join(unverified_styles)


def styles_at(line: str, at: int) -> list[str]:
    """The styles covering the character at `at` — what the eye sees there."""
    return [str(span.style) for span in paint(line).spans if span.start <= at < span.end]


def test_a_verdict_named_in_a_criterion_is_prose_not_a_verdict():
    # This repo's own goal file says CONTRADICTED inside its criteria. Painting
    # those would be the window claiming a verdict the verifier never issued.
    mentions = [line for line in goal_lines(load(REPO).phases) if "CONTRADICTED" in line]
    assert len(mentions) >= 3, "this repo's goal file no longer exercises the case"
    for line in mentions:
        assert styles_at(line, line.index("CONTRADICTED")) == []


def test_a_criterion_that_mentions_a_verdict_keeps_its_tag_painted_and_its_text_plain():
    line = "  3.1 [NOT met] the planted false claim is reported as CONTRADICTED"
    assert styles_at(line, line.index("[NOT met]")) == ["yellow"]
    assert styles_at(line, line.index("CONTRADICTED")) == []


def test_every_verdict_is_painted_in_the_claim_column_and_nowhere_else_on_the_line():
    for verdict in Verdict:
        # The column report.py prints a claim's verdict in, with a statement
        # beside it that happens to name a verdict of its own.
        line = f"        {verdict.value:<12}  a claim about CONTRADICTED handling"
        assert styles_at(line, line.index(verdict.value)), line
        assert styles_at(line, line.rindex("CONTRADICTED")) == []
        assert styles_at(line, 0) == []  # the indent is an anchor, not a highlight


def test_the_summary_count_and_the_banner_are_still_painted():
    summary = "Verified 12   Unverified 3   CONTRADICTED 1"
    assert styles_at(summary, summary.index("CONTRADICTED"))
    assert styles_at(HEADLINE, HEADLINE.index("CONTRADICTED"))


def test_the_golden_reports_paint_the_verdicts_report_py_actually_printed():
    # The anchors are positions in report.py's output; these pin them against
    # the real thing, so a spacing change there cannot silently unpaint them.
    columns = summaries = 0
    for expected in GOLDEN_TEXT:
        for line in expected.read_text(encoding="utf-8").splitlines():
            for verdict in Verdict:
                if line.startswith(f"        {verdict.value}"):
                    painted_as = styles_at(line, 8)
                    assert painted_as, line
                    assert ("reverse" in painted_as[0]) is (verdict is Verdict.CONTRADICTED)
                    columns += 1
            if line.startswith("Verified ") and "CONTRADICTED" in line:
                assert styles_at(line, line.index("CONTRADICTED")), line
                summaries += 1
    assert columns and summaries


def test_goal_lines_carry_no_tag_and_the_reports_numbering(planted: Path):
    inputs = load(planted)
    lines = goal_lines(inputs.phases)
    assert lines == [
        "Phase 1 -- Data model",
        "  1.1 src/app/models.py defines class Claim with a check method",
        "",
        "Phase 2 -- Report",
        "  2.1 src/app/report.py exists and defines def render",
        "  2.2 README.md documents the report command",
    ]
    assert not any("[" in line for line in lines)


def test_the_body_is_report_py_lines_and_nothing_else(planted: Path):
    s = session(root=planted)
    s.inputs = load(planted)
    assert body(s) == goal_lines(s.inputs.phases)
    run = judged(planted)
    s.on_run_done(run)
    expected: list[str] = []
    for phase in run.report.phases:
        if expected:
            expected.append("")
        expected.extend(phase_lines(phase, current=phase.number == run.report.current_phase))
    assert body(s) == expected
    assert banner(s)[1] == HEADLINE and "> src/app/report.py" in "\n".join(banner(s))


def test_the_header_states_the_cost_before_and_after_a_run(planted: Path):
    s = session(root=planted)
    text = "\n".join(header(s))
    assert "no full run yet" in text and "one model call" in text
    s.on_run_done(judged(planted), datetime(2026, 8, 31, 14, 2))
    text = "\n".join(header(s))
    assert "1 full run this session" in text and "14:02:00" in text
    assert "Verified 1   Unverified 1   CONTRADICTED 1" in text
    s.on_check_done(Checked(datetime(2026, 8, 31, 14, 31), s.inputs, None, None, True, None, judged(planted), False))
    text = "\n".join(header(s))
    assert "verifier looked again 14:31:00" in text and "BEHIND THE DISK" in text
    s.goal_changed = True
    assert "goal changed since the last run" in "\n".join(header(s))


def test_the_header_shows_the_state_files_pointer_before_the_first_run():
    from samt.sync import Pointer

    s = session(pointer=Pointer("phase 2 of 7 -- Verifier", "2.1 the verifier", "2026-08-30"))
    text = "\n".join(header(s))
    assert "as of 2026-08-30" in text and "phase 2 of 7 -- Verifier" in text and "2.1 the verifier" in text
    assert "VERIFIED" not in text.upper().replace("UNVERIFIED", "") or "Verified" not in text


def test_status_names_the_watcher_the_busy_tier_and_the_run_tests_price():
    s = session(run_tests=True)
    s.watching = "not watching (x); c re-checks by hand"
    s.on_started(Tier.RUN)
    line = status(s)[0]
    assert "running (model call)" in line and "not watching" in line and "--run-tests" in line


# --- the app, headless -------------------------------------------------------------


def make_app(root: Path, full_run=None, **overrides):
    calls: list[Path] = []
    observer = FakeObserver()

    def fake_run(root_, *, run_tests, timeout, warn):
        calls.append(root_)
        return judged(root_)

    factory = overrides.pop(
        "watcher_factory", lambda r, n: Watcher(r, n, observer_factory=lambda: observer)
    )
    app = WatchApp(
        root,
        run_tests=False,
        timeout=5,
        debounce=0.01,
        full_run=full_run or fake_run,
        watcher_factory=factory,
        **overrides,
    )
    return app, calls, observer


async def settle(app, pilot, delay: float | None = None) -> None:
    await pilot.pause(delay)
    await app.workers.wait_for_complete()
    await pilot.pause()


def shown(app, selector: str) -> str:
    content = app.query_one(selector, Static).content
    return content.plain if hasattr(content, "plain") else str(content)


@pytest.mark.anyio
async def test_launch_shows_the_goal_and_the_state_files_pointer_and_calls_nothing(planted: Path):
    state = (planted / PROJECT_STATE).read_text(encoding="utf-8")
    block = (
        f"{REPORT_BEGIN} 2026-08-30 -->\n## Derived from the last run\n\n"
        "- heading toward: phase 2 of 2 -- Report\n"
        "- first unmet: 2.1 src/app/report.py exists and defines def render\n"
        f"- as of 2026-08-30; run `samt .` for a fresh answer\n{REPORT_END}\n"
    )
    write(planted, PROJECT_STATE, state + "\n" + block)
    app, calls, _ = make_app(planted)
    async with app.run_test(size=(60, 16)) as pilot:
        await settle(app, pilot)
        head = shown(app, "#header")
        assert "no full run yet" in head and "as of 2026-08-30" in head and "phase 2 of 2" in head
        assert "Phase 2 -- Report" in shown(app, "#lines") and "[" not in shown(app, "#lines")
        assert not app.query_one("#banner").has_class("-shown")
    assert calls == [] and app.session.runs == 0


@pytest.mark.anyio
async def test_r_runs_once_and_the_screen_shouts_the_lie(planted: Path):
    app, calls, _ = make_app(planted)
    async with app.run_test(size=(60, 16)) as pilot:
        await settle(app, pilot)
        await pilot.press("r")
        await settle(app, pilot)
        assert calls == [planted] and app.session.runs == 1
        assert "1 full run this session" in shown(app, "#header")
        assert app.query_one("#banner").has_class("-shown")
        assert HEADLINE in shown(app, "#banner") and "src/app/report.py does not exist" in shown(app, "#banner")
        assert "2.1 [NOT met]" in shown(app, "#lines") and "CONTRADICTED" in shown(app, "#lines")


@pytest.mark.anyio
async def test_the_run_flag_runs_once_at_launch(planted: Path):
    app, calls, _ = make_app(planted, run_at_launch=True)
    async with app.run_test(size=(60, 16)) as pilot:
        await settle(app, pilot)
        await settle(app, pilot)
    assert calls == [planted] and app.session.runs == 1 and not app.session.run_pending


@pytest.mark.anyio
async def test_r_while_a_run_is_in_flight_starts_no_second_run(planted: Path):
    gate = threading.Event()
    calls: list[Path] = []

    def slow_run(root, *, run_tests, timeout, warn):
        calls.append(root)
        gate.wait(5)
        return judged(root)

    app, _, _ = make_app(planted, full_run=slow_run)
    async with app.run_test(size=(60, 16)) as pilot:
        await settle(app, pilot)
        await pilot.press("r")
        await pilot.pause(0.05)
        await pilot.press("r")
        await pilot.pause(0.05)
        assert app.session.busy is Tier.RUN and "busy" in shown(app, "#header")
        gate.set()
        await settle(app, pilot)
    assert calls == [planted] and app.session.runs == 1


@pytest.mark.anyio
async def test_file_changes_check_and_never_call_the_model(planted: Path, monkeypatch):
    checks: list[View] = []
    real_check = samt.watch.check

    def counting_check(view, root, **kwargs):
        checks.append(view)
        return real_check(view, root, **kwargs)

    monkeypatch.setattr(samt.watch, "check", counting_check)
    app, calls, _ = make_app(planted)
    async with app.run_test(size=(60, 16)) as pilot:
        await settle(app, pilot)
        assert len(checks) == 1  # the one at launch
        for _ in range(5):
            app._changed()
        await settle(app, pilot, 0.1)
        assert len(checks) == 2  # five events, one quiet period, one check
        assert app.session.changes == 0 and app.session.changed_at is not None
    assert calls == [] and app.session.runs == 0


@pytest.mark.anyio
async def test_changes_during_a_run_collapse_into_one_check_after_it(planted: Path, monkeypatch):
    checks: list[View] = []
    real_check = samt.watch.check
    monkeypatch.setattr(samt.watch, "check", lambda v, r, **k: (checks.append(v), real_check(v, r, **k))[1])
    gate = threading.Event()

    def slow_run(root, *, run_tests, timeout, warn):
        gate.wait(5)
        return judged(root)

    app, _, _ = make_app(planted, full_run=slow_run)
    async with app.run_test(size=(60, 16)) as pilot:
        await settle(app, pilot)
        await pilot.press("r")
        await pilot.pause(0.05)
        for _ in range(3):
            app._changed()
        await pilot.pause(0.05)
        assert app.session.dirty and len(checks) == 1
        gate.set()
        await settle(app, pilot)
        await settle(app, pilot)
    assert len(checks) == 2 and app.session.runs == 1 and not app.session.dirty


@pytest.mark.anyio
async def test_a_change_after_a_run_makes_the_verifier_look_again(planted: Path, monkeypatch):
    monkeypatch.setattr(samt.cli, "propose", never)
    app, calls, _ = make_app(planted)
    async with app.run_test(size=(60, 16)) as pilot:
        await settle(app, pilot)
        await pilot.press("r")
        await settle(app, pilot)
        assert app.session.report.contradicted == 1
        write(planted, PLANTED, "def render():\n    pass\n")
        app._changed()
        await settle(app, pilot, 0.1)
        assert app.session.report.contradicted == 0
        assert not app.query_one("#banner").has_class("-shown")
        assert "verifier looked again" in shown(app, "#header")
    assert calls == [planted]  # still the one model call


@pytest.mark.anyio
async def test_a_provider_failure_is_a_note_and_the_window_keeps_working(planted: Path):
    def failing(root, *, run_tests, timeout, warn):
        raise ProposerError("no credentials: set OPENROUTER_API_KEY")

    app, _, _ = make_app(planted, full_run=failing)
    async with app.run_test(size=(60, 16)) as pilot:
        await settle(app, pilot)
        await pilot.press("r")
        await settle(app, pilot)
        assert app.session.run is None and app.session.busy is None
        assert "no credentials" in shown(app, "#header")
        before = app.session.checked_at
        await pilot.press("c")
        await settle(app, pilot)
        assert app.session.checked_at != before
    assert app.session.crashes == []


@pytest.mark.anyio
async def test_a_run_that_failed_records_nothing(planted: Path):
    # There is no report to record, and half a run is not a run.
    def failing(root, *, run_tests, timeout, warn):
        raise ProposerError("no credentials: set OPENROUTER_API_KEY")

    app, _, _ = make_app(planted, full_run=failing)
    async with app.run_test(size=(60, 16)) as pilot:
        await settle(app, pilot)
        await pilot.press("r")
        await settle(app, pilot)
    assert not (planted / ".samt").exists()


@pytest.mark.anyio
async def test_a_history_that_could_not_be_written_is_a_footer_note_not_an_outcome(planted: Path):
    def refuse(root, run, *, source, run_tests):
        return ("history not written: read-only file system",)

    app, calls, _ = make_app(planted, record=refuse)
    async with app.run_test(size=(60, 16)) as pilot:
        await settle(app, pilot)
        await pilot.press("r")
        await settle(app, pilot)
        assert calls == [planted]
        assert app.session.run is not None  # the verdicts arrived regardless
        assert "history not written" in "\n".join(app.session.run.warnings)
        assert app.session.crashes == []


@pytest.mark.anyio
async def test_the_recorded_run_is_the_one_the_screen_is_showing(planted: Path):
    seen: list[tuple[str, bool]] = []

    def spy(root, run, *, source, run_tests):
        seen.append((source, run.report.contradicted > 0))
        return ()

    app, _, _ = make_app(planted, record=spy)
    async with app.run_test(size=(60, 16)) as pilot:
        await settle(app, pilot)
        await pilot.press("r")
        await settle(app, pilot)
        app._changed()  # a free check must not record
        await settle(app, pilot, 0.1)
    assert seen == [("watch", True)]


@pytest.mark.anyio
async def test_a_bug_in_a_run_is_kept_for_stderr_and_does_not_end_the_session(planted: Path):
    def buggy(root, *, run_tests, timeout, warn):
        raise RuntimeError("boom")

    app, _, _ = make_app(planted, full_run=buggy)
    async with app.run_test(size=(60, 16)) as pilot:
        await settle(app, pilot)
        await pilot.press("r")
        await settle(app, pilot)
        assert "internal error" in shown(app, "#header")
        await pilot.press("c")
        await settle(app, pilot)
        assert app.session.busy is None
    assert len(app.session.crashes) == 1 and "boom" in app.session.crashes[0]


@pytest.mark.anyio
async def test_a_watcher_that_cannot_start_leaves_c_and_r_working(planted: Path):
    failing = FakeObserver(fail=OSError(28, "inotify watch limit reached"))
    app, calls, _ = make_app(
        planted, watcher_factory=lambda r, n: Watcher(r, n, observer_factory=lambda: failing)
    )
    async with app.run_test(size=(60, 16)) as pilot:
        await settle(app, pilot)
        assert "not watching" in shown(app, "#status")
        await pilot.press("c")
        await settle(app, pilot)
        await pilot.press("r")
        await settle(app, pilot)
    assert calls == [planted]


@pytest.mark.anyio
async def test_a_tiny_terminal_still_renders_and_takes_keys(planted: Path):
    app, calls, _ = make_app(planted)
    async with app.run_test(size=(40, 12)) as pilot:
        await settle(app, pilot)
        await pilot.resize_terminal(20, 5)
        await pilot.pause()
        await pilot.press("r")
        await settle(app, pilot)
        assert app.screen.has_class("-narrow")
        assert "samt watch" in shown(app, "#header")
        await pilot.resize_terminal(100, 30)
        await pilot.pause()
        assert app.screen.has_class("-wide")
    assert calls == [planted]


@pytest.mark.anyio
async def test_q_stops_the_watcher_and_the_run_wrote_only_its_history_entry(planted: Path):
    # The window writes one thing and one thing only: the entry a completed full
    # run leaves behind, plus the file that keeps the directory out of git. The
    # check that follows adds nothing -- a second look is not a run.
    before = tree(planted)
    app, _, observer = make_app(planted)
    async with app.run_test(size=(60, 16)) as pilot:
        await settle(app, pilot)
        await pilot.press("r")
        await settle(app, pilot)
        app._changed()
        await settle(app, pilot, 0.1)
        await pilot.press("q")
        await pilot.pause()
    assert observer.stopped and observer.joined == 2
    after = tree(planted)
    assert {name: after[name] for name in before} == before  # nothing of the project touched
    added = {Path(name) for name in set(after) - set(before)}
    assert all(path.parts[0] == ".samt" for path in added)
    entries = [path for path in added if path.suffix == ".json"]
    assert len(entries) == 1 and entries[0].parts[:2] == (".samt", "history")
    assert {path.name for path in added} == {".gitignore", entries[0].name}


# --- the chat: one more worker kind, narrating only ---------------------------------


def test_a_question_while_idle_starts_a_chat_turn():
    s = session()
    assert s.on_ask("  where are we?  ") is Tier.CHAT
    assert s.chat_pending == "where are we?"
    assert s.transcript == (("you", "where are we?"),)


def test_an_empty_question_is_nothing():
    s = session()
    assert s.on_ask("   ") is None
    assert s.transcript == () and s.chat_pending is None


def test_a_question_while_busy_queues_and_is_answered_after_the_fresh_check(planted: Path):
    s = session(root=planted)
    s.on_started(Tier.RUN)
    assert s.on_ask("is it honest?") is None and s.chat_pending == "is it honest?"
    s.on_change()  # a file changed during the run too
    s.on_run_done(judged(planted), at=datetime(2026, 1, 1, 14, 30, 0))
    assert s.after(Tier.RUN) is Tier.CHECK  # the disk first
    s.on_started(Tier.CHECK)
    s.on_check_done(
        Checked(datetime(2026, 1, 1, 14, 31, 0), load(planted), None, None, False, None, None, False)
    )
    assert s.after(Tier.CHECK) is Tier.CHAT  # then the answer, against fresh verdicts
    s.on_started(Tier.CHAT)
    s.on_chat_done(Turn("is it honest?", "no", None, 1, ()))
    assert s.after(Tier.CHAT) is None
    assert s.chat_calls == 1 and s.chat_pending is None
    assert s.transcript[-1] == ("samt", "no")


def test_the_launch_run_outranks_a_queued_question():
    s = session(run_pending=True)
    s.on_started(Tier.CHECK)
    s.on_ask("well?")
    assert s.after(Tier.CHECK) is Tier.RUN
    assert s.chat_pending == "well?"  # still queued, answered after


def test_a_second_question_while_one_is_pending_is_refused_with_a_line():
    s = session()
    s.on_started(Tier.RUN)
    s.on_ask("one?")
    assert s.on_ask("two?") is None
    assert s.chat_pending == "one?"
    assert s.transcript[-1] == ("info", "one question at a time; wait for the answer")


def test_a_failed_turn_is_an_error_line_with_its_cost_counted():
    s = session()
    s.on_ask("q?")
    s.on_started(Tier.CHAT)
    s.on_chat_done(Turn("q?", None, "no key", 2, ()))
    assert s.transcript[-1] == ("error", "no key")
    assert s.chat_calls == 2 and s.chat_pending is None


def test_a_chat_bug_clears_the_question_and_keeps_the_traceback():
    s = session()
    s.on_ask("q?")
    s.on_started(Tier.CHAT)
    s.on_error(Tier.CHAT, RuntimeError("boom"))
    assert s.chat_pending is None
    assert s.after(Tier.CHAT) is None  # never re-fired
    assert len(s.crashes) == 1 and "internal error" in s.note


def test_the_divider_marks_each_report_update_once(planted: Path):
    s = session(root=planted)
    s.on_run_done(judged(planted))
    assert s.transcript == ()  # an empty chat gets no divider
    s.on_ask("q?")
    s.on_started(Tier.CHAT)
    s.on_chat_done(Turn("q?", "a", None, 1, ()))
    s.after(Tier.CHAT)
    s.on_run_done(judged(planted), at=datetime(2026, 1, 1, 14, 32, 0))
    assert s.transcript[-1] == ("info", "-- report updated 14:32:00 --")
    s.on_run_done(judged(planted), at=datetime(2026, 1, 1, 14, 33, 0))
    assert [kind for kind, _ in s.transcript].count("info") == 1  # never two in a row
    s.transcript += (("samt", "another answer"),)
    s.on_check_done(  # the verifier's second look is an update too
        Checked(
            datetime(2026, 1, 1, 14, 34, 0),
            load(planted),
            None,
            None,
            False,
            None,
            judged(planted),
            False,
        )
    )
    assert s.transcript[-1] == ("info", "-- report updated 14:34:00 --")


def test_the_header_and_status_price_the_chat(planted: Path):
    s = session(root=planted)
    s.chat_calls = 2
    assert "2 chat model calls" in "\n".join(header(s))
    s.on_started(Tier.CHAT)
    s.chat_call_now = 3
    assert "answering (model call 3)..." in status(s)[0]
    queued = session()
    queued.on_started(Tier.CHECK)
    queued.on_ask("q?")
    assert "question queued" in status(queued)[0]


def test_the_price_is_stated_before_it_is_paid():
    assert "1 model call" in ASK_PLACEHOLDER and str(MAX_CALLS) in ASK_PLACEHOLDER
    assert "/ ask" in HINTS


def test_transcript_text_never_parses_markup():
    s = session()
    s.transcript = (
        ("you", "is [met] painted?"),
        ("samt", "the tag [met] is report.py's"),
        ("error", "no key"),
        ("info", "-- report updated 14:32:00 --"),
    )
    assert transcript_text(s).plain == (
        "you> is [met] painted?\n"
        "the tag [met] is report.py's\n"
        "error: no key\n"
        "-- report updated 14:32:00 --"
    )


def make_ask(answer: str = "all good."):
    asked: list[tuple] = []

    def fake_ask(question, history, view, *, progress=lambda n: None, **kwargs):
        asked.append((question, history, view))
        progress(1)
        return Turn(question=question, answer=answer, error=None, calls=1, tools_used=())

    return fake_ask, asked


@pytest.mark.anyio
async def test_slash_focuses_the_field_and_letters_stop_being_keys(planted: Path):
    fake_ask, asked = make_ask()
    app, calls, _ = make_app(planted, ask=fake_ask)
    async with app.run_test(size=(60, 16)) as pilot:
        await settle(app, pilot)
        assert app.query_one("#ask", Input).placeholder == ASK_PLACEHOLDER
        await pilot.press("slash")
        assert app.focused is app.query_one("#ask")
        await pilot.press("r")
        await settle(app, pilot)
        assert calls == [] and app.query_one("#ask", Input).value == "r"
        await pilot.press("escape")
        assert app.focused is app.query_one("#body")
        await pilot.press("r")
        await settle(app, pilot)
        assert calls == [planted]
    assert asked == []


@pytest.mark.anyio
async def test_enter_asks_once_with_the_sessions_view(planted: Path):
    fake_ask, asked = make_ask("the state file lies.")
    app, calls, _ = make_app(planted, ask=fake_ask)
    async with app.run_test(size=(60, 16)) as pilot:
        await settle(app, pilot)
        await pilot.press("r")
        await settle(app, pilot)
        assert not app.query_one("#chat").has_class("-shown")
        await pilot.press("slash")
        await pilot.press("h", "i", "enter")
        await settle(app, pilot)
        assert [question for question, _, _ in asked] == ["hi"]
        _, history, view = asked[0]
        assert history == () and view.run is app.session.run and view.run_tests is False
        assert app.query_one("#ask", Input).value == ""
        assert app.query_one("#chat").has_class("-shown")
        transcript = shown(app, "#transcript")
        assert "you> hi" in transcript and "the state file lies." in transcript
        assert "1 chat model call" in shown(app, "#header")
    assert calls == [planted] and app.session.chat_calls == 1


@pytest.mark.anyio
async def test_a_question_during_a_run_waits_and_answers_against_the_fresh_report(planted: Path):
    gate = threading.Event()

    def slow_run(root, *, run_tests, timeout, warn):
        gate.wait(5)
        return judged(root)

    fake_ask, asked = make_ask()
    app, _, _ = make_app(planted, full_run=slow_run, ask=fake_ask)
    async with app.run_test(size=(60, 16)) as pilot:
        await settle(app, pilot)
        await pilot.press("r")
        await pilot.pause(0.05)
        await pilot.press("slash")
        await pilot.press("h", "enter")
        await pilot.pause(0.05)
        assert asked == [] and "question queued" in shown(app, "#status")
        gate.set()
        await settle(app, pilot)
        await settle(app, pilot)
        assert len(asked) == 1 and asked[0][2].run is not None
    assert app.session.chat_calls == 1 and app.session.chat_pending is None


@pytest.mark.anyio
async def test_a_chat_turn_writes_nothing_and_survives_20x5(planted: Path):
    before = tree(planted)
    fake_ask, asked = make_ask()
    app, _, _ = make_app(planted, ask=fake_ask)
    async with app.run_test(size=(60, 16)) as pilot:
        await settle(app, pilot)
        await pilot.press("slash")
        await pilot.press("h", "enter")
        await settle(app, pilot)
        assert len(asked) == 1
        await pilot.resize_terminal(20, 5)
        await pilot.pause()
        assert "samt watch" in shown(app, "#header")
        await pilot.press("escape")
        await pilot.press("q")
        await pilot.pause()
    assert tree(planted) == before


@pytest.mark.anyio
async def test_no_event_and_no_key_reaches_the_chat_model(planted: Path):
    app, _, _ = make_app(planted, ask=never)
    async with app.run_test(size=(60, 16)) as pilot:
        await settle(app, pilot)
        app._changed()
        await settle(app, pilot, 0.1)
        await pilot.press("r")
        await settle(app, pilot)
    # `never` would have landed in crashes had any event or key asked the chat.
    assert app.session.crashes == []


# --- the command --------------------------------------------------------------------


def test_the_plain_command_never_loads_textual_or_watchdog():
    script = (
        "import sys, samt.cli; "
        "assert 'textual' not in sys.modules, 'textual imported'; "
        "assert 'watchdog' not in sys.modules, 'watchdog imported'; "
        "assert 'samt.watch' not in sys.modules, 'watch imported'"
    )
    subprocess.run([sys.executable, "-c", script], check=True)


def test_watch_is_the_only_module_that_imports_textual_or_watchdog():
    package = Path(samt.watch.__file__).parent
    importers = sorted(
        path.name
        for path in package.glob("*.py")
        if "from textual" in path.read_text(encoding="utf-8")
        or "from watchdog" in path.read_text(encoding="utf-8")
    )
    assert importers == ["watch.py"]


def test_the_word_watch_is_dispatched_to_the_app(monkeypatch, planted: Path):
    opened: list[WatchApp] = []

    def fake_run(self):
        opened.append(self)

    monkeypatch.setattr(WatchApp, "run", fake_run)
    monkeypatch.setattr(sys, "argv", ["samt", "watch", str(planted), "--run-tests"])
    with pytest.raises(SystemExit) as exit_info:
        main()
    assert exit_info.value.code in (0, None)
    (app,) = opened
    assert app.session.root == planted and app.session.run_tests is True
    assert app.session.crashes == []


def test_a_crash_kept_by_the_window_reaches_stderr_after_it_closes(monkeypatch, planted: Path):
    def crashing_run(self):
        self.session.crashes.append("Traceback (most recent call last):\n  boom\n")

    monkeypatch.setattr(WatchApp, "run", crashing_run)
    result = CliRunner().invoke(watch_app, [str(planted)])
    assert result.exit_code == EXIT_NO_REPORT
    assert "boom" in result.stderr and "bug in Samt" in result.stderr


def test_samt_watch_help_declares_its_flags_and_not_json():
    options = declared_options(watch_app)
    assert options["--run-tests"] and options["--timeout"] and options["--run"]
    assert "--json" not in options
    text = plain(CliRunner().invoke(watch_app, ["--help"]).stdout)
    assert "one model call" in text and "never decides one" in text


def test_a_missing_directory_exits_2_before_anything_loads(tmp_path: Path):
    result = CliRunner().invoke(watch_app, [str(tmp_path / "nope")])
    assert result.exit_code == EXIT_NO_REPORT
    assert "is not a directory" in result.stderr


def test_a_changed_goal_is_refused_by_recheck_itself(planted: Path):
    run = judged(planted)
    goal = (planted / "FINAL_RESULT.md").read_text(encoding="utf-8")
    write(planted, "FINAL_RESULT.md", goal.replace("defines def render", "defines def draw"))
    with pytest.raises(GoalChanged):
        samt.cli.recheck(run, planted, run_tests=False, timeout=5)


# --- the tree screen: the same two objects, joined on the path, nothing judged ------


def walk_nodes(node):
    yield node
    for child in node.children:
        yield from walk_nodes(child)


def labels(app) -> list[str]:
    return [node.label.plain for node in walk_nodes(app.query_one("#tree", Tree).root)]


def nodes_by_key(app) -> dict:
    return {node.data: node for node in walk_nodes(app.query_one("#tree", Tree).root) if node.data}


def test_the_hints_and_the_session_know_the_tree_and_it_starts_nothing():
    assert "t tree" in HINTS
    s = session()
    assert s.screen == "report"
    s.on_toggle_tree()
    assert s.screen == "tree" and s.busy is None and s.dirty is False
    s.on_toggle_tree()
    assert s.screen == "report"


@pytest.mark.anyio
async def test_t_shows_the_tree_in_the_bodys_place_and_leaves_the_report_untouched(planted: Path):
    app, calls, _ = make_app(planted)
    async with app.run_test(size=(80, 24)) as pilot:
        await settle(app, pilot)
        before = shown(app, "#lines")
        await pilot.press("t")
        await pilot.pause()
        assert app.session.screen == "tree"
        assert app.query_one("#treeview").has_class("-shown")
        assert app.query_one("#body").has_class("-hidden")
        assert app.query_one("#tree", Tree).has_focus
        legend = shown(app, "#legend")
        assert "no full run yet" in legend and UNEXAMINED in legend
        seen = labels(app)
        assert seen[0] == f"{planted.name}/  files: 5 unexamined"
        assert f"README.md  {UNEXAMINED}" in seen
        assert not any(verdict.value in label for verdict in Verdict for label in seen)
        await pilot.press("escape")
        await pilot.pause()
        assert app.session.screen == "report"
        assert not app.query_one("#treeview").has_class("-shown")
        assert not app.query_one("#body").has_class("-hidden")
        assert shown(app, "#lines") == before
        await pilot.press("t")
        await pilot.press("t")
        await pilot.pause()
        assert app.session.screen == "report" and app.query_one("#body").has_focus
    assert calls == [] and app.session.runs == 0


@pytest.mark.anyio
async def test_the_tree_shows_the_planted_lie_after_r_and_only_r_calls_the_model(planted: Path):
    app, calls, _ = make_app(planted)
    async with app.run_test(size=(80, 24)) as pilot:
        await settle(app, pilot)
        await pilot.press("t")
        await pilot.press("r")
        await settle(app, pilot)
        assert calls == [planted]
        seen = labels(app)
        assert "report.py  claims: 1 CONTRADICTED  (not on disk)" in seen
        assert "models.py  claims: 1 VERIFIED" in seen
        assert "README.md  claims: 1 UNVERIFIED" in seen
        assert f"__init__.py  {UNEXAMINED}" in seen
        # Every label is tree.py's, built from the session's own snapshot and report.
        expected = build_tree(app.session.snapshot, app.session.report)
        want = {node.label() for node in expected.root.walk()}
        want |= {file.label() for node in expected.root.walk() for file in node.files}
        want |= {mark.label() for node in expected.root.walk() for file in node.files for mark in file.marks}
        assert want <= set(seen)
        assert "verdicts on the claims naming it" in shown(app, "#legend")
        assert app.query_one("#banner").has_class("-shown")  # the banner docks above both screens
        # `c` and a file change stay on the free tier from this screen too.
        await pilot.press("c")
        await settle(app, pilot)
        write(planted, "src/app/new.py", "x = 1\n")
        app._changed()
        await settle(app, pilot, 0.1)
        assert calls == [planted]
        assert f"new.py  {UNEXAMINED}" in labels(app)
    assert app.session.runs == 1


@pytest.mark.anyio
async def test_a_fold_made_by_hand_survives_a_refresh(planted: Path):
    app, _, _ = make_app(planted)
    async with app.run_test(size=(80, 24)) as pilot:
        await settle(app, pilot)
        await pilot.press("t")
        await pilot.press("r")
        await settle(app, pilot)
        by_key = nodes_by_key(app)
        assert by_key[("dir", "src")].is_expanded  # a marked directory opens by default
        by_key[("dir", "src")].collapse()
        by_key[("file", "README.md")].expand()
        write(planted, "src/app/new.py", "x = 1\n")
        app._changed()
        await settle(app, pilot, 0.1)
        by_key = nodes_by_key(app)
        assert ("file", "src/app/new.py") in by_key
        assert not by_key[("dir", "src")].is_expanded
        assert by_key[("file", "README.md")].is_expanded


@pytest.mark.anyio
async def test_q_from_the_tree_writes_only_the_history_entry(planted: Path):
    before = tree(planted)
    app, _, observer = make_app(planted)
    async with app.run_test(size=(80, 24)) as pilot:
        await settle(app, pilot)
        await pilot.press("t")
        await pilot.press("r")
        await settle(app, pilot)
        await pilot.press("q")
        await pilot.pause()
    assert observer.stopped
    after = tree(planted)
    assert {name: after[name] for name in before} == before
    added = {Path(name) for name in set(after) - set(before)}
    assert all(path.parts[0] == ".samt" for path in added)
    assert len([path for path in added if path.suffix == ".json"]) == 1


def test_tree_labels_keep_their_text_and_colour_a_verdict_as_the_claim_column_does(planted: Path):
    built = build_tree(take(planted), judged(planted).report)
    for node in built.root.walk():
        assert label_text(node.parts()).plain == node.label()
        for file in node.files:
            assert label_text(file.parts()).plain == file.label()
            for mark in file.marks:
                assert label_text(mark.parts()).plain == mark.label()
    lie = next(file for node in built.root.walk() for file in node.files if file.path == PLANTED)
    styles = {str(span.style) for span in label_text(lie.parts()).spans}
    assert _VERDICT_STYLE[Verdict.CONTRADICTED] in styles
    unexamined = next(file for node in built.root.walk() for file in node.files if not file.marks)
    assert {str(span.style) for span in label_text(unexamined.parts()).spans} == {"dim"}


# --- the distance view: the report's tags counted, drawn to the window's width ------


def test_the_hints_and_the_session_know_the_distance_view_and_it_starts_nothing():
    assert "d distance" in HINTS
    s = session()
    s.on_show("distance")
    assert s.screen == "distance" and s.busy is None and s.dirty is False
    s.on_show("distance")
    assert s.screen == "report"
    s.on_show("distance")
    s.on_toggle_tree()
    assert s.screen == "tree"
    with pytest.raises(ValueError):
        s.on_show("report")


@pytest.mark.anyio
async def test_d_shows_the_distance_view_in_the_bodys_place_and_leaves_the_report_untouched(
    planted: Path,
):
    app, calls, _ = make_app(planted)
    async with app.run_test(size=(80, 24)) as pilot:
        await settle(app, pilot)
        before = shown(app, "#lines")
        await pilot.press("d")
        await pilot.pause()
        assert app.session.screen == "distance"
        assert app.query_one("#derived").has_class("-shown")
        assert app.query_one("#body").has_class("-hidden")
        assert not app.query_one("#treeview").has_class("-shown")
        assert app.query_one("#derived").has_focus
        view = shown(app, "#view")
        assert view.startswith(NO_RUN) and "not checked yet" in view
        assert "met" not in view.split("\n", 1)[1]
        await pilot.press("escape")
        await pilot.pause()
        assert app.session.screen == "report"
        assert not app.query_one("#derived").has_class("-shown")
        assert not app.query_one("#body").has_class("-hidden")
        assert shown(app, "#lines") == before
        await pilot.press("d")
        await pilot.press("r")
        await settle(app, pilot)
        # Every line is views.py's, from the session's own report and inputs,
        # at the window's width less the container's padding.
        expected = "\n".join(
            text(distance(app.session.report, app.session.inputs, 78))
        )
        assert shown(app, "#view") == expected
        # The sample's phase 2 holds the lie and the gap: two failed claims.
        assert "Phase 2 -- Report  [current]\n  met 0  not met 2  unexamined 0" in expected
        assert "  [" + "x" * 40 + "]" in expected
        assert shown(app, "#lines") == "\n".join(body(app.session))
        await pilot.press("t")
        await pilot.pause()
        assert app.session.screen == "tree" and not app.query_one("#derived").has_class("-shown")
        await pilot.press("d")
        await pilot.press("d")
        await pilot.pause()
        assert app.session.screen == "report" and app.query_one("#body").has_focus
    assert calls == [planted] and app.session.runs == 1


@pytest.mark.anyio
async def test_the_bar_follows_the_window_and_a_narrow_one_keeps_the_counts(planted: Path):
    app, _, _ = make_app(planted)
    async with app.run_test(size=(30, 24)) as pilot:
        await settle(app, pilot)
        await pilot.press("r")
        await pilot.press("d")
        await settle(app, pilot)
        view = shown(app, "#view")
        assert "  met 0  not met 2  unexamined 0" in view
        (drawn,) = [line for line in view.split("\n") if line.startswith("  [")]
        assert len(drawn) == 2 + cells_for(28) + 2
        await pilot.resize_terminal(12, 24)
        await pilot.pause()
        view = shown(app, "#view")
        assert "  met 0  not met 2  unexamined 0" in view
        assert not any(line.startswith("  [") for line in view.split("\n"))


def test_distance_lines_keep_their_text_and_colour_a_bucket_as_its_tag(planted: Path):
    run = judged(planted)
    lines = distance(run.report, run.inputs, 80)
    for line in lines:
        assert label_text(line).plain == "".join(run_ for run_, _ in line)
    (drawn,) = [line for line in lines if line and line[0] == ("  ", "sep") and line[1] == ("[", "sep")]
    assert [str(span.style) for span in label_text(drawn).spans] == ["yellow"]
    heading = next(line for line in lines if line and line[0][0].startswith("Phase 1 "))
    assert ("[complete]", "complete") in heading
    assert "green" in [str(span.style) for span in label_text(heading).spans]


# --- the state and contradiction views: two sides, the verifier's join, nothing judged --


def rendered(app, width: int) -> str:
    """The `#view` Static's renderable as plain text at `width`, trailing
    spaces stripped: a Rich grid for the two-column layout is not a `Text`."""
    buffer = io.StringIO()
    Console(file=buffer, width=width, force_terminal=False, legacy_windows=False).print(
        app.query_one("#view", Static).content
    )
    return "\n".join(line.rstrip() for line in buffer.getvalue().rstrip("\n").split("\n"))


def test_the_hints_and_the_session_know_the_two_sided_views():
    assert "s state" in HINTS and "! contradictions" in HINTS
    s = session()
    s.on_show("state")
    assert s.screen == "state" and s.busy is None
    s.on_show("contradictions")
    assert s.screen == "contradictions"
    s.on_show("contradictions")
    assert s.screen == "report"


@pytest.mark.anyio
async def test_s_shows_the_done_lines_and_the_lie_lands_beside_its_line(planted: Path):
    app, calls, _ = make_app(planted)
    async with app.run_test(size=(80, 30)) as pilot:
        await settle(app, pilot)
        before = shown(app, "#lines")
        await pilot.press("s")
        await pilot.pause()
        assert app.session.screen == "state"
        assert app.query_one("#derived").has_class("-shown")
        assert app.query_one("#body").has_class("-hidden")
        view = rendered(app, 500)
        assert view.startswith(NO_RUN)
        assert view.count(UNEXAMINED) == 3  # the legend and both lines
        assert not VERDICT_WORD.search(view)
        await pilot.press("r")
        await settle(app, pilot)
        # Under 90 columns the sides stack, exactly as `rows_text` stacks them.
        header, rows = state(app.session.report, app.session.run.inputs, app.session.inputs)
        assert rendered(app, 500) == "\n".join(rows_text(header, rows))
        (accused,) = [r.contradicted_item for r in app.session.report.contradictions]
        assert f"> {accused}\nnames: src/app/report.py\n    claims: 1 CONTRADICTED" in rendered(app, 500)
        assert shown(app, "#lines") == "\n".join(body(app.session))
        await pilot.press("escape")
        await pilot.pause()
        assert app.session.screen == "report" and not app.query_one("#derived").has_class("-shown")
    assert calls == [planted]


@pytest.mark.anyio
async def test_a_wide_window_puts_the_two_sides_beside_each_other(planted: Path):
    app, _, _ = make_app(planted)
    async with app.run_test(size=(120, 30)) as pilot:
        await settle(app, pilot)
        await pilot.press("r")
        await pilot.press("s")
        await settle(app, pilot)
        lines = rendered(app, 118).split("\n")
        (row,) = [line for line in lines if line.startswith("> src/app/report.py")]
        assert "claims: 1 CONTRADICTED" in row
        # Narrowing the window stacks them again, from the resize event's size.
        await pilot.resize_terminal(80, 30)
        await pilot.pause()
        lines = rendered(app, 78).split("\n")
        (row,) = [line for line in lines if line.startswith("> src/app/report.py")]
        assert "CONTRADICTED" not in row
        assert "    claims: 1 CONTRADICTED" in lines


@pytest.mark.anyio
async def test_bang_shows_each_contradiction_with_its_gap(planted: Path):
    app, calls, _ = make_app(planted)
    async with app.run_test(size=(80, 30)) as pilot:
        await settle(app, pilot)
        await pilot.press("exclamation_mark")
        await pilot.pause()
        assert app.session.screen == "contradictions"
        assert rendered(app, 500) == NO_RUN
        await pilot.press("r")
        await settle(app, pilot)
        view = rendered(app, 500)
        header, rows = contradictions(app.session.report, app.session.run.inputs)
        assert view == "\n".join(rows_text(header, rows))
        assert view.split("\n")[0].startswith("1 contradiction:")
        (accused,) = [r.contradicted_item for r in app.session.report.contradictions]
        assert f"> {accused}" in view
        assert "  - src/app/report.py does not exist" in view
        # The gap is bold on both sides; the Done line's other words are not.
        content = app.query_one("#view", Static).content
        bold = {str(span.style) for renderable in content.renderables for span in getattr(renderable, "spans", [])}
        assert "bold" in bold
        await pilot.press("t")
        await pilot.pause()
        assert app.session.screen == "tree" and not app.query_one("#derived").has_class("-shown")
        await pilot.press("exclamation_mark")
        await pilot.press("exclamation_mark")
        await pilot.pause()
        assert app.session.screen == "report" and app.query_one("#body").has_focus
    assert calls == [planted] and app.session.runs == 1


def test_laid_out_keeps_every_word_of_the_view_in_both_layouts(planted: Path):
    run = judged(planted)
    header, rows = state(run.report, run.inputs, run.inputs)
    expected = rows_text(header, rows)
    for width in (60, 89):
        buffer = io.StringIO()
        Console(file=buffer, width=500, force_terminal=False, legacy_windows=False).print(
            laid_out(header, rows, width)
        )
        assert [line.rstrip() for line in buffer.getvalue().rstrip("\n").split("\n")] == expected
    buffer = io.StringIO()
    Console(file=buffer, width=200, force_terminal=False, legacy_windows=False).print(
        laid_out(header, rows, 200)
    )
    wide = buffer.getvalue()
    for line in expected:
        assert line.strip() in wide
