"""`samt init`: both input files scaffolded, never a Done line, written only on --write.

Four things are pinned here. What the goal file says (one TODO phase that no
evidence can verify, plus the project's test command when a manifest names
one). What the state file is (exactly what `samt sync --write` creates: Done
empty, derived block already current). What a write touches (the missing files
and nothing else; an existing file keeps every byte). And what the command does
without `--write`: prints, exits 1, writes nothing.
"""

import json
import re
import sys
from datetime import date
from pathlib import Path

import pytest
from typer.testing import CliRunner

from samt.cli import CLOSING_STEP, EXIT_NO_REPORT, EXIT_OK, EXIT_WOULD_CHANGE, app, init_app, main
from samt.init import (
    BUNDLE_RAKE,
    BUNDLE_RSPEC,
    CARGO,
    COMMANDS,
    COMPOSER,
    CRITERION,
    DOTNET,
    GO,
    GRADLE,
    GRADLEW,
    MVN,
    NPM,
    PHPUNIT,
    PNPM,
    PYTEST,
    RAKE,
    SCAFFOLD_MARK,
    SWIFT,
    TODO,
    VENDOR_PHPUNIT,
    YARN,
    InitError,
    Runner,
    detect_runner,
    goal_text,
    is_scaffold,
    plan,
    write,
)
from samt.loader import DERIVED_BEGIN, DERIVED_END, FINAL_RESULT, PROJECT_STATE, load
from samt.models import (
    WRAPPER,
    Claim,
    ClaimResult,
    EvidenceCheck,
    FileExistsEvidence,
    TestPassesEvidence,
    Verdict,
    placeholder,
    runner_of,
)
from samt.proposer import NOTHING_TO_PROPOSE, KEY_ENV, ProposerError, checkable, parse_proposal, propose
from samt.report import build, command_shaped
from samt.snapshot import render, take
from samt.sync import SKELETON, stale
from samt.sync import plan as plan_sync
from samt.verifier import verify
from test_cli import declared_options, plain
from test_proposer import proposal, sample_project
from test_proposer import write as put
from test_sync import block_of, listing

TODAY = date(2026, 9, 5)
LATER = date(2026, 9, 6)
UV_PYTEST = (*WRAPPER, *PYTEST)

runner = CliRunner()


def flat_stderr(text: str) -> str:
    """stderr as one line of words, a `samt:` prefix and the screens' indents
    gone: a long line is said on several (2026-10-12), and an assertion on
    its words should not care where."""
    return " ".join(" ".join(line[len("samt: "):] if line.startswith("samt: ") else line for line in text.splitlines()).split())


def next_steps(text: str) -> list[str]:
    """The numbered steps under the `Next` section, their words alone."""
    lines = text.splitlines()
    after = lines[lines.index("Next") + 1 :]
    return [re.sub(r"^  \d+\.\s+", "", line) for line in after if re.match(r"^  \d+\.\s", line)]


@pytest.fixture(autouse=True)
def _offline(monkeypatch):
    monkeypatch.delenv(KEY_ENV, raising=False)


def bare(root: Path) -> Path:
    """A half-built project with neither input file: one source file, no manifest."""
    put(root, "src/app.py", "def main():\n    pass\n")
    return root


def pytest_project(root: Path) -> Path:
    bare(root)
    put(root, "pyproject.toml", '[project]\nname = "app"\n\n[tool.pytest.ini_options]\ntestpaths = ["tests"]\n')
    put(root, "tests/test_app.py", "def test_main():\n    pass\n")
    return root


def read(root: Path, name: str) -> bytes:
    return (root / name).read_bytes()


# --- without --write: printed, not written -----------------------------------------------


def test_bare_init_prints_both_files_and_writes_nothing(tmp_path):
    root = bare(tmp_path)
    before = listing(root)
    result = runner.invoke(init_app, [str(root)])
    assert result.exit_code == EXIT_WOULD_CHANGE, result.stderr
    # The screen in place of the diff (the plan, step 3): one row
    # per file saying what it would hold; the full text behind --details.
    assert result.stdout == ""
    lines = result.stderr.splitlines()
    assert lines[0] == "samt init would create 2 files here (nothing written; pass --write)"
    assert lines[1] == f"  {FINAL_RESULT}   the goal: 1 phase with a {TODO} criterion"
    assert lines[2].startswith(f"  {PROJECT_STATE}  the state: five empty sections for you, and the part samt")
    assert lines[-1] == "  --details shows the full text of both."
    assert all(len(line) <= 80 for line in lines)
    assert listing(root) == before
    detailed = runner.invoke(init_app, [str(root), "--details"])
    assert detailed.exit_code == EXIT_WOULD_CHANGE, detailed.stderr
    assert "+# FINAL_RESULT" in detailed.stdout
    assert f"+## Phase 1 — {TODO}" in detailed.stdout
    assert "+# PROJECT_STATE" in detailed.stdout
    assert f"+{DERIVED_BEGIN}" in detailed.stdout
    assert "--details shows" not in detailed.stderr
    assert listing(root) == before


def test_planning_touches_nothing(tmp_path):
    root = bare(tmp_path)
    before = listing(root)
    planned = plan(root, TODAY)
    assert planned.changed and planned.goal is not None and planned.state is not None
    assert planned.diff.startswith("--- (no file)")
    assert listing(root) == before


# --- with --write: exactly the missing files -------------------------------------------------


def test_write_creates_exactly_the_two_files_and_they_load(tmp_path):
    root = bare(tmp_path)
    before = listing(root)
    result = runner.invoke(init_app, [str(root), "--write"])
    assert result.exit_code == EXIT_OK, result.stderr
    after = listing(root)
    assert set(after) - set(before) == {FINAL_RESULT, PROJECT_STATE}
    assert all(before[name] == after[name] for name in before)
    inputs = load(root)
    assert inputs.state.done == []
    assert inputs.state.current_phase == inputs.state.next_step == ""
    assert len(inputs.phases) == 1
    assert inputs.phases[0].title.startswith(f"Phase 1 — {TODO}")
    assert inputs.phases[0].criteria == [CRITERION]  # no manifest: no command bullet


def test_the_stderr_says_done_is_empty_on_purpose_and_what_comes_next(tmp_path):
    root = pytest_project(tmp_path)
    result = runner.invoke(init_app, [str(root), "--write"])
    assert result.exit_code == EXIT_OK, result.stderr
    # The whole screen as the user sees it (the plan, step 3):
    # what was made, then what to do next, one idea a line, the result
    # last; no `samt:` prefix on a body line, nothing wider than 80.
    assert result.stderr.splitlines() == [
        "Created",
        f"  {FINAL_RESULT}   1 phase; every TODO is yours to replace",
        f"  {PROJECT_STATE}  five sections for you, and the part samt keeps",
        "  Done is empty on purpose: only a Done line you write can be checked.",
        "Next",
        f"  1.  edit {FINAL_RESULT}",
        "  2.  samt setup   (asks whether to run `pytest`)",
        "  3.  samt check   (where the project stands; plain samt keeps it on screen)",
        "  samt setup takes every answer as a flag when no one is at the keyboard",
        "  samt init --write at a terminal offers to add samt's note to CLAUDE.md,",
        "  AGENTS.md or GEMINI.md",
    ]


def test_the_goal_file_is_lf_only_utf8(tmp_path):
    root = bare(tmp_path)
    assert runner.invoke(init_app, [str(root), "--write"]).exit_code == EXIT_OK
    raw = read(root, FINAL_RESULT)
    assert b"\r" not in raw
    assert raw.decode("utf-8").startswith(f"# FINAL_RESULT — {root.resolve().name}\n")


def test_write_then_nothing_to_do(tmp_path):
    root = bare(tmp_path)
    assert runner.invoke(init_app, [str(root), "--write"]).exit_code == EXIT_OK
    before = listing(root)
    result = runner.invoke(init_app, [str(root), "--write"])
    assert result.exit_code == EXIT_OK
    assert f"samt: {FINAL_RESULT} and {PROJECT_STATE}: nothing to do" in result.stderr.splitlines()
    assert listing(root) == before


# --- the state half is sync's -------------------------------------------------------------------


def test_the_created_state_file_is_exactly_what_sync_would_create(tmp_path):
    ours = pytest_project(tmp_path / "init")
    theirs = pytest_project(tmp_path / "sync")
    planned = plan(ours, TODAY)
    assert planned.goal is not None and planned.state is not None
    # The same tree with the goal file already on disk, handed to sync alone.
    (theirs / FINAL_RESULT).write_bytes(planned.goal)
    assert plan_sync(theirs, TODAY).after == planned.state.after
    text = planned.state.after.decode("utf-8")
    assert text.startswith("\n".join(SKELETON))
    assert "## Done\n\n## Structure notes" in text  # Done: nothing between the headings


def test_the_created_state_file_is_already_current_and_lists_the_goal_file(tmp_path):
    # `sync.plan(pending=...)`: the derived block is written before the goal
    # file lands, so it must list it or the very next `samt sync` says "behind".
    root = bare(tmp_path)
    write(plan(root, TODAY))
    assert stale(root) is False
    assert plan_sync(root, LATER).changed is False
    block = block_of(read(root, PROJECT_STATE).decode("utf-8"))
    assert f"{FINAL_RESULT}, {PROJECT_STATE}" in block
    assert block.endswith(DERIVED_END + "\n")


def test_no_done_line_anywhere_in_what_init_writes(tmp_path):
    root = pytest_project(tmp_path)
    write(plan(root, TODAY))
    state = load(root).state
    assert state.done == []
    # Not even as prose: the section is empty, and the block holds no bullet
    # a human could mistake for a claim about the goal.
    text = read(root, PROJECT_STATE).decode("utf-8")
    assert "## Done\n\n## Structure notes" in text
    block = block_of(text)
    assert "Done" not in block and "Phase" not in block


# --- existing files: never touched -------------------------------------------------------------


def test_an_existing_goal_file_keeps_every_byte_and_the_state_is_still_created(tmp_path):
    root = bare(tmp_path)
    original = b"\xef\xbb\xbf# my goal\r\n\r\n## Phase 1\r\n- something\r\n"
    (root / FINAL_RESULT).write_bytes(original)
    result = runner.invoke(init_app, [str(root), "--write"])
    assert result.exit_code == EXIT_OK, result.stderr
    assert read(root, FINAL_RESULT) == original
    assert (root / PROJECT_STATE).is_file()
    assert f"  {FINAL_RESULT}   already here; left as it is" in result.stderr.splitlines()
    assert "1 phase; every TODO" not in result.stderr
    assert next_steps(result.stderr) == ["samt setup", CLOSING_STEP]  # no edit step: the goal is yours
    assert "  samt setup takes every answer as a flag when no one is at the keyboard" in result.stderr.splitlines()


@pytest.mark.parametrize(
    "state",
    [
        b"garbage, not even the headings\n",
        b"# PROJECT_STATE\n\n## Done\n- x\n\n" + DERIVED_BEGIN.encode() + b" 2026-01-01 -->\nno end fence\n",
        b"",
    ],
    ids=["garbage", "mispaired-fences", "empty"],
)
def test_an_existing_state_file_keeps_every_byte_and_the_goal_is_still_created(tmp_path, state):
    root = bare(tmp_path)
    (root / PROJECT_STATE).write_bytes(state)
    result = runner.invoke(init_app, [str(root), "--write"])
    assert result.exit_code == EXIT_OK, result.stderr
    assert read(root, PROJECT_STATE) == state
    assert (root / FINAL_RESULT).is_file()
    assert f"{PROJECT_STATE} already here; left as it is (`samt sync --write` adds the part samt keeps)" in flat_stderr(result.stderr)
    assert "Done is empty on purpose" not in result.stderr  # not our Done to speak for


def test_both_files_existing_is_nothing_to_do_and_no_walk(tmp_path):
    root, _, _ = sample_project(tmp_path)
    before = listing(root)
    result = runner.invoke(init_app, [str(root)])
    assert result.exit_code == EXIT_OK, result.stderr
    assert result.stdout == ""
    assert f"samt: {FINAL_RESULT} and {PROJECT_STATE}: nothing to do" in result.stderr.splitlines()
    assert listing(root) == before


def test_a_file_that_appears_after_planning_is_never_overwritten(tmp_path):
    root = bare(tmp_path)
    planned = plan(root, TODAY)
    original = b"# written by hand while init was thinking\n"
    (root / FINAL_RESULT).write_bytes(original)
    with pytest.raises(InitError, match="appeared since the plan was made"):
        write(planned)
    assert read(root, FINAL_RESULT) == original
    assert not (root / PROJECT_STATE).exists()

    planned = plan(root, TODAY)  # goal exists now; only the state half is planned
    (root / PROJECT_STATE).write_bytes(original)
    with pytest.raises(InitError, match="appeared since the plan was made"):
        write(planned)
    assert read(root, PROJECT_STATE) == original


def test_help_declares_write_and_nothing_else(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(sys, "argv", ["samt", "init", "--help"])
    with pytest.raises(SystemExit) as exit_info:
        main()
    assert exit_info.value.code in (0, None)
    out = plain(capsys.readouterr().out)
    assert "samt init" in out and "--write" in out and "--draft" in out
    assert "Done" in out and "never writes a Done line" in out
    # As options, not as words: the help itself says "there is no --force".
    assert declared_options(init_app) == {"--write": True, "--draft": True, "--details": True}


# --- the one derived criterion -------------------------------------------------------------------

NPM_TESTED = json.dumps({"name": "app", "scripts": {"test": "jest"}})
NPM_STUB = json.dumps({"name": "app", "scripts": {"test": 'echo "Error: no test specified" && exit 1'}})


@pytest.mark.parametrize(
    ("files", "expected"),
    [
        ({"Cargo.toml": "[package]\nname = 'app'\n"}, CARGO),
        ({"go.mod": "module app\n"}, GO),
        ({"package.json": NPM_TESTED}, NPM),
        ({"package.json": NPM_TESTED, "pnpm-lock.yaml": ""}, PNPM),
        ({"package.json": NPM_TESTED, "yarn.lock": ""}, YARN),
        ({"package.json": NPM_STUB}, None),
        ({"package.json": json.dumps({"name": "app"})}, None),
        ({"package.json": "{not json"}, None),
        ({"pyproject.toml": "[tool.pytest.ini_options]\n"}, PYTEST),
        ({"pyproject.toml": "[project]\nname = 'app'\n"}, None),
        ({"setup.cfg": "[tool:pytest]\n"}, PYTEST),
        ({"tox.ini": "[pytest]\n"}, PYTEST),
        ({"pytest.ini": ""}, PYTEST),
        ({"conftest.py": ""}, PYTEST),
        ({"tests/test_a.py": ""}, PYTEST),
        ({"tests/unit/test_a.py": ""}, PYTEST),
        ({"test_a.py": ""}, PYTEST),
        ({"tests/helpers.py": ""}, None),
        ({"pyproject.toml": "[tool.pytest.ini_options]\n", "uv.lock": ""}, UV_PYTEST),
        ({"Cargo.toml": "", "pyproject.toml": "pytest\n"}, CARGO),  # first match wins
        ({}, None),
        # The six languages (2026-10-12): the manifest decides, not the language.
        ({"pom.xml": "<project/>\n"}, MVN),
        ({"build.gradle.kts": "plugins {}\n"}, GRADLE),
        ({"build.gradle": "apply plugin: 'java'\n"}, GRADLE),
        ({"build.gradle.kts": "", "gradlew": "#!/bin/sh\n"}, GRADLEW),
        ({"App.sln": ""}, DOTNET),
        ({"src/App.csproj": ""}, None),  # the root's own listing, not a walk
        ({"App.csproj": ""}, DOTNET),
        ({"Package.swift": "// swift-tools-version:5.9\n"}, SWIFT),
        ({"composer.json": json.dumps({"scripts": {"test": "phpunit"}})}, COMPOSER),
        ({"composer.json": json.dumps({"scripts": {"test": ["@clear", "phpunit"]}})}, COMPOSER),
        ({"composer.json": json.dumps({"name": "app/app"})}, None),
        ({"composer.json": json.dumps({"scripts": {"test": "echo no test specified"}})}, None),
        ({"phpunit.xml": "<phpunit/>\n"}, PHPUNIT),
        ({"phpunit.xml.dist": "<phpunit/>\n"}, PHPUNIT),
        ({"phpunit.xml": "", "vendor/bin/phpunit": "#!/usr/bin/env php\n"}, VENDOR_PHPUNIT),
        ({"composer.json": json.dumps({"scripts": {"test": "phpunit"}}), "phpunit.xml": ""}, COMPOSER),
        ({"Gemfile": "source 'https://rubygems.org'\n", "spec/cart_spec.rb": ""}, BUNDLE_RSPEC),
        ({"Gemfile": ""}, None),  # no spec/: nothing says RSpec
        ({"Rakefile": "", "test/cart_test.rb": ""}, RAKE),
        ({"Rakefile": "", "test/cart_test.rb": "", "Gemfile.lock": ""}, BUNDLE_RAKE),
        ({"Rakefile": ""}, None),  # no test/: nothing says minitest
        ({"Gemfile": "", "spec/a.rb": "", "Rakefile": "", "test/a.rb": ""}, BUNDLE_RSPEC),
        ({"package.json": NPM_TESTED, "pom.xml": ""}, NPM),  # the order holds
        ({"pom.xml": "", "pyproject.toml": "pytest\n"}, MVN),
    ],
)
def test_detect_runner_reads_root_manifests_only(tmp_path, files, expected):
    for path, text in files.items():
        put(tmp_path, path, text)
    found = detect_runner(tmp_path)
    assert (None if found is None else found.argv) == expected
    if found is not None:
        assert found.source  # the comment says why the line is there


def test_a_manifest_below_the_root_is_not_a_signal(tmp_path):
    put(tmp_path, "vendor/thing/Cargo.toml", "")
    put(tmp_path, "sub/package.json", NPM_TESTED)
    assert detect_runner(tmp_path) is None


def test_every_command_init_can_write_is_valid_test_passes_evidence():
    for argv in COMMANDS:
        evidence = TestPassesEvidence(type="test_passes", argv=argv)
        assert evidence.argv == argv
        assert runner_of(argv) is not None
    assert UV_PYTEST in COMMANDS
    for found in (detect_runner_for({"Cargo.toml": ""}), detect_runner_for({"pytest.ini": "", "uv.lock": ""})):
        assert found is not None and found.argv in COMMANDS


def detect_runner_for(files: dict[str, str]) -> Runner | None:
    import tempfile

    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        for path, text in files.items():
            put(root, path, text)
        return detect_runner(root)


def test_the_runner_bullet_is_command_shaped_and_grounded_and_the_todo_bullet_is_neither():
    found = Runner(PYTEST, "pyproject.toml names pytest")
    text = goal_text("app", found, TODAY)
    from samt.loader import parse_final_result

    [phase] = parse_final_result(text)
    assert phase.title == f"Phase 1 — {TODO}: name the first milestone"
    todo, command = phase.criteria
    assert todo == CRITERION and todo.startswith(TODO)
    assert command_shaped(todo) is False
    assert command_shaped(command) is True
    assert found.command in command  # layer 4: the argv appears verbatim in its criterion
    # The example paths live in the comment the loader drops, never in a bullet.
    assert "src/todo/store.py" in text and "src/todo/store.py" not in " ".join(phase.criteria)
    assert "because pyproject.toml names pytest" in text
    assert text.count("-->") == 1 and text.count("<!--") == 1


def test_the_comment_says_which_words_stay_english_in_one_line():
    # Piece 9 of the plan: a goal may be written in
    # any script, and the few words Samt reads are its grammar, like `## `.
    text = goal_text("app", None, TODAY)
    [line] = [each for each in text.splitlines() if "English" in each]
    for word in ("any language", f"`{TODO}`", "`guard:`", "five headings"):
        assert word in line
    assert text.count("-->") == 1 and text.count("<!--") == 1


def test_without_a_runner_the_goal_has_the_todo_bullet_alone():
    from samt.loader import parse_final_result

    text = goal_text("app", None, TODAY)
    [phase] = parse_final_result(text)
    assert phase.criteria == [CRITERION]
    assert "delete the line" not in text


# --- a TODO line is a placeholder: no claim admitted, never met ---------------------------------


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (CRITERION, True),
        ("TODO: name the file", True),
        ("TODO name the file", True),
        ("  TODO", True),
        ("TODOS are not placeholders", False),
        ("src/app.py defines def main, TODO tests", False),
        ("`pytest` passes", False),
    ],
)
def test_placeholder_is_a_criterion_that_starts_with_todo(text, expected):
    assert placeholder(text) is expected


def test_the_proposer_rejects_every_claim_against_the_todo_line(tmp_path):
    # Regression, from the first live run: the model attached true facts about
    # the disk ("there is a main function in src/app.py") to the TODO line, the
    # verifier confirmed them, and a stub goal read as reached.
    root = pytest_project(tmp_path)
    write(plan(root, TODAY))
    inputs = load(root)
    payload = proposal(
            {
                "statement": "src/app.py defines a main function",
                "evidence": [{"type": "contains", "path": "src/app.py", "text": "def main"}],
                "phase": 1,
                "criterion": 1,
            },
            {
                "statement": "the test suite runs",
                "evidence": [{"type": "test_passes", "argv": ["pytest"]}],
                "phase": 1,
                "criterion": 2,
            },
        )
    proposed = parse_proposal(payload, inputs, render(take(root)), run_tests=True)
    assert [claim.criterion for claim in proposed.claims] == [2]
    [dropped] = proposed.rejected
    assert dropped.index == 0
    assert "1.1" in dropped.reason and "TODO placeholder" in dropped.reason
    # With the TODO claim alone, nothing survives -- an empty proposal, and the
    # rejection says why; the report will read `[placeholder]` and exit 0.
    alone = parse_proposal({"1.1": payload["1.1"]}, inputs, render(take(root)), run_tests=True)
    assert alone.claims == []
    (only,) = alone.rejected
    assert "TODO placeholder" in only.reason


def test_a_verified_result_on_the_todo_line_still_does_not_meet_it(tmp_path):
    root = bare(tmp_path)
    write(plan(root, TODAY))
    inputs = load(root)
    claim = Claim(
        statement="src/app.py exists",
        evidence=[FileExistsEvidence(type="file_exists", path="src/app.py")],
        phase=1,
        criterion=1,
    )
    smuggled = ClaimResult(
        claim=claim,
        verdict=Verdict.VERIFIED,
        checks=[EvidenceCheck(evidence=claim.evidence[0], ok=True, detail="src/app.py exists")],
    )
    report = build([smuggled], inputs)
    [phase] = report.phases
    assert phase.criteria[0].met is False and phase.complete is False
    assert report.current_phase == 1 and report.next_criterion == (1, 1)
    assert report.verified == 1  # the verdict itself is reported as issued; only "met" is withheld


def test_a_goal_of_placeholders_alone_is_proposed_without_a_model(tmp_path):
    root = bare(tmp_path)
    write(plan(root, TODAY))
    inputs = load(root)
    assert checkable(inputs) is False

    class Untouchable:
        def __getattr__(self, name):
            raise AssertionError(f"the client was used ({name}); no model may be called")

    proposed = propose(render(take(root)), inputs, client=Untouchable())
    assert proposed.claims == [] and proposed.rejected == [] and proposed.pruned == []
    # One written criterion -- the runner bullet -- and the goal is checkable
    # again, but only once commands may run: the bullet names a command
    # result, and without the flag there is still nothing a model could add.
    other = pytest_project(tmp_path / "with_runner")
    write(plan(other, TODAY))
    assert checkable(load(other)) is False
    assert checkable(load(other), run_tests=True) is True


def test_the_first_samt_run_after_init_needs_no_key_and_points_at_the_todo(tmp_path):
    # `samt .` on the scaffold, offline: no model, exit 0, the report says what
    # is next -- writing the goal -- and the header says why no model ran.
    root = bare(tmp_path)
    assert runner.invoke(init_app, [str(root), "--write"]).exit_code == EXIT_OK
    result = runner.invoke(app, [str(root)])
    assert result.exit_code == EXIT_OK, result.stderr
    assert f"samt: warning: {NOTHING_TO_PROPOSE}" in result.stderr
    assert f"Next: 1.1 {CRITERION}" in result.stdout
    assert f"1.1 [placeholder] {CRITERION}" in result.stdout
    assert "Not proposed" not in result.stdout  # nobody was asked about a TODO line
    assert "Verified 0   Unverified 0" in result.stdout
    assert "   CONTRADICTED " not in result.stdout and "Goal reached" not in result.stdout
    # The scaffold's Done is empty, and the header says what that means.
    assert "Done lines: none in PROJECT_STATE.md -- CONTRADICTED cannot fire yet" in result.stdout



def test_the_first_run_after_init_contradicts_nothing_and_points_at_the_todo(tmp_path):
    root = pytest_project(tmp_path)
    write(plan(root, TODAY))
    inputs = load(root)
    # No model: the verifier with nothing to verify is still the verifier.
    results = verify([], inputs.state, root)
    report = build(results, inputs)
    assert (report.verified, report.unverified, report.contradicted) == (0, 0, 0)
    assert report.contradictions == []
    assert report.current_phase == 1
    assert report.next_criterion == (1, 1)
    [phase] = report.phases
    assert phase.criteria[0].text.startswith(TODO) and phase.criteria[0].met is False
    assert phase.criteria[1].text == "`pytest` passes"
    assert phase.criteria[1].verifiable is False  # command-shaped, commands did not run


# --- dispatch and boundaries ---------------------------------------------------------------------


def test_the_word_init_is_dispatched_before_typer_sees_it(monkeypatch, tmp_path, capsys):
    root = bare(tmp_path)
    monkeypatch.setattr(sys, "argv", ["samt", "init", str(root)])
    with pytest.raises(SystemExit) as exit_info:
        main()
    assert exit_info.value.code == EXIT_WOULD_CHANGE
    assert "samt init would create 2 files here" in capsys.readouterr().err
    assert not (root / FINAL_RESULT).exists()


def test_a_directory_named_init_is_still_a_root(monkeypatch, tmp_path, capsys):
    # Only the bare word dispatches; `samt ./init` is the report on that folder.
    root, _, _ = sample_project(tmp_path / "init")
    before = listing(root)
    monkeypatch.setattr(sys, "argv", ["samt", str(root)])
    with pytest.raises(SystemExit) as exit_info:
        main()
    assert exit_info.value.code == EXIT_NO_REPORT  # the report needs a key; init would not
    assert KEY_ENV in capsys.readouterr().err
    assert listing(root) == before


def test_a_root_that_is_not_a_directory_is_exit_2_with_nothing_written(tmp_path):
    result = runner.invoke(init_app, [str(tmp_path / "missing"), "--write"])
    assert result.exit_code == EXIT_NO_REPORT
    assert "samt: " in result.stderr
    assert not (tmp_path / "missing").exists()


# --- the closing offer: samt setup, right there ------------------------------------------


@pytest.fixture
def tty(monkeypatch):
    import samt.setup

    monkeypatch.setattr(samt.setup, "interactive", lambda: True)


def test_at_a_terminal_init_write_offers_setup_and_enter_runs_the_wizard(tty, tmp_path):
    from samt.setup import OFFER, OPENING
    from samt.trust import load

    root = pytest_project(tmp_path)
    result = runner.invoke(init_app, [str(root), "--write"], input="\n\nbalanced\ny\n\nn\n\n\n")
    assert result.exit_code == EXIT_OK, result.stderr
    assert OFFER.strip() in result.stdout and "How much samt does on its own" in result.stdout
    # The promise is said once: setup's opening is the offer, and the wizard
    # that follows does not open again (the plan, step 4).
    assert result.stdout.startswith(OPENING.render() + "\n" + OFFER.strip())
    assert result.stdout.count(OPENING.title) == 1
    # The tests question names the command the scaffold quotes.
    assert "A yes lets samt check the goals that say tests pass: FINAL_RESULT.md quotes `pytest`." in " ".join(result.stdout.split())
    # The same questions as samt setup: the model too, and the destination recorded.
    assert "Which model on OpenRouter" in result.stdout and load(root)[0].destination is not None
    consent, _ = load(root)
    assert consent.mode == "balanced" and consent.run_tests and not consent.hooks and consent.set_up
    assert "mode        balanced" in result.stdout
    assert next_steps(result.stderr) == [f"edit {FINAL_RESULT}", CLOSING_STEP]  # setup is done; two commands in all


def test_declining_the_offer_saves_nothing_and_names_the_next_command(tty, tmp_path):
    from samt.trust import DEFAULT, load

    root = pytest_project(tmp_path)
    result = runner.invoke(init_app, [str(root), "--write"], input="n\n\n")
    assert result.exit_code == EXIT_OK, result.stderr
    assert "How much samt does on its own" not in result.stdout
    assert load(root)[0] == DEFAULT
    assert next_steps(result.stderr) == [f"edit {FINAL_RESULT}", "samt setup   (asks whether to run `pytest`)", CLOSING_STEP]


def test_a_setup_on_record_makes_the_next_line_samt_even_when_the_offer_is_declined(tty, tmp_path, monkeypatch):
    # Declining the offer in a later init said "samt setup, then samt watch"
    # though a setup was recorded (trial, 2026-10-12).
    import samt.setup

    from samt.trust import Consent, save

    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    root = pytest_project(tmp_path)
    first = runner.invoke(init_app, [str(root), "--write"], input="n\n\n\n")
    assert first.exit_code == EXIT_OK, first.stderr
    assert next_steps(first.stderr)[1:] == ["samt setup   (asks whether to run `pytest`)", CLOSING_STEP]
    save(root, Consent(mode="balanced", run_tests=True, set_at="2026-10-12T09:00:00Z"))
    (root / PROJECT_STATE).unlink()  # something to create, so the closing line is printed
    result = runner.invoke(init_app, [str(root), "--write"], input="n\n\n\n")
    assert result.exit_code == EXIT_OK, result.stderr
    assert next_steps(result.stderr) == [CLOSING_STEP]
    # Off a terminal the same: a setup on record is never asked for again.
    monkeypatch.setattr(samt.setup, "interactive", lambda: False)
    (root / PROJECT_STATE).unlink()
    piped = runner.invoke(init_app, [str(root), "--write"])
    assert piped.exit_code == EXIT_OK, piped.stderr
    assert next_steps(piped.stderr) == [CLOSING_STEP]


def test_end_of_input_at_the_offer_is_a_no_never_a_hang(tty, tmp_path):
    from samt.trust import DEFAULT, load

    root = bare(tmp_path)
    result = runner.invoke(init_app, [str(root), "--write"], input="")
    assert result.exit_code == EXIT_OK, result.stderr
    assert load(root)[0] == DEFAULT
    assert next_steps(result.stderr)[1:] == ["samt setup", CLOSING_STEP]


def test_the_offer_is_made_only_after_a_write_and_never_off_a_terminal(tty, tmp_path):
    from samt.setup import OFFER
    from samt.trust import DEFAULT, load

    root = bare(tmp_path)
    dry = runner.invoke(init_app, [str(root)], input="y\nbalanced\ny\nn\n")
    assert dry.exit_code == EXIT_WOULD_CHANGE
    assert OFFER.strip() not in dry.stdout and load(root)[0] == DEFAULT
    both = runner.invoke(init_app, [str(pytest_project(tmp_path / "other")), "--write"], input="\ny\n")
    assert both.exit_code == EXIT_OK
    again = runner.invoke(init_app, [str(tmp_path / "other"), "--write"], input="n\n")
    assert "nothing to do" in again.stderr and OFFER.strip() not in again.stdout


def test_off_a_terminal_nothing_is_asked_and_the_flags_are_named(tmp_path):
    from samt.setup import OFFER
    from samt.trust import DEFAULT, load

    root = bare(tmp_path)
    result = runner.invoke(init_app, [str(root), "--write"], input="y\nbalanced\ny\nn\n")
    assert result.exit_code == EXIT_OK, result.stderr
    assert OFFER.strip() not in result.stdout and "How much samt does on its own" not in result.stdout
    assert "  samt setup takes every answer as a flag when no one is at the keyboard" in result.stderr.splitlines()
    assert load(root)[0] == DEFAULT


def test_importing_init_pulls_in_no_llm_sdk_and_not_the_proposer():
    for module in list(sys.modules):
        if module in ("openai", "samt.init", "samt.proposer") or module.startswith("openai."):
            del sys.modules[module]
    import samt.init  # noqa: F401

    assert "openai" not in sys.modules
    assert "samt.proposer" not in sys.modules


# --- is the goal file still the scaffold? ----------------------------------------


def test_the_scaffold_is_a_scaffold_with_and_without_the_runner_line(tmp_path: Path):
    assert is_scaffold(goal_text("x", None, TODAY))
    for argv in COMMANDS:
        assert is_scaffold(goal_text("x", Runner(argv=argv, source="a manifest"), TODAY))


def test_an_edited_title_is_still_a_scaffold_but_one_human_criterion_is_not(tmp_path: Path):
    text = goal_text("x", None, TODAY)
    assert is_scaffold(text.replace("TODO: name the first milestone", "Storage"))
    assert not is_scaffold(text.replace(CRITERION, "`src/store.py` defines `class Store`"))
    assert not is_scaffold(text + "\n## Phase 2 — More\n- `pytest tests/` passes offline\n")


def test_a_goal_without_the_mark_or_that_does_not_parse_is_not_a_scaffold():
    assert not is_scaffold("# goal\n\n## Phase 1 — TODO\n- TODO write it\n")
    assert not is_scaffold(SCAFFOLD_MARK + "2026-09-05. -->\n# goal\n\n## Phase 1 — empty\n")
    assert not is_scaffold("")


# --- the note for the coding agent: offered at a terminal with --write ------------------------


def agent_file(root: Path, name: str = "CLAUDE.md", text: str = "# My rules\n\n- be brief\n") -> Path:
    path = root / name
    path.write_bytes(text.encode("utf-8"))
    return path


def test_at_a_terminal_init_write_offers_the_note_for_each_agent_file_that_exists(tty, tmp_path):
    from samt.notes import BEGIN, END, NAMES, block, inspect, offer_line

    root = bare(tmp_path)
    agent_file(root, "CLAUDE.md")
    before = read(root, "CLAUDE.md")
    result = runner.invoke(init_app, [str(root), "--write"], input="n\n\n")  # no to setup; Enter: yes to the note
    assert result.exit_code == EXIT_OK, result.stderr
    assert offer_line(inspect(root, "CLAUDE.md")).strip() in result.stdout
    assert "Claude Code" in result.stdout
    after = read(root, "CLAUDE.md")
    assert after.startswith(before)
    assert after == before + b"\n" + ("\n".join(block()) + "\n").encode()
    assert after.count(BEGIN.encode()) == 1 and after.count(END.encode()) == 1
    # The outcome is a row of the Created section (the plan, step 3).
    assert "Created" in result.stderr.splitlines()
    assert "CLAUDE.md the note for your coding agent added at the end" in flat_stderr(result.stderr)
    assert not any((root / name).exists() for name in NAMES if name != "CLAUDE.md")


def test_each_existing_file_is_its_own_question_and_a_no_leaves_that_file_alone(tty, tmp_path):
    from samt.notes import inspect

    root = bare(tmp_path)
    agent_file(root, "CLAUDE.md")
    gemini = agent_file(root, "GEMINI.md", "# gemini\n")
    before = gemini.read_bytes()
    result = runner.invoke(init_app, [str(root), "--write"], input="n\ny\nn\n")
    assert result.exit_code == EXIT_OK, result.stderr
    assert result.stdout.count("has no note for your coding agent (") == 2
    assert "GEMINI.md has no note for your coding agent (Gemini CLI)." in result.stdout
    assert inspect(root, "CLAUDE.md").status == "current"
    assert inspect(root, "GEMINI.md").status == "none" and gemini.read_bytes() == before
    assert not (root / "AGENTS.md").exists()


def test_the_first_match_trap_is_offered_on_agents_md_with_the_reason(tty, tmp_path):
    # AGENTS.md without the note beside a CLAUDE.md that holds it: OpenCode
    # and the others that read AGENTS.md first never see the note.
    from samt.notes import TRAP, block, inspect

    root = bare(tmp_path)
    agent_file(root, "CLAUDE.md", "\n".join(block()) + "\n")
    agent_file(root, "AGENTS.md", "# rules\n")
    result = runner.invoke(init_app, [str(root), "--write"], input="n\n\n")  # no to setup; Enter: yes to AGENTS.md
    assert result.exit_code == EXIT_OK, result.stderr
    assert "AGENTS.md has no note for your coding agent (" in result.stdout
    assert "Agents that read AGENTS.md first (OpenCode and others) never see the note in CLAUDE.md." in " ".join(result.stdout.split())
    assert inspect(root, "AGENTS.md").status == "current"
    assert TRAP not in result.stderr


def test_off_a_terminal_the_first_match_trap_is_one_line_naming_the_file(tmp_path):
    from samt.notes import block

    root = bare(tmp_path)
    agent_file(root, "CLAUDE.md", "\n".join(block()) + "\n")
    before = agent_file(root, "AGENTS.md", "# rules\n").read_bytes()
    result = runner.invoke(init_app, [str(root), "--write"])
    assert result.exit_code == EXIT_OK, result.stderr
    assert (
        "AGENTS.md has no note for your coding agent, and agents that read AGENTS.md first "
        "(OpenCode and others) never see the note in CLAUDE.md; samt init --write at a terminal offers to add it there"
    ) in flat_stderr(result.stderr)
    assert all(len(line) <= 80 for line in result.stderr.splitlines())
    assert read(root, "AGENTS.md") == before


def test_another_agent_prints_the_note_to_paste_and_writes_no_file(tty, tmp_path):
    # Cline, Windsurf, Kiro and others keep their own rules file: Samt prints
    # the note and says where it goes, and writes nothing it does not know.
    from samt.notes import BEGIN, NAMES, NOTE

    root = bare(tmp_path)
    before = listing(root)
    result = runner.invoke(init_app, [str(root), "--write"], input="n\n4\n")
    assert result.exit_code == EXIT_OK, result.stderr
    assert "The note, to paste into your agent's own rules file" in result.stdout
    assert "\n".join(NOTE) in result.stdout and BEGIN not in result.stdout
    assert "Create " not in result.stdout  # nothing to confirm: no file was chosen
    assert set(listing(root)) - set(before) == {FINAL_RESULT, PROJECT_STATE}
    assert not any((root / name).exists() for name in NAMES)


def test_another_agent_beside_a_file_prints_the_note_and_still_creates_the_file(tty, tmp_path):
    from samt.notes import NOTE, inspect

    root = bare(tmp_path)
    result = runner.invoke(init_app, [str(root), "--write"], input="n\n1 4\n")
    assert result.exit_code == EXIT_OK, result.stderr
    assert "\n".join(NOTE) in result.stdout
    assert "Create " not in result.stdout  # the number typed is the yes (decided 2026-10-21)
    assert inspect(root, "CLAUDE.md").status == "current"
    assert not (root / "AGENTS.md").exists() and not (root / "GEMINI.md").exists()


def test_with_no_agent_file_init_asks_which_agent_and_enter_is_none(tty, tmp_path):
    from samt.notes import CHOOSE, NAMES, choices_lines

    root = bare(tmp_path)
    result = runner.invoke(init_app, [str(root), "--write"], input="n\n\n")
    assert result.exit_code == EXIT_OK, result.stderr
    for line in choices_lines():
        assert line in result.stdout
    assert "Claude Code" in result.stdout and "  CLAUDE.md" in result.stdout
    assert "Gemini CLI" in result.stdout and "  GEMINI.md" in result.stdout
    assert CHOOSE.strip() in result.stdout
    assert "Create " not in result.stdout  # nothing chosen, nothing to confirm
    assert not any((root / name).exists() for name in NAMES)


def test_a_claude_code_user_gets_claude_md_on_the_number_typed(tty, tmp_path):
    # The trial of 2026-10-08: offered AGENTS.md alone, a Claude Code user said
    # yes and CLAUDE.md was never written, so the agent never read the note.
    # The number typed is the yes (decided 2026-10-21, the plan
    # question 5): the `Create ...? [y/N]` question that followed is gone.
    from samt.notes import block, inspect

    root = bare(tmp_path)
    before = listing(root)
    result = runner.invoke(init_app, [str(root), "--write"], input="n\n1\n")
    assert result.exit_code == EXIT_OK, result.stderr
    assert "Create " not in result.stdout
    assert "A number creates that file with the note in it." in result.stdout
    assert set(listing(root)) - set(before) == {FINAL_RESULT, PROJECT_STATE, "CLAUDE.md"}
    assert read(root, "CLAUDE.md") == ("\n".join(block()) + "\n").encode()
    assert inspect(root, "CLAUDE.md").status == "current"
    lines = result.stderr.splitlines()
    assert lines[lines.index("Created") + 1 :][:3] == [
        f"  {FINAL_RESULT}   1 phase; every TODO is yours to replace",
        f"  {PROJECT_STATE}  five sections for you, and the part samt keeps",
        "  CLAUDE.md         created with the note for your coding agent",
    ]


def test_several_agents_are_several_files_on_one_answer(tty, tmp_path):
    from samt.notes import inspect

    root = bare(tmp_path)
    result = runner.invoke(init_app, [str(root), "--write"], input="n\n3 1\n")
    assert result.exit_code == EXIT_OK, result.stderr
    assert inspect(root, "CLAUDE.md").status == "current" and inspect(root, "GEMINI.md").status == "current"
    assert not (root / "AGENTS.md").exists()
    flat = flat_stderr(result.stderr)
    # NAMES order, whatever was typed.
    assert flat.index("CLAUDE.md created with the note") < flat.index("GEMINI.md created with the note")


def test_none_typed_at_the_choice_creates_nothing(tty, tmp_path):
    from samt.notes import NAMES

    root = bare(tmp_path)
    result = runner.invoke(init_app, [str(root), "--write"], input="n\nnone\n")
    assert result.exit_code == EXIT_OK, result.stderr
    assert "Create " not in result.stdout
    assert not any((root / name).exists() for name in NAMES)
    assert "Created" in result.stderr.splitlines() and "CLAUDE.md" not in result.stderr


def test_a_wrong_answer_at_the_choice_is_said_and_asked_again(tty, tmp_path):
    root = bare(tmp_path)
    result = runner.invoke(init_app, [str(root), "--write"], input="n\nclaude\n7\n1\n")
    assert result.exit_code == EXIT_OK, result.stderr
    assert result.stdout.count("numbers 1 to 4, or `none` for no file") == 2
    assert (root / "CLAUDE.md").exists()


def test_off_a_terminal_nothing_is_asked_and_no_agent_file_is_touched(tmp_path):
    from samt.notes import NAMES

    root = bare(tmp_path)
    agent_file(root, "CLAUDE.md")
    before = read(root, "CLAUDE.md")
    result = runner.invoke(init_app, [str(root), "--write"], input="y\ny\n")
    assert result.exit_code == EXIT_OK, result.stderr
    assert "note for your coding agent to" not in result.stdout
    assert read(root, "CLAUDE.md") == before
    assert "CLAUDE.md has no note for your coding agent; samt init --write at a terminal offers one" in flat_stderr(result.stderr)
    assert not any((root / name).exists() for name in NAMES if name != "CLAUDE.md")


def test_off_a_terminal_with_no_agent_file_one_line_says_what_init_would_offer(tmp_path):
    root = bare(tmp_path)
    result = runner.invoke(init_app, [str(root), "--write"], input="y\n")
    assert result.exit_code == EXIT_OK, result.stderr
    # One line under Next (the plan, step 3).
    lines = result.stderr.splitlines()
    assert lines.index("Next") < lines.index("  samt init --write at a terminal offers to add samt's note to CLAUDE.md,")
    assert "samt init --write at a terminal offers to add samt's note to CLAUDE.md, AGENTS.md or GEMINI.md" in flat_stderr(result.stderr)
    assert all(len(line) <= 80 for line in result.stderr.splitlines())
    assert not (root / "AGENTS.md").exists()


def test_without_write_nothing_is_asked_even_at_a_terminal(tty, tmp_path):
    root = bare(tmp_path)
    agent_file(root, "CLAUDE.md")
    before = listing(root)
    result = runner.invoke(init_app, [str(root)], input="y\ny\n")
    assert result.exit_code == EXIT_WOULD_CHANGE
    assert "note for your coding agent to" not in result.stdout
    assert listing(root) == before
    assert "CLAUDE.md has no note for your coding agent; samt init --write at a terminal offers one" in flat_stderr(result.stderr)


OLDER = ("## Samt", "", "An earlier wording.")


def older_file(root: Path, name: str = "CLAUDE.md") -> bytes:
    from samt.notes import BEGIN, END, digest

    text = "\n".join(["# rules", "", f"{BEGIN}{digest(OLDER)} -->", *OLDER, END, "", "## After", "- kept"]) + "\n"
    agent_file(root, name, text)
    return text.encode()


def test_running_init_again_updates_only_an_older_block_and_asks_nothing_about_it(tty, tmp_path):
    from samt.notes import block, inspect

    root = bare(tmp_path)
    older_file(root)
    assert runner.invoke(init_app, [str(root), "--write"], input="n\n").exit_code == EXIT_OK
    assert inspect(root, "CLAUDE.md").status == "current"
    # Put the older wording back: the second run finds Samt's own block out of date.
    older_file(root)
    result = runner.invoke(init_app, [str(root), "--write"], input="")
    assert result.exit_code == EXIT_OK, result.stderr
    assert "note for your coding agent to" not in result.stdout  # no question: the block is Samt's
    assert "CLAUDE.md Samt's note updated (the block only; your text is untouched)" in flat_stderr(result.stderr)
    assert read(root, "CLAUDE.md") == ("\n".join(["# rules", "", *block(), "", "## After", "- kept"]) + "\n").encode()


def test_an_older_block_off_a_terminal_is_said_and_left(tmp_path):
    root = bare(tmp_path)
    before = older_file(root)
    result = runner.invoke(init_app, [str(root), "--write"], input="")
    assert result.exit_code == EXIT_OK, result.stderr
    assert "CLAUDE.md holds an older Samt note; samt init --write at a terminal updates it" in flat_stderr(result.stderr)
    assert read(root, "CLAUDE.md") == before


def test_a_current_block_is_nothing_to_do_and_asks_nothing(tty, tmp_path):
    root = bare(tmp_path)
    agent_file(root, "CLAUDE.md")
    assert runner.invoke(init_app, [str(root), "--write"], input="n\n\n").exit_code == EXIT_OK
    before = listing(root)
    result = runner.invoke(init_app, [str(root), "--write"], input="y\ny\n")
    assert result.exit_code == EXIT_OK, result.stderr
    assert f"samt: {FINAL_RESULT} and {PROJECT_STATE}: nothing to do" in result.stderr.splitlines()
    assert "note for your coding agent" not in result.stdout
    assert "CLAUDE.md" not in result.stderr
    assert listing(root) == before


def test_a_block_the_user_edited_is_reported_and_never_overwritten(tty, tmp_path):
    from samt.notes import block

    root = bare(tmp_path)
    lines = block()
    lines[3] += " -- and keep the changelog current"
    text = "# rules\n\n" + "\n".join(lines) + "\n"
    agent_file(root, "CLAUDE.md", text)
    result = runner.invoke(init_app, [str(root), "--write"], input="n\n")  # setup's offer alone
    assert result.exit_code == EXIT_OK, result.stderr
    assert "note for your coding agent to" not in result.stdout
    assert "  CLAUDE.md: the note was edited by hand; left as yours" in result.stderr.splitlines()
    assert read(root, "CLAUDE.md") == text.encode()


def test_a_marker_without_its_partner_is_reported_and_left(tty, tmp_path):
    from samt.notes import BEGIN

    root = bare(tmp_path)
    text = f"# rules\n\n{BEGIN}abc -->\nhalf a block\n"
    agent_file(root, "AGENTS.md", text)
    result = runner.invoke(init_app, [str(root), "--write"], input="n\n")  # setup's offer alone
    assert result.exit_code == EXIT_OK, result.stderr
    assert "  AGENTS.md: a samt:agent marker without its partner; left as it is" in result.stderr.splitlines()
    assert read(root, "AGENTS.md") == text.encode()


def test_setup_is_offered_first_then_the_draft_then_the_note_and_none_moves_the_exit_code(tty, tmp_path, monkeypatch):
    # Setup first (2026-10-11), so a first-timer has a key when the draft is
    # offered; the note for the coding agent last, as before.
    from samt.draft import OFFER_TITLE
    from samt.notes import inspect, offer_line
    from samt.setup import OFFER

    root = pytest_project(tmp_path)
    agent_file(root, "CLAUDE.md")
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-test")
    result = runner.invoke(init_app, [str(root), "--write"], input="n\nn\nn\n")
    assert result.exit_code == EXIT_OK, result.stderr
    setup_at = result.stdout.index(OFFER.strip())
    draft_at = result.stdout.index(OFFER_TITLE)
    note_at = result.stdout.index(offer_line(inspect(root, "CLAUDE.md")).strip())
    assert setup_at < draft_at < note_at
    assert next_steps(result.stderr) == [f"edit {FINAL_RESULT}", "samt setup   (asks whether to run `pytest`)", CLOSING_STEP]


def test_a_key_stored_at_inits_setup_is_the_one_the_draft_is_offered_with(tty, tmp_path, monkeypatch):
    import samt.setup

    from samt import keystore
    from samt.cli import NO_KEY_NO_DRAFT
    from samt.draft import OFFER_TITLE

    root = pytest_project(tmp_path)
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.setattr(samt.setup, "read_secret", lambda prompt: "sk-or-typed-at-init")
    # Setup: Enter; the model kept; mode balanced; no tests; no hooks; no to the probe.
    # Then the draft is offered (Enter is no), then the agent's choice (none).
    result = runner.invoke(init_app, [str(root), "--write"], input="\n\nbalanced\nn\nn\n\n\n\n")
    assert result.exit_code == EXIT_OK, result.stderr
    assert keystore.read("OPENROUTER_API_KEY").value == "sk-or-typed-at-init"
    assert OFFER_TITLE in result.stdout and NO_KEY_NO_DRAFT not in result.stderr
    assert "sk-or-typed-at-init" not in result.output
    # Declined, with no key anywhere: one line names setup as the way to store one.
    other = pytest_project(tmp_path / "other")
    keystore.forget(("OPENROUTER_API_KEY",))
    result = runner.invoke(init_app, [str(other), "--write"], input="n\n")
    assert f"  {NO_KEY_NO_DRAFT}" in result.stderr.splitlines()  # under Next, a body line
    assert result.stderr.splitlines().index("Next") < result.stderr.splitlines().index(f"  {NO_KEY_NO_DRAFT}")


def test_end_of_input_at_the_note_question_is_a_no_never_a_hang(tty, tmp_path):
    root = bare(tmp_path)
    agent_file(root, "CLAUDE.md")
    before = read(root, "CLAUDE.md")
    result = runner.invoke(init_app, [str(root), "--write"], input="")
    assert result.exit_code == EXIT_OK, result.stderr
    assert read(root, "CLAUDE.md") == before


def test_the_help_names_the_three_files_and_declares_no_new_flag(capsys, monkeypatch):
    monkeypatch.setattr(sys, "argv", ["samt", "init", "--help"])
    with pytest.raises(SystemExit):
        main()
    out = plain(capsys.readouterr().out)
    assert "CLAUDE.md" in out and "AGENTS.md" in out and "GEMINI.md" in out
    assert declared_options(init_app) == {"--write": True, "--draft": True, "--details": True}


# --- an entry samt cannot confirm: said where setup will not run, never where it will -----------
# A trial on 2026-10-08 met the fingerprint warning twice on a folder seconds
# old -- once from the draft offer's consent read, once before the wizard that
# was about to replace the entry. The write path itself was verified sound;
# the entry was left at that path by an earlier run.


def stale_entry(root: Path) -> None:
    """An entry for `root` written by hand, as an older samt or an edit leaves one."""
    from samt.trust import key, path

    path().parent.mkdir(parents=True, exist_ok=True)
    path().write_text(
        json.dumps({"trust_version": 1, "projects": {key(root): {"mode": "balanced", "run_tests": True}}}),
        encoding="utf-8",
    )


def test_at_a_terminal_init_write_does_not_warn_about_the_entry_setup_replaces(tty, tmp_path):
    from samt.trust import load

    root = bare(tmp_path)
    stale_entry(root)
    result = runner.invoke(init_app, [str(root), "--write"], input="\n\nbalanced\ny\n\nn\n\n\n")
    assert result.exit_code == EXIT_OK, result.stderr
    assert "warning" not in result.stderr and "cannot confirm" not in result.stderr
    consent, note = load(root)
    assert note is None and consent.mode == "balanced"  # replaced, sealed


def test_declining_setup_says_the_entry_once_in_a_new_users_words(tty, tmp_path):
    root = bare(tmp_path)
    stale_entry(root)
    result = runner.invoke(init_app, [str(root), "--write"], input="n\n\n")
    assert result.exit_code == EXIT_OK, result.stderr
    assert result.stderr.count("cannot confirm it wrote") == 1
    assert "holds earlier answers for" in result.stderr
    assert "an older samt wrote them, or the file was edited by hand" in result.stderr
    assert "Manual until samt setup at a terminal records fresh ones" in result.stderr
    assert "fingerprint" not in result.stderr  # not a word a new user has met


def test_off_a_terminal_init_write_says_the_entry_once_before_the_next_line(tmp_path):
    root = bare(tmp_path)
    stale_entry(root)
    result = runner.invoke(init_app, [str(root), "--write"])
    assert result.exit_code == EXIT_OK, result.stderr
    assert result.stderr.count("cannot confirm it wrote") == 1
    lines = result.stderr.splitlines()
    assert next(at for at, line in enumerate(lines) if "cannot confirm it wrote" in line) < lines.index("Next")


# --- after L1 of the security review of 2026-11-25: init and the note write
# only the project's own files, never through a link (decided 2026-11-26)


def _outside(tmp_path: Path, text: str = "# my own notes, elsewhere\n") -> Path:
    elsewhere = tmp_path / "home" / "rules.md"
    elsewhere.parent.mkdir(exist_ok=True)
    elsewhere.write_bytes(text.encode("utf-8"))
    return elsewhere


def test_the_note_is_never_written_into_a_file_with_another_name_outside(tty, tmp_path):
    # A hard link needs no privilege on Windows either: the same file under
    # the project's CLAUDE.md and the user's ~/rules.md.
    import os

    from samt.notes import NotesError, install

    root = bare(tmp_path / "cloned")
    elsewhere = _outside(tmp_path)
    os.link(elsewhere, root / "CLAUDE.md")
    with pytest.raises(NotesError, match=r"has another name on this disk \(a hard link\); Samt writes only the project's own files"):
        install(root, "CLAUDE.md")
    assert elsewhere.read_bytes() == b"# my own notes, elsewhere\n"
    # Through samt init --write at a terminal: offered, answered yes, refused in words.
    result = runner.invoke(init_app, [str(root), "--write"], input="n\n\n")
    assert result.exit_code == EXIT_OK, result.stderr
    assert "a hard link" in flat_stderr(result.stderr)
    assert elsewhere.read_bytes() == b"# my own notes, elsewhere\n"


def test_the_note_is_never_written_through_a_link(tmp_path):
    from test_loader import _file_link

    from samt.notes import NotesError, install

    root = bare(tmp_path / "cloned")
    elsewhere = _outside(tmp_path)
    _file_link(root / "CLAUDE.md", elsewhere)
    _file_link(root / "AGENTS.md", tmp_path / "home" / "agents.md")  # dangling: exists() calls it absent
    for name in ("CLAUDE.md", "AGENTS.md"):
        with pytest.raises(NotesError, match="is a link; Samt writes only the project's own files, never through a link"):
            install(root, name)
    assert elsewhere.read_bytes() == b"# my own notes, elsewhere\n"
    assert not (tmp_path / "home" / "agents.md").exists()
    # A link to a file inside the project is refused too: a write is never redirected.
    (root / "docs").mkdir()
    (root / "docs" / "gemini.md").write_bytes(b"# gemini\n")
    _file_link(root / "GEMINI.md", root / "docs" / "gemini.md")
    with pytest.raises(NotesError, match="is a link"):
        install(root, "GEMINI.md")
    assert (root / "docs" / "gemini.md").read_bytes() == b"# gemini\n"


def test_init_never_creates_its_files_through_a_dangling_link(tmp_path):
    # `exists()` is False for a link whose target is missing, and a write
    # through it creates the target: wherever the cloned repository chose.
    from test_loader import _file_link

    root = bare(tmp_path / "cloned")
    (tmp_path / "home").mkdir()
    _file_link(root / FINAL_RESULT, tmp_path / "home" / "goal.md")
    _file_link(root / PROJECT_STATE, tmp_path / "home" / "state.md")
    result = runner.invoke(init_app, [str(root), "--write"])
    assert result.exit_code == EXIT_OK, result.stderr
    assert list((tmp_path / "home").iterdir()) == []
    assert "FINAL_RESULT.md and PROJECT_STATE.md are links; samt init writes only the project's own files, never through a link" in flat_stderr(result.stderr)
    assert "both exist" not in result.stderr


def test_init_s_rule_on_every_system_whether_or_not_links_can_be_made(tmp_path, monkeypatch):
    # Windows here lacks the privilege to make a symlink; the rule is the same.
    from samt.init import InitError, plan, write

    root = bare(tmp_path / "cloned")
    linked = root / FINAL_RESULT
    made = plan(root)
    assert made.goal is not None and made.state is not None
    monkeypatch.setattr(Path, "is_symlink", lambda self: self == linked)
    # Planned now: left alone, in words. Planned before the link appeared: refused, nothing written.
    assert (FINAL_RESULT, "a link here; left as it is (Samt writes only the project's own files)") in plan(root).skips
    with pytest.raises(InitError, match="is a link; Samt writes only the project's own files, never through a link; nothing was written"):
        write(made)
    assert not (root / FINAL_RESULT).exists() and not (root / PROJECT_STATE).exists()


def test_the_draft_never_starts_on_or_replaces_a_goal_file_that_is_a_link(tty, tmp_path, monkeypatch):
    # Found by the WSL run of 2026-11-26: init read the linked goal file to
    # see whether it was the scaffold, and a dangling one stopped it with a
    # traceback; a scaffold behind the link was offered to the draft, whose
    # `os.replace` would have put a file where the user's link was.
    from samt.draft import DraftError
    from samt.draft import write as draft_write
    from samt.init import goal_text

    root = bare(tmp_path / "cloned")
    scaffold = goal_text("cloned", None, date(2026, 11, 26)).encode("utf-8")
    (root / FINAL_RESULT).write_bytes(scaffold)
    linked = root / FINAL_RESULT
    monkeypatch.setattr(Path, "is_symlink", lambda self: self == linked)
    result = runner.invoke(init_app, [str(root), "--write", "--draft"])
    assert result.exit_code == EXIT_NO_REPORT, result.stderr
    assert "is a link; Samt writes only the project's own files, never through a link; no draft" in flat_stderr(result.stderr)
    with pytest.raises(DraftError, match="is a link; .*; nothing written"):
        draft_write(root, "# FINAL_RESULT\n", scaffold)
    assert (root / FINAL_RESULT).read_bytes() == scaffold


# The questions as asked on a folder already set up: a folder not set up
# opens on the guide at a terminal (tests/test_guide.py).
pytestmark = pytest.mark.usefixtures("asked_as_before")
