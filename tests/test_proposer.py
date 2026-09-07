"""The proposer proposes; these tests check it can do nothing else.

Nothing here touches the network. The one real response lives in
tests/fixtures/proposer_response.json, recorded once by `test_record_fixture`
(opt-in with SAMT_RECORD=1, through OpenRouter) and replayed through a fake
client that stands exactly where the SDK would. Without the fixture the replay
tests skip and say how to record it; everything else runs on hand-written
payloads.

Three groups matter most. The schema tests pin that no field shaped like a
verdict exists for the model to fill. The rejection tests pin that anything
resembling one — or anything malformed — dies on receipt. And the pass-through
tests pin that a claim about a missing file reaches the verifier untouched: the
proposer never looks at the disk, so it cannot pre-judge, and the verdict comes
from where it should.
"""

import json
import os
import sys
from pathlib import Path
from typing import Any

import httpx2
import openai
import pytest
from openai.types.chat import ChatCompletion

from samt.loader import load, parse_final_result
from samt.models import Claim, Inputs, ProjectState, Verdict
from samt.proposer import (
    NOT_QUOTED,
    RUN_OFF,
    KEY_ENV,
    MODEL,
    MODEL_ENV,
    SYSTEM,
    TOOL_NAME,
    ProposerError,
    _quotable,
    build_request,
    chat_completion_body,
    make_client,
    parse_proposal,
    propose,
    tool_schema,
)
from samt.snapshot import render, take
from samt.verifier import verify

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "proposer_response.json"
RECORD_COMMAND = "SAMT_RECORD=1 uv run pytest tests/test_proposer.py -k record -s"
SECRET = "sk-or-v1-TESTSECRET"

# The Done section claims this file; the sample project deliberately lacks it.
PLANTED = "src/app/report.py"

FINAL_RESULT = """\
# FINAL_RESULT — app

## Phase 1 — Data model
- src/app/models.py defines class Claim with a check method

## Phase 2 — Report
- src/app/report.py exists and defines def render
- README.md documents the report command
"""

PROJECT_STATE = f"""\
# PROJECT_STATE — app

## Current phase
Phase 2

## Done
- src/app/models.py — Claim with check()
- {PLANTED} — render() writes the report

## Structure notes
src layout.

## Next step
Wire the CLI.

## Protected rules
See CLAUDE.md.
"""


@pytest.fixture(autouse=True)
def _no_model_override(monkeypatch):
    """The developer's shell must not change what these tests compare against."""
    monkeypatch.delenv(MODEL_ENV, raising=False)


def write(root: Path, path: str, text: str) -> None:
    location = root / path
    location.parent.mkdir(parents=True, exist_ok=True)
    location.write_text(text, encoding="utf-8")


def sample_project(root: Path) -> tuple[Path, Inputs, str]:
    """The project the fixture was recorded against: two phases, one planted lie."""
    write(root, "FINAL_RESULT.md", FINAL_RESULT)
    write(root, "PROJECT_STATE.md", PROJECT_STATE)
    write(root, "src/app/__init__.py", "")
    write(root, "src/app/models.py", "class Claim:\n    def check(self):\n        return True\n")
    write(root, "README.md", "# app\n")
    return root, load(root), render(take(root))


@pytest.fixture
def project(tmp_path: Path) -> tuple[Path, Inputs, str]:
    return sample_project(tmp_path)


class _Completions:
    def __init__(self, completion: ChatCompletion | None, error: Exception | None):
        self.completion = completion
        self.error = error
        self.calls: list[dict[str, Any]] = []

    def create(self, **kwargs: Any) -> ChatCompletion:
        self.calls.append(kwargs)
        if self.error is not None:
            raise self.error
        assert self.completion is not None
        return self.completion


class _Chat:
    def __init__(self, completions: _Completions):
        self.completions = completions


class FakeClient:
    """Stands where `openai.OpenAI(...)` would: same `.chat.completions.create`, no network."""

    def __init__(self, completion: ChatCompletion | None = None, error: Exception | None = None):
        self.chat = _Chat(_Completions(completion, error))

    @property
    def calls(self) -> list[dict[str, Any]]:
        return self.chat.completions.calls


def completion_with(
    message: dict[str, Any],
    finish_reason: str = "tool_calls",
    *,
    choice_extra: dict[str, Any] | None = None,
    top_extra: dict[str, Any] | None = None,
    choices: list[dict[str, Any]] | None = None,
) -> ChatCompletion:
    """A chat completion as OpenRouter would return it, validated by the SDK's type."""
    choice = {
        "index": 0,
        "message": {"role": "assistant", "content": None, **message},
        "finish_reason": finish_reason,
        **(choice_extra or {}),
    }
    body = {
        "id": "gen-test",
        "object": "chat.completion",
        "created": 0,
        "model": MODEL,
        "choices": [choice] if choices is None else choices,
        "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
        **(top_extra or {}),
    }
    return ChatCompletion.model_validate(body)


def raw_tool_call(
    arguments: str, name: str = TOOL_NAME, finish_reason: str = "tool_calls"
) -> ChatCompletion:
    """A tool call whose arguments are whatever string the model produced."""
    call = {"id": "call_test", "type": "function", "function": {"name": name, "arguments": arguments}}
    return completion_with({"tool_calls": [call]}, finish_reason)


def tool_call(payload: Any, name: str = TOOL_NAME, finish_reason: str = "tool_calls") -> ChatCompletion:
    return raw_tool_call(json.dumps(payload), name, finish_reason)


def claim(**overrides: Any) -> dict[str, Any]:
    """A valid claim payload about the sample project, with fields overridden."""
    base = {
        "statement": "src/app/models.py defines Claim",
        "evidence": [{"type": "contains", "path": "src/app/models.py", "text": "class Claim"}],
        "phase": 1,
        "criterion": 1,
    }
    return {**base, **overrides}


def describe(evidence) -> str:
    """One piece of evidence for a recorder's console line: its path, or its command."""
    return getattr(evidence, "path", None) or "`" + " ".join(evidence.argv) + "`"


def recorded() -> ChatCompletion:
    return ChatCompletion.model_validate(json.loads(FIXTURE.read_text(encoding="utf-8")))


def status_error(status: int, message: str = "error") -> openai.APIStatusError:
    """An SDK error for `status`, of the class the SDK itself would raise."""
    request = httpx2.Request("POST", "https://openrouter.ai/api/v1/chat/completions")
    response = httpx2.Response(status, request=request)
    classes = {401: openai.AuthenticationError, 429: openai.RateLimitError}
    return classes.get(status, openai.APIStatusError)(message, response=response, body=None)


needs_fixture = pytest.mark.skipif(
    not FIXTURE.exists(), reason=f"no recorded response; run: {RECORD_COMMAND}"
)


def _walk(schema: Any):
    """Every (key, value) pair in a schema, at any depth."""
    if isinstance(schema, dict):
        for key, value in schema.items():
            yield key, value
            yield from _walk(value)
    elif isinstance(schema, list):
        for item in schema:
            yield from _walk(item)


def _property_names(schema: dict[str, Any]) -> set[str]:
    names: set[str] = set()
    for key, value in _walk(schema):
        if key == "properties":
            names |= set(value)
    return names


# --- the schema is the guardrail ---------------------------------------------


def test_schema_has_no_field_shaped_like_a_verdict():
    verdict_shaped = {"verdict", "status", "ok", "passed", "result", "done", "verified"}
    assert _property_names(tool_schema()).isdisjoint(verdict_shaped)
    text = json.dumps(tool_schema())
    for verdict in Verdict:
        assert verdict.value not in text


def test_schema_property_names_are_exactly_the_claim_contract():
    # Set equality: a new field the model may fill has to be added here on purpose.
    assert _property_names(tool_schema()) == {
        "claims", "statement", "evidence", "phase", "criterion", "type", "path", "text",
        "argv",
    }


def test_every_object_in_the_schema_forbids_extra_keys():
    objects = [
        value
        for _, value in _walk({"root": tool_schema()})
        if isinstance(value, dict) and value.get("type") == "object"
    ]
    assert len(objects) >= 5  # Proposal, Claim, and the three evidence types
    assert all(obj.get("additionalProperties") is False for obj in objects)


def test_schema_declares_exactly_the_three_evidence_types():
    consts = {value for key, value in _walk(tool_schema()) if key == "const"}
    assert consts == {"file_exists", "contains", "test_passes"}


def test_schema_uses_only_keywords_strict_mode_accepts():
    keys = {key for key, _ in _walk(tool_schema())}
    assert keys.isdisjoint(
        {"minLength", "maxLength", "pattern", "minimum", "maximum", "discriminator", "oneOf"}
    )
    assert "anyOf" in keys  # the evidence union survived the rename


def test_schema_requires_phase_and_criterion_on_every_claim():
    claim_schema = tool_schema()["$defs"]["Claim"]
    assert set(claim_schema["required"]) == {"statement", "evidence", "phase", "criterion"}


# --- the request --------------------------------------------------------------


def test_request_forces_one_strict_tool(project):
    _, inputs, text = project
    request = build_request(text, inputs, "some/model")
    (tool,) = request["tools"]
    assert tool["name"] == TOOL_NAME
    assert tool["strict"] is True
    assert tool["input_schema"] == tool_schema()
    assert request["tool_choice"] == {"type": "tool", "name": TOOL_NAME}
    assert request["model"] == "some/model"


def test_prompt_never_asks_for_a_format_or_names_a_verdict(project):
    # The tool is the format. If "json" appears here, the schema has stopped
    # being the guardrail and a sentence has started doing its job.
    _, inputs, text = project
    request = build_request(text, inputs)
    system = request["system"].lower()
    assert "json" not in system
    assert "json" not in request["messages"][0]["content"].lower()
    for verdict in Verdict:
        assert verdict.value.lower() not in system


def test_prompt_carries_every_criterion_the_done_items_and_the_snapshot(project):
    _, inputs, text = project
    user = build_request(text, inputs)["messages"][0]["content"]
    for p, phase in enumerate(inputs.phases, start=1):
        assert phase.title in user
        for c, criterion in enumerate(phase.criteria, start=1):
            assert f"{p}.{c} {criterion}" in user
    for item in inputs.state.done:
        assert item in user
    assert PLANTED in user
    assert text in user


def test_request_is_byte_identical_for_identical_inputs(project):
    _, inputs, text = project
    assert build_request(text, inputs) == build_request(text, inputs)
    assert build_request(text, inputs, run_tests=True) == build_request(
        text, inputs, run_tests=True
    )


# --- test_passes: told only when it may run, kept only when quoted ------------


def test_prompt_names_test_passes_only_when_commands_may_run(project):
    _, inputs, text = project
    off = build_request(text, inputs)["system"]
    on = build_request(text, inputs, run_tests=True)["system"]
    assert "test_passes" not in off
    assert "test_passes" in on
    assert on.startswith(off)  # frozen text first: the paragraph is appended
    assert build_request(text, inputs)["tools"] == build_request(text, inputs, run_tests=True)["tools"]


def test_prompt_with_commands_still_asks_for_no_format_and_names_no_verdict(project):
    _, inputs, text = project
    system = build_request(text, inputs, run_tests=True)["system"].lower()
    assert "json" not in system
    for verdict in Verdict:
        assert verdict.value.lower() not in system


COMMAND_CRITERION = "`pytest tests/` passes with exit code 0"


@pytest.fixture
def command_project(tmp_path: Path) -> tuple[Path, Inputs, str]:
    """The sample project with a command-shaped criterion 2.3."""
    root, _, _ = sample_project(tmp_path)
    write(root, "FINAL_RESULT.md", FINAL_RESULT + f"- {COMMAND_CRITERION}\n")
    return root, load(root), render(take(root))


def command_evidence(*argv: str) -> dict[str, Any]:
    return {"type": "test_passes", "argv": list(argv)}


def test_a_command_quoted_from_its_criterion_is_kept(command_project):
    _, inputs, text = command_project
    payload = {
        "claims": [
            claim(
                statement="the tests pass",
                evidence=[command_evidence("pytest", "tests/")],
                phase=2,
                criterion=3,
            )
        ]
    }
    proposed = parse_proposal(payload, inputs, text, run_tests=True)
    (kept,) = proposed.claims
    assert kept.evidence[0].argv == ("pytest", "tests/")
    assert proposed.pruned == [] and proposed.rejected == []


@pytest.mark.parametrize(
    "argv",
    [
        ("pytest", "tests"),  # a prefix of a token is not the token
        ("pytest", "-x", "tests/"),  # extended
        ("pytest", "tests/", "-q"),  # extended
        ("uv", "run", "pytest", "tests/"),  # wrapped: not what the criterion says
        ("python", "-m", "pytest", "tests/"),
    ],
    ids=lambda argv: " ".join(argv),
)
def test_a_command_not_quoted_word_for_word_is_pruned(command_project, argv):
    _, inputs, text = command_project
    payload = {
        "claims": [
            claim(
                statement="the tests pass",
                evidence=[command_evidence(*argv), exists("src/app/models.py")],
                phase=2,
                criterion=3,
            )
        ]
    }
    proposed = parse_proposal(payload, inputs, text, run_tests=True)
    (kept,) = proposed.claims
    assert [each.type for each in kept.evidence] == ["file_exists"]
    (pruned,) = proposed.pruned
    assert (pruned.path, pruned.text) == (None, " ".join(argv))
    assert pruned.reason == NOT_QUOTED


def test_a_command_under_another_criterion_is_not_quoted(command_project):
    # The command exists in the goal — under 2.3. Attached to 2.1 it is a guess.
    _, inputs, text = command_project
    payload = {
        "claims": [
            claim(
                statement="the tests pass",
                evidence=[command_evidence("pytest", "tests/")],
                phase=2,
                criterion=1,
            )
        ]
    }
    with pytest.raises(ProposerError, match=NOT_QUOTED):
        parse_proposal(payload, inputs, text, run_tests=True)


def test_quoting_ignores_backticks_and_wrapped_whitespace():
    from samt.proposer import _quoted

    assert _quoted("uv run pytest tests/", "`uv run pytest tests/` passes")
    assert _quoted("uv run pytest tests/", "run  `uv run\n  pytest tests/`, green")
    assert not _quoted("pytest tests", "`pytest tests/` passes")
    assert not _quoted("pytest", "`pytest-cov` is installed")
    assert _quoted("pytest", "`pytest` passes")


def test_without_run_tests_every_command_is_pruned_even_when_quoted(command_project):
    # Layer one: the user did not opt in, so nothing reaches the verifier — and
    # the claim that had nothing else is dropped with the reason on it.
    _, inputs, text = command_project
    payload = {
        "claims": [
            claim(
                statement="the tests pass",
                evidence=[command_evidence("pytest", "tests/")],
                phase=2,
                criterion=3,
            ),
            claim(),
        ]
    }
    proposed = parse_proposal(payload, inputs, text)
    assert len(proposed.claims) == 1
    (dropped,) = proposed.rejected
    assert dropped.index == 0
    assert RUN_OFF in dropped.reason and "'pytest tests/'" in dropped.reason
    assert proposed.pruned == []


def test_a_command_off_the_allowlist_fails_the_schema_gate(command_project):
    # Rule 2: not pruned, not rejected by prose — the claim does not parse.
    _, inputs, text = command_project
    payload = {
        "claims": [
            claim(
                statement="x",
                evidence=[command_evidence("rm", "-rf", "tests/")],
                phase=2,
                criterion=3,
            ),
            claim(),
        ]
    }
    proposed = parse_proposal(payload, inputs, text, run_tests=True)
    (dropped,) = proposed.rejected
    assert "allowed test runner" in dropped.reason


# --- the wire shape -----------------------------------------------------------


def test_wire_body_is_one_strict_function_forced_by_tool_choice(project):
    _, inputs, text = project
    body = chat_completion_body(build_request(text, inputs, "some/model"))
    (tool,) = body["tools"]
    assert tool["type"] == "function"
    assert tool["function"]["name"] == TOOL_NAME
    assert tool["function"]["strict"] is True
    assert tool["function"]["parameters"] == tool_schema()
    assert body["tool_choice"] == {"type": "function", "function": {"name": TOOL_NAME}}
    assert body["model"] == "some/model"


def test_wire_body_puts_the_system_prompt_first_and_routes_only_to_capable_providers(project):
    _, inputs, text = project
    request = build_request(text, inputs)
    body = chat_completion_body(request)
    assert body["messages"][0] == {"role": "system", "content": SYSTEM}
    assert body["messages"][1:] == request["messages"]
    assert body["extra_body"]["provider"]["require_parameters"] is True
    assert "thinking" not in json.dumps(body)


# --- replaying the recorded response -----------------------------------------


@needs_fixture
def test_recorded_response_replays_into_claims(project):
    _, inputs, text = project
    client = FakeClient(recorded())
    claims = propose(text, inputs, client=client).claims
    assert claims
    assert all(isinstance(each, Claim) for each in claims)
    # The fake sat exactly where the SDK sits: it received the whole wire body.
    assert client.calls == [chat_completion_body(build_request(text, inputs, MODEL))]


@needs_fixture
def test_every_recorded_claim_points_at_a_real_criterion(project):
    _, inputs, text = project
    for each in propose(text, inputs, client=FakeClient(recorded())).claims:
        assert 1 <= each.phase <= len(inputs.phases)
        assert 1 <= each.criterion <= len(inputs.phases[each.phase - 1].criteria)
        assert {e.type for e in each.evidence} <= {"file_exists", "contains"}


@needs_fixture
def test_recorded_claims_flow_through_the_verifier(project):
    root, inputs, text = project
    claims = propose(text, inputs, client=FakeClient(recorded())).claims
    results = verify(claims, inputs.state, root)
    assert [result.claim for result in results] == claims
    verdicts = {result.verdict for result in results}
    assert Verdict.VERIFIED in verdicts  # models.py really is there
    planted = [
        result
        for result in results
        if any(evidence.path == PLANTED for evidence in result.claim.evidence)
    ]
    # Pinned after recording: the model did claim the planted path, and the
    # verifier must call the lie by its name — the Done line, verbatim.
    assert planted, f"the recorded proposal no longer claims {PLANTED}; re-record it"
    for result in planted:
        assert result.verdict is Verdict.CONTRADICTED
        assert result.contradicted_item == inputs.state.done[1]


# --- one bad claim is dropped, not fatal --------------------------------------


def test_a_bad_claim_is_dropped_and_the_rest_survive(project):
    _, inputs, text = project
    payload = {"claims": [claim(), claim(statement="src/app/models.py is VERIFIED")]}
    proposed = propose(text, inputs, client=FakeClient(tool_call(payload)))
    assert [each.statement for each in proposed.claims] == ["src/app/models.py defines Claim"]
    (dropped,) = proposed.rejected
    assert dropped.index == 1
    assert "verdict" in dropped.reason
    assert dropped.statement == "src/app/models.py is VERIFIED"


def test_a_claim_failing_the_schema_is_dropped_naming_the_field(project):
    _, inputs, text = project
    bad = claim(evidence=[{"type": "http_get", "url": "http://localhost/"}])
    proposed = propose(text, inputs, client=FakeClient(tool_call({"claims": [bad, claim()]})))
    assert len(proposed.claims) == 1
    (dropped,) = proposed.rejected
    assert dropped.index == 0
    assert "evidence" in dropped.reason


def test_a_claim_outside_the_goal_is_dropped_naming_the_criterion(project):
    _, inputs, text = project
    payload = {"claims": [claim(), claim(phase=1, criterion=2)]}
    proposed = propose(text, inputs, client=FakeClient(tool_call(payload)))
    assert len(proposed.claims) == 1
    assert "1.2" in proposed.rejected[0].reason


def test_survivors_keep_their_order(project):
    _, inputs, text = project
    payload = {
        "claims": [
            claim(statement="first"),
            claim(statement="this one is VERIFIED"),
            claim(statement="third"),
        ]
    }
    proposed = propose(text, inputs, client=FakeClient(tool_call(payload)))
    assert [each.statement for each in proposed.claims] == ["first", "third"]
    assert [each.index for each in proposed.rejected] == [1]


def test_a_proposal_with_no_usable_claim_is_an_error_naming_each(project):
    _, inputs, text = project
    payload = {"claims": [claim(statement="this one is VERIFIED"), claim(phase=9)]}
    with pytest.raises(ProposerError) as exc_info:
        propose(text, inputs, client=FakeClient(tool_call(payload)))
    message = str(exc_info.value)
    assert "claims[0]" in message and "verdict" in message
    assert "claims[1]" in message and "phase 9" in message


def test_nothing_is_dropped_from_a_clean_proposal(project):
    _, inputs, text = project
    proposed = propose(text, inputs, client=FakeClient(tool_call({"claims": [claim()]})))
    assert proposed.rejected == []


# --- quoting the goal is not deciding -----------------------------------------
#
# This repository's own FINAL_RESULT.md is the fixture: its Phase 2 criterion
# names all three verdicts, which is what killed the first live run. The rule
# under test: a verdict word is tolerated exactly when the criterion the claim
# is attached to uses that word — per word, per criterion, nowhere else.

REPO = Path(__file__).resolve().parents[1]


def samt_inputs() -> Inputs:
    phases = parse_final_result((REPO / "FINAL_RESULT.md").read_text(encoding="utf-8-sig"))
    state = ProjectState(
        current_phase="Phase 3", done=[], structure_notes="", next_step="", protected_rules=""
    )
    return Inputs(phases=phases, state=state)


def samt_claim(statement: str, phase: int, criterion: int) -> dict[str, Any]:
    return {
        "statement": statement,
        "evidence": [{"type": "file_exists", "path": "src/samt/verifier.py"}],
        "phase": phase,
        "criterion": criterion,
    }


def test_the_repo_goal_really_names_the_verdicts():
    criterion = samt_inputs().phases[1].criteria[0]
    for verdict in Verdict:
        assert verdict.value in criterion


def test_quoting_the_attached_criterion_is_accepted():
    inputs = samt_inputs()
    criterion = inputs.phases[1].criteria[0]
    proposed = parse_proposal({"claims": [samt_claim(criterion, 2, 1)]}, inputs, "")
    assert proposed.rejected == []
    assert proposed.claims[0].statement == criterion


def test_the_same_words_under_another_criterion_are_a_leak():
    inputs = samt_inputs()
    criterion = inputs.phases[1].criteria[0]
    with pytest.raises(ProposerError, match="reads like a verdict"):
        parse_proposal({"claims": [samt_claim(criterion, 1, 1)]}, inputs, "")


def test_a_verdict_asserted_under_a_silent_criterion_is_a_leak():
    payload = {"claims": [samt_claim("src/samt/verifier.py is VERIFIED", 1, 1)]}
    with pytest.raises(ProposerError, match="VERIFIED"):
        parse_proposal(payload, samt_inputs(), "")


def test_the_exemption_is_exactly_the_criterions_vocabulary():
    # The documented cost of the rule: under a criterion that itself says
    # VERIFIED, an asserted VERIFIED passes the gate. Pinned so it is a known
    # property, not an accident — and harmless to the verdict, which the
    # verifier decides and the report prints beside the statement.
    payload = {"claims": [samt_claim("src/samt/verifier.py is VERIFIED", 2, 1)]}
    assert parse_proposal(payload, samt_inputs(), "").rejected == []


def test_the_exemption_is_per_word():
    inputs = samt_inputs()
    phase_3 = inputs.phases[2].criteria[0]
    assert "CONTRADICTED" in phase_3 and "VERIFIED" not in phase_3
    quoting = {"claims": [samt_claim("the planted claim comes out CONTRADICTED", 3, 1)]}
    assert parse_proposal(quoting, inputs, "").rejected == []
    deciding = {"claims": [samt_claim("every claim on it is VERIFIED", 3, 1)]}
    with pytest.raises(ProposerError, match="VERIFIED"):
        parse_proposal(deciding, inputs, "")


def test_quoting_is_case_insensitive_on_both_sides():
    payload = {"claims": [samt_claim("a failed done item yields contradicted", 2, 1)]}
    assert parse_proposal(payload, samt_inputs(), "").rejected == []


# --- guessed evidence is pruned, never verified -------------------------------
#
# The live defect: the model wrote `contains 'import pathlib'` for a file that
# says `from pathlib import ...`. The check failed honestly, and the Done line
# naming the file turned a guess into a false CONTRADICTED. The rule: a
# `contains` string must be a symbol the outline lists under that exact path.


def contains(path: str, text: str) -> dict[str, Any]:
    return {"type": "contains", "path": path, "text": text}


def exists(path: str) -> dict[str, Any]:
    return {"type": "file_exists", "path": path}


def test_the_live_defect_is_pruned_before_the_verifier():
    inputs = samt_inputs()
    snapshot_text = render(take(REPO))
    guessed = samt_claim("verifier.py imports pathlib and the models", 2, 1)
    guessed["evidence"] = [
        contains("src/samt/verifier.py", "import pathlib"),
        contains("src/samt/verifier.py", "import samt.models"),
    ]
    genuine = samt_claim("verifier.py defines verify", 2, 1)
    genuine["evidence"] = [contains("src/samt/verifier.py", "def verify")]
    proposed = parse_proposal({"claims": [guessed, genuine]}, inputs, snapshot_text)
    assert [each.statement for each in proposed.claims] == ["verifier.py defines verify"]
    (dropped,) = proposed.rejected
    assert dropped.index == 0
    assert "outline" in dropped.reason
    assert "'import pathlib' in src/samt/verifier.py" in dropped.reason
    assert "'import samt.models' in src/samt/verifier.py" in dropped.reason
    # A wholly guessed claim is one dropped claim, not a claim plus two prunes.
    assert proposed.pruned == []


def test_a_mixed_claim_keeps_its_checkable_evidence(project):
    _, inputs, text = project
    payload = {
        "claims": [
            claim(
                evidence=[
                    exists("src/app/models.py"),
                    contains("src/app/models.py", "def nothing_like_this"),
                ]
            )
        ]
    }
    proposed = parse_proposal(payload, inputs, text)
    (kept,) = proposed.claims
    assert [each.type for each in kept.evidence] == ["file_exists"]
    (pruned,) = proposed.pruned
    assert (pruned.index, pruned.path, pruned.text) == (0, "src/app/models.py", "def nothing_like_this")
    assert proposed.rejected == []


def test_a_symbol_quoted_under_the_wrong_path_is_pruned(project):
    _, inputs, text = project
    # `def check` is listed under models.py; __init__.py shows nothing.
    payload = {"claims": [claim(evidence=[contains("src/app/__init__.py", "def check")])]}
    with pytest.raises(ProposerError, match="outline"):
        parse_proposal(payload, inputs, text)


def test_an_outline_symbol_matches_despite_backslashes_or_indentation(project):
    _, inputs, text = project
    payload = {
        "claims": [
            claim(
                evidence=[
                    contains("src\\app\\models.py", "  def check"),
                    contains("./src/app/models.py", "class Claim"),
                ]
            )
        ]
    }
    proposed = parse_proposal(payload, inputs, text)
    assert proposed.pruned == []
    assert len(proposed.claims[0].evidence) == 2


def test_a_bare_symbol_name_from_the_outline_is_a_quote_not_a_guess(project):
    # The second live run proposed only bare names — `check`, not `def check`.
    _, inputs, text = project
    payload = {
        "claims": [
            claim(
                evidence=[
                    contains("src/app/models.py", "check"),
                    contains("src/app/models.py", "Claim"),
                ]
            )
        ]
    }
    proposed = parse_proposal(payload, inputs, text)
    assert proposed.pruned == []
    assert len(proposed.claims[0].evidence) == 2


def test_a_bare_name_the_outline_does_not_list_is_still_pruned(project):
    _, inputs, text = project
    payload = {"claims": [claim(evidence=[contains("src/app/models.py", "render")])]}
    with pytest.raises(ProposerError, match="outline"):
        parse_proposal(payload, inputs, text)


def test_file_exists_on_an_unseen_path_is_never_pruned(project):
    _, inputs, text = project
    payload = {"claims": [claim(evidence=[exists("does/not/exist.py")])]}
    proposed = parse_proposal(payload, inputs, text)
    assert proposed.pruned == []
    assert proposed.rejected == []


@needs_fixture
def test_the_recorded_readme_guess_is_dropped_and_the_planted_check_survives(project):
    _, inputs, text = project
    proposed = propose(text, inputs, client=FakeClient(recorded()))
    # README.md is never outlined: `contains 'report'` was a guess about content.
    (dropped,) = proposed.rejected
    assert dropped.index == 2
    assert "outline" in dropped.reason
    # The planted claim lost its guessed `def render` and kept `file_exists`,
    # which is the check that exposes the lie downstream.
    (pruned,) = proposed.pruned
    assert (pruned.index, pruned.text) == (1, "def render")
    planted = proposed.claims[1]
    assert [each.type for each in planted.evidence] == ["file_exists"]
    assert planted.evidence[0].path == PLANTED


# --- rejected on receipt ------------------------------------------------------

REJECTED = {
    "verdict key on a claim": {"claims": [claim(verdict="VERIFIED")]},
    "extra key on the proposal": {"claims": [claim()], "summary": "all good"},
    "evidence type not in the table": {
        "claims": [claim(evidence=[{"type": "http_get", "url": "http://localhost/"}])]
    },
    "free-text evidence": {"claims": [claim(evidence=["I looked, it is fine"])]},
    "no evidence": {"claims": [claim(evidence=[])]},
    "no phase": {"claims": [{k: v for k, v in claim().items() if k != "phase"}]},
    "phase zero": {"claims": [claim(phase=0)]},
    "phase beyond the goal": {"claims": [claim(phase=3)]},
    "criterion beyond the phase": {"claims": [claim(phase=1, criterion=2)]},
    "statement that is a verdict": {
        "claims": [claim(statement="src/app/models.py is VERIFIED")]
    },
    "lower-case verdict": {"claims": [claim(statement="this one is contradicted")]},
    "no claims": {"claims": []},
    "claims not a list": {"claims": claim()},
    "not an object": ["a", "list"],
}


@pytest.mark.parametrize("payload", REJECTED.values(), ids=REJECTED.keys())
def test_a_proposal_that_does_not_fit_is_rejected(project, payload):
    _, inputs, text = project
    with pytest.raises(ProposerError):
        propose(text, inputs, client=FakeClient(tool_call(payload)))


def test_the_rejection_names_the_offending_field(project):
    _, inputs, text = project
    with pytest.raises(ProposerError) as exc_info:
        propose(text, inputs, client=FakeClient(tool_call(REJECTED["verdict key on a claim"])))
    assert "verdict" in str(exc_info.value)


def test_malformed_argument_text_is_rejected(project):
    # Strict mode should make this impossible; the gate does not rely on that.
    _, inputs, text = project
    with pytest.raises(ProposerError, match="malformed"):
        propose(text, inputs, client=FakeClient(raw_tool_call('{"claims": [')))


def test_prose_instead_of_a_tool_call_is_rejected(project):
    _, inputs, text = project
    completion = completion_with({"content": "Everything looks done to me."}, "stop")
    with pytest.raises(ProposerError, match="prose") as exc_info:
        propose(text, inputs, client=FakeClient(completion))
    assert "Everything looks done" in str(exc_info.value)


def test_a_call_to_some_other_tool_is_rejected(project):
    _, inputs, text = project
    with pytest.raises(ProposerError, match=TOOL_NAME):
        propose(text, inputs, client=FakeClient(tool_call({"claims": [claim()]}, name="judge")))


def test_a_content_filter_stop_is_rejected(project):
    _, inputs, text = project
    with pytest.raises(ProposerError, match="declined"):
        propose(text, inputs, client=FakeClient(completion_with({}, "content_filter")))


def test_running_out_of_tokens_is_rejected(project):
    # Truncated arguments might still parse; the finish reason says they are partial.
    _, inputs, text = project
    completion = tool_call({"claims": [claim()]}, finish_reason="length")
    with pytest.raises(ProposerError, match="room"):
        propose(text, inputs, client=FakeClient(completion))


def test_a_provider_error_inside_a_200_is_rejected(project):
    # OpenRouter's documented shape: HTTP 200, error object on the choice.
    _, inputs, text = project
    completion = tool_call(
        {"claims": [claim()]},
    )
    failed = completion_with(
        {"tool_calls": completion.choices[0].message.model_dump()["tool_calls"]},
        "stop",
        choice_extra={"error": {"code": 502, "message": "Provider returned error"}},
    )
    with pytest.raises(ProposerError, match="Provider returned error"):
        propose(text, inputs, client=FakeClient(failed))


def test_a_top_level_error_inside_a_200_is_rejected(project):
    _, inputs, text = project
    completion = completion_with(
        {}, "stop", top_extra={"error": {"code": 429, "message": "Upstream overloaded"}}
    )
    with pytest.raises(ProposerError, match="Upstream overloaded"):
        propose(text, inputs, client=FakeClient(completion))


def test_a_response_with_no_choices_is_rejected(project):
    _, inputs, text = project
    with pytest.raises(ProposerError, match="no choices"):
        propose(text, inputs, client=FakeClient(completion_with({}, choices=[])))


# --- evidence about a missing file passes through ----------------------------


def test_evidence_naming_a_missing_file_passes_through_untouched(project):
    # The proposer does not look at the disk, so it cannot know the file is
    # missing — and must not try. The verifier knows.
    root, inputs, text = project
    payload = {
        "claims": [
            claim(
                statement="the report module exists",
                evidence=[{"type": "file_exists", "path": "does/not/exist.py"}],
                phase=2,
                criterion=1,
            )
        ]
    }
    (proposed,) = propose(text, inputs, client=FakeClient(tool_call(payload))).claims
    assert proposed.evidence[0].path == "does/not/exist.py"
    (result,) = verify([proposed], inputs.state, root)
    assert result.verdict is Verdict.UNVERIFIED


def test_a_claim_about_the_planted_done_item_is_contradicted_downstream(project):
    # The whole pipeline, offline: state says done, the model repeats it as a
    # claim, the disk disagrees, the verifier names the line.
    root, inputs, text = project
    payload = {
        "claims": [
            claim(
                statement="report.py is written",
                evidence=[{"type": "file_exists", "path": PLANTED}],
                phase=2,
                criterion=1,
            )
        ]
    }
    (proposed,) = propose(text, inputs, client=FakeClient(tool_call(payload))).claims
    (result,) = verify([proposed], inputs.state, root)
    assert result.verdict is Verdict.CONTRADICTED
    assert result.contradicted_item is not None
    assert PLANTED in result.contradicted_item


# --- the key ------------------------------------------------------------------


def test_missing_credentials_are_refused_before_any_client_exists(project, monkeypatch):
    monkeypatch.delenv(KEY_ENV, raising=False)
    _, inputs, text = project
    with pytest.raises(ProposerError) as exc_info:
        propose(text, inputs)  # no fake: this must fail before the SDK is touched
    assert KEY_ENV in str(exc_info.value)
    with pytest.raises(ProposerError):
        make_client()


def test_the_wire_body_carries_no_credential(project, monkeypatch):
    monkeypatch.setenv(KEY_ENV, SECRET)
    _, inputs, text = project
    assert SECRET not in json.dumps(chat_completion_body(build_request(text, inputs)))


def test_a_connection_failure_is_a_clear_error_that_leaks_nothing(project, monkeypatch):
    monkeypatch.setenv(KEY_ENV, SECRET)
    _, inputs, text = project
    request = httpx2.Request(
        "POST",
        "https://openrouter.ai/api/v1/chat/completions",
        headers={"Authorization": f"Bearer {SECRET}"},
    )
    error = openai.APIConnectionError(request=request)
    with pytest.raises(ProposerError, match="reach") as exc_info:
        propose(text, inputs, client=FakeClient(error=error))
    assert SECRET not in str(exc_info.value)
    # Not chained: the SDK exception carries the request, headers included.
    assert exc_info.value.__cause__ is None
    assert exc_info.value.__suppress_context__


@pytest.mark.parametrize(
    ("status", "expected"),
    [
        (401, KEY_ENV),
        (402, "credits"),
        (429, "rate limit"),
        (502, MODEL_ENV),
        (503, MODEL_ENV),
        (400, "OpenRouter error 400"),
    ],
)
def test_an_http_status_is_a_clear_error(project, status, expected):
    _, inputs, text = project
    with pytest.raises(ProposerError, match=expected) as exc_info:
        propose(text, inputs, client=FakeClient(error=status_error(status)))
    assert exc_info.value.__cause__ is None


def test_an_unrelated_exception_is_not_swallowed(project):
    # Only the SDK's errors are translated; a bug stays a bug.
    _, inputs, text = project
    with pytest.raises(TypeError, match="unexpected keyword"):
        propose(text, inputs, client=FakeClient(error=TypeError("unexpected keyword")))


@needs_fixture
def test_the_recorded_fixture_holds_no_credential():
    assert "sk-or" not in FIXTURE.read_text(encoding="utf-8")


# --- the model ----------------------------------------------------------------


def test_the_model_defaults_then_env_then_argument(project, monkeypatch):
    _, inputs, text = project
    completion = tool_call({"claims": [claim()]})

    client = FakeClient(completion)
    propose(text, inputs, client=client)
    assert client.calls[0]["model"] == MODEL

    monkeypatch.setenv(MODEL_ENV, "env/model")
    client = FakeClient(completion)
    propose(text, inputs, client=client)
    assert client.calls[0]["model"] == "env/model"

    client = FakeClient(completion)
    propose(text, inputs, client=client, model="arg/model")
    assert client.calls[0]["model"] == "arg/model"


def test_the_proposal_records_the_model_that_was_actually_asked(project, monkeypatch):
    # So a run written down later can say who proposed it. The name comes from
    # what Samt resolved and sent, never from the payload: a model does not get
    # to sign someone else's name.
    _, inputs, text = project
    client = FakeClient(tool_call({"claims": [claim()]}))
    assert propose(text, inputs, client=client).model == MODEL

    monkeypatch.setenv(MODEL_ENV, "env/model")
    client = FakeClient(tool_call({"claims": [claim()]}))
    assert propose(text, inputs, client=client).model == "env/model"


def test_a_goal_with_nothing_to_claim_against_names_no_model(project):
    # No model was asked, so there is no name to record.
    _, inputs, text = project
    stub = inputs.model_copy(
        update={
            "phases": [
                phase.model_copy(update={"criteria": ["TODO: write this"]})
                for phase in inputs.phases
            ]
        }
    )
    assert propose(text, stub).model is None


# --- the boundary -------------------------------------------------------------


def test_importing_the_proposer_pulls_in_no_verifier():
    # Proposing and judging stay in different import graphs, in both directions.
    for module in ("samt.proposer", "samt.verifier"):
        sys.modules.pop(module, None)
    import samt.proposer  # noqa: F401

    assert "samt.verifier" not in sys.modules


# --- recording ----------------------------------------------------------------


@pytest.mark.skipif(
    not os.environ.get("SAMT_RECORD"),
    reason=f"opt-in: hits the network and spends money. Run: {RECORD_COMMAND}",
)
def test_record_fixture(tmp_path: Path):
    """Not a test of behaviour: the one sanctioned live call, through OpenRouter.

    Writes the response the replay tests use. The fixture is written before the
    response is parsed, so a proposal that fails the schema can still be read.
    """
    root, inputs, text = sample_project(tmp_path)
    model = os.environ.get(MODEL_ENV) or MODEL
    body = chat_completion_body(build_request(text, inputs, model))
    completion = make_client().chat.completions.create(**body)
    payload = json.dumps(completion.model_dump(mode="json"), indent=2) + "\n"
    assert "sk-or" not in payload
    FIXTURE.parent.mkdir(exist_ok=True)
    FIXTURE.write_text(payload, encoding="utf-8")
    usage = completion.usage
    tokens = f"{usage.prompt_tokens} in, {usage.completion_tokens} out" if usage else "no usage"
    print(f"\nrecorded {FIXTURE} from {completion.model} ({tokens})")

    claims = propose(text, inputs, client=FakeClient(completion)).claims
    for result in verify(claims, inputs.state, root):
        paths = ", ".join(describe(e) for e in result.claim.evidence)
        where = f"{result.claim.phase}.{result.claim.criterion}"
        print(f"  {result.verdict.value:12} {where}  {paths}")


# --- heads from other languages -------------------------------------------------
#
# The outline now shows heads like `pub fn new` and `func (s *Server) Start`.
# The bare form the gate also accepts is the name at the end of the head — the
# last word, with a JavaScript method's parenthesis dropped.


@pytest.mark.parametrize(
    ("head", "bare"),
    [
        ("def check", "check"),
        ("class Claim", "Claim"),
        ("export function login", "login"),
        ("export default async function* gen", "gen"),
        ("pub(crate) async fn run", "run"),
        ("func (s *Server) Start", "Start"),
        ("impl fmt::Display for Point", "Point"),
        ("constructor(", "constructor"),
        ("static async load", "load"),
    ],
)
def test_the_bare_name_of_a_head_is_its_last_word(head: str, bare: str):
    assert _quotable(frozenset({head})) == {head, bare}


def test_a_head_from_a_typescript_file_is_quotable_whole_or_bare(project):
    root, inputs, _ = project
    (root / "src" / "auth.ts").write_text(
        "export function login(u: string) { return u; }\n", encoding="utf-8"
    )
    text = render(take(root))
    payload = {
        "claims": [
            claim(
                evidence=[
                    contains("src/auth.ts", "export function login"),
                    contains("src/auth.ts", "login"),
                ]
            )
        ]
    }
    proposed = parse_proposal(payload, inputs, text)
    assert proposed.pruned == []
    assert len(proposed.claims[0].evidence) == 2


def test_a_head_the_typescript_outline_does_not_show_is_pruned(project):
    root, inputs, _ = project
    (root / "src" / "auth.ts").write_text(
        "export function login(u: string) { return u; }\n", encoding="utf-8"
    )
    text = render(take(root))
    payload = {"claims": [claim(evidence=[contains("src/auth.ts", "function logout")])]}
    with pytest.raises(ProposerError, match="outline"):
        parse_proposal(payload, inputs, text)
