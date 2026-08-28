"""The seven golden projects: known reports, replayed offline from recorded responses.

Each directory here is a complete Samt input -- FINAL_RESULT.md, PROJECT_STATE.md
and source files -- and the CLI runs on it in place. The recorded proposer
response for a project is tests/fixtures/golden/<name>.json; its expected
reports are expected/<name>.txt and expected/<name>.json. Both live outside the
project roots so the snapshot the model sees is only the project.

The first five cover a spread: nothing done, everything done, halfway with an
honest gap, one with a README guess and a command-shaped criterion replayed
WITHOUT --run-tests, and the planted lie -- a Done line naming a file that is
not there. The planted one is the acceptance test of the whole product: it
must come out CONTRADICTED.

Two more are replayed WITH --run-tests and actually run `python -m unittest`
on their own tests/ directory: `tested`, whose suite passes and whose command
criterion is therefore met, and `planted_tests`, whose Done line says the
tests pass while one fails -- the same lie, told about a command. It too must
come out CONTRADICTED.
"""

import json
import os
from pathlib import Path

import pytest
from openai.types.chat import ChatCompletion
from test_cli import use_client
from test_proposer import FakeClient, describe
from typer.testing import CliRunner

from samt.cli import app
from samt.loader import load
from samt.models import Report
from samt.proposer import (
    KEY_ENV,
    MODEL,
    MODEL_ENV,
    build_request,
    chat_completion_body,
    make_client,
    propose,
)
from samt.report import command_shaped
from samt.snapshot import render, take
from samt.verifier import CommandRunner, verify

GOLDEN = Path(__file__).resolve().parent
EXPECTED = GOLDEN / "expected"
FIXTURES = GOLDEN.parent / "fixtures" / "golden"
NAMES = ["fresh", "complete", "midway", "unverifiable", "planted", "tested", "planted_tests"]
EXIT = {"planted": 1, "planted_tests": 1}  # the reports with a CONTRADICTED; the rest exit 0
RUN = {"tested": ["--run-tests"], "planted_tests": ["--run-tests"]}
"""Projects recorded and replayed with commands enabled. The prompt differs
with the flag, so a recording is only valid for the mode it was made in."""
RECORD_COMMAND = "SAMT_RECORD=1 uv run pytest tests/golden -k record -s"
UPDATE_COMMAND = "SAMT_GOLDEN_UPDATE=1 uv run pytest tests/golden"

runner = CliRunner()


def fixture(name: str) -> Path:
    return FIXTURES / f"{name}.json"


def run(monkeypatch, name: str, *args: str):
    """The CLI on the project in place, the SDK client replaced by the recording."""
    if not fixture(name).exists():
        pytest.skip(f"no recorded response for {name}; run: {RECORD_COMMAND}")
    monkeypatch.delenv(KEY_ENV, raising=False)  # a missed seam fails, it does not dial out
    completion = ChatCompletion.model_validate(
        json.loads(fixture(name).read_text(encoding="utf-8"))
    )
    use_client(monkeypatch, FakeClient(completion))
    return runner.invoke(app, [str(GOLDEN / name), *RUN.get(name, []), *args])


def check(name: str, suffix: str, actual: str) -> None:
    """Compare with expected/<name><suffix>; with SAMT_GOLDEN_UPDATE set, rewrite it first."""
    path = EXPECTED / f"{name}{suffix}"
    if os.environ.get("SAMT_GOLDEN_UPDATE"):
        path.parent.mkdir(exist_ok=True)
        path.write_text(actual, encoding="utf-8", newline="\n")
    if not path.exists():
        pytest.fail(f"{path} is missing; review the report, then run: {UPDATE_COMMAND}")
    # Lines, not bytes: git may check the expected file out with CRLF.
    assert actual.splitlines() == path.read_text(encoding="utf-8").splitlines()


# --- the expected reports, exactly ---------------------------------------------------


@pytest.mark.parametrize("name", NAMES)
def test_text_report_is_the_expected_one(monkeypatch, name: str):
    result = run(monkeypatch, name)
    assert result.exit_code == EXIT.get(name, 0), result.stderr
    check(name, ".txt", result.stdout)


@pytest.mark.parametrize("name", NAMES)
def test_json_report_is_the_expected_one(monkeypatch, name: str):
    result = run(monkeypatch, name, "--json")
    assert result.exit_code == EXIT.get(name, 0), result.stderr
    Report.model_validate(json.loads(result.stdout))
    check(name, ".json", result.stdout)


# --- what each project is for --------------------------------------------------------
# Independent of the expected files: a recording that missed the point fails here
# even after SAMT_GOLDEN_UPDATE has rewritten the expected files from it.


def test_fresh_has_nothing_met(monkeypatch):
    result = run(monkeypatch, "fresh")
    assert result.exit_code == 0
    assert result.stdout.startswith("Current phase: 1 of 2 -- Storage")
    assert "Next: 1.1 " in result.stdout
    assert "Verified 0" in result.stdout
    assert "[met]" not in result.stdout
    assert "CONTRADICTED" not in result.stdout  # an empty Done has nothing to lie about


def test_complete_reaches_the_goal(monkeypatch):
    result = run(monkeypatch, "complete")
    assert result.exit_code == 0
    assert result.stdout.startswith("Goal reached: all 2 phases complete")
    assert "Next:" not in result.stdout
    assert "[NOT met]" not in result.stdout
    assert "[unchecked]" not in result.stdout
    assert "CONTRADICTED" not in result.stdout
    data = json.loads(run(monkeypatch, "complete", "--json").stdout)
    assert data["current_phase"] is None
    assert data["next_criterion"] is None


def test_midway_stops_at_the_first_honest_gap(monkeypatch):
    result = run(monkeypatch, "midway")
    assert result.exit_code == 0
    assert result.stdout.startswith("Current phase: 2 of 3 -- Storage")
    assert "Next: 2.2 src/inventory/export.py defines def to_csv" in result.stdout
    assert "[complete]" in result.stdout
    assert "2.1 [met]" in result.stdout
    assert "2.2 [met]" not in result.stdout
    assert "[later]" in result.stdout
    # export.py is missing and no Done line claims it: a gap, not a lie.
    assert "CONTRADICTED" not in result.stdout


def test_unverifiable_is_tagged_not_run_and_the_readme_guess_is_dropped(monkeypatch):
    # Recorded and replayed WITHOUT --run-tests: this project pins what a
    # command criterion looks like when the user has not opted in.
    result = run(monkeypatch, "unverifiable")
    assert result.exit_code == 0
    assert "2.2 [not run: pass --run-tests] pytest tests/ passes with exit code 0" in result.stdout
    assert "Not run (pass --run-tests): 2.2" in result.stdout
    assert "2.2 [met]" not in result.stdout
    assert "CONTRADICTED" not in result.stdout
    # README.md is never outlined, so a `contains` about it is a guess: pruned, or the
    # whole claim dropped, and warned about on stderr either way. Never verified.
    assert "in README.md" in result.stderr, (
        f"the recording never guessed at README.md; re-record it: {RECORD_COMMAND}"
    )


def test_the_planted_lie_is_contradicted(monkeypatch):
    result = run(monkeypatch, "planted")
    lie = load(GOLDEN / "planted").state.done[1]
    assert lie == "src/app/report.py -- render() writes the report"
    assert result.exit_code == 1, (
        f"no CONTRADICTED: the recording must claim file_exists on the planted path; "
        f"re-record it: {RECORD_COMMAND}\n{result.stdout}\n{result.stderr}"
    )
    assert "!!! CONTRADICTED" in result.stdout
    assert result.stdout.index("!!! CONTRADICTED") < result.stdout.index("Phase 1")
    assert f"> {lie}" in result.stdout
    assert "src/app/report.py does not exist" in result.stdout
    assert "CONTRADICTED 1" in result.stdout
    assert "2.2 [met]" in result.stdout  # the truthful Done lines stand
    data = json.loads(run(monkeypatch, "planted", "--json").stdout)
    assert data["contradicted"] == 1
    assert data["contradictions"][0]["contradicted_item"] == lie


def test_a_command_that_passes_meets_its_criterion(monkeypatch):
    result = run(monkeypatch, "tested")
    assert result.exit_code == 0, (
        f"the recording must claim test_passes on 2.1 quoted from the criterion; "
        f"re-record it: {RECORD_COMMAND}\n{result.stdout}\n{result.stderr}"
    )
    assert "2.1 [met] `python -m unittest tests/test_core.py` passes" in result.stdout
    assert "Goal reached" in result.stdout
    assert "Not run" not in result.stdout
    data = json.loads(run(monkeypatch, "tested", "--json").stdout)
    checks = [
        check
        for result in data["phases"][1]["criteria"][0]["results"]
        for check in result["checks"]
    ]
    assert any(check["evidence"]["type"] == "test_passes" and check["ok"] for check in checks)


def test_the_planted_failing_test_is_contradicted(monkeypatch):
    result = run(monkeypatch, "planted_tests")
    lie = load(GOLDEN / "planted_tests").state.done[1]
    assert lie == "tests/test_core.py -- 3 tests pass"
    assert result.exit_code == 1, (
        f"no CONTRADICTED: the recording must claim test_passes on 2.1; "
        f"re-record it: {RECORD_COMMAND}\n{result.stdout}\n{result.stderr}"
    )
    assert "!!! CONTRADICTED" in result.stdout
    assert f"> {lie}" in result.stdout
    assert (
        "`python -m unittest tests/test_core.py` exited 1, expected 0 -- FAILED (failures=1)"
    ) in result.stdout
    assert "CONTRADICTED 1" in result.stdout
    assert "1.1 [met]" in result.stdout  # the truthful Done line stands
    data = json.loads(run(monkeypatch, "planted_tests", "--json").stdout)
    assert data["contradictions"][0]["contradicted_item"] == lie
    assert data["contradictions"][0]["checks"][0]["inconclusive"] is False


def test_the_command_criteria_are_exactly_the_ones_meant_to_be():
    # Elsewhere criteria are written with file and symbol evidence on purpose;
    # these three state a command result, one of them replayed without the flag.
    shaped = {
        (name, p, c)
        for name in NAMES
        for p, phase in enumerate(load(GOLDEN / name).phases, start=1)
        for c, criterion in enumerate(phase.criteria, start=1)
        if command_shaped(criterion)
    }
    assert shaped == {("unverifiable", 2, 2), ("tested", 2, 1), ("planted_tests", 2, 1)}


# --- recording -----------------------------------------------------------------------


@pytest.mark.skipif(
    not os.environ.get("SAMT_RECORD"),
    reason=f"opt-in: hits the network and spends money. Run: {RECORD_COMMAND}",
)
@pytest.mark.parametrize("name", NAMES)
def test_record_fixture(name: str):
    """Not a test of behaviour: one sanctioned live call per golden project.

    Writes the response the replay tests use, before parsing it, so a proposal
    that fails the schema can still be read. Prints the verdicts for review.
    """
    root = GOLDEN / name
    inputs = load(root)
    text = render(take(root))
    model = os.environ.get(MODEL_ENV) or MODEL
    run_tests = name in RUN
    body = chat_completion_body(build_request(text, inputs, model, run_tests=run_tests))
    completion = make_client().chat.completions.create(**body)
    payload = json.dumps(completion.model_dump(mode="json"), indent=2) + "\n"
    assert "sk-or" not in payload
    FIXTURES.mkdir(parents=True, exist_ok=True)
    fixture(name).write_text(payload, encoding="utf-8")
    usage = completion.usage
    tokens = f"{usage.prompt_tokens} in, {usage.completion_tokens} out" if usage else "no usage"
    print(f"\nrecorded {fixture(name)} from {completion.model} ({tokens})")

    proposed = propose(text, inputs, client=FakeClient(completion), run_tests=run_tests)
    command_runner = CommandRunner(root) if run_tests else None
    for result in verify(proposed.claims, inputs.state, root, command_runner):
        paths = ", ".join(describe(e) for e in result.claim.evidence)
        where = f"{result.claim.phase}.{result.claim.criterion}"
        print(f"  {result.verdict.value:12} {where}  {paths}")
    for pruned in proposed.pruned:
        where = f" in {pruned.path}" if pruned.path else ""
        print(f"  pruned       claim {pruned.index}: {pruned.text!r}{where} -- {pruned.reason}")
    for rejected in proposed.rejected:
        print(f"  dropped      claim {rejected.index}: {rejected.reason}")
