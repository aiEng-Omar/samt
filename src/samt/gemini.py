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
from collections.abc import Mapping
from typing import Any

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
