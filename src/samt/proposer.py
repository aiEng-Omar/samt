"""The one place an LLM appears: it proposes claims, and nothing more.

The model is shown the rendered snapshot and the phases of FINAL_RESULT.md and
must answer by calling a single function whose parameter schema is generated
from `models.Claim`. The call goes through OpenRouter's OpenAI-compatible
endpoint with strict function calling, so the provider enforces the schema
while the model writes, and Pydantic enforces it again on receipt. Neither gate
has a field for a verdict, so the model cannot issue one — rule 1 held by
structure, not by a sentence in a prompt.

Boundaries this module keeps, each asserted by a test:

- it never imports `samt.verifier`: proposing and judging live in different
  import graphs;
- it never reads the project's disk: `snapshot.py` looked, and this module only
  forwards what it saw. A claim about a file that does not exist passes through
  untouched and fails downstream, in the verifier, where failing is a verdict
  rather than a guess;
- the API key is read from `OPENROUTER_API_KEY` in exactly one place
  (`make_client`), handed to the SDK, and never logged, chained into an
  exception, or written anywhere.

The provider-specific code is `make_client`, `chat_completion_body` and
`_send`; a second provider is a replacement for those (the ideas list). The
neutral request from `build_request` and the gate in `parse_proposal` do not
know what is on the wire.
"""

import json
import os
import re
from typing import Any

import openai
from openai.types.chat import ChatCompletion
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from samt.models import Claim, Inputs, Verdict

OPENROUTER_URL = "https://openrouter.ai/api/v1"
KEY_ENV = "OPENROUTER_API_KEY"
MODEL_ENV = "SAMT_MODEL"
MODEL = "openai/gpt-4.1-mini"
"""Default model. Cheap, non-reasoning, and `strict` on a function is OpenAI's
own parameter, so on OpenAI models the schema is enforced rather than hinted."""

TOOL_NAME = "propose_claims"
MAX_TOKENS = 16_000

_STRICT = ConfigDict(extra="forbid", frozen=True)


class ProposerError(Exception):
    """No valid proposal could be obtained.

    Credentials, network, a refusal, or a response that does not fit the
    schema. The message is written for the user and never carries the request
    or a credential; the SDK exception, which does carry both, is not chained.
    """


class Proposal(BaseModel):
    """The tool's input: the claims, and nothing else.

    A schema root has to be an object, so the list gets one key around it.
    There is no second key — no summary, no status, nowhere for an opinion.
    """

    model_config = _STRICT

    claims: list[Claim] = Field(min_length=1)


# --- the prompt ---------------------------------------------------------------
#
# Frozen text first, per-run text last, so a cache breakpoint after SYSTEM is a
# one-line change when phase 2 gets there. Nothing below asks for a format: the
# tool is the format. A test asserts the word "json" never appears here, and
# that no verdict name does either — the model is not even shown the vocabulary.

SYSTEM = """\
You examine a software project and propose claims about it. You do not judge \
whether the project has met its goal: a separate program checks every claim you \
make against the files on disk and decides. Your job is to give that program \
things to check.

You are shown the project's goal as numbered phases, each with numbered \
acceptance criteria; what the project's own state file says is already done \
(not yet checked — treat it as a set of assertions to test, not as fact); and \
a listing of the files that actually exist, with the functions and classes \
defined in each Python file.

For every acceptance criterion of every phase, propose one to three claims \
which, if true, would show that criterion is met. Set `phase` and `criterion` \
to the numbers shown. Every claim must carry evidence the checker can test:

- `file_exists` with a path, or
- `contains` with a path and a string that must appear in that file.

Copy paths exactly as they appear in the listing. For `contains`, copy the \
symbol exactly as the outline shows it — `def main`, `class Config` — never a \
bare name. Prefer one specific piece of evidence over several vague ones.

Propose claims even for criteria you believe are not met: name the path where \
the file would have to be, and the check will fail on its own. Do the same for \
each item the state file says is done — a claim that turns out false is more \
useful than one you withheld. Do not describe outcomes, do not say whether a \
claim holds, and do not claim anything you cannot back with a path.
"""

TOOL_DESCRIPTION = (
    "Record the claims you propose about the project, each with evidence a "
    "checker can test against the files on disk."
)


def propose(
    snapshot_text: str,
    inputs: Inputs,
    *,
    client: openai.OpenAI | None = None,
    model: str | None = None,
) -> list[Claim]:
    """Ask the model for claims about the project described by `snapshot_text`.

    `client` exists so tests can stand a fake where the SDK would be; left as
    None, `make_client` builds one from `OPENROUTER_API_KEY`. `model` falls
    back to `SAMT_MODEL`, then to `MODEL`. Raises `ProposerError` for anything
    short of a proposal that fits the schema.
    """
    request = build_request(snapshot_text, inputs, model or os.environ.get(MODEL_ENV) or MODEL)
    payload = _send(request, client)
    return parse_proposal(payload, inputs)


# --- building the request (pure) ---------------------------------------------


def tool_schema() -> dict[str, Any]:
    """The tool's parameter schema: generated from the models, reduced to what
    strict mode accepts."""
    return _strict(Proposal.model_json_schema())


def build_request(snapshot_text: str, inputs: Inputs, model: str = MODEL) -> dict[str, Any]:
    """The one call, as provider-neutral data: what is asked, of whom, with
    which tool. `chat_completion_body` puts it on the wire.

    Pure, so a test can inspect the exact request — and so the request is
    byte-identical for identical inputs, which caching will need later.
    """
    user_text = "\n\n".join(
        [_goal_text(inputs), _done_text(inputs), "# files on disk\n" + snapshot_text]
    )
    return {
        "model": model,
        "max_tokens": MAX_TOKENS,
        "system": SYSTEM,
        "messages": [{"role": "user", "content": user_text}],
        "tools": [
            {
                "name": TOOL_NAME,
                "description": TOOL_DESCRIPTION,
                "strict": True,
                "input_schema": tool_schema(),
            }
        ],
        "tool_choice": {"type": "tool", "name": TOOL_NAME},
    }


def _goal_text(inputs: Inputs) -> str:
    """The phases, numbered the way `Claim.phase` / `Claim.criterion` count."""
    lines = ["# goal"]
    for p, phase in enumerate(inputs.phases, start=1):
        lines.append(f"Phase {p}: {phase.title}")
        lines.extend(
            f"  {p}.{c} {criterion}" for c, criterion in enumerate(phase.criteria, start=1)
        )
    return "\n".join(lines)


def _done_text(inputs: Inputs) -> str:
    """The state file's Done items — shown so the model proposes claims about
    them, which is how a false one gets caught downstream."""
    lines = ["# what PROJECT_STATE.md says is done (not yet checked)"]
    lines.extend(f"- {item}" for item in inputs.state.done)
    if not inputs.state.done:
        lines.append("(nothing)")
    return "\n".join(lines)


# Keywords strict mode does not accept. Each is still enforced by Pydantic when
# the proposal comes back, so dropping them from the wire loses nothing.
_UNSUPPORTED = frozenset(
    {"discriminator", "minLength", "maxLength", "pattern", "minimum", "maximum"}
)


def _strict(schema: dict[str, Any]) -> dict[str, Any]:
    """Reduce a Pydantic JSON schema to the subset strict function calling
    accepts: `oneOf` becomes `anyOf`, `minItems` survives only at 0 or 1, every
    object forbids extra keys, and the keywords in `_UNSUPPORTED` go."""
    out: dict[str, Any] = {}
    for key, value in schema.items():
        if key in _UNSUPPORTED or (key == "minItems" and value > 1):
            continue
        if key == "oneOf":
            key = "anyOf"
        if key in ("$defs", "properties"):
            value = {name: _strict(sub) for name, sub in value.items()}
        elif key in ("anyOf", "allOf"):
            value = [_strict(sub) for sub in value]
        elif key == "items":
            value = _strict(value)
        out[key] = value
    if out.get("type") == "object":
        out["additionalProperties"] = False
    return out


# --- the wire (OpenRouter, OpenAI-compatible) --------------------------------


def chat_completion_body(request: dict[str, Any]) -> dict[str, Any]:
    """The neutral request in chat-completions shape: one strict function,
    forced by `tool_choice`, routed only to providers that honour both.

    `provider.require_parameters` is OpenRouter's own switch: without it a
    provider that does not support `tools` would receive the request anyway
    and silently ignore them.
    """
    return {
        "model": request["model"],
        "max_tokens": request["max_tokens"],
        "messages": [{"role": "system", "content": request["system"]}, *request["messages"]],
        "tools": [
            {
                "type": "function",
                "function": {
                    "name": tool["name"],
                    "description": tool["description"],
                    "parameters": tool["input_schema"],
                    "strict": True,
                },
            }
            for tool in request["tools"]
        ],
        "tool_choice": {"type": "function", "function": {"name": request["tool_choice"]["name"]}},
        "extra_body": {"provider": {"require_parameters": True}},
    }


def make_client() -> openai.OpenAI:
    """The SDK client for OpenRouter, keyed from `OPENROUTER_API_KEY`.

    The only line in Samt that reads the key. A missing key is refused here,
    before any client exists, so nothing can reach the network without one.
    """
    key = os.environ.get(KEY_ENV)
    if not key:
        raise ProposerError(
            f"No OpenRouter credentials found. Set the {KEY_ENV} environment variable."
        )
    return openai.OpenAI(base_url=OPENROUTER_URL, api_key=key)


def _send(request: dict[str, Any], client: openai.OpenAI | None) -> Any:
    """Make the one API call and hand back the function arguments as data.

    The single function in Samt that talks to a model provider. Everything the
    SDK raises becomes a `ProposerError` with a message for the user — and is
    not chained, because the SDK's exceptions hold the request, `Authorization`
    header included.
    """
    if client is None:
        client = make_client()
    try:
        completion = client.chat.completions.create(**chat_completion_body(request))
    except openai.AuthenticationError:
        raise ProposerError(f"OpenRouter rejected the credentials. Check {KEY_ENV}.") from None
    except openai.RateLimitError:
        raise ProposerError("OpenRouter rate limit reached. Wait, then retry.") from None
    except openai.APIStatusError as exc:
        raise ProposerError(_status_message(exc.status_code, exc.message, request["model"])) from None
    except openai.APIConnectionError:
        raise ProposerError("Could not reach OpenRouter. Check the network connection.") from None
    return _tool_input(completion)


def _status_message(status: int, message: str, model: str) -> str:
    """OpenRouter's status codes, in the user's terms."""
    if status == 402:
        return "OpenRouter account has insufficient credits."
    if status == 503:
        return (
            f"No OpenRouter provider offers tools and tool_choice for {model}. "
            f"Set {MODEL_ENV} to another model."
        )
    if status == 502:
        return (
            f"The model behind {model} is down or answered badly. "
            f"Retry, or set {MODEL_ENV} to another model."
        )
    return f"OpenRouter error {status}: {message}"


def _tool_input(completion: ChatCompletion) -> Any:
    """The `propose_claims` call out of the response, or the reason there is none.

    OpenRouter can report a provider failure inside a 200 — on the response
    or on a choice — so both are checked before anything is read.
    """
    error = _embedded_error(completion)
    if error:
        raise ProposerError(f"OpenRouter reported an error: {error}")
    if not completion.choices:
        raise ProposerError("OpenRouter returned no choices.")
    choice = completion.choices[0]
    error = _embedded_error(choice)
    if error:
        raise ProposerError(f"The provider failed mid-request: {error}")
    if choice.finish_reason == "length":
        raise ProposerError(
            f"The model ran out of room ({MAX_TOKENS} tokens) before finishing its proposal."
        )
    if choice.finish_reason == "content_filter":
        raise ProposerError("The model declined to propose (content filter).")
    for call in choice.message.tool_calls or []:
        function = getattr(call, "function", None)
        if function is None or function.name != TOOL_NAME:
            continue
        try:
            return json.loads(function.arguments)
        except json.JSONDecodeError as exc:
            raise ProposerError(
                f"The model returned malformed arguments for {TOOL_NAME}: "
                f"{exc.msg} at position {exc.pos}."
            ) from None
    prose = (choice.message.content or "").strip()
    hint = f": {prose[:200]}" if prose else "."
    raise ProposerError(f"The model answered in prose instead of calling {TOOL_NAME}{hint}")


def _embedded_error(part: Any) -> str | None:
    """An `error` object OpenRouter attached to a 200 response or a choice."""
    extra = getattr(part, "model_extra", None) or {}
    error = extra.get("error")
    if not error:
        return None
    if isinstance(error, dict):
        return str(error.get("message") or error)
    return str(error)


# --- reading the response (pure) ---------------------------------------------

# Any verdict name in a statement means the model tried to decide. Built from
# the enum so a renamed verdict cannot slip past this check.
_VERDICT_WORDS = re.compile(
    r"\b(" + "|".join(re.escape(v.value) for v in Verdict) + r")\b", re.IGNORECASE
)


def parse_proposal(payload: Any, inputs: Inputs) -> list[Claim]:
    """Turn the function arguments into claims, or say precisely why not.

    The schema gate runs first (unknown keys, missing evidence, an evidence type
    not in the table, a payload that is not even an object). Then what a schema
    cannot know: that `phase` and `criterion` point inside this goal, and that
    no statement is a verdict.
    """
    try:
        proposal = Proposal.model_validate(payload)
    except ValidationError as exc:
        problems = "; ".join(
            f"{'.'.join(str(part) for part in error['loc']) or '<root>'}: {error['msg']}"
            for error in exc.errors()
        )
        raise ProposerError(
            f"The model's proposal does not fit the claim schema: {problems}"
        ) from None

    for index, claim in enumerate(proposal.claims):
        where = f"claims[{index}]"
        if claim.phase > len(inputs.phases):
            raise ProposerError(
                f"{where} names phase {claim.phase}, "
                f"but the goal has {len(inputs.phases)} phase(s)."
            )
        criteria = inputs.phases[claim.phase - 1].criteria
        if claim.criterion > len(criteria):
            raise ProposerError(
                f"{where} names criterion {claim.phase}.{claim.criterion}, "
                f"but that phase has {len(criteria)} criteria."
            )
        if _VERDICT_WORDS.search(claim.statement):
            raise ProposerError(
                f"{where} reads like a verdict: {claim.statement!r}. "
                "The model proposes; it does not decide."
            )
    return list(proposal.claims)
