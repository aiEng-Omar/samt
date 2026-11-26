"""Report history: written after a full run, read only by `samt history`.

The rule these tests exist for is the last one in the file: nothing in the
pipeline can read what history wrote. Everything above it checks that the entry
is honest about the run that produced it, that a directory of them stays small
and readable, and that failing to write one never changes an outcome -- a run's
verdicts are the disk's word, and a monitor that could not take notes still saw
what it saw.

No network anywhere: the CLI tests replay the recorded proposal exactly as
tests/test_cli.py does, and the rendering tests build entries by hand, because a
recording only shows the shapes the model happened to produce the day it was
made.
"""

import hashlib
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from typer.testing import CliRunner

import samt.cli
from samt import history
from samt.cli import EXIT_CONTRADICTED, EXIT_NO_REPORT, EXIT_OK, app, history_app, main, sync_app
from samt.history import Entry, FileStamp
from samt.models import (
    Claim,
    ClaimResult,
    CriterionReport,
    EvidenceCheck,
    FileExistsEvidence,
    PhaseReport,
    Report,
    TestPassesEvidence,
    Verdict,
)
from samt.proposer import KEY_ENV
from test_cli import declared_options, notices_of, planted, use_client  # noqa: F401
from test_proposer import FakeClient, needs_fixture, recorded

runner = CliRunner()

REPO = Path(__file__).resolve().parent.parent
START = datetime(2026, 9, 1, 9, 12, 0, tzinfo=timezone.utc)
SHA = "e704b062e42c4af5cd09f042f40cac18ab240730"


@pytest.fixture(autouse=True)
def _offline(monkeypatch):
    """No test here may hold credentials: a missed seam fails, it does not dial out."""
    monkeypatch.delenv(KEY_ENV, raising=False)


# --- building reports by hand -------------------------------------------------------


def result(phase: int, criterion: int, verdict: Verdict, item: str | None = None) -> ClaimResult:
    evidence = FileExistsEvidence(type="file_exists", path="src/app/report.py")
    claim = Claim(
        statement=f"claim for {phase}.{criterion}",
        evidence=[evidence],
        phase=phase,
        criterion=criterion,
    )
    return ClaimResult(
        claim=claim,
        verdict=verdict,
        checks=[
            EvidenceCheck(
                evidence=evidence, ok=verdict is Verdict.VERIFIED, detail="src/app/report.py"
            )
        ],
        contradicted_item=item,
    )


def make_report(
    criteria: list[tuple[bool, Verdict | None]], *, current: int | None = 1, guards: tuple[int, ...] = ()
) -> Report:
    """One phase, one criterion per entry in `criteria`, counts folded in;
    the criteria numbered in `guards` are written as `guard:` lines."""
    reported: list[CriterionReport] = []
    contradictions: list[ClaimResult] = []
    counts = {Verdict.VERIFIED: 0, Verdict.UNVERIFIED: 0, Verdict.CONTRADICTED: 0}
    for number, (met, verdict) in enumerate(criteria, start=1):
        results = []
        if verdict is not None:
            item = "src/app/report.py -- render() writes the report" if verdict is Verdict.CONTRADICTED else None
            each = result(1, number, verdict, item)
            results.append(each)
            counts[verdict] += 1
            if verdict is Verdict.CONTRADICTED:
                contradictions.append(each)
        reported.append(
            CriterionReport(
                number=number,
                text=f"{'guard: ' if number in guards else ''}criterion {number}",
                met=met,
                results=results,
            )
        )
    return Report(
        current_phase=current,
        next_criterion=(1, 1) if current is not None else None,
        state_says_current_phase="Phase 1",
        verified=counts[Verdict.VERIFIED],
        unverified=counts[Verdict.UNVERIFIED],
        contradicted=counts[Verdict.CONTRADICTED],
        contradictions=contradictions,
        phases=[
            PhaseReport(number=1, title="Report", complete=current is None, criteria=reported)
        ],
    )


def entry(report: Report, minutes: int = 0, **overrides) -> Entry:
    fields = {
        "at": (START + timedelta(minutes=minutes)).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "source": "cli",
        "commit": SHA,
        "run_tests": False,
        "model": "openai/gpt-4.1-mini",
        "report": report,
    }
    return Entry(**{**fields, **overrides})


def stored(root: Path) -> list[str]:
    """Entry filenames on disk, in time order."""
    directory = root / history.DIRECTORY / history.RUNS
    return sorted((path.name for path in directory.iterdir()), key=history._key)


# --- one entry ----------------------------------------------------------------------


def test_an_entry_holds_the_report_and_the_circumstances_and_nothing_else(tmp_path):
    report = make_report([(True, Verdict.VERIFIED)])
    history.write(tmp_path, report, source="cli", run_tests=True, model="a/b", now=START)
    raw = json.loads((tmp_path / ".samt" / "history" / "20260901T091200Z.json").read_text("utf-8"))

    assert set(raw) == {
        "history_version",
        "at",
        "source",
        "commit",
        "run_tests",
        "model",
        "tokens",
        "cost",
        "samt_version",
        "report",
        "files",
    }
    assert raw["at"] == "2026-09-01T09:12:00Z"
    assert raw["source"] == "cli" and raw["run_tests"] is True and raw["model"] == "a/b"
    # The report is the --json payload, so anything that reads one reads both.
    assert raw["report"] == report.model_dump(mode="json")


def test_an_entry_is_written_whole_or_not_at_all(tmp_path):
    history.write(tmp_path, make_report([(True, Verdict.VERIFIED)]), source="cli", run_tests=False, model=None, now=START)
    directory = tmp_path / ".samt" / "history"
    assert [path.suffix for path in directory.iterdir()] == [".json"]  # no leftover .tmp
    assert Entry.model_validate_json((directory / "20260901T091200Z.json").read_bytes())


def test_an_entry_refuses_a_field_it_was_not_given():
    with pytest.raises(ValueError):
        Entry(
            at="2026-09-01T09:12:00Z",
            source="cli",
            run_tests=False,
            report=make_report([(True, Verdict.VERIFIED)]),
            api_key="sk-secret",
        )


@pytest.mark.parametrize("source", ["mcp", "sync", "check", ""])
def test_only_the_two_writers_can_name_themselves(source):
    # A third source would mean a fourth thing writes history; the schema says
    # which two do.
    with pytest.raises(ValueError):
        entry(make_report([(True, Verdict.VERIFIED)]), source=source)


# --- the directory ------------------------------------------------------------------


def test_the_first_write_creates_the_directory_and_ignores_it(tmp_path):
    written = history.write(tmp_path, make_report([(True, Verdict.VERIFIED)]), source="cli", run_tests=False, model=None)
    assert written.created
    assert (tmp_path / ".samt" / ".gitignore").read_bytes() == b"*\n"
    assert "git-ignored" in history.created_note(tmp_path)


def test_an_existing_gitignore_is_never_rewritten(tmp_path):
    base = tmp_path / ".samt"
    base.mkdir()
    (base / ".gitignore").write_bytes(b"# mine\n")
    history.write(tmp_path, make_report([(True, Verdict.VERIFIED)]), source="cli", run_tests=False, model=None)
    assert (base / ".gitignore").read_bytes() == b"# mine\n"  # even an emptied one is theirs


def test_only_the_first_write_announces_itself(tmp_path):
    report = make_report([(True, Verdict.VERIFIED)])
    first = history.write(tmp_path, report, source="cli", run_tests=False, model=None)
    second = history.write(tmp_path, report, source="cli", run_tests=False, model=None)
    assert first.created and not second.created


def test_two_runs_in_one_second_are_two_entries_in_order(tmp_path):
    report = make_report([(True, Verdict.VERIFIED)])
    for _ in range(3):
        history.write(tmp_path, report, source="cli", run_tests=False, model=None, now=START)
    assert stored(tmp_path) == [
        "20260901T091200Z.json",
        "20260901T091200Z-2.json",
        "20260901T091200Z-3.json",
    ]


def test_the_sort_key_puts_a_collision_after_the_run_it_collided_with():
    # Bytewise `-` precedes `.`, so plain name order would read the second run
    # of a second first and prune the wrong file.
    assert sorted(["20260901T091200Z-2.json", "20260901T091200Z.json"]) == [
        "20260901T091200Z-2.json",
        "20260901T091200Z.json",
    ]
    assert sorted(["20260901T091200Z-2.json", "20260901T091200Z.json"], key=history._key) == [
        "20260901T091200Z.json",
        "20260901T091200Z-2.json",
    ]


def test_the_oldest_entries_go_when_the_directory_is_full(tmp_path):
    report = make_report([(True, Verdict.VERIFIED)])
    for minute in range(8):
        history.write(
            tmp_path, report, source="cli", run_tests=False, model=None,
            now=START + timedelta(minutes=minute), keep=5,
        )
    assert len(stored(tmp_path)) == 5
    entries, notes = history.read(tmp_path)
    assert len(entries) == 5 and notes == []
    assert entries[0].at == "2026-09-01T09:15:00Z" and entries[-1].at == "2026-09-01T09:19:00Z"


# --- reading back -------------------------------------------------------------------


def test_no_history_reads_as_no_entries_and_no_complaint(tmp_path):
    assert history.read(tmp_path) == ([], [])


def test_entries_come_back_oldest_first(tmp_path):
    for minute in (2, 0, 1):
        history.write(
            tmp_path, make_report([(True, Verdict.VERIFIED)]), source="cli",
            run_tests=False, model=None, now=START + timedelta(minutes=minute),
        )
    entries, notes = history.read(tmp_path)
    assert [each.at for each in entries] == [
        "2026-09-01T09:12:00Z",
        "2026-09-01T09:13:00Z",
        "2026-09-01T09:14:00Z",
    ]
    assert notes == []


def test_a_damaged_entry_is_skipped_and_counted_once(tmp_path):
    report = make_report([(True, Verdict.VERIFIED)])
    for minute in range(3):
        history.write(
            tmp_path, report, source="cli", run_tests=False, model=None,
            now=START + timedelta(minutes=minute),
        )
    directory = tmp_path / ".samt" / "history"
    (directory / "20260901T091200Z.json").write_text("{not json", encoding="utf-8")
    (directory / "20260901T091300Z.json").write_text('{"history_version": 99}', encoding="utf-8")

    entries, notes = history.read(tmp_path)
    assert len(entries) == 1  # not knowing the past is never a reason to fail
    assert len(notes) == 1 and notes[0].startswith("2 of 3 history entries")


def test_a_file_that_is_not_an_entry_is_ignored(tmp_path):
    history.write(tmp_path, make_report([(True, Verdict.VERIFIED)]), source="cli", run_tests=False, model=None, now=START)
    (tmp_path / ".samt" / "history" / "README.txt").write_text("notes", encoding="utf-8")
    entries, notes = history.read(tmp_path)
    assert len(entries) == 1 and notes == []


# --- the commit ---------------------------------------------------------------------


def test_a_plain_folder_has_no_commit(tmp_path):
    assert history.head(tmp_path) is None


def test_a_git_file_is_a_worktree_and_reads_as_no_commit(tmp_path):
    (tmp_path / ".git").write_text("gitdir: ../elsewhere/.git\n", encoding="utf-8")
    assert history.head(tmp_path) is None


def test_a_branch_is_followed_to_its_loose_ref(tmp_path):
    git = tmp_path / ".git"
    (git / "refs" / "heads").mkdir(parents=True)
    (git / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")
    (git / "refs" / "heads" / "main").write_text(f"{SHA}\n", encoding="utf-8")
    assert history.head(tmp_path) == SHA


def test_a_branch_with_no_loose_ref_is_found_in_packed_refs(tmp_path):
    git = tmp_path / ".git"
    git.mkdir()
    (git / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")
    (git / "packed-refs").write_text(
        "# pack-refs with: peeled fully-peeled sorted\n"
        f"{'a' * 40} refs/tags/v1\n"
        f"^{'b' * 40}\n"
        f"{SHA} refs/heads/main\n",
        encoding="utf-8",
    )
    assert history.head(tmp_path) == SHA


def test_a_detached_head_holds_the_commit_itself(tmp_path):
    git = tmp_path / ".git"
    git.mkdir()
    (git / "HEAD").write_text(f"{SHA}\n", encoding="utf-8")
    assert history.head(tmp_path) == SHA


@pytest.mark.parametrize(
    "head_text",
    ["ref: refs/heads/unborn\n", "ref: \n", "nonsense\n", "", "ref: ../../elsewhere\n"],
    ids=["unborn", "empty-ref", "not-a-ref", "empty", "traversal"],
)
def test_anything_unreadable_is_simply_no_commit(tmp_path, head_text):
    git = tmp_path / ".git"
    git.mkdir()
    (git / "HEAD").write_text(head_text, encoding="utf-8")
    assert history.head(tmp_path) is None


def test_this_repo_head_is_read_without_running_git():
    # The real thing, on the repository these tests live in.
    assert history.head(REPO) is None or len(history.head(REPO)) in (40, 64)


# --- the trend ----------------------------------------------------------------------


def test_the_trend_has_one_row_per_run_and_says_what_the_window_holds():
    entries = [
        entry(make_report([(True, Verdict.VERIFIED), (False, Verdict.UNVERIFIED)]), 0),
        entry(make_report([(True, Verdict.VERIFIED), (False, Verdict.CONTRADICTED)]), 60),
    ]
    lines = history.trend(entries)
    assert lines[0] == (
        ".samt/history: 2 runs, 2026-09-01 09:12 to 2026-09-01 10:12 (keeps the last 500)"
    )
    assert lines[2].split() == ["date", "commit", "phase", "met", "looked", "V", "U", "C", "tokens", "cost", "model"]
    assert lines[3].split() == ["2026-09-01", "09:12", "e704b06", "1/1", "1/2", "2/2", "1", "1", "0", "-", "-", "openai/gpt-4.1-mini"]
    assert lines[4].split() == ["2026-09-01", "10:12", "e704b06", "1/1", "1/2", "2/2", "1", "0", "1", "-", "-", "openai/gpt-4.1-mini"]


def test_the_trend_shows_what_each_run_cost_when_the_provider_said():
    priced = entry(make_report([(True, Verdict.VERIFIED)]), 0, tokens={"in": 21837, "out": 612}, cost=0.0009056)
    # Rule 9 of docs/boundaries/screens.md (step 8 of the plan):
    # separators in the tokens, money in two decimals, and a run under a
    # cent said in words so a priced run never reads as free (decided 2026-10-25).
    row = history.trend([priced])[3].split()
    assert row[9] == "21,837/612" and row[10:13] == ["under", "a", "cent"]
    dear = entry(make_report([(True, Verdict.VERIFIED)]), 0, tokens={"in": 1_218_370, "out": 6_120}, cost=0.0431)
    assert history.trend([dear])[3].split()[9:11] == ["1,218,370/6,120", "$0.04"]
    unpriced = entry(make_report([(True, Verdict.VERIFIED)]), 0, tokens={"in": 1, "out": 1})
    assert history.trend([unpriced])[3].split()[10] == "-"  # an entry from before the field, or no price sent


def test_the_trend_tells_a_coverage_collapse_from_a_project_collapse():
    # The run that exposed the defect: one criterion looked at, everything
    # VERIFIED, and a `met` column that read like a regression. `looked` is
    # the number that says which it was.
    whole = make_report([(True, Verdict.VERIFIED), (True, Verdict.VERIFIED)], current=None)
    partial = make_report([(True, Verdict.VERIFIED), (False, None)])
    lines = history.trend([entry(whole, 0), entry(partial, 60)])
    assert lines[3].split()[3:6] == ["done", "2/2", "2/2"]
    assert lines[4].split()[3:6] == ["1/1", "1/2", "1/2"]


def test_an_entry_written_before_coverage_still_reads():
    raw = entry(make_report([(True, Verdict.VERIFIED)]), 0).model_dump(mode="json")
    raw["report"]["schema_version"] = 2
    del raw["report"]["not_proposed"], raw["report"]["dropped"]
    for phase in raw["report"]["phases"]:
        for criterion in phase["criteria"]:
            del criterion["proposed"]
    loaded = Entry.model_validate(raw)
    assert loaded.report.not_proposed == [] and history._looked(loaded) == "1/1"


def test_an_entry_written_before_the_moving_tree_still_reads():
    # A schema_version 3 document has no `changed` key; the default fills it.
    raw = entry(make_report([(True, Verdict.VERIFIED)]), 0).model_dump(mode="json")
    raw["report"]["schema_version"] = 3
    del raw["report"]["changed"]
    assert Entry.model_validate(raw).report.changed == []


def test_the_trend_names_the_run_a_contradiction_started_in_and_whether_it_still_holds():
    entries = [
        entry(make_report([(True, Verdict.VERIFIED)]), 0),
        entry(make_report([(False, Verdict.CONTRADICTED)]), 60),
        entry(make_report([(False, Verdict.CONTRADICTED)]), 120),
    ]
    lines = history.trend(entries)
    assert "CONTRADICTED first seen:" in lines
    body = lines[lines.index("CONTRADICTED first seen:") + 1 :]
    assert body[0] == "  1.1  2026-09-01 10:12 (e704b06); still contradicted in the last run"
    assert body[1] == "       > src/app/report.py -- render() writes the report"


def test_a_contradiction_that_was_fixed_says_so():
    entries = [
        entry(make_report([(False, Verdict.CONTRADICTED)]), 0),
        entry(make_report([(True, Verdict.VERIFIED)]), 60),
    ]
    assert any("not contradicted in the last run" in line for line in history.trend(entries))


def test_a_clean_history_has_no_contradiction_section():
    entries = [entry(make_report([(True, Verdict.VERIFIED)]), 0)]
    assert history.contradiction_lines(entries) == []


def test_a_run_that_reached_the_goal_says_done():
    entries = [entry(make_report([(True, Verdict.VERIFIED)], current=None), 0)]
    assert " done " in history.trend(entries)[3] + " "


# --- one criterion over time --------------------------------------------------------


def timeline_of(states) -> list[str]:
    entries = [entry(make_report([state]), minute * 60) for minute, state in enumerate(states)]
    return history.timeline(entries, 1, 1)


def test_the_timeline_shows_transitions_and_collapses_what_did_not_change():
    lines = timeline_of(
        [
            (False, Verdict.UNVERIFIED),
            (True, Verdict.VERIFIED),
            (True, Verdict.VERIFIED),
            (True, Verdict.VERIFIED),
            (False, Verdict.CONTRADICTED),
            (False, Verdict.CONTRADICTED),
        ]
    )
    assert lines[0] == "1.1 criterion 1"
    assert "NOT met  UNVERIFIED" in lines[1]
    assert "met      VERIFIED" in lines[2]
    assert lines[3] == "  (2 runs unchanged)"
    assert "NOT met  CONTRADICTED" in lines[4] and lines[4].endswith(history.FIRST)
    # The newest run is always shown, changed or not: it is where the project is.
    assert "2026-09-01 14:12" in lines[5] and history.FIRST not in lines[5]
    assert len(lines) == 6


def test_one_run_is_one_line():
    lines = timeline_of([(True, Verdict.VERIFIED)])
    assert len(lines) == 2 and "met      VERIFIED" in lines[1]


def test_a_criterion_with_no_claim_says_so_rather_than_guessing():
    assert "no claim" in timeline_of([(False, None)])[1]


def test_a_criterion_absent_from_a_run_is_a_state_of_its_own():
    entries = [
        entry(make_report([(True, Verdict.VERIFIED)]), 0),
        entry(make_report([(True, Verdict.VERIFIED)]), 60),
    ]
    lines = history.timeline(entries, 1, 2)  # never in the goal
    assert lines[0] == f"1.2 {history.ABSENT}"
    assert all(history.ABSENT in line for line in lines[1:])


def test_a_reworded_criterion_is_marked_where_the_wording_changed():
    first = make_report([(True, Verdict.VERIFIED)])
    second = make_report([(True, Verdict.VERIFIED)])
    reworded = second.model_copy(
        update={
            "phases": [
                second.phases[0].model_copy(
                    update={
                        "criteria": [
                            second.phases[0].criteria[0].model_copy(update={"text": "criterion 1, reworded"})
                        ]
                    }
                )
            ]
        }
    )
    lines = history.timeline([entry(first, 0), entry(reworded, 60)], 1, 1)
    assert lines[0] == "1.1 criterion 1, reworded"  # the heading is the newest wording
    assert lines[2].endswith(history.CHANGED)


# --- the JSON summary ---------------------------------------------------------------


def test_the_json_summary_is_per_run_and_carries_no_report_body():
    entries = [entry(make_report([(True, Verdict.VERIFIED), (False, Verdict.CONTRADICTED)]), 0)]
    document = history.summary(entries)
    run = document["runs"][0]
    assert set(run) == {
        "at", "source", "commit", "run_tests", "model", "tokens", "cost", "samt_version",
        "current_phase", "next_criterion", "verified", "unverified",
        "contradicted", "contradictions",
    }
    assert "report" not in run and "phases" not in run
    assert run["contradictions"] == [
        {"phase": 1, "criterion": 2, "item": "src/app/report.py -- render() writes the report"}
    ]
    assert document["first_contradicted"][0]["phase"] == 1
    assert json.loads(json.dumps(document))  # a document, not objects


def test_the_criterion_summary_is_the_transitions():
    entries = [
        entry(make_report([(False, Verdict.UNVERIFIED)]), 0),
        entry(make_report([(True, Verdict.VERIFIED)]), 60),
        entry(make_report([(True, Verdict.VERIFIED)]), 120),
    ]
    document = history.criterion_summary(entries, 1, 1)
    assert document["phase"] == 1 and document["criterion"] == 1
    assert [each["met"] for each in document["transitions"]] == [False, True, True]
    assert document["transitions"][0]["verdicts"] == ["UNVERIFIED"]


# --- samt . writes one -------------------------------------------------------------


@needs_fixture
def test_a_run_appends_exactly_one_entry(monkeypatch, planted):  # noqa: F811
    use_client(monkeypatch, FakeClient(recorded()))
    assert runner.invoke(app, [str(planted)]).exit_code == EXIT_CONTRADICTED
    assert len(stored(planted)) == 1

    use_client(monkeypatch, FakeClient(recorded()))
    assert runner.invoke(app, [str(planted)]).exit_code == EXIT_CONTRADICTED
    assert len(stored(planted)) == 2


@needs_fixture
def test_the_entry_holds_the_same_report_the_json_flag_printed(monkeypatch, planted):  # noqa: F811
    use_client(monkeypatch, FakeClient(recorded()))
    printed = json.loads(runner.invoke(app, [str(planted), "--json"]).stdout)
    entries, _ = history.read(planted)
    assert entries[0].report.model_dump(mode="json") == printed


@needs_fixture
def test_the_entry_names_the_model_that_proposed(monkeypatch, planted):  # noqa: F811
    monkeypatch.setenv("SAMT_MODEL", "someone/else")
    use_client(monkeypatch, FakeClient(recorded()))
    runner.invoke(app, [str(planted)])
    entries, _ = history.read(planted)
    assert entries[0].model == "someone/else" and entries[0].source == "cli"
    assert entries[0].run_tests is False


@needs_fixture
def test_the_credential_reaches_no_history_byte(monkeypatch, planted):  # noqa: F811
    monkeypatch.setenv(KEY_ENV, "sk-planted-secret")
    use_client(monkeypatch, FakeClient(recorded()))
    runner.invoke(app, [str(planted)])
    for path in (planted / ".samt").rglob("*"):
        if path.is_file():
            assert b"sk-planted-secret" not in path.read_bytes()


@needs_fixture
def test_the_first_run_says_the_directory_now_exists_and_later_runs_do_not(monkeypatch, planted):  # noqa: F811
    use_client(monkeypatch, FakeClient(recorded()))
    # The last line of the result section (the plan, `samt .`):
    # new and git-ignored the first time, how many runs it keeps after.
    first = runner.invoke(app, [str(planted)])
    assert first.stderr.splitlines()[-1] == f"  Recorded in .samt/{history.RUNS}, new and git-ignored; `samt history` reads it"

    use_client(monkeypatch, FakeClient(recorded()))
    second = runner.invoke(app, [str(planted)]).stderr
    assert "new and git-ignored" not in second and second.splitlines()[-1] == f"  Recorded in .samt/{history.RUNS} (2 runs kept)"


@needs_fixture
def test_a_history_that_cannot_be_written_warns_and_changes_no_outcome(monkeypatch, planted):  # noqa: F811
    def refuse(*args, **kwargs):
        raise OSError("read-only file system")

    monkeypatch.setattr(samt.cli.history, "write", refuse)
    use_client(monkeypatch, FakeClient(recorded()))
    result = runner.invoke(app, [str(planted)])
    assert result.exit_code == EXIT_CONTRADICTED  # the lie is still a lie
    assert "CONTRADICTED" in result.stdout
    assert result.stderr.splitlines()[-1] == "  Not recorded in .samt/history: read-only file system"
    assert not (planted / ".samt").exists()


@needs_fixture
def test_a_run_that_produced_no_report_writes_no_entry(monkeypatch, tmp_path):
    result = runner.invoke(app, [str(tmp_path)])  # no input files
    assert result.exit_code == EXIT_NO_REPORT
    assert not (tmp_path / ".samt").exists()


# --- and the other commands do not --------------------------------------------------


@needs_fixture
def test_the_shared_pipeline_helper_records_nothing(monkeypatch, planted):  # noqa: F811
    # The MCP `report` tool comes through `pipeline`. Only the two commands
    # that show a human a fresh report write one down.
    use_client(monkeypatch, FakeClient(recorded()))
    samt.cli.pipeline(planted, run_tests=False, timeout=5, warn=lambda line: None)
    assert not (planted / ".samt").exists()


def test_bare_sync_writes_no_entry(planted):  # noqa: F811
    runner.invoke(sync_app, [str(planted), "--write"])
    assert not (planted / ".samt").exists()


def test_the_history_command_writes_nothing(planted):  # noqa: F811
    history.write(planted, make_report([(True, Verdict.VERIFIED)]), source="cli", run_tests=False, model=None, now=START)
    before = {path: path.stat().st_mtime_ns for path in (planted / ".samt").rglob("*")}
    assert runner.invoke(history_app, [str(planted)]).exit_code == EXIT_OK
    assert {path: path.stat().st_mtime_ns for path in (planted / ".samt").rglob("*")} == before


# --- samt history ------------------------------------------------------------------


def test_no_history_is_exit_two_and_says_what_writes_one(tmp_path):
    result = runner.invoke(history_app, [str(tmp_path)])
    assert result.exit_code == EXIT_NO_REPORT
    assert "no history" in result.stderr and "`samt check` and `samt watch`" in result.stderr


def test_a_contradiction_in_the_history_is_still_exit_zero(tmp_path):
    # The crux, as an exit code: a verdict from last week must not be able to
    # fail a build today. Only `samt .` gets to say 1.
    history.write(tmp_path, make_report([(False, Verdict.CONTRADICTED)]), source="cli", run_tests=False, model=None)
    result = runner.invoke(history_app, [str(tmp_path)])
    assert result.exit_code == EXIT_OK
    assert "CONTRADICTED first seen:" in result.stdout


def test_the_command_shows_one_criterion_when_asked(tmp_path):
    for minute, state in enumerate([(False, Verdict.UNVERIFIED), (True, Verdict.VERIFIED)]):
        history.write(
            tmp_path, make_report([state]), source="cli", run_tests=False, model=None,
            now=START + timedelta(minutes=minute),
        )
    result = runner.invoke(history_app, [str(tmp_path), "--criterion", "1.1"])
    assert result.exit_code == EXIT_OK
    assert result.stdout.startswith("1.1 criterion 1")
    assert "UNVERIFIED" in result.stdout and "VERIFIED" in result.stdout


def test_the_command_prints_json_when_asked(tmp_path):
    history.write(tmp_path, make_report([(True, Verdict.VERIFIED)]), source="cli", run_tests=False, model=None)
    document = json.loads(runner.invoke(history_app, [str(tmp_path), "--json"]).stdout)
    assert document["history_version"] == 1 and len(document["runs"]) == 1

    document = json.loads(
        runner.invoke(history_app, [str(tmp_path), "--json", "--criterion", "1.1"]).stdout
    )
    assert document["transitions"][0]["verdicts"] == ["VERIFIED"]


@pytest.mark.parametrize("text", ["8", "8.", ".1", "eight.one", "0.1", "8.1.2", "-1.1", ""])
def test_a_criterion_that_is_not_a_number_pair_is_refused(tmp_path, text):
    history.write(tmp_path, make_report([(True, Verdict.VERIFIED)]), source="cli", run_tests=False, model=None)
    result = runner.invoke(history_app, [str(tmp_path), "--criterion", text])
    assert result.exit_code == EXIT_NO_REPORT
    assert "like 8.1" in result.stderr


def test_a_criterion_no_run_ever_had_is_not_an_error(tmp_path):
    history.write(tmp_path, make_report([(True, Verdict.VERIFIED)]), source="cli", run_tests=False, model=None)
    result = runner.invoke(history_app, [str(tmp_path), "--criterion", "9.9"])
    assert result.exit_code == EXIT_OK and history.ABSENT in result.stdout


def test_a_damaged_entry_is_reported_on_stderr_not_in_the_table(tmp_path):
    history.write(tmp_path, make_report([(True, Verdict.VERIFIED)]), source="cli", run_tests=False, model=None, now=START)
    (tmp_path / ".samt" / "history" / "20260901T000000Z.json").write_text("{", encoding="utf-8")
    result = runner.invoke(history_app, [str(tmp_path)])
    assert result.exit_code == EXIT_OK
    assert "could not be read" in result.stderr
    assert "1 run," in result.stdout


def test_the_word_history_reaches_the_command(monkeypatch, tmp_path):
    history.write(tmp_path, make_report([(True, Verdict.VERIFIED)]), source="cli", run_tests=False, model=None)
    monkeypatch.setattr(sys, "argv", ["samt", "history", str(tmp_path)])
    with pytest.raises(SystemExit) as exit_code:
        main()
    assert exit_code.value.code == EXIT_OK


def test_the_command_declares_exactly_its_three_options():
    assert declared_options(history_app) == {"--criterion": True, "--json": True, "--spend": True}


# --- the boundary: nothing in the pipeline can read any of this ---------------------


def test_importing_the_verifier_pulls_in_no_history():
    # The crux made mechanical. A verifier that could read history would be
    # deciding today's verdict partly from yesterday's, which is the one thing
    # this feature must never do.
    for module in list(sys.modules):
        if module in ("samt.history", "samt.verifier"):
            del sys.modules[module]
    import samt.verifier  # noqa: F401

    assert "samt.history" not in sys.modules


PACKAGE = REPO / "src" / "samt"
ELSEWHERE = sorted(
    path.name for path in PACKAGE.glob("*.py") if path.name not in ("cli.py", "history.py")
)


@pytest.mark.parametrize("module", ELSEWHERE)
def test_no_module_but_the_cli_can_reach_the_history_module(module):
    # A source check, not an import check: a deferred import inside a function
    # would pass the test above and still reach the past. Prose may say the
    # word -- `snapshot.py` has to explain why it skips the directory -- but
    # none of these files may name the module. Read off the package, so a
    # module added later is covered without anyone remembering to add it.
    source = (PACKAGE / module).read_text(encoding="utf-8")
    assert "samt.history" not in source
    assert "import history" not in source


def test_only_the_cli_imports_the_history_module():
    # `watch.py` records through `cli.record` rather than importing this itself,
    # so the list is one name. The point is that it is a short, checked list.
    package = REPO / "src" / "samt"
    importers = sorted(
        path.name
        for path in package.glob("*.py")
        if "from samt import history" in path.read_text(encoding="utf-8")
        or "import samt.history" in path.read_text(encoding="utf-8")
    )
    assert importers == ["cli.py"]


def test_history_reaches_neither_the_model_nor_a_verdict():
    for module in list(sys.modules):
        if module in ("samt.history", "samt.verifier", "samt.proposer") or module == "openai":
            del sys.modules[module]
    import samt.history  # noqa: F401

    assert "openai" not in sys.modules
    assert "samt.proposer" not in sys.modules
    assert "samt.verifier" not in sys.modules


def test_writing_history_never_puts_the_state_file_behind_the_disk(planted):  # noqa: F811
    # The reason `.samt` is in the skip list: a run that took notes must not
    # make the next run nag about a derived block it just invalidated itself.
    from samt.sync import plan as plan_sync
    from samt.sync import stale
    from samt.sync import write as write_sync

    write_sync(plan_sync(planted))
    assert not stale(planted)
    history.write(planted, make_report([(True, Verdict.VERIFIED)]), source="cli", run_tests=False, model=None)
    assert not stale(planted)


def test_the_snapshot_never_shows_the_model_a_history_file(tmp_path):
    from samt.snapshot import render, take

    (tmp_path / "app.py").write_text("def main():\n    pass\n", encoding="utf-8")
    history.write(tmp_path, make_report([(True, Verdict.VERIFIED)]), source="cli", run_tests=False, model=None)
    text = render(take(tmp_path))
    assert "app.py" in text
    assert ".samt" not in text and "history" not in text


def test_the_trend_and_the_timeline_never_count_a_guard_as_met():
    # A guard is `met` in the report's own field (the evidence's word) but
    # never progress: the trend's `met` column counts what is to reach, and
    # the timeline says holds / BROKEN, never met / NOT met, on a guard.
    report = make_report(
        [(True, Verdict.VERIFIED), (True, Verdict.VERIFIED), (False, Verdict.UNVERIFIED)], guards=(2, 3)
    )
    row = history.trend([entry(report, 0)])[3].split()
    assert row[3] == "1/1"
    holding = history.timeline([entry(report, 0)], 1, 2)
    assert "holds    VERIFIED" in holding[1] and "met" not in holding[1]
    broken = history.timeline([entry(report, 0)], 1, 3)
    assert "BROKEN   UNVERIFIED" in broken[1] and "met" not in broken[1]
    plain = history.timeline([entry(report, 0)], 1, 1)
    assert "met      VERIFIED" in plain[1]


# --- notices: what history can say about a test file, a criterion and a run ----------
#
# Display only. Every test below builds entries by hand and asks what code says
# about the difference between two of them; none of them asks the verifier
# anything, because a notice never reaches one.

VERDICT_WORDS = ("VERIFIED", "UNVERIFIED", "CONTRADICTED")
COMMAND = "`python -m unittest tests/test_core.py` passes"
OTHER = "`python -m unittest tests/test_more.py` passes"
ONE = "a" * 64
TWO = "b" * 64


def command_result(phase: int, criterion: int, verdict: Verdict) -> ClaimResult:
    evidence = TestPassesEvidence(type="test_passes", argv=("python", "-m", "unittest", "tests/test_core.py"))
    claim = Claim(statement="the tests pass", evidence=[evidence], phase=phase, criterion=criterion)
    return ClaimResult(
        claim=claim,
        verdict=verdict,
        checks=[
            EvidenceCheck(
                evidence=evidence,
                ok=verdict is Verdict.VERIFIED,
                detail="`python -m unittest tests/test_core.py` exited",
            )
        ],
        contradicted_item="tests/test_core.py -- passing" if verdict is Verdict.CONTRADICTED else None,
    )


def goal(*criteria: tuple[str, bool, Verdict | None], verifiable: bool = True) -> Report:
    """One phase; each criterion is (text, met, the verdict of its one claim or None)."""
    reported = []
    for number, (text, met, verdict) in enumerate(criteria, start=1):
        results = [] if verdict is None else [command_result(1, number, verdict)]
        reported.append(
            CriterionReport(number=number, text=text, met=met, verifiable=verifiable, results=results)
        )
    return Report(
        current_phase=1,
        next_criterion=(1, 1),
        state_says_current_phase="Phase 1",
        verified=0,
        unverified=0,
        contradicted=0,
        phases=[PhaseReport(number=1, title="Tests", complete=False, criteria=reported)],
    )


def stamp(sha: str = ONE, tests: int | None = 2) -> dict[str, FileStamp]:
    return {"tests/test_core.py": FileStamp(sha256=sha, tests=tests)}


MET = (COMMAND, True, Verdict.VERIFIED)
FAILED = (COMMAND, False, Verdict.UNVERIFIED)


def test_a_stamp_is_the_bytes_and_the_test_functions_of_a_file(tmp_path):
    (tmp_path / "tests").mkdir()
    body = (
        b"import unittest\n\nclass T(unittest.TestCase):\n"
        b"    def test_a(self): pass\n    def test_b(self): pass\n    def helper(self): pass\n"
    )
    (tmp_path / "tests" / "test_core.py").write_bytes(body)
    found = history.stamps(tmp_path, goal(MET))
    assert set(found) == {"tests/test_core.py"}
    assert found["tests/test_core.py"].sha256 == hashlib.sha256(body).hexdigest()
    assert found["tests/test_core.py"].tests == 2


def test_a_stamp_reads_the_command_the_criterion_quotes_even_when_nobody_claimed_it(tmp_path):
    # The goal's own words, not the model's claims: a run that never ran the
    # command still records what the test file looked like.
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_core.py").write_bytes(b"def test_a(): pass\n")
    found = history.stamps(tmp_path, goal((COMMAND, False, None)))
    assert set(found) == {"tests/test_core.py"}


def test_a_directory_token_stands_for_the_files_under_it(tmp_path):
    tests = tmp_path / "tests"
    (tests / "__pycache__").mkdir(parents=True)
    (tests / "test_a.py").write_bytes(b"def test_one(): pass\n")
    (tests / "test_b.py").write_bytes(b"def test_two(): pass\ndef test_three(): pass\n")
    (tests / "__pycache__" / "test_a.cpython-312.pyc").write_bytes(b"\x00\x01")
    report = goal(("`pytest tests/` passes", True, None))
    first = history.stamps(tmp_path, report)["tests"]
    assert first.tests == 3
    # A bytecode cache is not the test: it changes on every run.
    (tests / "__pycache__" / "test_a.cpython-312.pyc").write_bytes(b"\x02\x03")
    assert history.stamps(tmp_path, report)["tests"] == first
    (tests / "test_b.py").write_bytes(b"def test_two(): pass\n")
    second = history.stamps(tmp_path, report)["tests"]
    assert second.sha256 != first.sha256 and second.tests == 2


def test_a_file_that_is_not_there_has_no_stamp(tmp_path):
    assert history.stamps(tmp_path, goal(MET)) == {}


def test_a_command_that_names_no_file_stamps_nothing(tmp_path):
    assert history.stamps(tmp_path, goal(("`pytest -q` passes", True, None))) == {}


def test_a_file_too_large_to_stamp_is_there_and_not_compared(tmp_path, monkeypatch):
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_core.py").write_bytes(b"def test_a(): pass\n")
    monkeypatch.setattr(history, "STAMP_MAX_BYTES", 4)
    found = history.stamps(tmp_path, goal(MET))["tests/test_core.py"]
    assert found.sha256 is None
    # There, and unknown: neither "changed" nor "gone".
    then = entry(goal(MET), 0, files=stamp())
    assert history.notices(entry(goal(MET), 5, files={"tests/test_core.py": found}), [then]) == []


def test_an_entry_carries_the_stamps_and_one_written_before_them_still_reads(tmp_path):
    written = history.write(
        tmp_path, goal(MET), source="cli", run_tests=True, model=None, files=stamp()
    )
    [read_back] = history.read(tmp_path)[0]
    assert read_back.files == stamp()
    old = json.loads(written.path.read_text(encoding="utf-8"))
    del old["files"]
    assert Entry.model_validate(old).files is None


def test_a_changed_test_file_under_a_met_criterion_is_a_notice_with_the_diff_to_review():
    then = entry(goal(MET), 0, files=stamp(ONE, 12))
    now = entry(goal(MET), 5, files=stamp(TWO, 9), commit="f" * 40)
    [notice] = history.notices(now, [then])
    assert notice.kind == "tamper" and (notice.phase, notice.criterion) == (1, 1)
    assert notice.at == now.at
    assert notice.text == (
        "tests/test_core.py changed since 1.1 was last met (2026-09-01 09:12Z, e704b06); "
        "12 test functions then, 9 now -- review: git diff e704b06 -- tests/test_core.py"
    )


def test_the_count_is_said_only_when_it_moved_and_the_diff_only_when_there_is_a_commit():
    then = entry(goal(MET), 0, files=stamp(ONE, 4), commit=None)
    now = entry(goal(MET), 5, files=stamp(TWO, 4))
    [notice] = history.notices(now, [then])
    assert notice.text == "tests/test_core.py changed since 1.1 was last met (2026-09-01 09:12Z) -- review it"


def test_an_unchanged_test_file_is_no_notice():
    then = entry(goal(MET), 0, files=stamp())
    assert history.notices(entry(goal(MET), 5, files=stamp()), [then]) == []


def test_the_baseline_is_the_run_where_the_criterion_was_last_met_not_the_last_run():
    met = entry(goal(MET), 0, files=stamp(ONE))
    broke = entry(goal(FAILED), 5, files=stamp(TWO))
    now = entry(goal(FAILED), 10, files=stamp(TWO))
    found = history.notices(now, [met, broke])
    assert [each.kind for each in found] == ["tamper"]
    assert "since 1.1 was last met (2026-09-01 09:12Z" in found[0].text


def test_a_test_file_that_is_gone_is_said():
    then = entry(goal(MET), 0, files=stamp())
    [notice] = history.notices(entry(goal(MET), 5, files={}), [then])
    assert notice.kind == "tamper"
    assert notice.text.startswith("tests/test_core.py is no longer there; it was when 1.1 was last met")


def test_no_baseline_no_tamper_notice():
    # Never met; met before the stamps existed; stamped then and not now; no past.
    assert history.notices(entry(goal(MET), 5, files=stamp(TWO)), [entry(goal(FAILED), 0, files=stamp())]) == []
    assert history.notices(entry(goal(MET), 5, files=stamp(TWO)), [entry(goal(MET), 0)]) == []
    assert history.notices(entry(goal(MET), 5), [entry(goal(MET), 0, files=stamp())]) == []
    assert history.notices(entry(goal(MET), 5, files=stamp()), []) == []


def test_a_criterion_whose_text_changed_since_it_was_last_met_is_a_notice():
    then = entry(goal(("`python -m unittest tests/` passes", True, Verdict.VERIFIED)), 0, files=stamp())
    now = entry(goal(MET), 5, files=stamp(TWO))
    [notice] = history.notices(now, [then])
    assert notice.kind == "goal"
    assert notice.text == (
        "1.1's text changed since it was last met (2026-09-01 09:12Z, e704b06); "
        "it read: `python -m unittest tests/` passes"
    )


def test_a_renumbered_criterion_is_not_a_changed_one():
    # The old text still stands elsewhere in the goal: a line was inserted
    # above it. Nothing is said about the number that now holds another line.
    then = entry(goal(MET), 0, files=stamp())
    now = entry(goal(("src/core.py exists", True, None), MET), 5, files=stamp(TWO))
    assert [each for each in history.notices(now, [then]) if each.criterion == 1] == []


def test_met_in_the_previous_run_and_failing_now_is_a_regression_with_the_last_good_commit():
    then = entry(goal(MET), 0, files=stamp())
    [notice] = history.notices(entry(goal(FAILED), 5, files=stamp()), [then])
    assert notice.kind == "regression"
    assert notice.text == (
        "1.1 was met in the previous run (2026-09-01 09:12Z, e704b06) and is not met in this one; "
        "last good commit e704b06"
    )


def test_a_guard_regresses_in_its_own_words():
    held = ("guard: " + COMMAND, True, Verdict.VERIFIED)
    broken = ("guard: " + COMMAND, False, Verdict.UNVERIFIED)
    [notice] = history.notices(entry(goal(broken), 5), [entry(goal(held), 0, commit=None)])
    assert notice.text == "1.1 (guard) held in the previous run (2026-09-01 09:12Z) and is BROKEN in this one"


def test_a_criterion_nobody_looked_at_did_not_regress():
    then = entry(goal(MET), 0)
    not_proposed = entry(goal((COMMAND, False, None)), 5)
    not_run = entry(goal((COMMAND, False, None), verifiable=False), 5)
    assert history.notices(not_proposed, [then]) == []
    assert history.notices(not_run, [then]) == []


def test_a_regression_is_against_the_previous_run_only():
    met = entry(goal(MET), 0)
    broke = entry(goal(FAILED), 5)
    assert history.notices(entry(goal(FAILED), 10), [met, broke]) == []


def test_no_notice_carries_a_verdict_word():
    then = entry(goal(MET, (OTHER, True, Verdict.VERIFIED)), 0, files=stamp(ONE, 3))
    reworded = ("`python -m unittest tests/test_more.py -v` passes", False, Verdict.CONTRADICTED)
    now = entry(goal(FAILED, reworded), 5, files=stamp(TWO, 1))
    found = history.notices(now, [then])
    assert {each.kind for each in found} == {"tamper", "goal", "regression"}
    for each in found:
        assert not any(word in each.text for word in VERDICT_WORDS), each.text


def test_the_trend_lists_each_notice_once_at_the_run_that_first_said_it():
    runs = [
        entry(goal(MET), 0, files=stamp(ONE)),
        entry(goal(FAILED), 5, files=stamp(TWO)),
        entry(goal(FAILED), 10, files=stamp(TWO)),
    ]
    lines = history.trend(runs)
    section = lines[lines.index("Notices:") + 1 :]
    assert len([line for line in section if "tests/test_core.py changed" in line]) == 1
    assert len([line for line in section if "was met in the previous run" in line]) == 1
    assert all(line.startswith("  2026-09-01 09:17  ") for line in section if "1.1" in line)


def test_a_history_with_nothing_to_notice_has_no_section():
    lines = history.trend([entry(goal(MET), 0, files=stamp()), entry(goal(MET), 5, files=stamp())])
    assert "Notices:" not in lines
    assert not any("No tamper notice" in line for line in lines)


def test_the_trend_says_which_commands_name_no_file():
    quiet = ("`pytest -q` passes", True, None)
    lines = history.trend([entry(goal(MET, quiet), 0, files=stamp())])
    assert "No tamper notice is possible for 1.2: its command names no file" in lines


def test_the_json_summary_carries_the_notices():
    runs = [entry(goal(MET), 0, files=stamp(ONE)), entry(goal(MET), 5, files=stamp(TWO))]
    [notice] = history.summary(runs)["notices"]
    assert notice["kind"] == "tamper" and notice["phase"] == 1 and notice["criterion"] == 1
    assert notice["at"] == runs[1].at and "changed since 1.1 was last met" in notice["text"]


# --- staleness: how far HEAD moved since the last full run ---------------------------

A, B, C, D = ("1" * 40, "2" * 40, "3" * 40, "4" * 40)
ZERO = "0" * 40


def git(root: Path, moves: list[tuple[str, str, str]]) -> None:
    """A `.git` holding a reflog of (old, new, message), HEAD at the last new."""
    (root / ".git" / "logs").mkdir(parents=True, exist_ok=True)
    lines = [f"{old} {new} A <a@b> 1790000000 +0000\t{message}\n" for old, new, message in moves]
    (root / ".git" / "logs" / "HEAD").write_bytes("".join(lines).encode("utf-8"))
    (root / ".git" / "HEAD").write_bytes((moves[-1][1] + "\n").encode("utf-8"))


def last_run_at(root: Path, commit: str | None, minute: int = 0) -> None:
    written = history.write(
        root, goal(MET), source="cli", run_tests=False, model=None, now=START + timedelta(minutes=minute)
    )
    saved = json.loads(written.path.read_text(encoding="utf-8"))
    saved["commit"] = commit
    written.path.write_bytes(json.dumps(saved).encode("utf-8"))


def test_commits_since_the_last_full_run_are_counted_from_the_reflog(tmp_path):
    git(tmp_path, [(ZERO, A, "commit (initial): one"), (A, B, "commit: two"), (B, C, "commit (merge): three")])
    last_run_at(tmp_path, A)
    assert history.staleness(tmp_path) == "2 commits since the last full run (1111111)"
    last_run_at(tmp_path, B, minute=1)
    assert history.staleness(tmp_path) == "1 commit since the last full run (2222222)"


def test_nothing_moved_is_no_line(tmp_path):
    git(tmp_path, [(ZERO, A, "commit (initial): one")])
    last_run_at(tmp_path, A)
    assert history.staleness(tmp_path) is None


@pytest.mark.parametrize(
    "message",
    [
        "commit (amend): two",
        "pull: Fast-forward",
        "reset: moving to HEAD~1",
        "rebase (finish): returning to refs/heads/main",
        "checkout: moving from a to b",
    ],
)
def test_a_move_that_is_not_a_commit_is_said_without_a_number(tmp_path, message):
    git(tmp_path, [(ZERO, A, "commit (initial): one"), (A, B, "commit: two"), (B, C, message)])
    last_run_at(tmp_path, A)
    assert history.staleness(tmp_path) == "HEAD moved since the last full run (1111111 -> 3333333)"


def test_a_commit_the_reflog_does_not_hold_is_said_without_a_number(tmp_path):
    git(tmp_path, [(B, C, "commit: three")])
    last_run_at(tmp_path, D)
    assert history.staleness(tmp_path) == "HEAD moved since the last full run (4444444 -> 3333333)"


def test_a_plain_folder_a_run_without_a_commit_and_no_history_say_nothing(tmp_path):
    assert history.staleness(tmp_path) is None
    last_run_at(tmp_path, None)
    assert history.staleness(tmp_path) is None
    git(tmp_path, [(ZERO, A, "commit (initial): one")])
    assert history.staleness(tmp_path) is None


def test_the_latest_entry_is_read_without_reading_the_rest(tmp_path, monkeypatch):
    for minute in range(3):
        last_run_at(tmp_path, None, minute=minute)
    opened: list[str] = []
    real = Path.read_bytes

    def counting(self):
        opened.append(self.name)
        return real(self)

    monkeypatch.setattr(Path, "read_bytes", counting)
    newest = history.latest(tmp_path)
    assert newest is not None and newest.at == (START + timedelta(minutes=2)).strftime("%Y-%m-%dT%H:%M:%SZ")
    assert len(opened) == 1


def test_a_damaged_newest_entry_falls_back_to_the_one_before(tmp_path):
    last_run_at(tmp_path, None, minute=0)
    last_run_at(tmp_path, None, minute=1)
    newest = tmp_path / history.DIRECTORY / history.RUNS / stored(tmp_path)[-1]
    newest.write_bytes(b"{not json")
    found = history.latest(tmp_path)
    assert found is not None and found.at == START.strftime("%Y-%m-%dT%H:%M:%SZ")


# --- notices on a real run: beside the report, never in it ---------------------------


@needs_fixture
def test_a_second_run_prints_its_notices_on_stderr_and_the_same_report_on_stdout(monkeypatch, planted):  # noqa: F811
    use_client(monkeypatch, FakeClient(recorded()))
    first = runner.invoke(app, [str(planted)])
    # A past in which every criterion was met under other words.
    path = planted / history.DIRECTORY / history.RUNS / stored(planted)[0]
    saved = json.loads(path.read_text(encoding="utf-8"))
    for phase in saved["report"]["phases"]:
        for item in phase["criteria"]:
            item["met"] = True
            item["text"] = "an earlier wording of " + item["text"]
    path.write_bytes(json.dumps(saved).encode("utf-8"))
    use_client(monkeypatch, FakeClient(recorded()))
    second = runner.invoke(app, [str(planted)])
    assert second.exit_code == first.exit_code == EXIT_CONTRADICTED
    assert second.stdout == first.stdout
    assert any(each.startswith("notice: 1.1's text changed since it was last met") for each in notices_of(second.stderr))
    assert "notice" not in second.stdout
    assert "notice" not in first.stderr


@needs_fixture
def test_a_run_is_never_its_own_baseline(monkeypatch, planted):  # noqa: F811
    use_client(monkeypatch, FakeClient(recorded()))
    assert "notice" not in runner.invoke(app, [str(planted)]).stderr
    assert len(stored(planted)) == 1


@needs_fixture
def test_notices_that_cannot_be_derived_cost_the_run_nothing(monkeypatch, planted):  # noqa: F811
    def broken(*args, **kwargs):
        raise RuntimeError("the past is unavailable")

    monkeypatch.setattr(samt.cli.history, "notices", broken)
    use_client(monkeypatch, FakeClient(recorded()))
    result = runner.invoke(app, [str(planted)])
    assert result.exit_code == EXIT_CONTRADICTED
    assert "CONTRADICTED" in result.stdout
    assert len(stored(planted)) == 1


@needs_fixture
def test_the_entry_a_run_writes_carries_its_stamps(monkeypatch, planted):  # noqa: F811
    use_client(monkeypatch, FakeClient(recorded()))
    runner.invoke(app, [str(planted)])
    [written] = history.read(planted)[0]
    assert written.files is not None


# --- how a run says its notices: once per file, the loss first ----------------------
#
# Found live on 2026-10-04: one run printed 18 tamper notices, `tests/golden`
# nine times over -- once per criterion whose command names it -- and every
# one said the count went up. True, and noise: what the notices exist for is a
# test file that lost test functions, or vanished, since its criterion was
# last met. `notices` still says one per criterion (`samt history` keeps that
# detail); `said` is how a run prints them.


def on(path: str) -> tuple[str, bool, None]:
    return (f"`python -m unittest {path}` passes", True, None)


def files(**stamps: tuple[str, int | None]) -> dict[str, FileStamp]:
    return {
        path.replace("__py", ".py").replace("__", "/"): FileStamp(sha256=sha, tests=tests)
        for path, (sha, tests) in stamps.items()
    }


def test_nine_criteria_on_one_directory_that_only_grew_are_one_quiet_line():
    nine = [on("tests/golden")] * 9
    then = entry(goal(*nine), 0, files=files(tests__golden=(ONE, 57)))
    now = entry(goal(*nine), 5, files=files(tests__golden=(TWO, 66)))
    found = history.notices(now, [then])
    assert len(found) == 9  # the full detail, kept for `samt history`
    assert history.said(found) == [
        "1 test file gained test functions since its criteria were last met (tests/golden) "
        "-- samt history has the detail"
    ]


def test_one_file_under_three_criteria_that_lost_tests_is_one_line_naming_all_three():
    three = [on("tests/test_auth.py")] * 3
    then = entry(goal(*three), 0, files=files(tests__test_auth__py=(ONE, 12)))
    now = entry(goal(*three), 5, files=files(tests__test_auth__py=(TWO, 9)))
    assert history.said(history.notices(now, [then])) == [
        "tests/test_auth.py LOST 3 of 12 test functions since 1.1, 1.2 and 1.3 were last met "
        "(2026-09-01 09:12Z, e704b06) -- review: git diff e704b06 -- tests/test_auth.py"
    ]


def test_gone_then_lost_then_changed_then_grew():
    criteria = [on("tests/a.py"), on("tests/b.py"), on("tests/c.py"), on("tests/d.py"), on("tests/e.py")]
    then = entry(
        goal(*criteria),
        0,
        files=files(
            tests__a__py=(ONE, 3), tests__b__py=(ONE, 5), tests__c__py=(ONE, 4), tests__d__py=(ONE, 2),
            tests__e__py=(ONE, None),
        ),
    )
    now = entry(
        goal(*criteria),
        5,
        files=files(tests__b__py=(TWO, 1), tests__c__py=(TWO, 4), tests__d__py=(TWO, 6), tests__e__py=(TWO, None)),
    )
    lines = history.said(history.notices(now, [then]))
    assert lines == [
        "tests/a.py is GONE -- it was there when 1.1 was last met (2026-09-01 09:12Z, e704b06)",
        "tests/b.py LOST 4 of 5 test functions since 1.2 was last met (2026-09-01 09:12Z, e704b06) "
        "-- review: git diff e704b06 -- tests/b.py",
        "tests/c.py changed since 1.3 was last met (2026-09-01 09:12Z, e704b06) "
        "-- review: git diff e704b06 -- tests/c.py",
        "tests/e.py changed since 1.5 was last met (2026-09-01 09:12Z, e704b06) "
        "-- review: git diff e704b06 -- tests/e.py",
        "1 test file gained test functions since its criteria were last met (tests/d.py) "
        "-- samt history has the detail",
    ]


def test_with_different_baselines_the_line_names_the_biggest_loss_and_says_so():
    # 1.1 was last met at minute 0, when the file had 12; 1.2 at minute 5,
    # when it had 10. Now it has 9.
    early = entry(goal(on("tests/x.py"), (on("tests/x.py")[0], False, None)), 0, files=files(tests__x__py=(ONE, 12)))
    later = entry(goal((on("tests/x.py")[0], False, None), on("tests/x.py")), 5, files=files(tests__x__py=(TWO, 10)))
    now = entry(goal(on("tests/x.py"), on("tests/x.py")), 10, files=files(tests__x__py=("c" * 64, 9)))
    [line] = history.said(history.notices(now, [early, later]))
    assert line.startswith("tests/x.py LOST 3 of 12 test functions since 1.1 and 1.2 were last met ")
    assert "(the biggest loss: 1.1, 2026-09-01 09:12Z, e704b06)" in line


def test_a_file_in_two_tiers_is_said_once_in_the_worse():
    # Grew since 1.2's baseline, lost since 1.1's: it lost tests.
    early = entry(goal(on("tests/x.py"), (on("tests/x.py")[0], False, None)), 0, files=files(tests__x__py=(ONE, 12)))
    later = entry(goal((on("tests/x.py")[0], False, None), on("tests/x.py")), 5, files=files(tests__x__py=(TWO, 4)))
    now = entry(goal(on("tests/x.py"), on("tests/x.py")), 10, files=files(tests__x__py=("c" * 64, 9)))
    [line] = history.said(history.notices(now, [early, later]))
    assert "LOST 3 of 12" in line and "gained" not in line


def test_the_grown_line_names_three_files_then_a_count():
    paths = [f"tests/t{n}.py" for n in range(5)]
    then = entry(goal(*map(on, paths)), 0, files={p: FileStamp(sha256=ONE, tests=1) for p in paths})
    now = entry(goal(*map(on, paths)), 5, files={p: FileStamp(sha256=TWO, tests=2) for p in paths})
    assert history.said(history.notices(now, [then])) == [
        "5 test files gained test functions since their criteria were last met "
        "(tests/t0.py, tests/t1.py, tests/t2.py and 2 more) -- samt history has the detail"
    ]


def test_regressions_and_goal_changes_are_said_as_they_were_between_loss_and_change():
    then = entry(goal(MET, (OTHER, True, Verdict.VERIFIED)), 0, files=stamp(ONE, 3))
    reworded = ("`python -m unittest tests/test_more.py -v` passes", False, Verdict.UNVERIFIED)
    now = entry(goal(FAILED, reworded), 5, files=stamp(TWO, 3))
    found = history.notices(now, [then])
    lines = history.said(found)
    texts = {each.kind: each.text for each in found}
    assert lines == [texts["regression"], texts["goal"], lines[2]]
    assert lines[2].startswith("tests/test_core.py changed since 1.1 was last met")


def test_nothing_said_carries_a_verdict_word():
    then = entry(goal(MET, (OTHER, True, Verdict.VERIFIED)), 0, files=stamp(ONE, 3))
    reworded = ("`python -m unittest tests/test_more.py -v` passes", False, Verdict.CONTRADICTED)
    now = entry(goal(FAILED, reworded), 5, files=stamp(TWO, 1))
    for line in history.said(history.notices(now, [then])):
        assert not any(word in line for word in VERDICT_WORDS), line
    assert history.said([]) == []


def inconclusive_result(phase: int, criterion: int, detail: str) -> ClaimResult:
    evidence = TestPassesEvidence(type="test_passes", argv=("python", "-m", "unittest", "tests/test_core.py"))
    claim = Claim(statement="the tests pass", evidence=[evidence], phase=phase, criterion=criterion)
    return ClaimResult(
        claim=claim,
        verdict=Verdict.UNVERIFIED,
        checks=[EvidenceCheck(evidence=evidence, ok=False, inconclusive=True, detail=detail)],
    )


def with_results(report: Report, *results: ClaimResult) -> Report:
    [phase] = report.phases
    [item] = phase.criteria
    item = item.model_copy(update={"results": list(results), "met": False})
    return report.model_copy(update={"phases": [phase.model_copy(update={"criteria": [item]})]})


TIMED_OUT = "`python -m unittest tests/test_core.py` not run: timed out after 120s and was killed"


@pytest.mark.parametrize(
    "detail",
    [
        TIMED_OUT,
        "`python -m unittest tests/test_core.py` not run: python is not on PATH",
        "`python -m unittest tests/test_core.py` exited 0 -- and still exits 0 on a copy with "
        "`def run` in src/core.py made to fail: the test does not depend on it",
    ],
)
def test_a_line_whose_failing_checks_are_all_inconclusive_did_not_regress(detail):
    # Found live: four commands timed out at the default limit, and each
    # line was said to have regressed. The tool did not finish its look.
    then = entry(goal(MET), 0)
    now = entry(with_results(goal(FAILED), inconclusive_result(1, 1, detail)), 5)
    assert history.notices(now, [then]) == []


def test_an_outright_failure_beside_a_timed_out_sibling_is_still_a_regression():
    then = entry(goal(MET), 0)
    now = entry(
        with_results(goal(FAILED), inconclusive_result(1, 1, TIMED_OUT), command_result(1, 1, Verdict.UNVERIFIED)),
        5,
    )
    [notice] = history.notices(now, [then])
    assert notice.kind == "regression"


# --- L1 of the security review of 2026-11-25: history never written through a link


def _link_folder(link: Path, target: Path) -> None:
    """`link` pointing at the folder `target`: a junction on Windows, which
    needs no privilege, a symlink elsewhere -- what a cloned repository can
    ship (git checks a symlink out as one on Linux and macOS)."""
    if sys.platform == "win32":
        import _winapi

        _winapi.CreateJunction(str(target), str(link))
    else:
        link.symlink_to(target, target_is_directory=True)


@pytest.mark.parametrize("linked", [".samt", ".samt/history"])
def test_history_is_never_written_or_pruned_through_a_link(tmp_path: Path, linked: str):
    root = tmp_path / "cloned"
    elsewhere = tmp_path / "somewhere-else"
    elsewhere.mkdir(parents=True)
    # A folder the repository chose, holding more `.json` than the prune keeps.
    for number in range(3):
        (elsewhere / f"setting-{number}.json").write_text("{}", encoding="utf-8")
    link = root / linked
    link.parent.mkdir(parents=True, exist_ok=True)
    _link_folder(link, elsewhere)
    before = sorted(path.name for path in elsewhere.rglob("*"))
    with pytest.raises(OSError, match="is a link; samt writes its history only inside the project"):
        history.write(root, make_report([(True, Verdict.VERIFIED)]), source="cli", run_tests=False, model=None, keep=1)
    assert sorted(path.name for path in elsewhere.rglob("*")) == before


def test_the_prune_deletes_only_samt_s_own_entries(tmp_path: Path):
    folder = tmp_path / history.DIRECTORY / history.RUNS
    folder.mkdir(parents=True)
    (folder / "notes.json").write_text("{}", encoding="utf-8")
    (folder / "00000000T000000Z-x.json").write_text("{}", encoding="utf-8")
    for minute in range(3):
        history.write(tmp_path, make_report([(True, Verdict.VERIFIED)]), source="cli", run_tests=False, model=None, now=START + timedelta(minutes=minute), keep=1)
    left = sorted(path.name for path in folder.iterdir())
    assert left == ["00000000T000000Z-x.json", (START + timedelta(minutes=2)).strftime("%Y%m%dT%H%M%SZ") + ".json", "notes.json"]
