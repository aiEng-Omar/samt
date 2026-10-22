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
from samt.proposer import KEY_ENV
from samt.snapshot import take
from samt.sync import (
    HEADING,
    LIMITS,
    PROSE,
    RETIRED,
    STALE,
    SyncError,
    derive,
    plan,
    stale,
    write,
)
from test_cli import declared_options, use_client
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
    assert lines[4] == "- 7 files in 4 directories; 4 test functions by name (`test_*`, Go `Test*`, `test*` in Java, C#, PHP, Kotlin, Swift)"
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
        "retired-begin-only",
        "retired-end-only",
        "two-retired-begins",
        "retired-end-before-begin",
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
    # The screen in place of the diff (the plan, step 3): the
    # whole of stderr, the diff behind --details on stdout as it was.
    assert result.stdout == ""
    assert result.stderr.splitlines() == [
        "samt sync would update PROJECT_STATE.md (nothing written; pass --write)",
        "  the part samt keeps, added at the end: 5 files in 2 directories, 0 test",
        "  functions",
        "  --details shows the change line by line.",
    ]
    assert listing(root) == before
    detailed = runner.invoke(sync_app, [str(root), "--details"])
    assert detailed.exit_code == EXIT_WOULD_CHANGE
    assert f"+{DERIVED_BEGIN}" in detailed.stdout
    assert f"+{HEADING}" in detailed.stdout
    assert f"+{DERIVED_END}" in detailed.stdout
    assert "--details shows" not in detailed.stderr
    assert listing(root) == before


def test_write_then_up_to_date(tmp_path):
    root = project(tmp_path)
    first = runner.invoke(sync_app, [str(root), "--write"])
    assert first.exit_code == EXIT_OK, first.stderr
    assert first.stdout == ""
    assert first.stderr.splitlines() == ["samt: PROJECT_STATE.md: samt's part written"]
    second = runner.invoke(sync_app, [str(root)])
    assert second.exit_code == EXIT_OK
    assert second.stdout == ""
    # Rule 7's one message for nothing to do, and the fact beneath it.
    assert second.stderr.splitlines() == ["samt: PROJECT_STATE.md: nothing to do", "  the part samt keeps is up to date"]


def test_write_creates_a_missing_state_file(tmp_path):
    put(tmp_path, "FINAL_RESULT.md", "# goal\n\n## Phase 1\n- something\n")
    result = runner.invoke(sync_app, [str(tmp_path), "--write"])
    assert result.exit_code == EXIT_OK, result.stderr
    assert result.stderr.splitlines() == ["samt: PROJECT_STATE.md: created; five sections for you, and the part samt keeps"]
    assert (tmp_path / PROJECT_STATE).exists()


def test_a_change_is_said_in_the_blocks_own_numbers_with_what_they_were(tmp_path):
    # `change_words`: the counts now, `(was N)` beside each that moved, the
    # extensions and the directories that changed; the diff is for --details.
    root = project(tmp_path)
    write(plan(root, TODAY))
    put(root, "src/app/extra.py", "def extra():\n    pass\n")
    put(root, "notes.md", "x\n")
    planned = plan(root, LATER)
    assert planned.changed and planned.had_block
    assert planned.summary.startswith("7 files (was 5) in 2 directories, 0 test functions, ")
    assert "4 .md (was 3), 3 .py (was 2)" in planned.summary
    assert planned.summary.endswith("./ now 4 files (was 3), src/ now 3 files (was 2), src/app/ now 3 files (was 2)")
    result = runner.invoke(sync_app, [str(root)])
    assert result.exit_code == EXIT_WOULD_CHANGE
    assert result.stderr.splitlines()[1].startswith("  the part samt keeps: 7 files (was 5) in 2 directories, 0 test functions,")
    # A missing file: the same words `samt init` uses for the state half.
    (root / PROJECT_STATE).unlink()
    fresh = runner.invoke(sync_app, [str(root)])
    assert fresh.stderr.splitlines()[:2] == [
        "samt sync would create PROJECT_STATE.md (nothing written; pass --write)",
        "  five sections for you, and the part samt keeps: 7 files in 2 directories, 0",
    ]


def test_facts_read_back_what_derive_wrote(tmp_path):
    # The words and the block cannot disagree: `derive` writes the bullets
    # and `facts` reads them, in one module.
    from samt.sync import Facts, change_words, derive, facts, kept_words

    body = derive(take(project(tmp_path))).splitlines()
    found = facts(body)
    assert found.files == 5 and found.directories == 2 and found.tests == 0
    assert found.extensions == {".md": 3, ".py": 2}
    assert found.folders == {"./": 3, "src/": 2, "src/app/": 2}
    assert kept_words(found) == "5 files in 2 directories, 0 test functions"
    assert change_words(None, found) == kept_words(found)
    same = change_words(found, found)
    assert same == "5 files in 2 directories, 0 test functions, the same counts; the names listed changed"
    gone = Facts(3, 1, 0, {".py": 2, ".md": 1}, {"./": 1, "src/": 2})
    assert change_words(found, gone) == "3 files (was 5) in 1 directory (was 2), 0 test functions, 1 .md (was 3), ./ now 1 file (was 3), src/app/ gone"
    grown = Facts(6, 3, 0, {".py": 2, ".md": 3, ".rs": 1}, {"./": 3, "src/": 2, "src/app/": 2, "rs/": 1})
    assert change_words(found, grown) == "6 files (was 5) in 3 directories (was 2), 0 test functions, 1 .rs (was 0), rs/ new, 1 file"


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
    assert "samt sync would update PROJECT_STATE.md" in capsys.readouterr().err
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


# --- the guardrail ---------------------------------------------------------------


def test_importing_sync_pulls_in_no_llm_sdk_not_the_proposer_and_not_the_report():
    for module in list(sys.modules):
        if module in ("openai", "samt.sync", "samt.proposer", "samt.report") or module.startswith("openai."):
            del sys.modules[module]
    import samt.sync  # noqa: F401

    assert "openai" not in sys.modules
    assert "samt.proposer" not in sys.modules
    assert "samt.report" not in sys.modules


def test_sync_takes_no_flag_but_write():
    # `--report` (a model call behind a typed flag) was retired with the consent
    # boundary, and `--run-tests`/`--timeout` only ever served it.
    assert declared_options(sync_app) == {"--write": True, "--details": True}


# --- the retired report block ------------------------------------------------------


RETIRED_BLOCK = (
    f"{REPORT_BEGIN} 2026-08-30 -->\n## Derived from the last run\n"
    "- heading toward: phase 2 of 3 -- Storage layer\n"
    f"- as of 2026-08-30; run `samt .` for a fresh answer\n{REPORT_END}\n"
)


def test_a_retired_report_block_is_removed_on_write_and_every_other_byte_kept(tmp_path):
    root = project(tmp_path)
    write(plan(root, TODAY))
    synced = (root / PROJECT_STATE).read_text(encoding="utf-8")
    put_state(root, synced + "\n" + RETIRED_BLOCK)
    planned = plan(root, LATER)
    assert planned.changed and planned.retired
    assert f"-{REPORT_BEGIN} 2026-08-30 -->" in planned.diff
    write(planned)
    # The derived block keeps its date: nothing about the disk changed.
    assert (root / PROJECT_STATE).read_text(encoding="utf-8") == synced
    assert plan(root, LATER).changed is False


def test_a_retired_block_ahead_of_the_derived_block_is_removed_while_that_block_is_rewritten(tmp_path):
    root = project(tmp_path)
    write(plan(root, TODAY))
    synced = (root / PROJECT_STATE).read_text(encoding="utf-8")
    put_state(root, STATE + "\n" + RETIRED_BLOCK + "\n" + block_of(synced))
    put(root, "src/app/new.py", "def new():\n    pass\n")  # so the derived block changes too
    write(plan(root, LATER))
    text = (root / PROJECT_STATE).read_text(encoding="utf-8")
    assert REPORT_BEGIN not in text
    assert text == STATE + "\n" + block_of(text)
    assert f"{DERIVED_BEGIN} {LATER} -->" in text and "new.py" in text


def test_a_retired_block_with_no_derived_block_is_replaced_by_one(tmp_path):
    root = project(tmp_path)
    put_state(root, STATE + "\n" + RETIRED_BLOCK)
    write(plan(root, TODAY))
    text = (root / PROJECT_STATE).read_text(encoding="utf-8")
    assert REPORT_BEGIN not in text
    assert text == STATE + "\n" + block_of(text)


def test_bare_sync_on_a_retired_block_exits_1_and_names_it(tmp_path):
    root = project(tmp_path)
    write(plan(root, TODAY))
    put_state(root, (root / PROJECT_STATE).read_text(encoding="utf-8") + "\n" + RETIRED_BLOCK)
    assert stale(root) is True  # the fix is the same command
    result = runner.invoke(sync_app, [str(root)])
    assert result.exit_code == EXIT_WOULD_CHANGE
    assert "retired report block would be removed" in result.stderr
    written = runner.invoke(sync_app, [str(root), "--write"])
    assert written.exit_code == EXIT_OK and RETIRED in written.stderr
    assert REPORT_BEGIN not in (root / PROJECT_STATE).read_text(encoding="utf-8")


def test_done_is_never_touched(tmp_path):
    # The one section sync must never write: Done is the human's assertion, and
    # a Done line sync wrote would agree with the disk by construction.
    root = project(tmp_path)
    state = load(root).state
    assert state.done  # the pin is worthless on an empty list
    write(plan(root, TODAY))
    assert load(root).state == state
    # Byte for byte: the whole file is the human's text plus the one block.
    text = (root / PROJECT_STATE).read_text(encoding="utf-8")
    assert text == STATE + "\n" + block_of(text)


