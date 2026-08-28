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

from samt.loader import load
from samt.models import Claim, Inputs, Verdict
from samt.proposer import (
    KEY_ENV,
    MODEL,
    MODEL_ENV,
    SYSTEM,
    TOOL_NAME,
    ProposerError,
    build_request,
    chat_completion_body,
    make_client,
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
    }


def test_every_object_in_the_schema_forbids_extra_keys():
    objects = [
        value
        for _, value in _walk({"root": tool_schema()})
        if isinstance(value, dict) and value.get("type") == "object"
    ]
    assert len(objects) >= 4  # Proposal, Claim, and the two evidence types
    assert all(obj.get("additionalProperties") is False for obj in objects)


def test_schema_declares_exactly_the_two_evidence_types():
    consts = {value for key, value in _walk(tool_schema()) if key == "const"}
    assert consts == {"file_exists", "contains"}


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
    claims = propose(text, inputs, client=client)
    assert claims
    assert all(isinstance(each, Claim) for each in claims)
    # The fake sat exactly where the SDK sits: it received the whole wire body.
    assert client.calls == [chat_completion_body(build_request(text, inputs, MODEL))]


@needs_fixture
def test_every_recorded_claim_points_at_a_real_criterion(project):
    _, inputs, text = project
    for each in propose(text, inputs, client=FakeClient(recorded())):
        assert 1 <= each.phase <= len(inputs.phases)
        assert 1 <= each.criterion <= len(inputs.phases[each.phase - 1].criteria)
        assert {e.type for e in each.evidence} <= {"file_exists", "contains"}


@needs_fixture
def test_recorded_claims_flow_through_the_verifier(project):
    root, inputs, text = project
    claims = propose(text, inputs, client=FakeClient(recorded()))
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


# --- rejected on receipt ------------------------------------------------------

REJECTED = {
    "verdict key on a claim": {"claims": [claim(verdict="VERIFIED")]},
    "extra key on the proposal": {"claims": [claim()], "summary": "all good"},
    "evidence type from phase 2": {
        "claims": [claim(evidence=[{"type": "test_passes", "command": "pytest"}])]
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
    (proposed,) = propose(text, inputs, client=FakeClient(tool_call(payload)))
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
                statement="report.py defines render",
                evidence=[{"type": "contains", "path": PLANTED, "text": "def render"}],
                phase=2,
                criterion=1,
            )
        ]
    }
    (proposed,) = propose(text, inputs, client=FakeClient(tool_call(payload)))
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

    claims = propose(text, inputs, client=FakeClient(completion))
    for result in verify(claims, inputs.state, root):
        paths = ", ".join(e.path for e in result.claim.evidence)
        where = f"{result.claim.phase}.{result.claim.criterion}"
        print(f"  {result.verdict.value:12} {where}  {paths}")
