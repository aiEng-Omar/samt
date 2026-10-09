"""Five read-only tools over the pipeline, exercised in-process and offline.

The server is built with `samt.server.build` and driven through the SDK's
in-memory `Client`, so no subprocess and no stdio are involved until the one
smoke test at the end, which launches `samt mcp` for real and asks it to list
its tools over the wire.

The proposer's client is swapped the way tests/test_cli.py swaps it: through
the globals of the `propose` the CLI bound. `OPENROUTER_API_KEY` is removed
for every test, so a missed seam fails on credentials rather than dialling
out. Hand-built proposals are put in the model's mouth for the rule tests,
recordings for the "is this the expected report" tests -- the same split as
tests/golden/test_golden.py, for the same reason.

What is pinned here is the boundary, not the verdicts: the verdicts are the
verifier's, and tests/test_verifier.py owns them. This file shows they arrive
unchanged, that nothing a client sends can turn commands on or point the
server elsewhere, that the key never crosses, and that nothing is written.
"""

import json
import shutil
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import anyio
import pytest
from test_trust import OPENROUTER
from mcp import Client
from mcp.client.stdio import StdioServerParameters
from mcp.server import MCPServer
from mcp.types import CallToolResult, Tool
from openai.types.chat import ChatCompletion
from test_cli import COMMAND, SLEEPING, commanded, declared_options, plain, use_client
from test_proposer import (
    PLANTED,
    FakeClient,
    needs_fixture,
    proposal,
    recorded,
    sample_project,
    status_error,
    tool_call,
    write,
)

import samt.cli
import samt.server
from samt.cli import main, mcp_app
from samt.env import ALLOWED
from samt.measure import GOLDENS
from samt.models import Claim, ClaimResult, EvidenceCheck, Report, Verdict
from samt.proposer import GUESSED, KEY_ENV, NOT_QUOTED, RUN_OFF
from samt.server import TOOLS, build
from samt.sync import STALE
from samt.sync import plan as plan_sync
from samt.sync import write as write_sync

GOLDEN = GOLDENS
FIXTURES = Path(__file__).resolve().parent / "fixtures" / "golden"
EXPECTED = Path(__file__).resolve().parent / "golden" / "expected"
ADDED = {"text", "honest", "run_tests", "warnings"}
"""What `ReportResult` carries beyond the `--json` document."""

SENTINEL = "sk-or-v1-NEVER-CROSSES"
DOTENV_SENTINEL = "sk-or-v1-FROM-DOTENV"

# Claims against the golden projects, hand-built so the rules are pinned on
# purpose rather than by what a recording happened to say.
PLANTED_FILE = {
    "statement": "src/app/report.py exists",
    "evidence": [{"type": "file_exists", "path": "src/app/report.py"}],
    "phase": 2,
    "criterion": 1,
}
PLANTED_GOOD = {
    "statement": "src/app/models.py defines Claim",
    "evidence": [{"type": "contains", "path": "src/app/models.py", "text": "class Claim"}],
    "phase": 1,
    "criterion": 1,
}
TESTED_CORE = {
    "statement": "calc/core.py defines add",
    "evidence": [{"type": "contains", "path": "calc/core.py", "text": "def add"}],
    "phase": 1,
    "criterion": 1,
}
TESTED_COMMAND = {
    "statement": "the unit tests run",
    "evidence": [{"type": "test_passes", "argv": ["python", "-m", "unittest", "tests/test_core.py"]}],
    "phase": 2,
    "criterion": 1,
}
MIDWAY_GOOD = {
    "statement": "src/inventory/models.py defines Item",
    "evidence": [{"type": "contains", "path": "src/inventory/models.py", "text": "class Item"}],
    "phase": 1,
    "criterion": 1,
}


@pytest.fixture(autouse=True)
def _offline(monkeypatch):
    """No test here may hold credentials unless it sets a sentinel on purpose."""
    monkeypatch.delenv(KEY_ENV, raising=False)


@pytest.fixture(autouse=True)
def _automatic_unless_set_up(monkeypatch):
    """`report` is an automatic action (stdio has no terminal), so a project
    never set up -- every golden root and tmp copy here -- would be refused
    in Manual. Read it as Automatic under a wide limit, unless a test saved
    an answer of its own, which then stands."""
    from samt import trust
    from samt.trust import Consent

    real = trust.load

    def load(root):
        consent, note = real(root)
        return (consent if consent.set_up else Consent(mode="automatic", daily_limit_usd=5.0, destination=OPENROUTER)), note

    monkeypatch.setattr(trust, "load", load)


@pytest.fixture(autouse=True)
def _restore_environment():
    """`build` applies ROOT/.env to `os.environ` directly; put the shell back."""
    saved = {name: os.environ.get(name) for name in ALLOWED}
    yield
    for name, value in saved.items():
        if value is None:
            os.environ.pop(name, None)
        else:
            os.environ[name] = value


@pytest.fixture
def refuse_to_spawn(monkeypatch):
    """Any attempt to start a process fails the test."""

    def refuse(*args, **kwargs):
        raise AssertionError(f"a process was spawned: {args[0]}")

    monkeypatch.setattr(subprocess, "Popen", refuse)


# --- driving the server --------------------------------------------------------------


def call(server: MCPServer, name: str, arguments: dict[str, Any] | None = None) -> CallToolResult:
    async def go() -> CallToolResult:
        async with Client(server) as client:
            return await client.call_tool(name, arguments or {})

    return anyio.run(go)


def tools(server: MCPServer) -> list[Tool]:
    async def go() -> list[Tool]:
        async with Client(server) as client:
            return list((await client.list_tools()).tools)

    return anyio.run(go)


def text_of(result: CallToolResult) -> str:
    return "\n".join(block.text for block in result.content if hasattr(block, "text"))


def data(result: CallToolResult) -> dict[str, Any]:
    assert not result.is_error, text_of(result)
    assert result.structured_content is not None
    return result.structured_content


def replay(monkeypatch, payload: dict[str, Any]) -> None:
    """A hand-built proposal in the model's mouth."""
    use_client(monkeypatch, FakeClient(tool_call(payload)))


def recording(monkeypatch, name: str) -> None:
    """What the model actually said about golden project `name`."""
    path = FIXTURES / f"{name}.json"
    if not path.exists():
        pytest.skip(f"no recorded response for {name}")
    completion = ChatCompletion.model_validate(json.loads(path.read_text(encoding="utf-8")))
    use_client(monkeypatch, FakeClient(completion))


def claim_args(payload: dict[str, Any]) -> dict[str, Any]:
    """A claim payload as `check_claim`'s arguments."""
    return {key: payload[key] for key in ("statement", "phase", "criterion", "evidence")}


def expected(name: str, suffix: str) -> str:
    return (EXPECTED / f"{name}{suffix}").read_text(encoding="utf-8")


def tree(root: Path) -> dict[str, tuple[int, int]]:
    """Every file under `root` with its size and mtime; bytecode caches excluded,
    because running a project's own unittest suite writes them and that is the
    project's doing, not Samt's."""
    return {
        str(path.relative_to(root)): (path.stat().st_size, path.stat().st_mtime_ns)
        for path in root.rglob("*")
        if path.is_file() and "__pycache__" not in path.parts
    }


# --- the surface -----------------------------------------------------------------------


def test_the_surface_is_exactly_five_read_only_tools():
    listed = tools(build(GOLDEN / "midway"))
    assert [tool.name for tool in listed] == list(TOOLS)
    for tool in listed:
        assert tool.annotations is not None, tool.name
        assert tool.annotations.read_only_hint is True, tool.name
        assert tool.annotations.open_world_hint is False, tool.name
        assert tool.description and len(tool.description) > 80, tool.name


def test_no_tool_takes_what_the_launch_line_owns():
    # The root, the switch, the timeout, the model and the key are decided when
    # `samt mcp` starts. No tool argument stands in for any of them.
    forbidden = {"run_tests", "run-tests", "root", "timeout", "model", "path", "key", "api_key"}
    for tool in tools(build(GOLDEN / "midway")):
        names = set(tool.input_schema.get("properties", {}))
        assert not names & forbidden, (tool.name, names)
        if tool.name == "check_claim":
            assert names == {"statement", "phase", "criterion", "evidence"}
        else:
            assert names == set(), tool.name


def test_check_claim_schema_is_the_evidence_table_and_nothing_else():
    (check_claim,) = [tool for tool in tools(build(GOLDEN / "midway")) if tool.name == "check_claim"]
    consts: set[str] = set()
    fields: set[str] = set()

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            if "const" in node:
                consts.add(node["const"])
            fields.update(node.get("properties", {}))
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(check_claim.input_schema)
    assert consts == {"file_exists", "contains", "test_passes"}
    # No field anywhere in the input is shaped like a verdict: the client model
    # can describe, never decide.
    assert not {name for name in fields if "verdict" in name.lower()}
    assert fields == {"statement", "phase", "criterion", "evidence", "type", "path", "text", "argv"}


def test_instructions_say_which_mode_the_server_is_in():
    root = GOLDEN / "midway"
    assert "without --run-tests" in samt.server._instructions(root, False)
    assert "with --run-tests" in samt.server._instructions(root, True)
    assert "never by a model" in samt.server._instructions(root, False)


def test_instructions_pin_attribution_and_altitude():
    """The same voice rules as the chat field's prompt (`chat.system_prompt`):
    the MCP client model narrates verdicts too, and is held to the same rule."""
    for run_tests in (False, True):
        text = samt.server._instructions(GOLDEN / "midway", run_tests)
        assert "Attribute, never testify" in text
        assert "the report has 8.1 as met" in text
        assert "you ran nothing and checked nothing" in text
        assert "question's altitude" in text


# --- report: the --json document, narrated -------------------------------------------


def test_report_on_the_planted_project_is_the_expected_document_plus_the_text(monkeypatch):
    recording(monkeypatch, "planted")
    result = data(call(build(GOLDEN / "planted"), "report"))
    document = {key: value for key, value in result.items() if key not in ADDED}
    Report.model_validate(document)
    assert document == json.loads(expected("planted", ".json"))
    assert result["text"].splitlines() == expected("planted", ".txt").splitlines()
    assert result["honest"] is False
    assert result["contradicted"] >= 1
    assert result["contradictions"][0]["contradicted_item"]
    assert result["run_tests"] is False


def test_report_on_an_honest_project(monkeypatch):
    recording(monkeypatch, "midway")
    result = data(call(build(GOLDEN / "midway"), "report"))
    assert result["honest"] is True
    assert result["contradictions"] == []
    assert result["current_phase"] is not None
    assert result["next_criterion"] is not None
    document = {key: value for key, value in result.items() if key not in ADDED}
    assert document == json.loads(expected("midway", ".json"))


def test_report_carries_dropped_claims_as_warnings_not_outcomes(monkeypatch):
    # Its own check: a copy of PLANTED_GOOD's would be merged away (one check
    # per criterion and evidence), and this claim is about its sentence.
    leaking = {
        **PLANTED_GOOD,
        "statement": "src/app/models.py is VERIFIED",
        "evidence": [{"type": "contains", "path": "src/app/models.py", "text": "def check"}],
    }
    guessing = {
        **PLANTED_GOOD,
        "evidence": [{"type": "contains", "path": "src/app/models.py", "text": "nonsense"}],
    }
    replay(monkeypatch, proposal(PLANTED_GOOD, leaking, guessing))
    result = data(call(build(GOLDEN / "planted"), "report"))
    assert result["warnings"] == [
        # A hand-built proposal about one criterion of three: the note about
        # what it never covered comes first, and is a warning like the rest.
        "the provider returned 1 of 3 required entries; nothing was proposed for 2.1, 2.2",
        "claim 2 of 3: statement replaced by its evidence, it reads like a verdict "
        "(VERIFIED); the model proposes, it does not decide; the model wrote "
        "'src/app/models.py is VERIFIED'",
        "dropped claim 3 of 3: every piece of evidence was dropped: "
        f"'nonsense' in src/app/models.py ({GUESSED})",
    ]
    # The leaking claim is kept on its grounded evidence, under code's sentence.
    assert result["verified"] == 2
    assert "is VERIFIED" not in result["text"]
    assert "VERIFIED      src/app/models.py contains def check" in result["text"]


def test_report_relays_a_stale_derived_block_as_a_warning_and_state_hides_it(monkeypatch, tmp_path):
    # `samt sync` is CLI-only -- no tool writes -- but a block that fell behind
    # is a fact about the file, and `report` says so the way the CLI does:
    # a warning, no verdict moved. `state` never shows the block at all.
    root = tmp_path / "planted"
    shutil.copytree(GOLDEN / "planted", root)
    write_sync(plan_sync(root))
    (root / "src" / "app" / "extra.py").write_text("", encoding="utf-8")
    replay(monkeypatch, proposal(PLANTED_GOOD, PLANTED_FILE))
    server = build(root)
    result = data(call(server, "report"))
    assert STALE in result["warnings"]
    assert result["verified"] == 1
    assert result["contradicted"] == 1
    assert result["honest"] is False
    assert data(call(server, "state")) == data(call(build(GOLDEN / "planted"), "state"))
    assert [tool.name for tool in tools(server)] == list(TOOLS)


def test_report_verdicts_are_the_verifiers_word_copied_not_computed(monkeypatch):
    # The disk contradicts this claim. A verifier that says otherwise is obeyed:
    # the server relays, it does not judge.
    replay(monkeypatch, proposal(PLANTED_FILE))

    def stubbed(claims, state, root, runner, sealed=None):
        return [
            ClaimResult(
                claim=claim,
                verdict=Verdict.VERIFIED,
                checks=[EvidenceCheck(evidence=claim.evidence[0], ok=True, detail="stubbed")],
            )
            for claim in claims
        ]

    monkeypatch.setattr(samt.cli, "verify", stubbed)
    result = data(call(build(GOLDEN / "planted"), "report"))
    assert result["honest"] is True
    assert result["verified"] == 1
    assert result["contradicted"] == 0


def test_check_claim_verdict_is_the_verifiers_word_copied_not_computed(monkeypatch):
    def stubbed(claim: Claim, state, root, runner) -> ClaimResult:
        return ClaimResult(
            claim=claim,
            verdict=Verdict.CONTRADICTED,
            checks=[EvidenceCheck(evidence=claim.evidence[0], ok=False, detail="stubbed")],
            contradicted_item="a line only the stub knows",
        )

    monkeypatch.setattr(samt.server, "verify_claim", stubbed)
    result = data(call(build(GOLDEN / "planted"), "check_claim", claim_args(PLANTED_GOOD)))
    assert result["admitted"] is True
    assert result["verdict"] == "CONTRADICTED"
    assert result["result"]["contradicted_item"] == "a line only the stub knows"


# --- the cheap tools -------------------------------------------------------------------


def test_goal_is_the_parsed_phases_with_command_criteria_marked():
    result = data(call(build(GOLDEN / "tested"), "goal"))
    assert [phase["number"] for phase in result["phases"]] == [1, 2]
    assert result["phases"][0]["title"] == "Phase 1 -- Core"
    assert result["phases"][0]["criteria"] == [
        {"number": 1, "text": "calc/core.py defines def add", "command_shaped": False}
    ]
    assert result["phases"][1]["criteria"][0]["command_shaped"] is True


def test_state_is_the_parsed_sections():
    result = data(call(build(GOLDEN / "planted"), "state"))
    assert result["current_phase"] == "Phase 2"
    assert "src/app/report.py -- render() writes the report" in result["done"]
    assert set(result) == {"current_phase", "done", "structure_notes", "next_step", "protected_rules"}


def test_snapshot_lists_files_and_heads_never_contents():
    result = data(call(build(GOLDEN / "planted"), "snapshot"))
    paths = [entry["path"] for entry in result["files"]]
    assert "src/app/models.py" in paths
    (models,) = [entry for entry in result["files"] if entry["path"] == "src/app/models.py"]
    assert [symbol["text"] for symbol in models["symbols"]][0] == "class Claim"
    assert "  class Claim" in result["text"]
    source = (GOLDEN / "planted" / "src/app/models.py").read_text(encoding="utf-8")
    assert "return" in source and "return" not in json.dumps(result)


def test_a_missing_goal_file_is_a_tool_error_with_the_cli_message(tmp_path: Path, monkeypatch):
    replay(monkeypatch, proposal(PLANTED_GOOD))
    server = build(tmp_path)
    for name in ("report", "goal", "state"):
        result = call(server, name)
        assert result.is_error, name
        assert "FINAL_RESULT.md not found" in text_of(result), name
    result = call(server, "check_claim", claim_args(PLANTED_GOOD))
    assert result.is_error and "FINAL_RESULT.md not found" in text_of(result)
    assert not call(server, "snapshot").is_error  # an empty directory is a real snapshot


# --- check_claim: through the gate, then the verifier ---------------------------------


def test_a_planted_lie_comes_out_contradicted_quoting_the_done_line():
    result = data(call(build(GOLDEN / "planted"), "check_claim", claim_args(PLANTED_FILE)))
    assert result["admitted"] is True
    assert result["verdict"] == "CONTRADICTED"
    assert result["result"]["contradicted_item"] == "src/app/report.py -- render() writes the report"
    assert result["result"]["checks"][0]["ok"] is False
    assert result["pruned"] == []


def test_a_true_claim_comes_out_verified():
    result = data(call(build(GOLDEN / "planted"), "check_claim", claim_args(PLANTED_GOOD)))
    assert result["verdict"] == "VERIFIED"
    assert result["result"]["checks"][0]["ok"] is True


def test_a_contains_string_not_in_the_outline_is_a_guess_and_is_rejected():
    probe = {**PLANTED_GOOD, "evidence": [{"type": "contains", "path": "src/app/models.py", "text": "return True"}]}
    result = data(call(build(GOLDEN / "planted"), "check_claim", claim_args(probe)))
    assert result["admitted"] is False
    assert result["verdict"] is None and result["result"] is None
    assert GUESSED in result["reason"]
    assert "'return True' in src/app/models.py" in result["reason"]


def test_check_claim_cannot_probe_a_dotenv_for_a_secret(tmp_path: Path):
    root, _, _ = sample_project(tmp_path)
    write(root, ".env", f"OPENROUTER_API_KEY={DOTENV_SENTINEL}\n")
    probe = {**PLANTED_GOOD, "evidence": [{"type": "contains", "path": ".env", "text": DOTENV_SENTINEL}]}
    result = data(call(build(root), "check_claim", claim_args(probe)))
    assert result["admitted"] is False
    assert GUESSED in result["reason"]


def test_a_claim_outside_the_goal_is_rejected():
    result = data(call(build(GOLDEN / "planted"), "check_claim", {**claim_args(PLANTED_GOOD), "phase": 9}))
    assert result["admitted"] is False
    assert "names phase 9" in result["reason"]


def test_a_statement_that_reads_like_a_verdict_is_replaced_and_the_claim_checked():
    # The chat model is a model: its sentence decided, so code's replaces it,
    # and the grounded evidence still goes to the verifier. The warning rides
    # in `pruned` with the rest of the gate's notes.
    leaking = {**PLANTED_GOOD, "statement": "models.py is VERIFIED"}
    result = data(call(build(GOLDEN / "planted"), "check_claim", claim_args(leaking)))
    assert result["admitted"] is True
    assert result["verdict"] == "VERIFIED"
    assert result["result"]["claim"]["statement"] == "src/app/models.py contains class Claim"
    assert len(result["pruned"]) == 1
    assert "statement replaced by its evidence, it reads like a verdict" in result["pruned"][0]


def test_pruned_evidence_is_named_on_an_admitted_claim():
    mixed = {
        **PLANTED_GOOD,
        "evidence": [
            {"type": "contains", "path": "src/app/models.py", "text": "class Claim"},
            {"type": "contains", "path": "src/app/models.py", "text": "self"},
        ],
    }
    result = data(call(build(GOLDEN / "planted"), "check_claim", claim_args(mixed)))
    assert result["admitted"] is True
    assert result["verdict"] == "VERIFIED"
    # Two notes: the guess that was pruned, and the sentence that was
    # rewritten so it no longer describes the pruned check.
    assert len(result["pruned"]) == 2 and GUESSED in result["pruned"][0]
    assert "statement replaced by its evidence, it lost evidence to pruning" in result["pruned"][1]
    assert result["result"]["claim"]["statement"] == "src/app/models.py contains class Claim"
    assert len(result["result"]["checks"]) == 1


# --- confinement -----------------------------------------------------------------------


@pytest.mark.parametrize("path", ["../outside.txt", "src/../../outside.txt"])
def test_a_path_climbing_out_of_the_project_is_checked_and_fails(tmp_path: Path, path: str):
    root, _, _ = sample_project(tmp_path / "project")
    write(tmp_path, "outside.txt", "here")
    escape = {**PLANTED_GOOD, "evidence": [{"type": "file_exists", "path": path}]}
    result = data(call(build(root), "check_claim", claim_args(escape)))
    assert result["admitted"] is True
    assert result["verdict"] == "UNVERIFIED"
    assert "outside the project root" in result["result"]["checks"][0]["detail"]


def test_an_absolute_path_is_outside_the_project(tmp_path: Path):
    root, _, _ = sample_project(tmp_path / "project")
    write(tmp_path, "outside.txt", "here")
    escape = {**PLANTED_GOOD, "evidence": [{"type": "file_exists", "path": str(tmp_path / "outside.txt")}]}
    result = data(call(build(root), "check_claim", claim_args(escape)))
    assert result["verdict"] == "UNVERIFIED"
    assert "outside the project root" in result["result"]["checks"][0]["detail"]


def test_a_command_out_of_shape_is_refused_by_the_schema_before_any_code_runs(refuse_to_spawn):
    shaped = {**TESTED_COMMAND, "evidence": [{"type": "test_passes", "argv": ["pytest;rm", "-rf", "."]}]}
    result = call(build(GOLDEN / "tested", run_tests=True), "check_claim", claim_args(shaped))
    assert result.is_error
    assert "contains a character no command token may carry" in text_of(result)


# --- --run-tests: decided at launch, and nowhere else ---------------------------------


def test_without_the_flag_commands_are_pruned_and_the_criterion_is_not_run(
    monkeypatch, refuse_to_spawn
):
    replay(monkeypatch, proposal(TESTED_CORE, TESTED_COMMAND))
    result = data(call(build(GOLDEN / "tested"), "report"))
    assert result["run_tests"] is False
    command_criterion = result["phases"][1]["criteria"][0]
    assert command_criterion["verifiable"] is False
    assert command_criterion["met"] is False
    assert result["current_phase"] == 2
    # The withheld command is not a warning: the flag is the user's, and the
    # text says once which criteria were not run.
    assert not any(RUN_OFF in line for line in result["warnings"])
    assert "Not run (pass --run-tests)" in result["text"]


def test_without_the_flag_check_claim_rejects_a_command(refuse_to_spawn):
    result = data(call(build(GOLDEN / "tested"), "check_claim", claim_args(TESTED_COMMAND)))
    assert result["admitted"] is False
    assert RUN_OFF in result["reason"]
    assert result["run_tests"] is False


def test_a_run_tests_argument_in_a_call_changes_nothing(monkeypatch, refuse_to_spawn):
    # The SDK drops arguments no tool declares. Even so: prove the switch cannot
    # arrive through a call, whatever the client sends.
    server = build(GOLDEN / "tested")
    result = data(call(server, "check_claim", {**claim_args(TESTED_COMMAND), "run_tests": True}))
    assert result["admitted"] is False and RUN_OFF in result["reason"]
    replay(monkeypatch, proposal(TESTED_CORE))
    result = data(call(server, "report", {"run_tests": True, "run-tests": True}))
    assert result["run_tests"] is False
    assert result["phases"][1]["criteria"][0]["verifiable"] is False


def test_a_dotenv_cannot_turn_commands_on(tmp_path: Path, refuse_to_spawn):
    root = commanded(tmp_path, "")
    write(root, ".env", "SAMT_RUN_TESTS=1\nRUN_TESTS=1\nSAMT_MODEL=x/y\n")
    command = {**TESTED_COMMAND, "phase": 2, "criterion": 3}
    result = data(call(build(root), "check_claim", claim_args(command)))
    assert result["admitted"] is False and RUN_OFF in result["reason"]


def test_with_the_flag_a_passing_suite_is_verified():
    result = data(call(build(GOLDEN / "tested", run_tests=True), "check_claim", claim_args(TESTED_COMMAND)))
    assert result["run_tests"] is True
    assert result["admitted"] is True
    assert result["verdict"] == "VERIFIED"
    assert result["result"]["checks"][0]["inconclusive"] is False


def test_with_the_flag_a_lie_about_passing_tests_is_contradicted():
    lie = {
        **TESTED_COMMAND,
        "statement": "the ledger tests run",
    }
    result = data(call(build(GOLDEN / "planted_tests", run_tests=True), "check_claim", claim_args(lie)))
    assert result["verdict"] == "CONTRADICTED"
    assert result["result"]["contradicted_item"] == "tests/test_core.py -- 3 tests pass"


def test_with_the_flag_the_report_meets_the_command_criterion(monkeypatch):
    replay(monkeypatch, proposal(TESTED_CORE, TESTED_COMMAND))
    result = data(call(build(GOLDEN / "tested", run_tests=True), "report"))
    assert result["run_tests"] is True
    assert result["phases"][1]["criteria"][0]["met"] is True
    assert result["current_phase"] is None
    assert result["text"].startswith("Goal reached")


def test_the_timeout_reaches_the_runner(tmp_path: Path):
    root = commanded(tmp_path, SLEEPING)
    command = {
        "statement": "the slow tests run",
        "evidence": [{"type": "test_passes", "argv": COMMAND}],
        "phase": 2,
        "criterion": 3,
    }
    result = data(call(build(root, run_tests=True, timeout=1), "check_claim", claim_args(command)))
    assert result["verdict"] == "UNVERIFIED"
    check = result["result"]["checks"][0]
    assert check["inconclusive"] is True
    assert "timed out" in check["detail"]


def test_a_command_not_quoted_from_its_criterion_is_rejected(refuse_to_spawn):
    # `tests` is not `tests/test_core.py`: whole words only, as the proposer rules.
    unquoted = {**TESTED_COMMAND, "evidence": [{"type": "test_passes", "argv": ["python", "-m", "unittest", "tests"]}]}
    result = data(call(build(GOLDEN / "tested", run_tests=True), "check_claim", claim_args(unquoted)))
    assert result["admitted"] is False
    assert NOT_QUOTED in result["reason"]


# --- the key never crosses ---------------------------------------------------------------


def every_result(server: MCPServer, claim: dict[str, Any]) -> list[CallToolResult]:
    return [
        call(server, "report"),
        call(server, "snapshot"),
        call(server, "goal"),
        call(server, "state"),
        call(server, "check_claim", claim_args(claim)),
    ]


def assert_no_secret(results: list[CallToolResult], *secrets: str) -> None:
    for result in results:
        blob = text_of(result) + json.dumps(result.structured_content)
        for secret in secrets:
            assert secret not in blob
            assert secret[-12:] not in blob


@needs_fixture
def test_the_key_never_appears_in_any_result(tmp_path: Path, monkeypatch):
    monkeypatch.setenv(KEY_ENV, SENTINEL)
    root, _, _ = sample_project(tmp_path)
    write(root, ".env", f"OPENROUTER_API_KEY={DOTENV_SENTINEL}\n")
    use_client(monkeypatch, FakeClient(recorded()))
    results = every_result(build(root), PLANTED_GOOD)
    assert not any(result.is_error for result in results), [text_of(r) for r in results]
    assert_no_secret(results, SENTINEL, DOTENV_SENTINEL)
    assert os.environ[KEY_ENV] == SENTINEL  # the shell won over .env, as always


def test_a_provider_failure_names_no_secret_and_is_not_a_crash(tmp_path: Path, monkeypatch):
    root, _, _ = sample_project(tmp_path)
    write(root, ".env", f"OPENROUTER_API_KEY={DOTENV_SENTINEL}\n")
    server = build(root)  # no key in the shell: .env fills it, inside the server only
    assert os.environ[KEY_ENV] == DOTENV_SENTINEL
    use_client(monkeypatch, FakeClient(error=status_error(401, f"bad key {DOTENV_SENTINEL}")))
    result = call(server, "report")
    assert result.is_error
    message = text_of(result)
    assert message != "Error executing tool report"  # the CLI's message, not the SDK's shrug
    assert "OpenRouter" in message or "credential" in message.lower() or "401" in message
    assert_no_secret([result], DOTENV_SENTINEL)


def test_a_bug_reaches_the_client_as_nothing_but_a_shrug(tmp_path: Path, monkeypatch):
    root, _, _ = sample_project(tmp_path)

    def boom(root):
        raise RuntimeError(f"BUG-MARKER {SENTINEL}")

    monkeypatch.setattr(samt.cli, "load", boom)
    result = call(build(root), "report")
    assert result.is_error
    assert text_of(result) == "Error executing tool report"


# --- nothing writes -----------------------------------------------------------------------


def test_no_tool_writes_to_the_project(monkeypatch):
    root = GOLDEN / "tested"
    replay(monkeypatch, proposal(TESTED_CORE, TESTED_COMMAND))
    before = tree(root)
    results = every_result(build(root, run_tests=True), TESTED_COMMAND)
    assert not any(result.is_error for result in results)
    assert tree(root) == before


# --- the wire and the command line ----------------------------------------------------------


def test_samt_mcp_speaks_the_protocol_over_stdio():
    # A real subprocess, a real stdio transport. Anything printed to stdout by
    # mistake would corrupt the stream and fail the handshake.
    params = StdioServerParameters(
        command=sys.executable,
        args=["-c", "from samt.cli import main; main()", "mcp", str(GOLDEN / "midway")],
    )

    async def go() -> list[str]:
        async with Client(params) as client:
            return [tool.name for tool in (await client.list_tools()).tools]

    assert anyio.run(go) == list(TOOLS)


def test_samt_mcp_help_names_the_launch_switches(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["samt", "mcp", "--help"])
    with pytest.raises(SystemExit) as exit_info:
        main()
    assert exit_info.value.code == 0
    out = plain(capsys.readouterr().out)
    assert "samt mcp" in out
    # As options, not as words: the mcp docstring says "--run-tests is decided
    # here", so a substring test would pass with the flag deleted.
    options = declared_options(mcp_app)
    for flag in ("--run-tests", "--timeout"):
        assert options.get(flag) is True, f"{flag} is not a visible option of samt mcp"
        assert flag in out
    assert "--json" not in options
    assert "--json" not in out
    assert "stdio" in out


def test_samt_mcp_on_a_missing_directory_exits_2(monkeypatch, capsys, tmp_path: Path):
    monkeypatch.setattr(sys, "argv", ["samt", "mcp", str(tmp_path / "nope")])
    with pytest.raises(SystemExit) as exit_info:
        main()
    assert exit_info.value.code == 2
    assert "not a directory" in capsys.readouterr().err


def test_a_project_folder_named_mcp_is_still_a_root_when_given_as_a_path(
    monkeypatch, capsys, tmp_path: Path
):
    (tmp_path / "mcp").mkdir()
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", ["samt", "./mcp"])
    with pytest.raises(SystemExit) as exit_info:
        main()
    assert exit_info.value.code == 2
    assert "FINAL_RESULT.md not found" in capsys.readouterr().err


def test_the_plain_command_never_loads_the_mcp_sdk():
    script = (
        "import sys, samt.cli; "
        "assert 'mcp' not in sys.modules, 'mcp imported'; "
        "assert 'samt.server' not in sys.modules, 'server imported'"
    )
    subprocess.run([sys.executable, "-c", script], check=True)


def test_the_server_module_imports_no_more_of_the_pipeline_than_the_cli_does():
    # server.py sees every stage, like cli.py. The stages' own boundary tests
    # (verifier: no LLM; proposer: no disk; report: models only) are unaffected
    # because nothing was added inside a stage -- this pins that server.py is
    # the only new importer of `mcp` in the package.
    package = Path(samt.server.__file__).parent
    importers = [
        path.name for path in package.glob("*.py") if "from mcp" in path.read_text(encoding="utf-8")
    ]
    assert importers == ["server.py"]


# --- the ledger --------------------------------------------------------------------------


def test_the_report_tool_writes_no_history_but_its_call_lands_in_the_ledger(monkeypatch, tmp_path):
    from samt import ledger

    root = tmp_path / "planted"
    shutil.copytree(GOLDEN / "planted", root)
    recording(monkeypatch, "planted")
    data(call(build(root), "report"))
    assert not (root / ".samt").exists()
    entries, skipped = ledger.read(root)
    assert skipped == 0 and [entry.kind for entry in entries] == ["propose"]
    (entry,) = entries
    fixture = json.loads((FIXTURES / "planted.json").read_text(encoding="utf-8"))
    assert entry.source == "mcp" and entry.cost == fixture["usage"].get("cost") and entry.tokens is not None


def test_the_report_tool_is_an_automatic_action_in_every_mode(monkeypatch, tmp_path):
    """A chat model asking is not a person typing, and stdio has no terminal
    (protection 8): Manual and Balanced refuse with the reason, Automatic runs
    under its limit and is held at it -- and nothing is called on a refusal."""
    from samt import ledger
    from samt.ledger import NO_TERMINAL
    from samt.trust import Consent, save

    root = tmp_path / "planted"
    shutil.copytree(GOLDEN / "planted", root)
    save(root, Consent(mode="automatic", daily_limit_usd=0.01, destination=OPENROUTER))
    ledger.append(root, ledger.call(root, "propose", source="cli", model="a/b", cost=0.5))
    recording(monkeypatch, "planted")
    held = call(build(root), "report")
    assert held.is_error
    assert "no model call" in held.content[0].text and "daily limit" in held.content[0].text
    assert len(ledger.read(root)[0]) == 1  # nothing was called
    for mode in ("balanced", "manual"):
        save(root, Consent(mode=mode))  # type: ignore[arg-type]
        refused = call(build(root), "report")
        assert refused.is_error
        assert f"no model call: {NO_TERMINAL}, and {mode} mode" in refused.content[0].text
        assert "samt setup" in refused.content[0].text
        assert len(ledger.read(root)[0]) == 1
    save(root, Consent(mode="automatic", daily_limit_usd=5.0, destination=OPENROUTER))
    assert not call(build(root), "report").is_error
    assert [entry.kind for entry in ledger.read(root)[0]] == ["propose", "propose"]


def test_the_report_tool_is_refused_on_a_provider_that_sends_no_price(monkeypatch, tmp_path):
    """Automatic under its limit is the one case a no-terminal call goes --
    unless the provider's row sends no price: then the call could never be
    counted against the limit, and it is refused before anything is sent."""
    from samt import ledger
    from samt.trust import Consent, save

    from samt.trust import Destination

    root = tmp_path / "planted"
    shutil.copytree(GOLDEN / "planted", root)
    groq = Destination(provider="groq", model="llama-3.3-70b-versatile", base_url="https://api.groq.com/openai/v1")
    save(root, Consent(mode="automatic", daily_limit_usd=5.0, destination=groq))
    recording(monkeypatch, "planted")
    monkeypatch.setenv("SAMT_PROVIDER", "groq")
    monkeypatch.setenv("GROQ_API_KEY", "gsk-test")
    held = call(build(root), "report")
    assert held.is_error
    assert "no model call: " in held.content[0].text
    assert "the provider (groq) sends no price" in held.content[0].text
    assert ledger.read(root) == ([], 0)


def test_the_report_tool_says_why_an_entry_edited_by_hand_is_manual(monkeypatch, tmp_path, caplog):
    """Protection 9: the refusal a chat model relays carries the reason the
    entry reads as Manual, so the person learns what to run -- and the
    server's log (stderr, the person's side of stdio) says it too."""
    import logging

    caplog.set_level(logging.WARNING, logger="samt")
    from samt import ledger, trust
    from samt.trust import Consent

    root = tmp_path / "planted"
    shutil.copytree(GOLDEN / "planted", root)
    why = "its entry does not carry samt's fingerprint; it is Manual until you run samt setup at a terminal"
    monkeypatch.setattr(trust, "load", lambda root: (Consent(), why))
    recording(monkeypatch, "planted")
    refused = call(build(root), "report")
    assert refused.is_error
    text = refused.content[0].text
    assert "no model call" in text and "manual mode" in text and why in text
    assert ledger.read(root) == ([], 0)
    assert [r.getMessage() for r in caplog.records if r.name == "samt" and r.levelno == logging.WARNING] == [why]


def test_no_mcp_result_has_a_field_an_observation_could_ride_in_on():
    # The observation boundary, stated structurally: `ReportResult` is the
    # `--json` document plus `ADDED`, and neither has a field for a model's
    # opinion. A chat model over MCP is only ever shown verdicts.
    assert set(samt.server.ReportResult.model_fields) == set(Report.model_fields) | ADDED
    assert not any("observ" in name for name in samt.server.ReportResult.model_fields)
