"""`samt init`: both input files scaffolded, never a Done line, written only on --write.

Four things are pinned here. What the goal file says (one TODO phase that no
evidence can verify, plus the project's test command when a manifest names
one). What the state file is (exactly what `samt sync --write` creates: Done
empty, derived block already current). What a write touches (the missing files
and nothing else; an existing file keeps every byte). And what the command does
without `--write`: prints, exits 1, writes nothing.
"""

import json
import sys
from datetime import date
from pathlib import Path

import pytest
from typer.testing import CliRunner

from samt.cli import EXIT_NO_REPORT, EXIT_OK, EXIT_WOULD_CHANGE, app, init_app, main
from samt.init import (
    CARGO,
    COMMANDS,
    CRITERION,
    GO,
    NPM,
    PNPM,
    PYTEST,
    SCAFFOLD_MARK,
    TODO,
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
    assert "+# FINAL_RESULT" in result.stdout
    assert f"+## Phase 1 — {TODO}" in result.stdout
    assert "+# PROJECT_STATE" in result.stdout
    assert f"+{DERIVED_BEGIN}" in result.stdout
    assert f"nothing written; pass --write to create {FINAL_RESULT} and {PROJECT_STATE}" in result.stderr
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
    assert f"samt: {FINAL_RESULT} created: 1 phase; every TODO is yours to replace" in result.stderr
    assert f"samt: {PROJECT_STATE} created: five sections empty, derived block current" in result.stderr
    assert "Done is empty on purpose" in result.stderr
    assert "Samt never writes a Done line" in result.stderr
    assert (
        f"samt: next: edit {FINAL_RESULT}, then samt setup (every answer a flag when not at a terminal), "
        "then samt watch (setup asks whether to run `pytest`)"
    ) in result.stderr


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
    assert f"samt: {FINAL_RESULT} and {PROJECT_STATE} exist; nothing to do" in result.stderr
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
    assert f"samt: {FINAL_RESULT} exists; left as it is" in result.stderr
    assert f"{FINAL_RESULT} created" not in result.stderr
    assert "samt: next: samt setup (every answer a flag when not at a terminal), then samt watch" in result.stderr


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
    assert f"samt: {PROJECT_STATE} exists; left as it is (`samt sync --write` adds the derived block)" in result.stderr
    assert "Done is empty on purpose" not in result.stderr  # not our Done to speak for


def test_both_files_existing_is_nothing_to_do_and_no_walk(tmp_path):
    root, _, _ = sample_project(tmp_path)
    before = listing(root)
    result = runner.invoke(init_app, [str(root)])
    assert result.exit_code == EXIT_OK, result.stderr
    assert result.stdout == ""
    assert f"samt: {FINAL_RESULT} and {PROJECT_STATE} exist; nothing to do" in result.stderr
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
    assert declared_options(init_app) == {"--write": True, "--draft": True}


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
    assert "CONTRADICTED" not in result.stdout and "Goal reached" not in result.stdout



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
    assert "+# FINAL_RESULT" in capsys.readouterr().out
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
    from samt.setup import OFFER
    from samt.trust import load

    root = pytest_project(tmp_path)
    result = runner.invoke(init_app, [str(root), "--write"], input="\nbalanced\ny\nn\n")
    assert result.exit_code == EXIT_OK, result.stderr
    assert OFFER.strip() in result.stdout and "Mode --" in result.stdout
    consent, _ = load(root)
    assert consent.mode == "balanced" and consent.run_tests and not consent.hooks and consent.set_up
    assert "mode        balanced" in result.stdout
    assert f"samt: next: edit {FINAL_RESULT}, then samt watch" in result.stderr
    assert "samt setup" not in result.stderr.split("samt: next:")[-1]  # setup is done; two commands in all


def test_declining_the_offer_saves_nothing_and_names_the_next_command(tty, tmp_path):
    from samt.trust import DEFAULT, load

    root = pytest_project(tmp_path)
    result = runner.invoke(init_app, [str(root), "--write"], input="n\n")
    assert result.exit_code == EXIT_OK, result.stderr
    assert "Mode --" not in result.stdout
    assert load(root)[0] == DEFAULT
    assert f"samt: next: edit {FINAL_RESULT}, then samt setup, then samt watch (setup asks whether to run `pytest`)" in result.stderr


def test_end_of_input_at_the_offer_is_a_no_never_a_hang(tty, tmp_path):
    from samt.trust import DEFAULT, load

    root = bare(tmp_path)
    result = runner.invoke(init_app, [str(root), "--write"], input="")
    assert result.exit_code == EXIT_OK, result.stderr
    assert load(root)[0] == DEFAULT
    assert "then samt setup, then samt watch" in result.stderr


def test_the_offer_is_made_only_after_a_write_and_never_off_a_terminal(tty, tmp_path):
    from samt.setup import OFFER
    from samt.trust import DEFAULT, load

    root = bare(tmp_path)
    dry = runner.invoke(init_app, [str(root)], input="y\nbalanced\ny\nn\n")
    assert dry.exit_code == EXIT_WOULD_CHANGE
    assert OFFER.strip() not in dry.stdout and load(root)[0] == DEFAULT
    both = runner.invoke(init_app, [str(pytest_project(tmp_path / "other")), "--write"], input="y\n")
    assert both.exit_code == EXIT_OK
    again = runner.invoke(init_app, [str(tmp_path / "other"), "--write"], input="y\n")
    assert "nothing to do" in again.stderr and OFFER.strip() not in again.stdout


def test_off_a_terminal_nothing_is_asked_and_the_flags_are_named(tmp_path):
    from samt.setup import OFFER
    from samt.trust import DEFAULT, load

    root = bare(tmp_path)
    result = runner.invoke(init_app, [str(root), "--write"], input="y\nbalanced\ny\nn\n")
    assert result.exit_code == EXIT_OK, result.stderr
    assert OFFER.strip() not in result.stdout and "Mode --" not in result.stdout
    assert "every answer a flag when not at a terminal" in result.stderr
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
