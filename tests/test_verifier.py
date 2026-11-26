"""The verifier's contract, tested against real files on a real disk.

Every test builds a throwaway project under `tmp_path` and points the verifier at
it. Nothing here touches the network or an LLM, and the last test asserts that the
module could not reach one even if it wanted to.

The CONTRADICTED tests are the important ones: they pin both directions of the
join — a done line that names the failing path *does* contradict, and one that
merely looks similar does *not*.
"""

import re
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from pydantic import ValidationError

from samt.models import Claim, ClaimResult, EvidenceCheck, Probed, ProjectState, TestPassesEvidence, Verdict
from samt.verifier import (
    FAILED_NAMED,
    LAPSED,
    CommandRunner,
    discount,
    failed_tests,
    lapse,
    run_command,
    settle,
    verify,
    verify_claim,
)


def make_state(done: list[str]) -> ProjectState:
    """A ProjectState whose only interesting field is `done`."""
    return ProjectState(
        current_phase="Phase 2",
        done=done,
        structure_notes="",
        next_step="",
        protected_rules="",
    )


EMPTY = make_state([])


def file_exists(path: str) -> Claim:
    return Claim(
        statement=f"{path} exists",
        evidence=[{"type": "file_exists", "path": path}],
        phase=1,
        criterion=1,
    )


def contains(path: str, text: str) -> Claim:
    return Claim(
        statement=f"{path} contains {text}",
        evidence=[{"type": "contains", "path": path, "text": text}],
        phase=1,
        criterion=1,
    )


@pytest.fixture
def project(tmp_path: Path) -> Path:
    """A small project: src/samt/verifier.py with a `def verify` in it."""
    (tmp_path / "src" / "samt").mkdir(parents=True)
    (tmp_path / "src" / "samt" / "verifier.py").write_text(
        "def verify(claims, state, root):\n    return []\n", encoding="utf-8"
    )
    return tmp_path


# --- file_exists --------------------------------------------------------------


def test_file_exists_verified_when_the_file_is_there(project: Path):
    result = verify_claim(file_exists("src/samt/verifier.py"), EMPTY, project)
    assert result.verdict is Verdict.VERIFIED


def test_file_exists_unverified_when_the_file_is_missing(project: Path):
    result = verify_claim(file_exists("src/samt/report.py"), EMPTY, project)
    assert result.verdict is Verdict.UNVERIFIED
    assert "does not exist" in result.checks[0].detail


def test_file_exists_accepts_a_directory(project: Path):
    # The evidence table says "path exists on disk" — a directory is a path.
    assert verify_claim(file_exists("src/samt"), EMPTY, project).verdict is Verdict.VERIFIED


# --- contains -----------------------------------------------------------------


def test_contains_verified_when_the_text_is_present(project: Path):
    result = verify_claim(contains("src/samt/verifier.py", "def verify"), EMPTY, project)
    assert result.verdict is Verdict.VERIFIED


def test_contains_unverified_when_the_text_is_absent(project: Path):
    result = verify_claim(contains("src/samt/verifier.py", "def report"), EMPTY, project)
    assert result.verdict is Verdict.UNVERIFIED
    assert "does not contain" in result.checks[0].detail


def test_contains_is_case_sensitive(project: Path):
    result = verify_claim(contains("src/samt/verifier.py", "DEF VERIFY"), EMPTY, project)
    assert result.verdict is Verdict.UNVERIFIED


def test_contains_on_a_missing_file_fails_rather_than_raising(project: Path):
    # A symbol quoted from the criterion is checked on a file that may be
    # gone: the detail says so -- a missing file is a plain failure, and a
    # Done line naming it is still contradicted.
    result = verify_claim(contains("src/samt/report.py", "def report"), EMPTY, project)
    assert result.verdict is Verdict.UNVERIFIED and not result.checks[0].inconclusive
    assert result.checks[0].detail == "src/samt/report.py does not exist"
    state = make_state(["src/samt/report.py -- report() written"])
    assert verify_claim(contains("src/samt/report.py", "def report"), state, project).verdict is Verdict.CONTRADICTED


# Unreadable is "could not look", not "not there": a directory or bytes that
# are not UTF-8 give the verifier nothing to search, so the check is
# inconclusive -- UNVERIFIED, never CONTRADICTED, whatever a Done line says --
# and the detail says why.


def test_contains_on_a_directory_is_inconclusive_and_never_accuses(project: Path):
    state = make_state(["src/samt -- the package"])
    result = verify_claim(contains("src/samt", "def verify"), state, project)
    assert result.verdict is Verdict.UNVERIFIED and result.contradicted_item is None
    [check] = result.checks
    assert check.inconclusive and not check.ok
    assert check.detail == "src/samt is a directory, not a text file; could not look for 'def verify'"


def test_contains_on_a_file_that_is_not_utf8_is_inconclusive_and_never_accuses(project: Path):
    # A source file saved in cp1252 defines the symbol for anyone who can read
    # it; Samt cannot, and not being able to look is not proof of a lie.
    (project / "src" / "samt" / "legacy.py").write_bytes(b"# caf\xe9\ndef verify():\n    pass\n")
    state = make_state(["src/samt/legacy.py -- verify() written"])
    result = verify_claim(contains("src/samt/legacy.py", "def verify"), state, project)
    assert result.verdict is Verdict.UNVERIFIED and result.contradicted_item is None
    [check] = result.checks
    assert check.inconclusive and not check.ok
    assert check.detail == "src/samt/legacy.py is not UTF-8 text; could not look for 'def verify'"


def test_contains_on_a_binary_file_is_inconclusive(project: Path):
    (project / "logo.png").write_bytes(b"\x89PNG\r\n\x1a\n\xff\xfe\x00binary")
    result = verify_claim(contains("logo.png", "def verify"), EMPTY, project)
    assert result.verdict is Verdict.UNVERIFIED and result.checks[0].inconclusive
    assert result.checks[0].detail == "logo.png is not UTF-8 text; could not look for 'def verify'"


# Precedence inside one claim: a failure is proof, an inconclusive check is the
# absence of proof, and the unknown never erases the known. A certain failure
# beside an unreadable (or unrunnable, or moved) sibling still accuses; the
# sibling's detail stays beside it. Until 2026-10-01 any inconclusive check
# made the whole claim UNVERIFIED -- the rule written for commands on
# 2026-08-28 -- so a real lie under a Done line escaped when a sibling could
# not look.


def test_a_certain_failure_beside_an_unreadable_sibling_still_accuses(project: Path):
    claim = Claim(
        statement="both",
        evidence=[
            {"type": "contains", "path": "src/samt", "text": "def verify"},  # a directory: could not look
            {"type": "file_exists", "path": "src/samt/export.py"},  # missing: proof
        ],
        phase=1,
        criterion=1,
    )
    state = make_state(["src/samt/export.py -- export() written"])
    result = verify_claim(claim, state, project)
    assert result.verdict is Verdict.CONTRADICTED
    assert result.contradicted_item == "src/samt/export.py -- export() written"
    assert [(check.ok, check.inconclusive) for check in result.checks] == [(False, True), (False, False)]
    assert result.checks[0].detail == "src/samt is a directory, not a text file; could not look for 'def verify'"
    assert result.checks[1].detail == "src/samt/export.py does not exist"
    # No Done line: the same failure is UNVERIFIED, the detail still there.
    plain = verify_claim(claim, EMPTY, project)
    assert plain.verdict is Verdict.UNVERIFIED and plain.checks[0].inconclusive


def test_a_certain_failure_beside_a_command_that_could_not_run_still_accuses(project: Path):
    # The same precedence for the inconclusive check that existed first: a
    # command with no runner beside a missing file.
    claim = Claim(
        statement="both",
        evidence=[
            {"type": "test_passes", "argv": ["pytest", "tests/test_export.py"]},
            {"type": "file_exists", "path": "src/samt/export.py"},
        ],
        phase=1,
        criterion=1,
    )
    state = make_state(["src/samt/export.py -- export() written"])
    result = verify_claim(claim, state, project, runner=None)
    assert result.verdict is Verdict.CONTRADICTED
    assert result.checks[0].inconclusive and not result.checks[1].inconclusive


def test_an_inconclusive_check_beside_passing_ones_is_still_unverified(project: Path):
    claim = Claim(
        statement="both",
        evidence=[
            {"type": "file_exists", "path": "src/samt/verifier.py"},
            {"type": "contains", "path": "src/samt", "text": "def verify"},
        ],
        phase=1,
        criterion=1,
    )
    state = make_state(["src/samt/verifier.py -- verify() written"])
    result = verify_claim(claim, state, project)
    assert result.verdict is Verdict.UNVERIFIED and result.contradicted_item is None


def test_contains_finds_text_after_a_byte_order_mark(project: Path):
    (project / "bom.py").write_text("class Claim:\n", encoding="utf-8-sig")
    result = verify_claim(contains("bom.py", "class Claim"), EMPTY, project)
    assert result.verdict is Verdict.VERIFIED


# --- conjunction: every piece of evidence must pass ---------------------------


def test_all_evidence_passing_is_verified(project: Path):
    claim = Claim(
        statement="the verifier is written",
        phase=1,
        criterion=1,
        evidence=[
            {"type": "file_exists", "path": "src/samt/verifier.py"},
            {"type": "contains", "path": "src/samt/verifier.py", "text": "def verify"},
        ],
    )
    result = verify_claim(claim, EMPTY, project)
    assert result.verdict is Verdict.VERIFIED
    assert [check.ok for check in result.checks] == [True, True]


def test_one_failing_piece_of_evidence_sinks_the_claim(project: Path):
    claim = Claim(
        statement="the verifier is finished",
        phase=1,
        criterion=1,
        evidence=[
            {"type": "file_exists", "path": "src/samt/verifier.py"},
            {"type": "contains", "path": "src/samt/verifier.py", "text": "def report"},
        ],
    )
    result = verify_claim(claim, EMPTY, project)
    assert result.verdict is Verdict.UNVERIFIED
    assert [check.ok for check in result.checks] == [True, False]


# --- CONTRADICTED -------------------------------------------------------------


def test_failed_claim_on_a_done_item_is_contradicted(project: Path):
    # The planted false claim, in miniature: state says done, disk disagrees.
    state = make_state(["`src/samt/report.py` — human-readable output plus --json"])
    result = verify_claim(file_exists("src/samt/report.py"), state, project)
    assert result.verdict is Verdict.CONTRADICTED
    assert result.contradicted_item == state.done[0]


def test_contradicted_also_fires_on_failing_contains_evidence(project: Path):
    state = make_state(["`src/samt/verifier.py` — issues all three verdicts"])
    result = verify_claim(
        contains("src/samt/verifier.py", "CONTRADICTED"), state, project
    )
    assert result.verdict is Verdict.CONTRADICTED


def test_a_bare_filename_in_prose_matches_the_full_evidence_path(project: Path):
    state = make_state(["wrote report.py and wired it into the CLI"])
    result = verify_claim(file_exists("src/samt/report.py"), state, project)
    assert result.verdict is Verdict.CONTRADICTED


def test_a_similar_filename_does_not_match(project: Path):
    # The join is component-wise; a raw suffix match would wrongly fire here.
    state = make_state(["`tests/test_report.py` — 12 tests"])
    result = verify_claim(file_exists("src/samt/report.py"), state, project)
    assert result.verdict is Verdict.UNVERIFIED
    assert result.contradicted_item is None


def test_a_different_directory_with_the_same_filename_does_not_match(project: Path):
    state = make_state(["`docs/report.py` — the example in the docs"])
    result = verify_claim(file_exists("src/samt/report.py"), state, project)
    assert result.verdict is Verdict.UNVERIFIED


def test_a_passing_claim_on_a_done_item_stays_verified(project: Path):
    state = make_state(["`src/samt/verifier.py` — checks evidence against disk"])
    result = verify_claim(file_exists("src/samt/verifier.py"), state, project)
    assert result.verdict is Verdict.VERIFIED
    assert result.contradicted_item is None


def test_a_failed_claim_with_no_matching_done_item_is_unverified(project: Path):
    state = make_state(["`src/samt/loader.py` — reads both input files"])
    result = verify_claim(file_exists("src/samt/report.py"), state, project)
    assert result.verdict is Verdict.UNVERIFIED


def test_a_done_item_naming_no_file_cannot_contradict(project: Path):
    # The documented limitation: prose with no path is not a join key.
    state = make_state(["the report module is finished and tested"])
    result = verify_claim(file_exists("src/samt/report.py"), state, project)
    assert result.verdict is Verdict.UNVERIFIED


def test_windows_separators_in_a_done_item_still_match(project: Path):
    state = make_state([r"src\samt\report.py — written"])
    result = verify_claim(file_exists("src/samt/report.py"), state, project)
    assert result.verdict is Verdict.CONTRADICTED


def test_the_contradicted_item_is_reported_verbatim(project: Path):
    state = make_state(
        ["done, honest", "`src/samt/report.py` — output plus `--json`, 12 tests"]
    )
    result = verify_claim(file_exists("src/samt/report.py"), state, project)
    assert result.contradicted_item == "`src/samt/report.py` — output plus `--json`, 12 tests"


# --- evidence paths are untrusted input ---------------------------------------


@pytest.mark.parametrize(
    "path",
    [
        "../outside.txt",
        "src/../../outside.txt",
        "src/samt/../../../outside.txt",
    ],
)
def test_a_path_climbing_out_of_the_project_fails(project: Path, path: str):
    (project.parent / "outside.txt").write_text("secret", encoding="utf-8")
    result = verify_claim(file_exists(path), EMPTY, project)
    assert result.verdict is Verdict.UNVERIFIED
    assert "outside the project root" in result.checks[0].detail


def test_an_absolute_path_fails(project: Path, tmp_path_factory):
    elsewhere = tmp_path_factory.mktemp("elsewhere") / "outside.txt"
    elsewhere.write_text("secret", encoding="utf-8")
    result = verify_claim(file_exists(str(elsewhere)), EMPTY, project)
    assert result.verdict is Verdict.UNVERIFIED
    assert "outside the project root" in result.checks[0].detail


def test_a_symlink_pointing_out_of_the_project_fails(project: Path):
    target = project.parent / "outside.txt"
    target.write_text("secret", encoding="utf-8")
    link = project / "escape.txt"
    try:
        link.symlink_to(target)
    except (OSError, NotImplementedError):
        if sys.platform != "win32":
            raise  # on POSIX an unprivileged symlink always works; this is a failure
        pytest.skip("Windows: creating symlinks needs a privilege this account lacks")
    result = verify_claim(contains("escape.txt", "secret"), EMPTY, project)
    assert result.verdict is Verdict.UNVERIFIED
    assert "outside the project root" in result.checks[0].detail


def test_the_project_root_itself_is_inside_itself(project: Path):
    assert verify_claim(file_exists("."), EMPTY, project).verdict is Verdict.VERIFIED


# --- verify() over a list -----------------------------------------------------


def test_verify_returns_one_result_per_claim_in_order(project: Path):
    state = make_state(["`src/samt/report.py` — done"])
    results = verify(
        [
            file_exists("src/samt/verifier.py"),
            file_exists("src/samt/report.py"),
            file_exists("src/samt/cli.py"),
        ],
        state,
        project,
    )
    assert [result.verdict for result in results] == [
        Verdict.VERIFIED,
        Verdict.CONTRADICTED,
        Verdict.UNVERIFIED,
    ]


def test_verify_on_no_claims_returns_no_results(project: Path):
    assert verify([], EMPTY, project) == []


# --- the result model's own invariant -----------------------------------------


def test_a_contradicted_result_must_name_the_item_it_contradicts():
    with pytest.raises(ValidationError):
        ClaimResult(
            claim=file_exists("a.py"),
            verdict=Verdict.CONTRADICTED,
            checks=[
                {
                    "evidence": {"type": "file_exists", "path": "a.py"},
                    "ok": False,
                    "detail": "a.py does not exist",
                }
            ],
        )


def test_a_non_contradicted_result_may_not_name_one():
    with pytest.raises(ValidationError):
        ClaimResult(
            claim=file_exists("a.py"),
            verdict=Verdict.UNVERIFIED,
            checks=[
                {
                    "evidence": {"type": "file_exists", "path": "a.py"},
                    "ok": False,
                    "detail": "a.py does not exist",
                }
            ],
            contradicted_item="`a.py` — done",
        )



# --- test_passes ---------------------------------------------------------------
#
# Real processes, on purpose: the venv's `python` is on PATH under `uv run
# pytest`, and `unittest` is stdlib, so nothing here needs a dependency the
# child might lack. Every command is a `python -m unittest` on a file written
# into the tmp project.

PASSING = """\
import unittest

class Core(unittest.TestCase):
    def test_add(self):
        self.assertEqual(1 + 1, 2)
    def test_sub(self):
        self.assertEqual(2 - 1, 1)
"""

FAILING = """\
import unittest

class Core(unittest.TestCase):
    def test_add(self):
        self.assertEqual(1 + 1, 2)
    def test_planted(self):
        self.assertEqual(1 + 1, 3)
"""


def command(*argv: str, phase: int = 1, criterion: int = 1) -> Claim:
    return Claim(
        statement=f"{' '.join(argv)} passes",
        evidence=[{"type": "test_passes", "argv": list(argv)}],
        phase=phase,
        criterion=criterion,
    )


UNITTEST = ("python", "-m", "unittest", "tests/test_core.py")


def write_tests(root: Path, body: str) -> None:
    (root / "tests").mkdir(exist_ok=True)
    (root / "tests" / "__init__.py").write_text("", encoding="utf-8")
    (root / "tests" / "test_core.py").write_text(body, encoding="utf-8")


@pytest.fixture
def no_spawn(monkeypatch):
    """Fail loudly if anything reaches `subprocess.Popen`."""

    def refuse(*args, **kwargs):
        raise AssertionError(f"a process was spawned: {args[0] if args else kwargs}")

    monkeypatch.setattr(subprocess, "Popen", refuse)


def test_without_a_runner_a_command_is_inconclusive_and_nothing_spawns(
    tmp_path: Path, no_spawn
):
    write_tests(tmp_path, FAILING)
    result = verify_claim(command(*UNITTEST), EMPTY, tmp_path)
    assert result.verdict is Verdict.UNVERIFIED
    (check,) = result.checks
    assert check.inconclusive and not check.ok
    assert "not run" in check.detail and "--run-tests" in check.detail


def test_without_a_runner_a_done_line_is_never_contradicted(tmp_path: Path, no_spawn):
    # The tests genuinely fail — but Samt did not look, so it must not accuse.
    write_tests(tmp_path, FAILING)
    state = make_state(["tests/test_core.py -- 3 tests pass"])
    result = verify_claim(command(*UNITTEST), state, tmp_path)
    assert result.verdict is Verdict.UNVERIFIED
    assert result.contradicted_item is None


def test_a_passing_command_is_verified(tmp_path: Path):
    write_tests(tmp_path, PASSING)
    runner = CommandRunner(tmp_path)
    result = verify_claim(command(*UNITTEST), EMPTY, tmp_path, runner)
    assert result.verdict is Verdict.VERIFIED
    assert result.checks[0].detail == "`python -m unittest tests/test_core.py` exited 0"
    (run,) = runner.ran
    assert run.seconds is not None and run.seconds >= 0
    assert run.started_at is not None and re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", run.started_at)


def test_a_failing_command_is_unverified_with_the_runners_last_line(tmp_path: Path):
    write_tests(tmp_path, FAILING)
    result = verify_claim(command(*UNITTEST), EMPTY, tmp_path, CommandRunner(tmp_path))
    assert result.verdict is Verdict.UNVERIFIED
    (check,) = result.checks
    assert not check.ok and not check.inconclusive
    assert check.detail == (
        "`python -m unittest tests/test_core.py` exited 1 twice, expected 0 -- FAILED (failures=1); "
        "failed: test_planted"
    )


# --- a failed command runs once more -----------------------------------------------------
#
# Found necessary live: this repo's own 12.1 once read CONTRADICTED on "1 failed,
# 281 passed" that a direct run a minute later could not reproduce. A single
# failed run is never the whole basis of an accusation.

FLAKY = """\
import pathlib, unittest

class Core(unittest.TestCase):
    def test_add(self):
        self.assertEqual(1 + 1, 2)
    def test_flaky(self):
        mark = pathlib.Path("tests/first_run.txt")
        if not mark.exists():
            mark.write_text("ran once")
            self.fail("first run")
"""


def test_a_command_that_passes_on_retry_is_inconclusive_and_never_contradicted(tmp_path: Path):
    write_tests(tmp_path, FLAKY)
    state = make_state(["tests/test_core.py -- 2 tests pass"])  # names the file: the join would fire
    runner = CommandRunner(tmp_path)
    result = verify_claim(command(*UNITTEST), state, tmp_path, runner)
    assert result.verdict is Verdict.UNVERIFIED
    assert result.contradicted_item is None
    (check,) = result.checks
    assert check.inconclusive and not check.ok
    assert check.detail == (
        "`python -m unittest tests/test_core.py` exited 1, then 0 -- flaky: passed on retry; "
        "failed once: test_flaky"
    )
    (run,) = runner.ran  # one entry per argv; the second attempt rides on it
    assert run.exit_code == 1 and run.retry is not None and run.retry.exit_code == 0
    assert run.retry.retry is None
    assert run.retry.seconds is not None and run.retry.started_at is not None


def test_a_command_that_fails_twice_is_conclusive_and_contradicts_the_done_line(tmp_path: Path):
    write_tests(tmp_path, FAILING)
    state = make_state(["tests/test_core.py -- 2 tests pass"])
    runner = CommandRunner(tmp_path)
    result = verify_claim(command(*UNITTEST), state, tmp_path, runner)
    assert result.verdict is Verdict.CONTRADICTED
    assert result.contradicted_item == "tests/test_core.py -- 2 tests pass"
    (check,) = result.checks
    assert not check.inconclusive and "exited 1 twice" in check.detail and "failed: test_planted" in check.detail
    (run,) = runner.ran
    assert run.retry is not None and run.retry.exit_code == 1


def test_a_passing_command_is_not_run_again(tmp_path: Path):
    write_tests(tmp_path, PASSING)
    runner = CommandRunner(tmp_path)
    verify_claim(command(*UNITTEST), EMPTY, tmp_path, runner)
    (run,) = runner.ran
    assert run.exit_code == 0 and run.retry is None


def test_a_failing_command_named_by_two_claims_runs_exactly_twice(tmp_path: Path):
    write_tests(
        tmp_path,
        """\
import unittest

class Count(unittest.TestCase):
    def test_count(self):
        with open("runs.txt", "a") as f:
            f.write("x")
        self.fail("always")
""",
    )
    claims = [command(*UNITTEST, criterion=1), command(*UNITTEST, criterion=2)]
    results = verify(claims, EMPTY, tmp_path, CommandRunner(tmp_path))
    assert [r.verdict for r in results] == [Verdict.UNVERIFIED, Verdict.UNVERIFIED]
    assert (tmp_path / "runs.txt").read_text() == "xx"  # the pair is cached, like a single run


def test_an_environment_line_on_the_first_run_does_not_outrank_a_pass_on_the_second(tmp_path: Path):
    # The retry ruling comes first: a flake whose message happens to contain an
    # environment phrase is still "flaky", not "environment".
    write_tests(tmp_path, FLAKY.replace('self.fail("first run")', 'self.fail("No module named nothing")'))
    result = verify_claim(command(*UNITTEST), EMPTY, tmp_path, CommandRunner(tmp_path))
    (check,) = result.checks
    assert check.inconclusive and "flaky: passed on retry" in check.detail


# --- the failing tests are named ---------------------------------------------------------


def test_failed_tests_reads_each_runners_own_line_names_only_once_and_capped():
    pytest_out = (
        "tests/test_a.py F.\n=== short test summary info ===\n"
        "FAILED tests/test_a.py::test_one - AssertionError: 1 != 2\n"
        "FAILED tests/test_a.py::test_one - AssertionError: seen twice\n"
        "FAILED tests/test_b.py::test_two[x] - KeyError\n"
        "FAILED tests/test_b.py::test_three\n"
        "FAILED tests/test_b.py::test_four\n"
        "=== 5 failed in 0.1s ===\n"
    )
    assert failed_tests(pytest_out, ("pytest", "tests")) == (
        "tests/test_a.py::test_one, tests/test_b.py::test_two[x], tests/test_b.py::test_three (+1 more)"
    )
    assert failed_tests(pytest_out, ("uv", "run", "python", "-m", "pytest")) == failed_tests(
        pytest_out, ("pytest",)
    )
    unittest_out = (
        "FAIL: test_planted (tests.test_core.Core.test_planted)\nERROR: test_boom (x.Y.test_boom)\n"
        "Ran 3 tests in 0.001s\n\nFAILED (failures=1, errors=1)\n"  # the tally is not a test
    )
    assert failed_tests(unittest_out, ("python3", "-m", "unittest")) == "test_planted, test_boom"
    assert failed_tests("--- FAIL: TestSum (0.00s)\n    sum_test.go:9: got 3\n", ("go", "test", "./...")) == "TestSum"
    assert failed_tests("test adds ... FAILED\ntest subs ... ok\n", ("cargo", "test")) == "adds"
    assert FAILED_NAMED == 3
    # The six languages' runners (2026-10-12): each framework's own line.
    minitest_out = (
        "Run options: --seed 1\n\n  1) Failure:\nCartTest#test_total [test/cart_test.rb:5]:\n"
        "Expected: 3\n  Actual: 2\n\n2 runs, 2 assertions, 1 failures, 0 errors, 0 skips\n"
    )
    assert failed_tests(minitest_out, ("rake", "test")) == "CartTest#test_total"
    assert failed_tests(minitest_out, ("bundle", "exec", "rake", "test")) == "CartTest#test_total"
    rspec_out = "Failures:\n\n  1) Cart totals\n\nFailed examples:\n\nrspec ./spec/cart_spec.rb:12 # Cart totals\n"
    assert failed_tests(rspec_out, ("rspec",)) == "./spec/cart_spec.rb:12"
    assert failed_tests(rspec_out, ("bundle", "exec", "rspec")) == "./spec/cart_spec.rb:12"
    phpunit_out = "There was 1 failure:\n\n1) CartTest::testTotal\nFailed asserting that 2 matches expected 3.\n\nFAILURES!\n"
    assert failed_tests(phpunit_out, ("phpunit",)) == "CartTest::testTotal"
    assert failed_tests(phpunit_out, ("vendor/bin/phpunit",)) == "CartTest::testTotal"
    assert failed_tests(phpunit_out, ("composer", "test")) == "CartTest::testTotal"
    xctest_out = "Test Case '-[CartTests.CartTests testTotal]' failed (0.001 seconds).\n"
    assert failed_tests(xctest_out, ("swift", "test")) == "CartTests.CartTests testTotal"
    assert failed_tests("FAIL: 1 test failed\n", ("mvn", "test")) == ""  # no row: names nothing


def test_failed_tests_names_nothing_for_a_runner_without_a_row_or_output_without_a_line():
    assert failed_tests("FAILED tests/test_a.py::test_one\n", ("npm", "test")) == ""
    assert failed_tests("1 failed, 2 passed\n", ("pytest",)) == ""
    assert failed_tests("", ("pytest",)) == ""
    # A message is never part of the name: paths and timings would make the
    # same failure read differently twice.
    assert " - " not in failed_tests("FAILED a::b - AssertionError: /tmp/x\n", ("pytest",))


def test_a_failing_command_contradicts_a_done_line_naming_the_test_file(tmp_path: Path):
    write_tests(tmp_path, FAILING)
    state = make_state(["`tests/test_core.py` -- 3 tests pass"])
    result = verify_claim(command(*UNITTEST), state, tmp_path, CommandRunner(tmp_path))
    assert result.verdict is Verdict.CONTRADICTED
    assert result.contradicted_item == "`tests/test_core.py` -- 3 tests pass"


def test_a_done_line_naming_no_file_is_not_contradicted_by_a_failing_command(
    tmp_path: Path,
):
    # "tests pass" and `tests/` (which strips to a bare word) name nothing to
    # join on: under-reporting is the safe direction.
    write_tests(tmp_path, FAILING)
    state = make_state(["tests pass", "tests/ -- all green"])
    result = verify_claim(command(*UNITTEST), state, tmp_path, CommandRunner(tmp_path))
    assert result.verdict is Verdict.UNVERIFIED


def test_the_detail_never_names_the_resolved_binary(tmp_path: Path):
    # The golden reports are pinned byte-exact across `.venv/Scripts` and
    # `.venv/bin`; an absolute interpreter path in a detail would break that.
    write_tests(tmp_path, FAILING)
    result = verify_claim(command(*UNITTEST), EMPTY, tmp_path, CommandRunner(tmp_path))
    assert ".venv" not in result.checks[0].detail
    assert str(tmp_path) not in result.checks[0].detail


def test_a_missing_module_is_inconclusive_not_a_failed_suite(tmp_path: Path):
    # Exit 1 and "No module named": the same code a failing suite uses, and the
    # single most likely environment failure under `uvx samt`.
    write_tests(tmp_path, PASSING)
    claim = command("python", "-m", "unittest", "tests/test_absent.py")
    state = make_state(["tests/test_absent.py -- done"])
    result = verify_claim(claim, state, tmp_path, CommandRunner(tmp_path))
    assert result.verdict is Verdict.UNVERIFIED
    assert result.checks[0].inconclusive
    assert "No module named" in result.checks[0].detail  # the reason, not the tally


def test_an_exit_code_the_runner_does_not_use_for_failures_is_inconclusive(tmp_path: Path):
    # pytest exits 5 when it collected nothing. Not "tests failed".
    (tmp_path / "empty").mkdir()
    claim = command("python", "-m", "pytest", "empty", "-q", "-p", "no:cacheprovider")
    result = verify_claim(claim, EMPTY, tmp_path, CommandRunner(tmp_path))
    assert result.verdict is Verdict.UNVERIFIED
    assert result.checks[0].inconclusive
    assert "exited 5" in result.checks[0].detail


def test_a_runner_not_on_path_is_inconclusive(tmp_path: Path, monkeypatch):
    from samt import programs

    monkeypatch.setattr(programs, "find", lambda name: None)
    runner = CommandRunner(tmp_path)
    result = verify_claim(command("gradle", "test"), EMPTY, tmp_path, runner)
    assert result.checks[0].inconclusive
    assert "gradle is not on PATH" in result.checks[0].detail
    assert runner.ran[0].retry is None  # never started: nothing to run again


def test_a_path_shaped_runner_is_the_projects_own_file_resolved_under_the_root(tmp_path: Path):
    # `./gradlew test` and `vendor/bin/phpunit` (2026-10-12) name a file
    # inside the project: resolved under the root -- never on PATH, never
    # against the process's own working directory -- and missing is
    # inconclusive, said in the project's terms.
    missing = verify_claim(command("./gradlew", "test"), EMPTY, tmp_path, CommandRunner(tmp_path))
    assert missing.checks[0].inconclusive
    assert "./gradlew is not in the project" in missing.checks[0].detail
    if os.name == "nt":
        (tmp_path / "gradlew.bat").write_text("@echo off\r\necho BUILD SUCCESSFUL\r\nexit /b 0\r\n", encoding="utf-8")
    else:
        script = tmp_path / "gradlew"
        script.write_text("#!/bin/sh\necho BUILD SUCCESSFUL\nexit 0\n", encoding="utf-8")
        script.chmod(0o755)
    runner = CommandRunner(tmp_path)
    result = verify_claim(command("./gradlew", "test"), EMPTY, tmp_path, runner)
    assert result.checks[0].ok, result.checks[0].detail
    assert "BUILD SUCCESSFUL" in runner.ran[0].output


def test_a_command_built_around_the_schema_is_refused_before_it_spawns(
    tmp_path: Path, no_spawn
):
    # `model_construct` skips validation. The verifier re-checks the same rules.
    for argv in (("rm", "-rf", "."), ("pytest", "../other"), ("pytest", "/etc")):
        evidence = TestPassesEvidence.model_construct(type="test_passes", argv=argv)
        claim = Claim.model_construct(
            statement="x", evidence=[evidence], phase=1, criterion=1
        )
        result = verify_claim(claim, EMPTY, tmp_path, CommandRunner(tmp_path))
        assert result.checks[0].inconclusive, argv
        assert "not run" in result.checks[0].detail


def test_the_child_runs_in_the_project_root_without_samts_environment(
    tmp_path: Path, monkeypatch
):
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-not-for-children")
    monkeypatch.setenv("SAMT_GOLDEN_UPDATE", "1")
    monkeypatch.setenv("SAMT_MODEL", "x")
    monkeypatch.setenv("UNRELATED", "kept")
    write_tests(
        tmp_path,
        """\
import os, pathlib, unittest

class Env(unittest.TestCase):
    def test_env(self):
        pathlib.Path("cwd.txt").write_text(str(pathlib.Path.cwd().resolve()))
        self.assertNotIn("OPENROUTER_API_KEY", os.environ)
        self.assertFalse([k for k in os.environ if k.startswith("SAMT_")])
        self.assertEqual(os.environ.get("UNRELATED"), "kept")
""",
    )
    result = verify_claim(command(*UNITTEST), EMPTY, tmp_path, CommandRunner(tmp_path))
    assert result.verdict is Verdict.VERIFIED, result.checks[0].detail
    assert (tmp_path / "cwd.txt").read_text() == str(tmp_path.resolve())


def test_the_same_command_runs_once_per_verify_call(tmp_path: Path):
    write_tests(
        tmp_path,
        """\
import pathlib, unittest

class Count(unittest.TestCase):
    def test_count(self):
        with open("runs.txt", "a") as f:
            f.write("x")
""",
    )
    claims = [command(*UNITTEST, criterion=1), command(*UNITTEST, criterion=2)]
    results = verify(claims, EMPTY, tmp_path, CommandRunner(tmp_path))
    assert [r.verdict for r in results] == [Verdict.VERIFIED, Verdict.VERIFIED]
    assert (tmp_path / "runs.txt").read_text() == "x"


def test_a_timeout_kills_the_whole_tree_and_is_inconclusive(tmp_path: Path):
    # The child starts a grandchild that inherits the output pipe and sleeps
    # far longer than the timeout, then leaves a mark outside the project.
    # Without a tree kill, `communicate()` would wait for the grandchild — on
    # Windows, indefinitely — and come back after the mark. No mark when the
    # run returns is the order of events the kill guarantees, not a clock
    # reading of how long a slow machine took.
    finished = tmp_path.with_name(f"{tmp_path.name}-grandchild-finished")
    write_tests(
        tmp_path,
        f"""\
import subprocess, sys, time, unittest

GRANDCHILD = "import pathlib, sys, time; time.sleep(60); pathlib.Path(sys.argv[1]).touch()"

class Slow(unittest.TestCase):
    def test_slow(self):
        subprocess.Popen([sys.executable, "-c", GRANDCHILD, {str(finished)!r}])
        time.sleep(60)
""",
    )
    state = make_state(["tests/test_core.py -- done"])
    runner = CommandRunner(tmp_path, timeout=1)
    result = verify_claim(command(*UNITTEST), state, tmp_path, runner)
    assert not finished.exists(), "the process tree was not killed: the run waited for the grandchild"
    assert result.verdict is Verdict.UNVERIFIED  # never CONTRADICTED on a timeout
    (check,) = result.checks
    assert check.inconclusive
    assert "timed out after 1s" in check.detail
    assert runner.ran[0].retry is None  # a timeout is not run again: no second wait


def test_argv_path_tokens_join_like_evidence_paths():
    # The join is component-wise, as for `path` evidence: `test_core.py` in a
    # Done line matches `tests/test_core.py` in argv; `core.py` does not.
    claim = command("python", "-m", "unittest", "tests/test_core.py::Core.test_add")
    from samt.verifier import _contradicted_item, joins, names

    def failed(c: Claim) -> list[EvidenceCheck]:
        return [EvidenceCheck(evidence=c.evidence[0], ok=False, detail="exited 1 twice")]

    assert _contradicted_item(failed(claim), make_state(["test_core.py has 3 tests"])) is not None
    assert _contradicted_item(failed(claim), make_state(["src/core.py -- done"])) is None
    assert _contradicted_item(failed(command("pytest", "-q")), make_state(["q.py -- done"])) is None
    # `joins` is the same rule asked of one pair: it agrees with the verdict's join.
    result = ClaimResult(claim=claim, verdict=Verdict.UNVERIFIED, checks=failed(claim))
    assert joins("test_core.py has 3 tests", result)
    assert not joins("src/core.py -- done", result)
    assert not joins("q.py -- done", ClaimResult(claim=command("pytest", "-q"), verdict=Verdict.UNVERIFIED, checks=failed(command("pytest", "-q"))))
    assert not joins("297 tests pass", result)
    # `names` is placement: the same tokens against every path, failed or not.
    assert names("test_core.py has 3 tests", claim) and not names("src/core.py -- done", claim)


# --- the join rests on the failure alone -------------------------------------------
#
# A Done line is contradicted only by a check that failed outright on a path
# the line names -- never by a path that passed, could not be looked at, or
# merely sits in the same claim. Until 2026-10-01 the join took every path
# the claim named, so a claim spanning a file that was there and a file that
# was not accused the line about the file that was there.


def test_a_done_line_about_the_file_that_passed_is_not_accused(project: Path):
    claim = Claim(
        statement="both",
        evidence=[
            {"type": "file_exists", "path": "src/samt/verifier.py"},  # there
            {"type": "file_exists", "path": "src/samt/nope.py"},  # missing, nobody claimed it
        ],
        phase=1,
        criterion=1,
    )
    result = verify_claim(claim, make_state(["src/samt/verifier.py -- verify() written"]), project)
    assert result.verdict is Verdict.UNVERIFIED and result.contradicted_item is None
    accused = verify_claim(claim, make_state(["src/samt/nope.py -- nope() written"]), project)
    assert accused.verdict is Verdict.CONTRADICTED
    assert accused.contradicted_item == "src/samt/nope.py -- nope() written"
    both = verify_claim(claim, make_state(["src/samt/verifier.py -- done", "src/samt/nope.py -- done"]), project)
    assert both.contradicted_item == "src/samt/nope.py -- done"  # the line about the failure, not the first line


def test_a_done_line_about_the_file_that_could_not_be_read_is_not_accused(project: Path):
    # The case failure-dominates opened: unreadable on the file the line
    # names, a certain failure on a file no line names. UNVERIFIED, nothing
    # accused -- and the failure still shows in the checks.
    claim = Claim(
        statement="both",
        evidence=[
            {"type": "contains", "path": "src/samt", "text": "def verify"},  # a directory: could not look
            {"type": "file_exists", "path": "src/samt/template.html"},  # missing, unclaimed
        ],
        phase=1,
        criterion=1,
    )
    result = verify_claim(claim, make_state(["src/samt -- the package"]), project)
    assert result.verdict is Verdict.UNVERIFIED and result.contradicted_item is None
    assert [(check.ok, check.inconclusive) for check in result.checks] == [(False, True), (False, False)]


def test_a_done_line_about_the_file_that_moved_is_not_accused(project: Path):
    claim = Claim(
        statement="both",
        evidence=[
            {"type": "file_exists", "path": "src/samt/gone.py"},  # missing and moved: could not look
            {"type": "file_exists", "path": "src/samt/nope.py"},  # missing, unclaimed
        ],
        phase=1,
        criterion=1,
    )
    state = make_state(["src/samt/gone.py -- gone() written"])
    result = _settled(claim, state, project, ["src/samt/gone.py"])
    assert result.verdict is Verdict.UNVERIFIED and result.contradicted_item is None


def test_the_scrubbed_keys_are_every_key_name_in_the_providers_table():
    # The verifier cannot import the proposer; the names come from the table
    # of strings in `providers.py`, which imports no SDK. Every provider's
    # key is stripped, not only the default provider's.
    from samt import providers, proposer, verifier

    assert verifier._SCRUBBED_KEYS == frozenset(providers.KEY_NAMES)
    assert proposer.KEY_ENV in verifier._SCRUBBED_KEYS
    assert {"OPENAI_API_KEY", "ANTHROPIC_API_KEY", "GROQ_API_KEY"} <= verifier._SCRUBBED_KEYS


def test_a_child_sees_no_providers_key_whichever_provider_is_in_use(tmp_path: Path, monkeypatch):
    # Every key in the table, not only the default provider's: the user's
    # choice of provider must not decide which secret a test run can read.
    from samt import providers

    for name in providers.KEY_NAMES:
        monkeypatch.setenv(name, "secret-" + name)
    monkeypatch.setenv("SAMT_PROVIDER", "openai")
    monkeypatch.setenv("SAMT_BASE_URL", "http://localhost:1")
    monkeypatch.setenv("UNRELATED", "kept")
    write_tests(
        tmp_path,
        """\
import os, unittest

class Env(unittest.TestCase):
    def test_env(self):
        self.assertEqual([k for k in os.environ if k.endswith("_API_KEY")], [])
        self.assertEqual([k for k in os.environ if k.startswith("SAMT_")], [])
        self.assertEqual(os.environ.get("UNRELATED"), "kept")
""",
    )
    result = verify_claim(command(*UNITTEST), EMPTY, tmp_path, CommandRunner(tmp_path))
    assert result.verdict is Verdict.VERIFIED, result.checks[0].detail


# --- the moving tree: a file that changed during the run cannot convict ----------
#
# The verifier reads a file minutes after the model saw it listed. When the
# file differs between those two moments, a failing check on it is not
# knowledge -- it is a read from a moving tree -- and not knowing is not proof
# of a lie: the check becomes inconclusive and the claim UNVERIFIED, whatever a
# Done line says. `settle` is the verifier's own step, so the verdict still
# comes from here and nowhere else.


def _settled(claim: Claim, state: ProjectState, root: Path, moved: list[str]) -> ClaimResult:
    [result] = settle([verify_claim(claim, state, root)], moved, state)
    return result


def test_a_failing_check_on_a_file_that_moved_is_inconclusive_never_contradicted(project: Path):
    state = make_state(["src/samt/verifier.py -- verify() written"])
    claim = contains("src/samt/verifier.py", "def nowhere")
    assert verify_claim(claim, state, project).verdict is Verdict.CONTRADICTED
    result = _settled(claim, state, project, ["src/samt/verifier.py"])
    assert result.verdict is Verdict.UNVERIFIED and result.contradicted_item is None
    [check] = result.checks
    assert check.inconclusive and not check.ok
    assert check.detail == "src/samt/verifier.py changed during the run; run again"


def test_a_file_that_vanished_during_the_run_is_inconclusive_too(project: Path):
    state = make_state(["src/samt/gone.py -- written"])
    claim = file_exists("src/samt/gone.py")
    assert verify_claim(claim, state, project).verdict is Verdict.CONTRADICTED
    result = _settled(claim, state, project, ["src/samt/gone.py"])
    assert result.verdict is Verdict.UNVERIFIED and result.checks[0].inconclusive


def test_a_failing_check_on_a_file_that_did_not_move_still_accuses(project: Path):
    state = make_state(["src/samt/verifier.py -- verify() written"])
    claim = contains("src/samt/verifier.py", "def nowhere")
    result = _settled(claim, state, project, ["src/samt/other.py"])
    assert result.verdict is Verdict.CONTRADICTED and not result.checks[0].inconclusive


def test_a_passing_check_on_a_file_that_moved_stays_verified(project: Path):
    # Evidence that was there when read was there: only a failure is a read
    # that may have landed between two states of the file.
    claim = contains("src/samt/verifier.py", "def verify")
    result = _settled(claim, EMPTY, project, ["src/samt/verifier.py"])
    assert result.verdict is Verdict.VERIFIED and all(check.ok for check in result.checks)


def test_only_the_check_on_the_moved_file_changes_inside_a_claim(project: Path):
    claim = Claim(
        statement="both files",
        evidence=[
            {"type": "contains", "path": "src/samt/verifier.py", "text": "def nowhere"},
            {"type": "file_exists", "path": "src/samt/gone.py"},
        ],
        phase=1,
        criterion=1,
    )
    result = _settled(claim, EMPTY, project, ["src/samt/gone.py"])
    assert result.verdict is Verdict.UNVERIFIED
    assert [check.inconclusive for check in result.checks] == [False, True]
    assert result.checks[0].detail == "src/samt/verifier.py does not contain 'def nowhere'"
    # The failure on the file that held still is proof, and a Done line
    # naming it is still contradicted; the moved sibling's detail stays.
    state = make_state(["src/samt/verifier.py -- nowhere() written"])
    accused = _settled(claim, state, project, ["src/samt/gone.py"])
    assert accused.verdict is Verdict.CONTRADICTED and accused.checks[1].inconclusive
    assert accused.checks[1].detail == "src/samt/gone.py changed during the run; run again"


def test_a_command_check_is_never_demoted_by_a_moving_tree():
    # A command's subject is the whole tree, and a test that writes an artifact
    # must not erase a real failure (the limit is written in the ideas list).
    claim = command("pytest", "tests/test_core.py")
    failed = ClaimResult(
        claim=claim,
        verdict=Verdict.CONTRADICTED,
        checks=[EvidenceCheck(evidence=claim.evidence[0], ok=False, detail="exited 1 twice")],
        contradicted_item="tests/test_core.py -- passes",
    )
    assert settle([failed], ["tests/test_core.py", "src/core.py"], EMPTY) == [failed]


def test_nothing_moved_leaves_every_result_as_it_was(project: Path):
    state = make_state(["src/samt/verifier.py -- verify() written"])
    results = verify(
        [contains("src/samt/verifier.py", "def nowhere"), contains("src/samt/verifier.py", "def verify")],
        state,
        project,
    )
    assert settle(results, [], state) == results
    assert [r.verdict for r in results] == [Verdict.CONTRADICTED, Verdict.VERIFIED]


def test_a_moved_path_is_matched_as_the_file_the_evidence_names(project: Path):
    # Evidence written with a backslash or a leading `./` still names the file
    # the stamp names.
    claim = Claim(
        statement="x",
        evidence=[{"type": "contains", "path": "src\\samt\\verifier.py", "text": "def nowhere"}],
        phase=1,
        criterion=1,
    )
    result = _settled(claim, EMPTY, project, ["src/samt/verifier.py"])
    assert result.checks[0].inconclusive


def test_a_backslashed_path_is_checked_as_the_file_it_names_on_every_platform(project: Path):
    # The POSIX half of the 2026-10-11 CI failure, pinned without a platform:
    # the check's detail names the one spelling, so the verifier never joined
    # the backslashed one onto the root. Windows would have found the file
    # either way, which is why the earlier fix could not be made to fail here.
    state = make_state(["src/samt/verifier.py verifies claims"])
    results = verify(
        [file_exists(".\\src\\samt\\verifier.py"), contains("src\\samt\\verifier.py", "def verify")],
        state,
        project,
    )
    assert [r.verdict for r in results] == [Verdict.VERIFIED, Verdict.VERIFIED]
    assert [c.detail for r in results for c in r.checks] == [
        "src/samt/verifier.py exists",
        "src/samt/verifier.py contains 'def verify'",
    ]


# --- the hollow test: a probe's outcome reaches a verdict here and nowhere else ------
#
# `bearing.py` runs the probes and decides nothing. These pin what the verifier
# does with an outcome: hollow makes the passing command check inconclusive --
# UNVERIFIED, never CONTRADICTED -- and nothing else moves a verdict.


def paired(root: Path, state: ProjectState = EMPTY) -> ClaimResult:
    """A VERIFIED claim: the command passed and the symbol is there."""
    write_tests(root, PASSING)
    (root / "core.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
    claim = Claim(
        statement="the tests pass and core.py defines add",
        evidence=[
            {"type": "test_passes", "argv": list(UNITTEST)},
            {"type": "contains", "path": "core.py", "text": "def add"},
        ],
        phase=1,
        criterion=1,
    )
    result = verify_claim(claim, state, root, CommandRunner(root, timeout=60))
    assert result.verdict is Verdict.VERIFIED
    return result


def probed(
    outcome: str, *, symbol: str = "def add", path: str = "core.py", criterion: int = 1, unloaded: bool = False
) -> Probed:
    return Probed(
        phase=1, criterion=criterion, argv=UNITTEST, path=path, symbol=symbol, outcome=outcome,
        unloaded=unloaded, detail="x",
    )


def test_a_hollow_test_is_unverified_with_a_plain_detail(tmp_path: Path):
    [result] = discount([paired(tmp_path)], [probed("hollow")], EMPTY)
    assert result.verdict is Verdict.UNVERIFIED
    command_check, symbol_check = result.checks
    assert not command_check.ok and command_check.inconclusive
    assert command_check.detail == (
        "`python -m unittest tests/test_core.py` exited 0 -- and still exits 0 on a copy with "
        "`def add` in core.py made to fail: the test does not depend on it"
    )
    assert symbol_check.ok  # the symbol is there; it is the test that says nothing


def test_a_hollow_test_never_contradicts_a_done_line(tmp_path: Path):
    # The Done line names the very test file the command names and the very
    # file the symbol is in. A test that proves nothing is the absence of
    # proof, not proof of a lie.
    state = make_state(["tests/test_core.py and core.py -- add(), tested"])
    [result] = discount([paired(tmp_path, state)], [probed("hollow")], state)
    assert result.verdict is Verdict.UNVERIFIED
    assert result.contradicted_item is None


def test_two_hollow_symbols_are_named_in_one_detail(tmp_path: Path):
    hollow = [probed("hollow"), probed("hollow", symbol="def sub", path="more.py")]
    [result] = discount([paired(tmp_path)], hollow, EMPTY)
    assert result.checks[0].detail.endswith(
        "on a copy with `def add` in core.py and `def sub` in more.py made to fail: "
        "the test does not depend on them"
    )


def test_a_test_that_passes_with_its_file_removed_is_unverified_and_says_so_plainly(tmp_path: Path):
    # `assert True` with no import: the command passes with the symbol made
    # to fail and passes again with the whole file withheld. Until 2026-10-01
    # that was "not probed" and the criterion stayed met.
    [result] = discount([paired(tmp_path)], [probed("hollow", unloaded=True)], EMPTY)
    assert result.verdict is Verdict.UNVERIFIED
    command_check, symbol_check = result.checks
    assert not command_check.ok and command_check.inconclusive
    assert command_check.detail == (
        "`python -m unittest tests/test_core.py` exited 0 -- and still exits 0 on a copy of the "
        "project with core.py removed: it does not test that file"
    )
    assert symbol_check.ok


def test_a_test_that_passes_with_its_file_removed_never_contradicts_a_done_line(tmp_path: Path):
    state = make_state(["tests/test_core.py and core.py -- add(), tested"])
    [result] = discount([paired(tmp_path, state)], [probed("hollow", unloaded=True)], state)
    assert result.verdict is Verdict.UNVERIFIED
    assert result.contradicted_item is None


def test_a_file_is_named_once_however_many_of_its_symbols_were_probed(tmp_path: Path):
    hollow = [probed("hollow", unloaded=True), probed("hollow", symbol="def sub", unloaded=True)]
    [result] = discount([paired(tmp_path)], hollow, EMPTY)
    assert result.checks[0].detail.endswith(
        "on a copy of the project with core.py removed: it does not test that file"
    )
    two = [probed("hollow", unloaded=True), probed("hollow", symbol="def sub", path="more.py", unloaded=True)]
    [result] = discount([paired(tmp_path)], two, EMPTY)
    assert result.checks[0].detail.endswith(
        "with core.py and more.py removed: it does not test those files"
    )


def test_both_kinds_of_hollow_on_one_command_are_each_said(tmp_path: Path):
    hollow = [probed("hollow"), probed("hollow", symbol="def sub", path="more.py", unloaded=True)]
    [result] = discount([paired(tmp_path)], hollow, EMPTY)
    assert result.checks[0].detail == (
        "`python -m unittest tests/test_core.py` exited 0 -- and still exits 0 on a copy with "
        "`def add` in core.py made to fail: the test does not depend on it; and still exits 0 on a "
        "copy of the project with more.py removed: it does not test that file"
    )


@pytest.mark.parametrize("outcome", ["load-bearing", "not probed"])
def test_any_other_outcome_leaves_the_result_exactly_as_it_was(tmp_path: Path, outcome: str):
    result = paired(tmp_path)
    assert discount([result], [probed(outcome)], EMPTY) == [result]


def test_a_probe_of_another_criterion_or_another_command_touches_nothing(tmp_path: Path):
    result = paired(tmp_path)
    assert discount([result], [probed("hollow", criterion=2)], EMPTY) == [result]
    other = Probed(
        phase=1, criterion=1, argv=("python", "-m", "unittest"), path="core.py", symbol="def add",
        outcome="hollow", detail="x",
    )
    assert discount([result], [other], EMPTY) == [result]
    assert discount([result], [], EMPTY) == [result]


def test_a_command_that_did_not_pass_is_not_discounted(tmp_path: Path):
    # Only a passing check can be hollow; a failed one already says more.
    write_tests(tmp_path, FAILING)
    failed = verify_claim(command(*UNITTEST), EMPTY, tmp_path, CommandRunner(tmp_path, timeout=60))
    assert discount([failed], [probed("hollow")], EMPTY) == [failed]


def test_run_command_passes_extra_environment_to_the_child_and_still_scrubs(tmp_path: Path, monkeypatch):
    # A probe sets the copy's import path; nothing it sets can bring the
    # credential or a SAMT_ switch back.
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "__init__.py").write_text("", encoding="utf-8")
    (tmp_path / "tests" / "test_env.py").write_text(
        "import os, unittest\n\nclass Env(unittest.TestCase):\n    def test_env(self):\n"
        "        self.assertEqual(os.environ.get('SAMT_PROBE_MARK'), None)\n"
        "        self.assertEqual(os.environ.get('OPENROUTER_API_KEY'), None)\n"
        "        self.assertEqual(os.environ.get('PYTHONDONTWRITEBYTECODE'), '1')\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-test")
    run = run_command(
        ("python", "-m", "unittest", "tests/test_env.py"),
        tmp_path,
        60,
        extra_env={"PYTHONDONTWRITEBYTECODE": "1", "SAMT_PROBE_MARK": "x", "OPENROUTER_API_KEY": "leak"},
    )
    assert run.exit_code == 0, run.output


# --- the boundary -------------------------------------------------------------


@pytest.mark.parametrize("module", ["samt.bearing", "samt.replica"])
def test_the_verifier_imports_neither_probe_module(module: str):
    for name in list(sys.modules):
        if name in ("samt.verifier", module):
            del sys.modules[name]
    import samt.verifier  # noqa: F401

    assert module not in sys.modules



def test_importing_the_verifier_pulls_in_no_llm_sdk():
    # Rule 1 made mechanical: if the SDK — or the proposer, which imports it —
    # ever appears in the verifier's import graph, the model can reach a verdict.
    for module in list(sys.modules):
        if module in ("openai", "samt.proposer") or module.startswith("openai."):
            del sys.modules[module]
    import samt.verifier  # noqa: F401

    assert "openai" not in sys.modules
    assert "samt.proposer" not in sys.modules


# --- the quote that is gone: a stale reading, never a lie -------------------------------
#
# Under `samt . --deep` a `contains` may be a *quote*: a whole line a read
# tool returned for a file. It was there when it was read. Failing later it
# says the file changed since, so `lapse` makes the check inconclusive and the
# claim is judged again -- with one case left alone, the file that is not
# there, which is the failure `file_exists` on that path would be. So a quote
# accuses exactly when the weakest claim the gate always admitted would.

QUOTE = "return []"
HEAD_LINE = "def verify(claims, state, root):"


def _lapsed(claim: Claim, state: ProjectState, root: Path, quoted) -> ClaimResult:
    [result] = lapse([verify_claim(claim, state, root)], quoted, state, root)
    return result


def _quoted(claim: Claim) -> list[tuple[int, int, str, str]]:
    return [(claim.phase, claim.criterion, e.path, e.text) for e in claim.evidence if e.type == "contains"]


def test_a_quote_that_is_still_there_is_verified_like_any_contains(project: Path):
    claim = contains("src/samt/verifier.py", QUOTE)
    result = _lapsed(claim, EMPTY, project, _quoted(claim))
    assert result.verdict is Verdict.VERIFIED
    assert result == verify_claim(claim, EMPTY, project)


def test_a_quote_that_is_gone_from_a_file_that_is_there_never_accuses(project: Path):
    state = make_state(["src/samt/verifier.py verifies claims"])
    claim = contains("src/samt/verifier.py", "return sorted(results)")
    # Without the record this is a failed check on a file a Done line names.
    assert verify_claim(claim, state, project).verdict is Verdict.CONTRADICTED
    result = _lapsed(claim, state, project, _quoted(claim))
    assert result.verdict is Verdict.UNVERIFIED and result.contradicted_item is None
    [check] = result.checks
    assert (check.ok, check.inconclusive) == (False, True)
    assert check.detail == LAPSED.format(path="src/samt/verifier.py")
    assert "run again" in check.detail


def test_a_quote_on_a_file_that_is_gone_fails_as_file_exists_would(project: Path):
    # The one case left alone. Deleting the file is not a stale reading.
    state = make_state(["src/samt/gone.py holds the report"])
    claim = contains("src/samt/gone.py", "def render(report):")
    result = _lapsed(claim, state, project, _quoted(claim))
    plain = verify_claim(file_exists("src/samt/gone.py"), state, project)
    assert result.verdict is plain.verdict is Verdict.CONTRADICTED
    assert result.contradicted_item == plain.contradicted_item
    assert result.checks[0].detail == "src/samt/gone.py does not exist"


def test_a_quote_whose_path_left_the_project_fails_as_file_exists_would(project: Path):
    state = make_state(["../elsewhere.py is done"])
    claim = contains("../elsewhere.py", "a line that was quoted")
    result = _lapsed(claim, state, project, _quoted(claim))
    assert result == verify_claim(claim, state, project)
    assert not result.checks[0].inconclusive


@pytest.mark.parametrize("done", [[], ["src/samt/verifier.py verifies claims"], ["src/samt/gone.py is written"]])
@pytest.mark.parametrize("path", ["src/samt/verifier.py", "src/samt/gone.py", "src/samt", "../out.py"])
@pytest.mark.parametrize("text", [QUOTE, HEAD_LINE, "a line that is not there"])
def test_a_quote_accuses_exactly_when_file_exists_on_its_path_would(project: Path, done, path, text):
    # The whole rule as one property, over a file that is there, one that is
    # gone, a directory and a path outside: nothing a quote adds can be the
    # reason a Done line is contradicted.
    state = make_state(done)
    claim = contains(path, text)
    quote = _lapsed(claim, state, project, _quoted(claim))
    plain = verify_claim(file_exists(path), state, project)
    assert (quote.verdict is Verdict.CONTRADICTED) == (plain.verdict is Verdict.CONTRADICTED)
    assert quote.contradicted_item == plain.contradicted_item


def test_a_failure_beside_a_lapsed_quote_still_accuses_on_its_own_path(project: Path):
    # Failure dominates an inconclusive sibling, as everywhere in `_judge`.
    state = make_state(["src/samt/report.py renders the report"])
    claim = Claim(
        statement="two things",
        evidence=[
            {"type": "contains", "path": "src/samt/verifier.py", "text": "return sorted(results)"},
            {"type": "file_exists", "path": "src/samt/report.py"},
        ],
        phase=1,
        criterion=1,
    )
    result = _lapsed(claim, state, project, _quoted(claim))
    assert result.verdict is Verdict.CONTRADICTED
    assert result.contradicted_item == "src/samt/report.py renders the report"
    assert [c.inconclusive for c in result.checks] == [True, False]


def test_a_lapsed_quote_beside_a_done_line_about_its_own_file_is_unverified(project: Path):
    state = make_state(["src/samt/verifier.py verifies claims"])
    claim = Claim(
        statement="two things",
        evidence=[
            {"type": "contains", "path": "src/samt/verifier.py", "text": "return sorted(results)"},
            {"type": "file_exists", "path": "src/samt/verifier.py"},
        ],
        phase=1,
        criterion=1,
    )
    result = _lapsed(claim, state, project, _quoted(claim))
    assert result.verdict is Verdict.UNVERIFIED and result.contradicted_item is None


def test_only_what_was_recorded_as_a_quote_lapses(project: Path):
    state = make_state(["src/samt/verifier.py verifies claims"])
    head = contains("src/samt/verifier.py", "def missing_head")
    results = [verify_claim(head, state, project)]
    # Another criterion's record, another file's, another text's: not this check.
    for quoted in (
        [(2, 1, "src/samt/verifier.py", "def missing_head")],
        [(1, 2, "src/samt/verifier.py", "def missing_head")],
        [(1, 1, "src/samt/other.py", "def missing_head")],
        [(1, 1, "src/samt/verifier.py", "def missing")],
        [],
    ):
        assert lapse(results, quoted, state, project) == results
    assert results[0].verdict is Verdict.CONTRADICTED


def test_a_quote_is_matched_whichever_way_its_path_is_spelled(project: Path):
    state = make_state(["src/samt/verifier.py verifies claims"])
    claim = contains("src\\samt\\verifier.py", "return sorted(results)")
    quoted = [(1, 1, "src/samt/verifier.py", "return sorted(results)")]
    [result] = lapse([verify_claim(claim, state, project)], quoted, state, project)
    assert result.verdict is Verdict.UNVERIFIED


def test_a_check_that_already_could_not_look_is_left_as_it_was(project: Path):
    (project / "src" / "samt" / "legacy.py").write_bytes("name = 'caf\xe9'\n".encode("cp1252"))
    claim = contains("src/samt/legacy.py", "a line that was quoted")
    before = verify_claim(claim, EMPTY, project)
    assert before.checks[0].inconclusive
    assert _lapsed(claim, EMPTY, project, _quoted(claim)) == before


def test_lapse_returns_everything_else_untouched_and_in_order(project: Path):
    state = make_state(["src/samt/verifier.py verifies claims"])
    claims = [
        file_exists("src/samt/verifier.py"),
        contains("src/samt/verifier.py", "return sorted(results)"),
        file_exists("src/samt/gone.py"),
    ]
    results = verify(claims, state, project)
    lapsed = lapse(results, _quoted(claims[1]), state, project)
    assert [r.claim for r in lapsed] == claims
    assert lapsed[0] is results[0] and lapsed[2] is results[2]
    assert [r.verdict for r in lapsed] == [Verdict.VERIFIED, Verdict.UNVERIFIED, Verdict.UNVERIFIED]
