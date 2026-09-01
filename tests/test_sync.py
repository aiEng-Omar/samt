"""`samt sync`: the disk half of PROJECT_STATE.md derived by code, written only on --write.

Three things are pinned here. What the block says (counts and names, never a
phase or a Done line). What a write does to the file (the block and nothing
else: every other byte, line ending and BOM included, comes through as it was,
and nothing else on disk is touched). And what the command does without
`--write`: prints, exits 1, writes nothing.

The crux — that a synced state file is still caught lying — lives with the
planted golden projects in tests/golden/test_golden.py, because that is where
the lies are.
"""

import sys
from datetime import date
from pathlib import Path

import pytest
from typer.testing import CliRunner

from samt.cli import EXIT_NO_REPORT, EXIT_OK, EXIT_WOULD_CHANGE, app, main, sync_app
from samt.loader import DERIVED_BEGIN, DERIVED_END, PROJECT_STATE, REPORT_BEGIN, REPORT_END, load
from samt.models import (
    Claim,
    ClaimResult,
    CriterionReport,
    EvidenceCheck,
    FileExistsEvidence,
    PhaseReport,
    Report,
    Verdict,
)
from samt.proposer import KEY_ENV
from samt.snapshot import take
from samt.sync import (
    HEADING,
    LIMITS,
    PROSE,
    REPORT_HEADING,
    REPORT_PROSE,
    STALE,
    SyncError,
    derive,
    derive_report,
    plan,
    stale,
    write,
)
from test_cli import use_client
from test_proposer import FakeClient, needs_fixture, recorded, sample_project
from test_proposer import write as put

TODAY = date(2026, 8, 30)
LATER = date(2026, 9, 1)
BOM = b"\xef\xbb\xbf"

STATE = """\
# PROJECT_STATE -- app

## Current phase
Phase 2

## Done
- src/app/models.py -- Claim with check()
- src/app/report.py -- render() writes the report

## Structure notes
src layout.

## Next step
Ship.

## Protected rules
See CLAUDE.md.
"""

runner = CliRunner()


@pytest.fixture(autouse=True)
def _offline(monkeypatch):
    monkeypatch.delenv(KEY_ENV, raising=False)


def project(root: Path) -> Path:
    """The sample project from test_proposer (the planted lie included), with a
    state file of known bytes: LF line endings, no BOM."""
    sample_project(root)
    put_state(root, STATE)
    return root


def put_state(root: Path, text: str) -> None:
    # Bytes, not `write_text`: on Windows text mode would turn every "\n"
    # into "\r\n", and these tests are about which line ending survives.
    (root / PROJECT_STATE).write_bytes(text.encode("utf-8"))


def state_bytes(root: Path) -> bytes:
    return (root / PROJECT_STATE).read_bytes()


def block_of(text: str, begin: str = DERIVED_BEGIN, end: str = DERIVED_END) -> str:
    """One fenced block, fences included, as it appears in `text`."""
    lines = text.splitlines()
    first = next(index for index, line in enumerate(lines) if line.startswith(begin))
    return "\n".join(lines[first : lines.index(end) + 1]) + "\n"


LIE = "src/app/report.py -- render() writes the report"


def fake_report(
    current_phase: int | None = 2, next_criterion: tuple[int, int] | None = (2, 2)
) -> Report:
    """A hand-built report, deliberately loaded with verdicts and a
    contradiction, so a test can prove the report block omits them."""
    claim = Claim(
        statement="render is defined in src/app/report.py",
        evidence=[FileExistsEvidence(type="file_exists", path="src/app/report.py")],
        phase=2,
        criterion=2,
    )
    contradiction = ClaimResult(
        claim=claim,
        verdict=Verdict.CONTRADICTED,
        checks=[
            EvidenceCheck(
                evidence=claim.evidence[0], ok=False, detail="src/app/report.py does not exist"
            )
        ],
        contradicted_item=LIE,
    )
    return Report(
        current_phase=current_phase,
        next_criterion=next_criterion,
        state_says_current_phase="Phase 2",
        verified=3,
        unverified=1,
        contradicted=1,
        contradictions=[contradiction],
        phases=[
            PhaseReport(
                number=1,
                title="Phase 1 -- Models",
                complete=True,
                criteria=[
                    CriterionReport(number=1, text="src/app/models.py defines class Claim", met=True)
                ],
            ),
            PhaseReport(
                number=2,
                title="Phase 2 -- Storage layer",
                complete=False,
                criteria=[
                    CriterionReport(number=1, text="src/app/store.py exists", met=True),
                    CriterionReport(
                        number=2,
                        text="src/inventory/export.py defines def to_csv",
                        met=False,
                        results=[contradiction],
                    ),
                ],
            ),
            PhaseReport(
                number=3,
                title="Phase 3 -- Report",
                complete=False,
                criteria=[CriterionReport(number=1, text="src/app/report.py exists", met=False)],
            ),
        ],
    )


def listing(root: Path) -> dict[str, tuple[int, int]]:
    """Every file under `root`: size and mtime, keyed by relative path."""
    return {
        str(path.relative_to(root)): (path.stat().st_size, path.stat().st_mtime_ns)
        for path in root.rglob("*")
        if path.is_file()
    }


# --- what the block says -------------------------------------------------------


def test_derive_counts_files_directories_and_test_functions_by_name(tmp_path):
    root = project(tmp_path)
    put(
        root,
        "tests/test_models.py",
        "def test_a():\n    pass\n\n\ndef test_b():\n    pass\n\n\n"
        "class TestClaim:\n    def test_c(self):\n        pass\n\n\ndef helper():\n    pass\n",
    )
    put(root, "pkg/server_test.go", "package pkg\n\nfunc TestStart(t *testing.T) {}\n\nfunc helper() {}\n")
    lines = derive(take(root, LIMITS)).splitlines()
    assert lines[0] == HEADING
    assert lines[1:3] == list(PROSE)
    assert lines[3] == ""
    assert lines[4] == "- 7 files in 4 directories; 4 test functions by name (`test_*`, Go `Test*`)"
    assert lines[5] == "- languages by extension: 3 .md, 3 .py, 1 .go"
    assert "- `./` — 3 files here: FINAL_RESULT.md, PROJECT_STATE.md, README.md" in lines
    assert "- `pkg/` — 1 file, 1 test function: server_test.go (2 top-level symbols)" in lines
    assert "- `src/` — 2 files; 1 subdirectory: app (1 top-level symbol)" in lines
    assert "- `src/app/` — 2 files: __init__.py, models.py (1 top-level symbol)" in lines
    assert "- `tests/` — 1 file, 3 test functions: test_models.py (4 top-level symbols)" in lines


def test_derive_is_deterministic(tmp_path):
    root = project(tmp_path)
    assert derive(take(root, LIMITS)) == derive(take(root, LIMITS))


def test_derive_lists_directories_two_deep_and_folds_the_rest_into_them(tmp_path):
    root = project(tmp_path)
    put(root, "src/app/deep/er/test_x.py", "def test_x():\n    pass\n")
    lines = derive(take(root, LIMITS)).splitlines()
    assert "- `src/` — 3 files, 1 test function; 1 subdirectory: app (2 top-level symbols)" in lines
    assert (
        "- `src/app/` — 3 files, 1 test function; 1 subdirectory: deep; "
        "2 files here: __init__.py, models.py (2 top-level symbols)"
    ) in lines
    assert not any(line.startswith("- `src/app/deep") for line in lines)


def test_derive_names_up_to_twelve_entries_and_counts_past_that(tmp_path):
    root = project(tmp_path)
    for index in range(13):
        put(root, f"assets/{index:02}.txt", "")
    for index in range(12):
        put(root, f"docs/{index:02}.md", "")
    (root / "empty").mkdir()
    lines = derive(take(root, LIMITS)).splitlines()
    assert "- `assets/` — 13 files" in lines
    assert "- `docs/` — 12 files: 00.md, 01.md, 02.md, 03.md, 04.md, 05.md, 06.md, 07.md, 08.md, 09.md, 10.md, 11.md" in lines
    assert "- `empty/` — empty" in lines


def test_derive_says_when_a_file_was_not_outlined(tmp_path):
    root = project(tmp_path)
    put(root, "static/app.min.js", "function test_x(){}\n")
    lines = derive(take(root, LIMITS)).splitlines()
    assert lines[4].startswith("- 6 files in 3 directories; 0 test functions")
    assert "- 1 file listed but not outlined, so test functions there are not counted" in lines


def test_derive_carries_the_snapshot_notes(tmp_path):
    root = project(tmp_path)
    lines = derive(take(root, LIMITS.model_copy(update={"max_files": 2}))).splitlines()
    assert "- note: listing stopped at 2 files; the project holds more" in lines


def test_derive_lifts_the_outline_caps_so_counts_are_not_truncated(tmp_path):
    root = project(tmp_path)
    put(root, "tests/test_many.py", "".join(f"def test_{i}():\n    pass\n\n" for i in range(100)))
    lines = derive(take(root, LIMITS)).splitlines()
    assert "- `tests/` — 1 file, 100 test functions: test_many.py (100 top-level symbols)" in lines


def test_derive_never_mentions_the_goal(tmp_path):
    # Observations only. The words a Done line or a phase would use are absent
    # by construction: the derivation has never read FINAL_RESULT.md.
    body = derive(take(project(tmp_path), LIMITS)).lower()
    assert "phase" not in body
    assert "done" not in body
    assert "verified" not in body


# --- what a write does to the file -----------------------------------------------


def test_planning_writes_nothing_and_the_first_write_appends_after_everything(tmp_path):
    root = project(tmp_path)
    before = state_bytes(root)
    planned = plan(root, TODAY)
    assert planned.changed and not planned.had_block and planned.before == before
    assert state_bytes(root) == before
    assert planned.after.startswith(before)
    tail = planned.after[len(before) :].decode("utf-8").splitlines()
    assert tail[0] == ""
    assert tail[1] == f"{DERIVED_BEGIN} 2026-08-30 -->"
    assert tail[2] == HEADING
    assert tail[-1] == DERIVED_END
    assert write(planned) is True
    assert state_bytes(root) == planned.after


def test_a_file_without_a_final_newline_still_gets_the_block_on_its_own_line(tmp_path):
    root = project(tmp_path)
    (root / PROJECT_STATE).write_bytes(state_bytes(root).rstrip(b"\n"))
    before = state_bytes(root)
    planned = plan(root, TODAY)
    assert planned.after.startswith(before + b"\n\n" + DERIVED_BEGIN.encode())


def test_crlf_and_a_bom_are_kept_and_the_block_uses_the_same_line_ending(tmp_path):
    root = project(tmp_path)
    original = BOM + state_bytes(root).replace(b"\n", b"\r\n")
    (root / PROJECT_STATE).write_bytes(original)
    state = load(root).state
    write(plan(root, TODAY))
    after = state_bytes(root)
    assert after.startswith(original)
    assert BOM not in after[len(BOM) :]
    tail = after[len(original) :]
    assert tail.count(b"\r\n") == tail.count(b"\n") > 0
    assert load(root).state == state


def test_regeneration_replaces_the_block_where_the_user_moved_it(tmp_path):
    root = project(tmp_path)
    write(plan(root, TODAY))
    text = (root / PROJECT_STATE).read_text(encoding="utf-8")
    block = block_of(text)
    assert text.endswith("\n" + block)
    moved = text.removesuffix("\n" + block).replace("src layout.\n", "src layout.\n" + block)
    put_state(root, moved)
    put(root, "src/app/extra.py", "")

    planned = plan(root, LATER)
    assert planned.changed and planned.had_block
    after = planned.after.decode("utf-8")
    fresh = block_of(after)
    assert f"{DERIVED_BEGIN} 2026-09-01 -->" in fresh
    assert "extra.py" in fresh
    assert after.split(fresh) == moved.split(block)  # everything around it is untouched
    assert after.endswith("## Protected rules\nSee CLAUDE.md.\n")


def test_an_unchanged_disk_is_never_rewritten_and_the_date_stays(tmp_path):
    root = project(tmp_path)
    assert write(plan(root, TODAY)) is True
    written = state_bytes(root)
    again = plan(root, LATER)
    assert not again.changed and again.had_block and again.diff == ""
    assert again.after == written
    assert write(again) is False
    assert state_bytes(root) == written
    assert f"{DERIVED_BEGIN} 2026-08-30 -->" in written.decode("utf-8")


def test_an_edit_inside_the_block_is_overwritten_and_an_edit_outside_is_kept(tmp_path):
    root = project(tmp_path)
    write(plan(root, TODAY))
    text = (root / PROJECT_STATE).read_text(encoding="utf-8")
    put_state(root, text.replace(HEADING, "## My own heading").replace("Ship.", "Ship it tomorrow."))
    planned = plan(root, LATER)
    assert planned.changed
    after = planned.after.decode("utf-8")
    assert "## My own heading" not in after
    assert HEADING in after
    assert "Ship it tomorrow." in after


def test_a_missing_state_file_is_created_with_the_five_headings_empty(tmp_path):
    put(tmp_path, "FINAL_RESULT.md", "# goal\n\n## Phase 1\n- something\n")
    planned = plan(tmp_path, TODAY)
    assert planned.before is None and planned.changed and not planned.had_block
    assert planned.diff.startswith("--- (no file)")
    assert not (tmp_path / PROJECT_STATE).exists()
    write(planned)
    text = (tmp_path / PROJECT_STATE).read_text(encoding="utf-8")
    assert text.startswith(
        "# PROJECT_STATE\n\n## Current phase\n\n## Done\n\n## Structure notes\n\n"
        "## Next step\n\n## Protected rules\n\n"
    )
    state = load(tmp_path).state
    assert state.done == []
    assert state.current_phase == state.next_step == ""


def test_a_created_state_file_is_already_current(tmp_path):
    # Regression: the block used to be derived before the file existed, so a
    # fresh `--write` was one file behind itself, and the very next
    # `samt sync` — or a freshly installed pre-commit hook — asked for a
    # second write. First run, first commit, no surprise.
    put(tmp_path, "FINAL_RESULT.md", "# goal\n\n## Phase 1\n- something\n")
    write(plan(tmp_path, TODAY))
    assert stale(tmp_path) is False
    assert plan(tmp_path, LATER).changed is False
    text = (tmp_path / PROJECT_STATE).read_text(encoding="utf-8")
    assert "- `./` — 2 files here: FINAL_RESULT.md, PROJECT_STATE.md" in text


@pytest.mark.parametrize(
    "extra",
    [
        f"{DERIVED_BEGIN} 2026-08-30 -->\n",
        f"{DERIVED_END}\n",
        f"{DERIVED_BEGIN} x -->\n{DERIVED_BEGIN} x -->\n{DERIVED_END}\n",
        f"{DERIVED_END}\n{DERIVED_BEGIN} x -->\n",
        f"{REPORT_BEGIN} 2026-08-30 -->\n",
        f"{REPORT_END}\n",
        f"{REPORT_BEGIN} x -->\n{REPORT_BEGIN} x -->\n{REPORT_END}\n",
        f"{REPORT_END}\n{REPORT_BEGIN} x -->\n",
        f"{DERIVED_BEGIN} x -->\n{REPORT_BEGIN} x -->\n{DERIVED_END}\n{REPORT_END}\n",
    ],
    ids=[
        "begin-only",
        "end-only",
        "two-begins",
        "end-before-begin",
        "report-begin-only",
        "report-end-only",
        "two-report-begins",
        "report-end-before-begin",
        "interleaved",
    ],
)
def test_unpaired_fences_refuse_to_write(tmp_path, extra: str):
    root = project(tmp_path)
    (root / PROJECT_STATE).write_bytes(state_bytes(root) + extra.encode("utf-8"))
    original = state_bytes(root)
    with pytest.raises(SyncError) as exc_info:
        plan(root, TODAY)
    assert "nothing was written" in str(exc_info.value)
    result = runner.invoke(sync_app, [str(root), "--write"])
    assert result.exit_code == EXIT_NO_REPORT
    assert "Fix the fences by hand" in result.stderr
    assert state_bytes(root) == original


def test_write_touches_exactly_one_file(tmp_path):
    root = project(tmp_path)
    put(root, "tests/test_a.py", "def test_a():\n    pass\n")
    before = listing(root)
    result = runner.invoke(sync_app, [str(root), "--write"])
    assert result.exit_code == EXIT_OK, result.stderr
    after = listing(root)
    assert set(after) == set(before)
    assert [name for name in before if before[name] != after[name]] == [PROJECT_STATE]


# --- stale -----------------------------------------------------------------------


def test_stale_is_false_without_a_block_and_tracks_the_disk_with_one(tmp_path):
    root = project(tmp_path)
    assert stale(root) is False
    put(root, "src/app/new.py", "")
    assert stale(root) is False  # no block: the project has not opted in
    write(plan(root, TODAY))
    assert stale(root) is False
    put(root, "src/app/newer.py", "")
    assert stale(root) is True
    write(plan(root, TODAY))
    assert stale(root) is False


def test_stale_is_false_with_no_state_file(tmp_path):
    assert stale(tmp_path) is False


# --- the command -----------------------------------------------------------------


def test_without_write_the_diff_is_printed_nothing_is_written_and_the_exit_code_says_so(tmp_path):
    root = project(tmp_path)
    before = listing(root)
    result = runner.invoke(sync_app, [str(root)])
    assert result.exit_code == EXIT_WOULD_CHANGE
    assert f"+{DERIVED_BEGIN}" in result.stdout
    assert f"+{HEADING}" in result.stdout
    assert f"+{DERIVED_END}" in result.stdout
    assert "samt: PROJECT_STATE.md is behind the disk; pass --write to apply" in result.stderr
    assert listing(root) == before


def test_write_then_up_to_date(tmp_path):
    root = project(tmp_path)
    first = runner.invoke(sync_app, [str(root), "--write"])
    assert first.exit_code == EXIT_OK, first.stderr
    assert first.stdout == ""
    assert "samt: PROJECT_STATE.md: derived block written" in first.stderr
    second = runner.invoke(sync_app, [str(root)])
    assert second.exit_code == EXIT_OK
    assert second.stdout == ""
    assert "samt: PROJECT_STATE.md: derived block up to date" in second.stderr


def test_write_creates_a_missing_state_file(tmp_path):
    put(tmp_path, "FINAL_RESULT.md", "# goal\n\n## Phase 1\n- something\n")
    result = runner.invoke(sync_app, [str(tmp_path), "--write"])
    assert result.exit_code == EXIT_OK, result.stderr
    assert "samt: PROJECT_STATE.md: derived block created" in result.stderr
    assert (tmp_path / PROJECT_STATE).exists()


def test_an_unwalkable_root_exits_2(tmp_path):
    result = runner.invoke(sync_app, [str(tmp_path / "nope")])
    assert result.exit_code == EXIT_NO_REPORT
    assert "is not a directory" in result.stderr


def test_the_word_sync_is_dispatched_before_typer_sees_it(monkeypatch, tmp_path, capsys):
    root = project(tmp_path)
    before = state_bytes(root)
    monkeypatch.setattr(sys, "argv", ["samt", "sync", str(root)])
    with pytest.raises(SystemExit) as exit_info:
        main()
    assert exit_info.value.code == EXIT_WOULD_CHANGE
    assert f"+{DERIVED_BEGIN}" in capsys.readouterr().out
    assert state_bytes(root) == before


def test_a_directory_named_sync_is_still_a_root(monkeypatch, tmp_path, capsys):
    # Only the bare word dispatches; `samt ./sync` is the report on that folder.
    root = project(tmp_path / "sync")
    monkeypatch.setattr(sys, "argv", ["samt", str(root)])
    with pytest.raises(SystemExit) as exit_info:
        main()
    assert exit_info.value.code == EXIT_NO_REPORT  # the report needs a key; sync would not
    assert KEY_ENV in capsys.readouterr().err
    assert DERIVED_BEGIN not in state_bytes(root).decode("utf-8")


@needs_fixture
def test_samt_warns_once_when_the_block_is_behind_and_never_otherwise(monkeypatch, tmp_path):
    root = project(tmp_path)
    use_client(monkeypatch, FakeClient(recorded()))

    def report():
        return runner.invoke(app, [str(root)])

    assert STALE not in report().stderr  # no block: not opted in, nothing to say
    assert runner.invoke(sync_app, [str(root), "--write"]).exit_code == EXIT_OK
    assert STALE not in report().stderr

    put(root, "src/app/extra.py", "")
    result = report()
    assert result.stderr.count(f"samt: warning: {STALE}") == 1
    assert result.exit_code == 1  # the planted lie is still a lie; the warning changes no verdict
    assert "CONTRADICTED" in result.stdout

    assert runner.invoke(sync_app, [str(root), "--write"]).exit_code == EXIT_OK
    assert STALE not in report().stderr


# --- the report block --------------------------------------------------------------


def test_derive_report_names_the_phase_and_the_first_unmet_criterion():
    lines = derive_report(fake_report(), TODAY).splitlines()
    assert lines[0] == REPORT_HEADING
    assert lines[1:3] == list(REPORT_PROSE)
    assert lines[3] == ""
    assert lines[4] == "- heading toward: phase 2 of 3 -- Storage layer"
    assert lines[5] == "- first unmet: 2.2 src/inventory/export.py defines def to_csv"
    assert lines[6] == "- as of 2026-08-30; run `samt .` for a fresh answer"
    assert len(lines) == 7


def test_derive_report_stores_no_verdicts():
    # The pointer and nothing else. A verdict stored in the state file would be
    # the model's proposals returning as the next run's claims; the block's
    # format has no place for one, and this pins that it stays without one.
    body = derive_report(fake_report(), TODAY).upper()
    for verdict in Verdict:
        assert verdict.value not in body
    assert LIE.upper() not in body  # no contradicted Done line
    assert "RENDER IS DEFINED" not in body  # no claim statement
    assert "DOES NOT EXIST" not in body  # no check detail


def test_derive_report_when_the_goal_is_reached():
    lines = derive_report(fake_report(current_phase=None, next_criterion=None), TODAY).splitlines()
    assert lines[4] == "- heading toward: goal reached -- all 3 phases complete"
    assert not any(line.startswith("- first unmet") for line in lines)


def test_derive_report_when_the_phase_is_blocked_without_run_tests():
    lines = derive_report(fake_report(next_criterion=None), TODAY).splitlines()
    assert lines[5] == "- first unmet: nothing checkable in this phase without --run-tests"


def test_plan_with_a_report_appends_the_report_block_after_the_derived_block(tmp_path):
    root = project(tmp_path)
    state = load(root).state
    write(plan(root, TODAY, report=fake_report()))
    text = (root / PROJECT_STATE).read_text(encoding="utf-8")
    assert 0 < text.index(DERIVED_BEGIN) < text.index(REPORT_BEGIN)
    assert f"{REPORT_BEGIN} 2026-08-30 -->" in text
    assert text.endswith(REPORT_END + "\n")
    assert load(root).state == state  # both blocks are invisible to the loader


def test_a_report_block_is_replaced_where_the_user_moved_it(tmp_path):
    root = project(tmp_path)
    write(plan(root, TODAY, report=fake_report()))
    text = (root / PROJECT_STATE).read_text(encoding="utf-8")
    block = block_of(text, REPORT_BEGIN, REPORT_END)
    moved = text.removesuffix("\n" + block).replace("src layout.\n", "src layout.\n" + block)
    put_state(root, moved)

    planned = plan(root, LATER, report=fake_report(next_criterion=(2, 1)))
    assert planned.changed
    after = planned.after.decode("utf-8")
    fresh = block_of(after, REPORT_BEGIN, REPORT_END)
    assert f"{REPORT_BEGIN} 2026-09-01 -->" in fresh
    assert "- first unmet: 2.1 src/app/store.py exists" in fresh
    assert after.split(fresh) == moved.split(block)  # everything around it is untouched


def test_bare_sync_preserves_a_stale_report_block_verbatim(tmp_path):
    root = project(tmp_path)
    write(plan(root, TODAY, report=fake_report()))
    old = block_of((root / PROJECT_STATE).read_text(encoding="utf-8"), REPORT_BEGIN, REPORT_END)
    put(root, "src/app/extra.py", "")

    planned = plan(root, LATER)  # bare: no report handed in
    assert planned.changed
    write(planned)
    text = (root / PROJECT_STATE).read_text(encoding="utf-8")
    assert block_of(text, REPORT_BEGIN, REPORT_END) == old  # date and body kept
    assert f"{REPORT_BEGIN} 2026-08-30 -->" in old
    assert "extra.py" in block_of(text)  # while the derived block moved on


def test_a_same_day_report_rerun_changes_nothing_and_a_later_day_updates_the_date(tmp_path):
    root = project(tmp_path)
    write(plan(root, TODAY, report=fake_report()))
    written = state_bytes(root)
    again = plan(root, TODAY, report=fake_report())
    assert not again.changed
    assert write(again) is False
    assert state_bytes(root) == written

    later = plan(root, LATER, report=fake_report())
    assert later.changed  # `as of` is part of the body: the date records the run
    after = later.after.decode("utf-8")
    assert f"{REPORT_BEGIN} 2026-09-01 -->" in after
    assert "- as of 2026-09-01" in after
    assert f"{DERIVED_BEGIN} 2026-08-30 -->" in after  # the disk block's date stays


def test_done_is_never_touched_in_any_mode(tmp_path):
    # The one section sync must never write: Done is the human's assertion, and
    # a Done line sync wrote would agree with the disk by construction.
    root = project(tmp_path)
    state = load(root).state
    assert state.done  # the pin is worthless on an empty list

    write(plan(root, TODAY))
    assert load(root).state == state
    write(plan(root, LATER, report=fake_report()))
    assert load(root).state == state
    # Byte for byte: the whole file is the human's text plus the two blocks.
    text = (root / PROJECT_STATE).read_text(encoding="utf-8")
    derived = block_of(text)
    pointer = block_of(text, REPORT_BEGIN, REPORT_END)
    assert text == STATE + "\n" + derived + "\n" + pointer


def test_stale_ignores_the_report_block(tmp_path):
    root = project(tmp_path)
    write(plan(root, TODAY, report=fake_report()))
    assert stale(root) is False  # an aging report block is not staleness
    text = (root / PROJECT_STATE).read_text(encoding="utf-8")
    put_state(root, text.replace("\n" + block_of(text, REPORT_BEGIN, REPORT_END), ""))
    assert stale(root) is False  # neither is its absence


def test_sync_report_without_a_key_exits_2_and_writes_nothing(tmp_path):
    root = project(tmp_path)
    before = listing(root)
    result = runner.invoke(sync_app, [str(root), "--report", "--write"])
    assert result.exit_code == EXIT_NO_REPORT
    assert KEY_ENV in result.stderr
    assert listing(root) == before


def test_run_tests_without_report_is_refused(tmp_path):
    root = project(tmp_path)
    before = listing(root)
    result = runner.invoke(sync_app, [str(root), "--run-tests", "--write"])
    assert result.exit_code == EXIT_NO_REPORT
    assert "--report" in result.stderr
    assert listing(root) == before


@needs_fixture
def test_sync_report_without_write_previews_both_blocks(monkeypatch, tmp_path):
    root = project(tmp_path)
    use_client(monkeypatch, FakeClient(recorded()))
    before = listing(root)
    result = runner.invoke(sync_app, [str(root), "--report"])
    assert result.exit_code == EXIT_WOULD_CHANGE
    assert f"+{DERIVED_BEGIN}" in result.stdout
    assert f"+{REPORT_BEGIN}" in result.stdout
    assert f"+{REPORT_HEADING}" in result.stdout
    assert listing(root) == before


@needs_fixture
def test_sync_report_write_then_up_to_date(monkeypatch, tmp_path):
    root = project(tmp_path)
    use_client(monkeypatch, FakeClient(recorded()))
    first = runner.invoke(sync_app, [str(root), "--report", "--write"])
    assert first.exit_code == EXIT_OK, first.stderr
    assert "samt: PROJECT_STATE.md: derived and report blocks written" in first.stderr
    second = runner.invoke(sync_app, [str(root), "--report"])
    assert second.exit_code == EXIT_OK
    assert "samt: PROJECT_STATE.md: derived and report blocks up to date" in second.stderr


@needs_fixture
def test_sync_report_does_not_warn_stale(monkeypatch, tmp_path):
    root = project(tmp_path)
    assert runner.invoke(sync_app, [str(root), "--write"]).exit_code == EXIT_OK
    put(root, "src/app/extra.py", "")  # the derived block is now behind
    use_client(monkeypatch, FakeClient(recorded()))
    result = runner.invoke(sync_app, [str(root), "--report", "--write"])
    assert result.exit_code == EXIT_OK, result.stderr
    assert STALE not in result.stderr  # sync fixes staleness; nagging about it here is noise


# --- the guardrail ---------------------------------------------------------------


def test_importing_sync_pulls_in_no_llm_sdk_and_not_the_proposer():
    for module in list(sys.modules):
        if module in ("openai", "samt.sync", "samt.proposer") or module.startswith("openai."):
            del sys.modules[module]
    import samt.sync  # noqa: F401

    assert "openai" not in sys.modules
    assert "samt.proposer" not in sys.modules


# --- reading the report block back: a pointer, nothing more --------------------------------


def _fenced(body: str) -> str:
    return f"# PROJECT_STATE\n\n## Done\n- x\n\n{REPORT_BEGIN} {TODAY} -->\n{body}\n{REPORT_END}\n"


def test_read_report_round_trips_what_derive_report_wrote():
    from samt.sync import read_report

    point = read_report(_fenced(derive_report(fake_report(), TODAY)))
    assert point is not None
    assert point.as_of == str(TODAY)
    assert point.heading.startswith("phase 2 of ")
    assert point.first_unmet is not None and point.first_unmet.startswith("2.2 ")
    assert "VERDICT" not in repr(point).upper() and "CONTRADICTED" not in repr(point)


def test_read_report_when_the_goal_was_reached_has_no_first_unmet():
    from samt.sync import read_report

    point = read_report(_fenced(derive_report(fake_report(current_phase=None, next_criterion=None), TODAY)))
    assert point.heading.startswith("goal reached") and point.first_unmet is None


def test_read_report_is_none_without_a_block_or_with_broken_fences():
    from samt.sync import read_report

    assert read_report("# PROJECT_STATE\n\n## Done\n- x\n") is None
    assert read_report(f"# x\n{REPORT_BEGIN} {TODAY} -->\n- as of {TODAY}\n") is None  # no end
    assert read_report(_fenced("## Derived from the last run\n\nnothing here")) is None


def test_pointer_reads_the_root_state_file_and_is_none_without_one(tmp_path):
    from samt.sync import plan as plan_sync
    from samt.sync import pointer
    from samt.sync import write as write_sync

    assert pointer(tmp_path) is None
    root = project(tmp_path)
    assert pointer(root) is None  # a state file with no report block
    write_sync(plan_sync(root, today=TODAY, report=fake_report()))
    point = pointer(root)
    assert point is not None and point.as_of == str(TODAY)
