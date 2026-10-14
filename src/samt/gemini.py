"""The Gemini row's wire: Google's native `generateContent` API, by translation.

Every door in Samt builds one neutral chat-completions body
(`proposer.chat_completion_body`, `chat.chat_body`) and reads one
`ChatCompletion` back. Google's OpenAI-compatibility layer takes that body
but documents no way to force one named function -- its page shows
`tool_choice` only as `"auto"` and says unlisted parameters are "silently
ignored", which is what `answered in prose` looks like -- while the native
API documents the forcing: `toolConfig.functionCallingConfig` with mode
`ANY` and `allowedFunctionNames` (ai.google.dev/api/caching, read
2026-10-13; the plan). So this module translates: the
chat-completions body into a `generateContent` body (`request`), the
schema into what the wire takes (`schema`), and the native response back
into the SDK's `ChatCompletion` (`completion`), so nothing above the wire
-- the gate, the probe, the chat, the ledger, the measure's transcripts --
knows which shape went out. The three are pure. The client that carries
them is below, and `proposer.make_client` hands it back for the row whose
`wire` is `gemini`, so `complete`, `Recording` and `listed_models` call it
exactly as they call the SDK's.

What the translation decides, and what it never does:

- A forced call is `{"mode": "ANY", "allowedFunctionNames": [name]}`;
  `"auto"` is `AUTO`, `"none"` is `NONE`. `VALIDATED` is never sent: it
  lets the model answer in prose, so it is not a forcing mode.
- The schema goes as `parametersJsonSchema` with `$defs` inlined and
  `const` written as a one-member `enum`, the keywords both Google pages
  list; `additionalProperties: false` and `anyOf` stay. There is no
  `strict` field on this wire, and the row's word for it is `unknown`.
- Thinking tokens (`thoughtsTokenCount`) are counted inside
  `completion_tokens`, as Google bills them ("Output price (including
  thinking tokens)"), and reported as `reasoning_tokens` beside it, so
  `proposer.usage_of` and the typed price read them as OpenRouter's.
- No cost is ever put on a completion: the response carries none, and
  `cost_of` must say so. No `thinkingConfig` is sent: Samt never tunes a
  model.
- A `thoughtSignature` on a function-call part rides on the tool call as
  the extra field `thought_signature`; the chat's echo carries it back and
  `request` puts it on the part again. Nothing else reads it.
- Nothing here judges: a response is reshaped and handed on; the words a
  failure is said in stay in `proposer.complete`.
"""

import json
import random
import time
from collections.abc import Callable, Mapping
from typing import Any

import httpx2
from openai.types.chat import ChatCompletion

METHOD = "generateContent"
"""The method a call goes to: `POST {base_url}/models/{model}:generateContent`."""

PREFIX = "models/"
"""Google names a model `models/gemini-2.5-flash`; Samt names it bare, and
strips this once wherever a user may have typed it."""

MINTED = "samt-call-"
"""The id a tool call gets when Google sent none: never echoed back as an
`id`, since Google never saw it."""

SIGNATURE = "thought_signature"
"""The extra field on a tool call carrying the part's `thoughtSignature`."""

FORCED = "ANY"
MODES: Mapping[str, str] = {"auto": "AUTO", "none": "NONE", "required": "ANY"}

FILTERED = frozenset(
    {"SAFETY", "RECITATION", "LANGUAGE", "BLOCKLIST", "PROHIBITED_CONTENT", "SPII", "ESCALATION"}
)
"""Finish reasons that are the provider declining: `content_filter` in the
SDK's words, which `tool_arguments` already says."""

ENDED = "STOP"
OUT_OF_ROOM = "MAX_TOKENS"


def model_name(model: str) -> str:
    """`gemini-2.5-flash` for `models/gemini-2.5-flash`, once; a bare name as it is."""
    return model[len(PREFIX) :] if model.startswith(PREFIX) else model


# --- the request ----------------------------------------------------------------------


def request(body: Mapping[str, Any]) -> dict[str, Any]:
    """The chat-completions body as a `generateContent` body: the system
    message as `systemInstruction`, each turn as a `contents` entry, the
    tools as one `functionDeclarations` list, the tool choice as the
    function-calling config, `max_tokens` as `maxOutputTokens`. The model
    is not in the body -- it names the URL -- and neither are `timeout`
    (the client's), `strict` (no field) or `extra_body` (empty on this row)."""
    system: list[str] = []
    contents: list[dict[str, Any]] = []
    names: dict[str, str] = {}
    for message in body["messages"]:
        role = message.get("role")
        if role == "system":
            system.append(str(message.get("content") or ""))
        elif role == "user":
            contents.append({"role": "user", "parts": [{"text": str(message.get("content") or "")}]})
        elif role == "assistant":
            parts: list[dict[str, Any]] = []
            text = message.get("content")
            if text:
                parts.append({"text": str(text)})
            for call in message.get("tool_calls") or []:
                function = call["function"]
                ident = str(call.get("id") or "")
                names[ident] = function["name"]
                part: dict[str, Any] = {
                    "functionCall": {"name": function["name"], "args": _args(function.get("arguments"))}
                }
                if ident and not ident.startswith(MINTED):
                    part["functionCall"]["id"] = ident
                if call.get(SIGNATURE):
                    part["thoughtSignature"] = call[SIGNATURE]
                parts.append(part)
            contents.append({"role": "model", "parts": parts})
        elif role == "tool":
            ident = str(message.get("tool_call_id") or "")
            response: dict[str, Any] = {
                "functionResponse": {
                    "name": names.get(ident, ""),
                    "response": {"content": str(message.get("content") or "")},
                }
            }
            if ident and not ident.startswith(MINTED):
                response["functionResponse"]["id"] = ident
            # Every result for one model turn in one user turn, as Google
            # pairs them.
            if contents and contents[-1]["role"] == "user" and all("functionResponse" in p for p in contents[-1]["parts"]):
                contents[-1]["parts"].append(response)
            else:
                contents.append({"role": "user", "parts": [response]})
        else:
            raise ValueError(f"a message of role {role!r} has no place on the wire")
    out: dict[str, Any] = {"contents": contents}
    if system:
        out["systemInstruction"] = {"parts": [{"text": "\n\n".join(system)}]}
    tools = body.get("tools") or []
    if tools:
        out["tools"] = [
            {
                "functionDeclarations": [
                    {
                        "name": tool["function"]["name"],
                        "description": tool["function"]["description"],
                        "parametersJsonSchema": schema(tool["function"]["parameters"]),
                    }
                    for tool in tools
                ]
            }
        ]
    choice = body.get("tool_choice")
    if choice is not None:
        if isinstance(choice, Mapping):
            config: dict[str, Any] = {"mode": FORCED, "allowedFunctionNames": [choice["function"]["name"]]}
        else:
            config = {"mode": MODES[str(choice)]}
        out["toolConfig"] = {"functionCallingConfig": config}
    if body.get("max_tokens") is not None:
        out["generationConfig"] = {"maxOutputTokens": int(body["max_tokens"])}
    return out


def _args(arguments: Any) -> dict[str, Any]:
    """A call's arguments as the object Google's `args` is; `{}` for none
    or for a string that is not an object (the chat echoes what the model
    sent, and a malformed call is still a turn to answer)."""
    if isinstance(arguments, Mapping):
        return dict(arguments)
    if isinstance(arguments, str) and arguments.strip():
        try:
            loaded = json.loads(arguments)
        except json.JSONDecodeError:
            return {}
        return loaded if isinstance(loaded, dict) else {}
    return {}


# --- the schema -------------------------------------------------------------------------


def schema(parameters: Mapping[str, Any]) -> dict[str, Any]:
    """The strict schema as `parametersJsonSchema`: every `$ref` replaced
    by its `$defs` entry (keys beside the `$ref` kept, the definition's
    under them), `$defs` dropped, and `const: x` written `enum: [x]`.
    Everything else -- `additionalProperties`, `anyOf`, `required`,
    `items`, `minItems`, descriptions -- passes through. A reference to a
    definition being expanded is refused: the wire takes no recursive
    schema, and Samt's has none."""
    definitions = parameters.get("$defs") or {}
    return _inline(parameters, definitions, ())


def _inline(node: Any, definitions: Mapping[str, Any], expanding: tuple[str, ...]) -> Any:
    if isinstance(node, list):
        return [_inline(each, definitions, expanding) for each in node]
    if not isinstance(node, Mapping):
        return node
    if "$ref" in node:
        ref = str(node["$ref"])
        name = ref[len("#/$defs/") :] if ref.startswith("#/$defs/") else None
        if name is None or name not in definitions:
            raise ValueError(f"{ref}: not a definition of this schema")
        if name in expanding:
            raise ValueError(f"{ref} refers to itself; the wire takes no recursive schema")
        merged = {**definitions[name], **{key: value for key, value in node.items() if key != "$ref"}}
        return _inline(merged, definitions, expanding + (name,))
    out: dict[str, Any] = {}
    for key, value in node.items():
        if key == "$defs":
            continue
        if key == "const":
            out["enum"] = [value]
        elif key == "properties" and isinstance(value, Mapping):
            out[key] = {name: _inline(sub, definitions, expanding) for name, sub in value.items()}
        else:
            out[key] = _inline(value, definitions, expanding)
    return out


# --- the response -----------------------------------------------------------------------


def completion(response: Mapping[str, Any], *, model: str, created: int = 0) -> ChatCompletion:
    """The native response as the SDK's object, so every reader of a
    completion reads it unchanged: `responseId` as `id`, `modelVersion` as
    `model`, the first candidate's function-call parts as `tool_calls`
    (`args` dumped to the JSON string `tool_arguments` loads; an `id` Google
    sent kept, else one minted), its text parts joined as `content`
    (thought parts left out), its finish reason in the SDK's four words,
    and `usageMetadata` as `usage` with thinking inside `completion_tokens`
    and beside it as `reasoning_tokens`. No candidate at all is a
    `content_filter` choice naming the block reason, so `complete`'s "no
    choices" never hides a safety block. `created` is the client's clock;
    the function itself keeps none."""
    candidates = response.get("candidates") or []
    texts: list[str] = []
    calls: list[dict[str, Any]] = []
    if candidates:
        candidate = candidates[0] or {}
        parts = (candidate.get("content") or {}).get("parts") or []
        texts = [str(part["text"]) for part in parts if "text" in part and not part.get("thought")]
        for n, part in enumerate(part for part in parts if "functionCall" in part):
            function = part["functionCall"] or {}
            args = function.get("args")
            call: dict[str, Any] = {
                "id": str(function.get("id") or f"{MINTED}{n}"),
                "type": "function",
                "function": {
                    "name": str(function.get("name") or ""),
                    "arguments": json.dumps(args if isinstance(args, Mapping) else {}),
                },
            }
            if part.get("thoughtSignature"):
                call[SIGNATURE] = part["thoughtSignature"]
            calls.append(call)
        reason = str(candidate.get("finishReason") or ENDED)
        if reason == OUT_OF_ROOM:
            finish = "length"
        elif reason in FILTERED:
            finish = "content_filter"
        elif reason in (ENDED, "FINISH_REASON_UNSPECIFIED"):
            finish = "tool_calls" if calls else "stop"
        else:
            finish = "stop"
            texts.append(f"(Gemini finished with {reason})")
    else:
        block = (response.get("promptFeedback") or {}).get("blockReason")
        texts = [f"(Gemini returned no candidate{f': {block}' if block else ''})"]
        finish = "content_filter" if block else "stop"
    message: dict[str, Any] = {"role": "assistant", "content": "\n".join(texts) or None}
    if calls:
        message["tool_calls"] = calls
    body: dict[str, Any] = {
        "id": str(response.get("responseId") or ""),
        "object": "chat.completion",
        "created": created,
        "model": str(response.get("modelVersion") or model),
        "choices": [{"index": 0, "message": message, "finish_reason": finish}],
    }
    usage = _usage(response.get("usageMetadata"))
    if usage is not None:
        body["usage"] = usage
    return ChatCompletion.model_validate(body)


def _usage(meta: Any) -> dict[str, Any] | None:
    """`usageMetadata` in the SDK's shape, thinking counted as output."""
    if not isinstance(meta, Mapping) or not isinstance(meta.get("promptTokenCount"), int):
        return None
    prompt = int(meta.get("promptTokenCount") or 0)
    answered = int(meta.get("candidatesTokenCount") or 0)
    thoughts = int(meta.get("thoughtsTokenCount") or 0)
    total = meta.get("totalTokenCount")
    usage: dict[str, Any] = {
        "prompt_tokens": prompt,
        "completion_tokens": answered + thoughts,
        "total_tokens": int(total) if isinstance(total, int) else prompt + answered + thoughts,
    }
    if thoughts > 0:
        usage["completion_tokens_details"] = {"reasoning_tokens": thoughts}
    return usage


# --- the client ---------------------------------------------------------------------------
#
# What the SDK's client is to every other row, this is to the Gemini row:
# `.chat.completions.create(**body)` and `.models.list()`, the two calls Samt
# makes (`proposer.complete`, `proposer.Recording`, `proposer.listed_models`),
# over one `httpx2.Client` -- the HTTP library the SDK itself depends on --
# with the same timeout, the same request counter (`attempts.sent`, read by
# `proposer.sent`) and the SDK's retry rule written out below, so
# `retries_of` and a `TimedOut`'s attempts mean the same thing on both wires.


class WireError(Exception):
    """A call that failed on this wire, in the shape `proposer.complete`
    reads beside the SDK's own: `status_code` and `message`. Never chained
    into: an `httpx2` exception holds the request, header included."""

    def __init__(self, message: str, *, status: int | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status


class Timeout(WireError):
    """No attempt answered in time (the SDK's `APITimeoutError`)."""


class Authentication(WireError):
    """401, 403, or a 400 whose message names the API key (`AuthenticationError`)."""


class RateLimit(WireError):
    """429 after the retries (`RateLimitError`)."""


class Status(WireError):
    """Any other 4xx or 5xx, or a body that is not JSON (`APIStatusError`)."""


class Connection(WireError):
    """The server could not be reached (`APIConnectionError`)."""


MAX_RETRIES = 2
RETRIED = frozenset({408, 409, 429})
"""The statuses retried, with every 5xx, a timeout and a connection error:
the SDK's list (`openai._base_client._should_retry`)."""
INITIAL_DELAY = 0.5
MAX_DELAY = 8.0
MAX_RETRY_AFTER = 60.0
"""The backoff: `min(0.5 * 2**n, 8)` seconds with a quarter of jitter taken
off, or the server's `retry-after` when it is at most a minute -- the SDK's
`_calculate_retry_timeout`, so a retry here waits as one there would."""

KEY_HEADER = "x-goog-api-key"
"""The key goes in a header and never in the URL (ai.google.dev/gemini-api/docs/api-key)."""


class _Counter:
    """Every HTTP request this client sends, retries included: what the
    request hook `proposer.Attempts` is on the SDK's client."""

    def __init__(self) -> None:
        self.sent = 0

    def __call__(self, request: Any) -> None:
        self.sent += 1


class Listed:
    """One model of the list, as `proposer.parse_listing` reads the SDK's:
    an `id`, the bare name."""

    def __init__(self, ident: str) -> None:
        self.id = ident


class Client:
    """The Gemini row's client. `base_url` is the row's
    (`https://generativelanguage.googleapis.com/v1beta`); `api_key` goes
    into `x-goog-api-key` on every request and nowhere else -- not the
    repr, not an exception, not `raw`. `transport`, `sleep` and `clock`
    exist so a test can run the retry loop with nothing on the network and
    no time passing. `raw` is the last response body as Google sent it,
    for the recording tests alone."""

    def __init__(
        self,
        base_url: str,
        api_key: str,
        *,
        timeout: float = 300.0,
        transport: Any = None,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.time,
        retries: int = MAX_RETRIES,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self._timeout = timeout
        self._sleep = sleep
        self._clock = clock
        self._retries = retries
        self.attempts = _Counter()
        extra: dict[str, Any] = {"transport": transport} if transport is not None else {}
        self._http = httpx2.Client(timeout=timeout, event_hooks={"request": [self.attempts]}, **extra)
        self.raw: Any = None
        self.chat = self
        self.completions = self
        self.models = self

    def __repr__(self) -> str:
        return f"gemini.Client({self.base_url!r})"

    # `.chat.completions.create` --------------------------------------------------------

    def create(self, **body: Any) -> ChatCompletion:
        """One `generateContent` call: the chat-completions body translated,
        posted to `models/{model}:generateContent`, the response translated
        back. A `timeout` in the body is this call's, as the SDK takes it."""
        timeout = body.pop("timeout", None)
        model = model_name(str(body["model"]))
        payload = request(body)
        response = self._send("POST", f"{self.base_url}/models/{model}:{METHOD}", json=payload, timeout=timeout)
        data = self._json(response)
        self.raw = data
        return completion(data, model=model, created=int(self._clock()))

    # `.models.list` -----------------------------------------------------------------------

    def list(self) -> list[Listed]:
        """`GET /models`, every page, as the models that take
        `generateContent`, by bare name."""
        found: list[Listed] = []
        token: str | None = None
        while True:
            params: dict[str, Any] = {"pageSize": 1000}
            if token:
                params["pageToken"] = token
            data = self._json(self._send("GET", f"{self.base_url}/models", params=params))
            self.raw = data  # the last page, as Google sent it (found 2026-10-13: a list recording kept the proposal)
            for model in data.get("models") or []:
                if not isinstance(model, Mapping):
                    continue
                name = model.get("name")
                methods = model.get("supportedGenerationMethods") or ()
                if isinstance(name, str) and name and METHOD in methods:
                    found.append(Listed(model_name(name)))
            next_page = data.get("nextPageToken")
            token = next_page if isinstance(next_page, str) and next_page else None
            if not token:
                return found

    # the wire ------------------------------------------------------------------------------

    def _send(
        self,
        method: str,
        url: str,
        *,
        json: Any = None,
        params: Mapping[str, Any] | None = None,
        timeout: Any = None,
    ) -> httpx2.Response:
        """One request with the SDK's retries: a timeout, a connection
        error, a 408, 409, 429 or 5xx is tried again up to `retries` times
        with the backoff above; the last failure is raised in this module's
        words, never the library's."""
        headers = {KEY_HEADER: self.api_key, "content-type": "application/json"}
        made = 0
        while True:
            failure: WireError | None = None
            response: httpx2.Response | None = None
            try:
                response = self._http.request(
                    method,
                    url,
                    json=json,
                    params=params,
                    headers=headers,
                    timeout=float(timeout) if isinstance(timeout, (int, float)) else self._timeout,
                )
            except httpx2.TimeoutException:
                failure = Timeout("no answer in time")
            except httpx2.TransportError:
                failure = Connection("could not connect")
            if response is not None:
                if response.status_code < 400:
                    return response
                if response.status_code not in RETRIED and response.status_code < 500:
                    raise self._error(response)
                failure = self._error(response)
            assert failure is not None
            if made >= self._retries:
                raise failure
            self._sleep(self._delay(made, response))
            made += 1

    def _delay(self, made: int, response: httpx2.Response | None) -> float:
        """The SDK's backoff: the server's `retry-after` when it names one
        at most a minute long, else exponential from half a second to eight,
        a quarter of jitter taken off."""
        if response is not None:
            header = response.headers.get("retry-after")
            try:
                after = float(header) if header is not None else None
            except ValueError:
                after = None
            if after is not None and 0 < after <= MAX_RETRY_AFTER:
                return after
        return min(INITIAL_DELAY * (2.0**made), MAX_DELAY) * (1 - 0.25 * random.random())

    def _error(self, response: httpx2.Response) -> WireError:
        """The failure a non-2xx is, in this module's classes, its message
        the body's `error.message` with the body's status word beside it."""
        status = response.status_code
        message = _message(response)
        if status in (401, 403) or (status == 400 and "api key" in message.lower()):
            return Authentication(message, status=status)
        if status == 429:
            return RateLimit(message, status=status)
        return Status(message, status=status)

    def _json(self, response: httpx2.Response) -> dict[str, Any]:
        try:
            data = response.json()
        except ValueError:
            raise Status(f"the response was not JSON ({response.text[:80]!r})", status=response.status_code) from None
        if not isinstance(data, dict):
            raise Status("the response was not a JSON object", status=response.status_code)
        return data


def _message(response: httpx2.Response) -> str:
    """`error.message (error.status)` out of a Google error body, else the
    text, cut short."""
    try:
        data = response.json()
    except ValueError:
        return response.text[:200].strip() or f"HTTP {response.status_code}"
    error = data.get("error") if isinstance(data, dict) else None
    if not isinstance(error, dict):
        return response.text[:200].strip() or f"HTTP {response.status_code}"
    message = str(error.get("message") or f"HTTP {response.status_code}")
    word = error.get("status") if isinstance(error.get("status"), str) else error.get("code")
    return f"{message} ({word})" if isinstance(word, str) and word else message
