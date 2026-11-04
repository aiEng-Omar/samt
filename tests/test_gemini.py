"""The Gemini row's wire (`gemini.py`): the chat-completions body translated
to Google's `generateContent` body and the native response translated back
to the SDK's `ChatCompletion`, so nothing above the wire changes.

Fixtures under tests/fixtures/gemini/ are native responses: the ones with
a `note` are written by hand on the reference's field names and say so;
the ones with a `recorded` date are real, typed by the user at a terminal
(`SAMT_RECORD=1`, tests/test_doctor.py and the recording test below) and
never by a test on its own. Every test here is offline.
"""

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest

from samt import gemini
from samt.gemini import MINTED, SIGNATURE, completion, model_name, request, schema
from samt.proposer import (
    PROBE_TOOL,
    TOOL_NAME,
    ProposerError,
    build_request,
    chat_completion_body,
    cost_of,
    probe_request,
    strict_schema,
    tool_arguments,
    usage_of,
)
from samt.providers import PROVIDERS

from test_proposer import sample_project  # the tests directory is on the path, as every test file imports it

REPO = Path(__file__).resolve().parents[1]
FIXTURES = REPO / "tests" / "fixtures" / "gemini"
GEMINI = PROVIDERS["gemini"]


def fixture(name: str) -> dict[str, Any]:
    return json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))


def native(name: str) -> dict[str, Any]:
    return fixture(name)["response"]


def _walk(node: Any):
    """Every (key, value) pair at any depth."""
    if isinstance(node, dict):
        for key, value in node.items():
            yield key, value
            yield from _walk(value)
    elif isinstance(node, list):
        for item in node:
            yield from _walk(item)


# --- the request ------------------------------------------------------------------------


def test_the_probe_becomes_one_declaration_forced_by_name_with_the_rooms_cap():
    body = chat_completion_body(probe_request("gemini-2.5-flash"), GEMINI)
    out = request(body)
    assert out["contents"] == [{"role": "user", "parts": [{"text": body["messages"][1]["content"]}]}]
    assert out["systemInstruction"] == {"parts": [{"text": body["messages"][0]["content"]}]}
    (declaration,) = out["tools"][0]["functionDeclarations"]
    assert declaration["name"] == PROBE_TOOL and declaration["description"]
    assert declaration["parametersJsonSchema"] == {
        "type": "object",
        "properties": {"ready": {"type": "boolean", "description": "Always true."}},
        "required": ["ready"],
        "additionalProperties": False,
    }
    assert out["toolConfig"] == {"functionCallingConfig": {"mode": "ANY", "allowedFunctionNames": [PROBE_TOOL]}}
    assert out["generationConfig"] == {"maxOutputTokens": body["max_tokens"]}
    assert set(out) == {"contents", "systemInstruction", "tools", "toolConfig", "generationConfig"}


def test_the_proposing_call_carries_the_whole_schema_with_no_ref_defs_const_or_strict(tmp_path: Path):
    _, inputs, text = sample_project(tmp_path)
    body = chat_completion_body(build_request(text, inputs, "gemini-2.5-flash"), GEMINI)
    out = request(body)
    (declaration,) = out["tools"][0]["functionDeclarations"]
    sent = declaration["parametersJsonSchema"]
    keys = {key for key, _ in _walk(sent)}
    assert not keys & {"$ref", "$defs", "const", "strict", "discriminator", "oneOf"}
    assert sent["required"] == list(sent["properties"]) and sent["additionalProperties"] is False
    # One criterion's entry: a list of claims, each the inlined Claim with
    # its evidence union, every evidence type an enum of one.
    first = sent["properties"][sent["required"][0]]
    claim = first["items"]
    assert first["type"] == "array" and claim["type"] == "object" and claim["additionalProperties"] is False
    evidence = claim["properties"]["evidence"]["items"]
    assert "anyOf" in evidence
    types = sorted(variant["properties"]["type"]["enum"] for variant in evidence["anyOf"])
    assert types == [["contains"], ["file_exists"], ["test_passes"]]
    assert out["toolConfig"]["functionCallingConfig"] == {"mode": "ANY", "allowedFunctionNames": [TOOL_NAME]}
    # Nothing of the row's secrets or the SDK's knobs crosses.
    assert "timeout" not in out and "extra_body" not in out and "model" not in out


def test_the_model_names_the_url_not_the_body_and_a_typed_prefix_is_stripped_once():
    assert model_name("gemini-2.5-flash") == "gemini-2.5-flash"
    assert model_name("models/gemini-2.5-flash") == "gemini-2.5-flash"
    assert model_name("models/models/x") == "models/x"
    assert "model" not in request(chat_completion_body(probe_request("models/gemini-2.5-flash"), GEMINI))


def test_the_chats_open_and_closing_turns_are_auto_and_none_over_every_declaration():
    from samt.chat import chat_body

    open_body = request(chat_body("gemini-2.5-flash", "s", [{"role": "user", "content": "where are we?"}], provider=GEMINI))
    assert open_body["toolConfig"] == {"functionCallingConfig": {"mode": "AUTO"}}
    assert [d["name"] for d in open_body["tools"][0]["functionDeclarations"]] == ["report", "goal", "state", "snapshot", "check_claim"]
    closing = request(chat_body("gemini-2.5-flash", "s", [{"role": "user", "content": "?"}], final=True, provider=GEMINI))
    assert closing["toolConfig"] == {"functionCallingConfig": {"mode": "NONE"}}
    assert "required" not in str(closing["toolConfig"])


def test_an_echoed_tool_call_and_its_result_become_a_model_turn_and_a_function_response():
    body = {
        "messages": [
            {"role": "system", "content": "s"},
            {"role": "user", "content": "q"},
            {
                "role": "assistant",
                "content": None,
                "tool_calls": [
                    {"id": "fc-1", "type": "function", "function": {"name": "goal", "arguments": "{}"}, SIGNATURE: "c2ln"},
                    {"id": f"{MINTED}1", "type": "function", "function": {"name": "state", "arguments": '{"a": 1}'}},
                ],
            },
            {"role": "tool", "tool_call_id": "fc-1", "content": "the goal text"},
            {"role": "tool", "tool_call_id": f"{MINTED}1", "content": "the state text"},
            {"role": "assistant", "content": "an answer"},
        ],
        "tools": [],
        "tool_choice": "auto",
        "max_tokens": 10,
    }
    out = request(body)
    assert out["contents"] == [
        {"role": "user", "parts": [{"text": "q"}]},
        {
            "role": "model",
            "parts": [
                {"functionCall": {"name": "goal", "args": {}, "id": "fc-1"}, "thoughtSignature": "c2ln"},
                {"functionCall": {"name": "state", "args": {"a": 1}}},  # a minted id is never sent
            ],
        },
        {
            "role": "user",
            "parts": [
                {"functionResponse": {"name": "goal", "response": {"content": "the goal text"}, "id": "fc-1"}},
                {"functionResponse": {"name": "state", "response": {"content": "the state text"}}},
            ],
        },
        {"role": "model", "parts": [{"text": "an answer"}]},
    ]
    assert "tools" not in out  # none offered, none declared


def test_malformed_echoed_arguments_become_an_empty_object_and_an_unknown_role_is_refused():
    body = {
        "messages": [
            {"role": "assistant", "tool_calls": [{"id": "x", "type": "function", "function": {"name": "f", "arguments": "{not json"}}]},
        ]
    }
    assert request(body)["contents"][0]["parts"][0]["functionCall"]["args"] == {}
    with pytest.raises(ValueError, match="no place on the wire"):
        request({"messages": [{"role": "developer", "content": "x"}]})


# --- the schema -------------------------------------------------------------------------


def test_schema_inlines_definitions_keeps_siblings_and_writes_const_as_enum():
    given = {
        "type": "object",
        "properties": {
            "a": {"$ref": "#/$defs/Leaf", "description": "the first"},
            "b": {"type": "array", "items": {"$ref": "#/$defs/Leaf"}},
            "const": {"type": "string"},  # a property that happens to be called const
        },
        "required": ["a", "b"],
        "additionalProperties": False,
        "$defs": {"Leaf": {"type": "object", "properties": {"kind": {"const": "leaf", "type": "string"}}, "additionalProperties": False}},
    }
    out = schema(given)
    leaf = {"type": "object", "properties": {"kind": {"enum": ["leaf"], "type": "string"}}, "additionalProperties": False}
    assert out == {
        "type": "object",
        "properties": {"a": {**leaf, "description": "the first"}, "b": {"type": "array", "items": leaf}, "const": {"type": "string"}},
        "required": ["a", "b"],
        "additionalProperties": False,
    }
    assert "$defs" in given  # the input is not touched


def test_schema_refuses_a_reference_outside_defs_and_a_recursive_one():
    with pytest.raises(ValueError, match="not a definition"):
        schema({"$ref": "#/components/x", "$defs": {}})
    with pytest.raises(ValueError, match="refers to itself"):
        schema({"$ref": "#/$defs/Node", "$defs": {"Node": {"type": "object", "properties": {"next": {"$ref": "#/$defs/Node"}}}}})


def test_the_two_schema_passes_compose_on_the_wire_claim():
    from samt.proposer import _WireClaim

    strict = strict_schema(_WireClaim.model_json_schema())
    out = schema({"type": "object", "properties": {"claims": {"type": "array", "items": strict}}, "required": ["claims"], "additionalProperties": False, "$defs": strict.get("$defs", {})})
    keys = {key for key, _ in _walk(out)}
    assert not keys & {"$ref", "$defs", "const"}
    assert "additionalProperties" in keys


# --- the response -----------------------------------------------------------------------


def test_a_function_call_part_is_a_tool_call_the_probe_reads_with_thinking_counted_as_output():
    done = completion(native("call"), model="gemini-2.5-flash", created=7)
    assert done.id == "resp-hand-call" and done.model == "gemini-2.5-flash" and done.created == 7
    assert done.object == "chat.completion"
    assert done.choices[0].finish_reason == "tool_calls"
    (call,) = done.choices[0].message.tool_calls
    assert call.id == f"{MINTED}0" and call.function.name == PROBE_TOOL
    assert tool_arguments(done, PROBE_TOOL, out_of_room="x") == {"ready": True}
    assert usage_of(done) == {"in": 120, "out": 49, "reasoning": 40}
    assert done.usage.total_tokens == 169
    assert cost_of(done) is None


def test_a_signature_rides_on_the_tool_call_and_a_thought_part_is_not_content():
    done = completion(native("signature"), model="m")
    (call,) = done.choices[0].message.tool_calls
    assert call.id == "fc-1" and (call.model_extra or {}).get(SIGNATURE) == "c2lnbmF0dXJl"
    assert done.choices[0].message.content is None
    assert usage_of(done) == {"in": 50, "out": 3}
    assert done.model == "gemini-2.5-pro"
    # The dump a transcript keeps carries it too, so a replayed chat echoes it.
    dumped = done.model_dump(mode="json")
    assert dumped["choices"][0]["message"]["tool_calls"][0][SIGNATURE] == "c2lnbmF0dXJl"


def test_prose_where_a_call_was_forced_is_the_prose_error_naming_the_tool():
    done = completion(native("prose"), model="m")
    assert done.choices[0].finish_reason == "stop" and done.choices[0].message.tool_calls is None
    with pytest.raises(ProposerError, match="answered in prose instead of calling confirm_channel: I cannot call a tool here."):
        tool_arguments(done, PROBE_TOOL, out_of_room="x")


def test_max_tokens_is_length_and_the_callers_room_words():
    done = completion(native("max_tokens"), model="m")
    assert done.choices[0].finish_reason == "length"
    assert usage_of(done) == {"in": 30, "out": 256, "reasoning": 256}
    with pytest.raises(ProposerError, match="^the room$"):
        tool_arguments(done, PROBE_TOOL, out_of_room="the room")


@pytest.mark.parametrize("name", ["safety", "blocked"])
def test_a_safety_stop_and_a_blocked_prompt_are_content_filter(name: str):
    done = completion(native(name), model="m")
    assert done.choices[0].finish_reason == "content_filter"
    assert done.choices  # never "no choices": the block reason is the content
    if name == "blocked":
        assert done.choices[0].message.content == "(Gemini returned no candidate: PROHIBITED_CONTENT)"
    with pytest.raises(ProposerError, match="content filter"):
        tool_arguments(done, PROBE_TOOL, out_of_room="x")


def test_a_finish_reason_outside_the_four_words_is_said_in_the_prose_error():
    done = completion(native("malformed"), model="m")
    assert done.choices[0].finish_reason == "stop"
    with pytest.raises(ProposerError, match=r"answered in prose instead of calling confirm_channel: \(Gemini finished with MALFORMED_FUNCTION_CALL\)"):
        tool_arguments(done, PROBE_TOOL, out_of_room="x")


def test_a_response_with_no_usage_has_none_and_a_count_without_a_total_sums():
    none = completion({"candidates": [{"content": {"parts": [{"text": "hi"}]}, "finishReason": "STOP"}]}, model="m")
    assert none.usage is None and usage_of(none) is None and none.id == "" and none.model == "m"
    summed = completion({"candidates": [], "usageMetadata": {"promptTokenCount": 5, "candidatesTokenCount": 2, "thoughtsTokenCount": 1}}, model="m")
    assert summed.usage.total_tokens == 8 and usage_of(summed) == {"in": 5, "out": 3, "reasoning": 1}


def test_every_hand_written_fixture_says_so_and_names_no_key():
    from samt.providers import KEY_NAMES

    for path in sorted(FIXTURES.glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        assert ("note" in data) != ("recorded" in data), path.name  # by hand, or recorded: one or the other
        if "note" in data:
            assert "Not a recording" in data["note"], path.name
        text = path.read_text(encoding="utf-8")
        for name in KEY_NAMES:
            assert name not in text, (path.name, name)


# --- boundaries -------------------------------------------------------------------------


def test_gemini_judges_nothing_and_the_doors_do_not_import_it():
    source = (REPO / "src" / "samt" / "gemini.py").read_text(encoding="utf-8")
    for name in ("verifier", "report", "history", "chat", "doctor", "proposer", "deep", "draft", "seal", "cli"):
        assert f"samt.{name}" not in source and f"import {name}" not in source, name
    assert "VERIFIED" not in source
    import re

    imports = re.compile(r"^\s*(from samt\.gemini import|import samt\.gemini|from samt import [^\n]*\bgemini\b)", re.M)
    for door in ("verifier", "doctor", "chat", "deep", "draft", "seal", "server", "providers", "ledger", "trust", "cli"):
        text = (REPO / "src" / "samt" / f"{door}.py").read_text(encoding="utf-8")
        assert not imports.search(text), door  # the wire is reached through `proposer.make_client` alone
    assert gemini.__doc__ and "never tunes" in gemini.__doc__


# --- the client, over a mock transport ----------------------------------------------------

import httpx2  # noqa: E402

from samt import providers  # noqa: E402
from samt.gemini import KEY_HEADER, Client  # noqa: E402
from samt.proposer import (  # noqa: E402
    KeyRefused,
    Recording,
    TimedOut,
    complete,
    listed_models,
    make_client,
    probe,
    retries_of,
)

SECRET = "gm-TESTSECRET"
BASE = GEMINI.base_url
SELECTION = providers.select({"SAMT_PROVIDER": "gemini", "GEMINI_API_KEY": SECRET})


def scripted(*answers: Any, **options: Any) -> tuple[Client, list[Any], list[float]]:
    """A client over a mock transport: each item answers one HTTP attempt --
    a `(status, body)` or `(status, body, headers)` tuple, an exception the
    transport raises, or a body returned as 200. The requests seen and the
    seconds slept are handed back; the clock stands still."""
    script = list(answers)
    seen: list[Any] = []
    slept: list[float] = []

    def handler(request: Any) -> Any:
        seen.append(request)
        item = script.pop(0)
        if isinstance(item, Exception):
            raise item
        if isinstance(item, tuple):
            status, body, *rest = item
            return httpx2.Response(status, json=body, headers=rest[0] if rest else None)
        return httpx2.Response(200, json=item)

    client = Client(BASE, SECRET, transport=httpx2.MockTransport(handler), sleep=slept.append, clock=lambda: 1_700_000_000, **options)
    return client, seen, slept


def test_create_posts_the_translated_body_with_the_key_in_a_header_and_keeps_the_raw_reply():
    client, seen, slept = scripted(native("call"))
    body = chat_completion_body(probe_request("models/gemini-2.5-flash"), GEMINI)
    done = client.chat.completions.create(**body)
    (sent,) = seen
    assert sent.method == "POST" and str(sent.url) == f"{BASE}/models/gemini-2.5-flash:generateContent"
    assert sent.headers[KEY_HEADER] == SECRET and "authorization" not in sent.headers
    assert "key" not in str(sent.url) and SECRET not in str(sent.url)
    assert json.loads(sent.content) == request(body)
    assert sent.extensions["timeout"]["read"] == 300.0  # the client's, as `make_client` sets it
    assert tool_arguments(done, PROBE_TOOL, out_of_room="x") == {"ready": True} and done.created == 1_700_000_000
    assert client.raw == native("call") and client.attempts.sent == 1 and slept == []
    assert SECRET not in repr(client) and client.api_key == SECRET


def test_a_timeout_in_the_body_is_this_calls_and_never_crosses_the_wire():
    client, seen, _ = scripted(native("call"))
    body = {**chat_completion_body(probe_request("m"), GEMINI), "timeout": 12}
    client.chat.completions.create(**body)
    assert seen[0].extensions["timeout"]["read"] == 12.0
    assert "timeout" not in json.loads(seen[0].content) and body["timeout"] == 12  # the caller's dict is not emptied


def test_retried_statuses_are_tried_twice_more_with_the_sdks_backoff_then_answered():
    client, seen, slept = scripted((429, {"error": {"message": "slow down", "status": "RESOURCE_EXHAUSTED"}}, {"retry-after": "3"}), (503, {}), native("call"))
    done = complete(chat_completion_body(probe_request("m"), GEMINI), client, selection=SELECTION)
    assert len(seen) == 3 and retries_of(done) == 2
    assert slept[0] == 3.0  # the server's retry-after, honoured
    assert 0.75 <= slept[1] <= 1.0  # 0.5 * 2**1, a quarter of jitter taken off at most


def test_retries_exhausted_are_said_in_completes_words_and_never_name_the_key():
    for answers, expected in (
        ([(429, {"error": {"message": "quota", "status": "RESOURCE_EXHAUSTED"}})] * 3, "Google Gemini rate limit reached. Wait, then retry."),
        ([(500, {"error": {"message": "boom", "status": "INTERNAL"}})] * 3, "Google Gemini error 500: boom (INTERNAL)"),
        ([httpx2.ConnectError("refused")] * 3, "Could not reach Google Gemini. Check the network connection."),
    ):
        client, seen, slept = scripted(*answers)
        with pytest.raises(ProposerError) as caught:
            complete(chat_completion_body(probe_request("m"), GEMINI), client, selection=SELECTION)
        assert str(caught.value) == expected and SECRET not in str(caught.value)
        assert len(seen) == 3 and len(slept) == 2 and caught.value.__cause__ is None


def test_a_timeout_on_every_attempt_is_timed_out_with_the_attempts_counted():
    client, seen, _ = scripted(*[httpx2.ReadTimeout("slow")] * 3)
    with pytest.raises(TimedOut) as caught:
        complete({**chat_completion_body(probe_request("m"), GEMINI), "timeout": 7}, client, selection=SELECTION)
    assert caught.value.attempts == 3 and caught.value.limit == 7.0 and len(seen) == 3


@pytest.mark.parametrize(
    ("status", "body", "expected"),
    [
        (401, {"error": {"code": "authentication", "message": "API key not valid"}}, "Google Gemini rejected the credentials. Check GEMINI_API_KEY."),
        (403, {"error": {"code": 403, "message": "forbidden", "status": "PERMISSION_DENIED"}}, "Google Gemini rejected the credentials. Check GEMINI_API_KEY."),
        (400, {"error": {"code": 400, "message": "API key not valid. Please pass a valid API key.", "status": "INVALID_ARGUMENT"}}, "Google Gemini rejected the credentials. Check GEMINI_API_KEY."),
        (404, {"error": {"code": 404, "message": "models/m is not found", "status": "NOT_FOUND"}}, "Google Gemini has no endpoint for m (models/m is not found (NOT_FOUND)). Check the model id in SAMT_MODEL."),
        (402, {"error": {"code": "payment_required", "message": "no credit"}}, "Google Gemini refused the request for lack of credit (402): no credit (payment_required)"),
        (400, {"error": {"code": 400, "message": "Invalid JSON payload", "status": "INVALID_ARGUMENT"}}, "Google Gemini error 400: Invalid JSON payload (INVALID_ARGUMENT)"),
    ],
)
def test_a_4xx_is_not_retried_and_is_said_as_the_sdks_would_be(status: int, body: dict[str, Any], expected: str):
    client, seen, slept = scripted((status, body))
    with pytest.raises(ProposerError) as caught:
        complete(chat_completion_body(probe_request("m"), GEMINI), client, selection=SELECTION)
    assert str(caught.value) == expected
    assert len(seen) == 1 and slept == []


def test_a_reply_that_is_not_json_is_a_status_error_not_a_crash():
    def handler(request: Any) -> Any:
        return httpx2.Response(200, text="<html>sorry</html>")

    client = Client(BASE, SECRET, transport=httpx2.MockTransport(handler), sleep=lambda s: None)
    with pytest.raises(ProposerError, match=r"Google Gemini error 200: the response was not JSON"):
        complete(chat_completion_body(probe_request("m"), GEMINI), client, selection=SELECTION)


def test_the_error_words_are_the_bodys_message_and_status_word_in_either_shape():
    def message(status: int, body: Any = None, text: str | None = None) -> str:
        response = httpx2.Response(status, json=body) if text is None else httpx2.Response(status, text=text)
        return gemini._message(response)

    assert message(404, {"error": {"code": 404, "message": "m", "status": "NOT_FOUND"}}) == "m (NOT_FOUND)"
    assert message(404, {"error": {"code": "model_not_found", "message": "m"}}) == "m (model_not_found)"
    assert message(500, {"error": {"message": "m"}}) == "m"
    assert message(502, text="bad gateway") == "bad gateway"
    assert message(503, text="") == "HTTP 503"


def test_the_list_follows_every_page_and_keeps_generatecontent_models_by_bare_name():
    first = {
        "models": [
            {"name": "models/gemini-2.5-flash", "supportedGenerationMethods": ["generateContent", "countTokens"]},
            {"name": "models/embedding-001", "supportedGenerationMethods": ["embedContent"]},
            {"name": "models/no-methods"},
        ],
        "nextPageToken": "page-2",
    }
    second = {"models": [{"name": "models/gemini-2.5-pro", "supportedGenerationMethods": ["generateContent"]}]}
    client, seen, _ = scripted(first, second)
    client.lists_models = True  # the conftest's seam lets a double that says so be read
    found = client.models.list()
    assert [each.id for each in found] == ["gemini-2.5-flash", "gemini-2.5-pro"]
    assert seen[0].method == "GET" and seen[0].url.path == "/v1beta/models" and seen[0].url.params["pageSize"] == "1000"
    assert "pageToken" not in seen[0].url.params and seen[1].url.params["pageToken"] == "page-2"
    assert all(sent.headers[KEY_HEADER] == SECRET and "key" not in sent.url.params for sent in seen)
    assert client.raw == second  # the last page as Google sent it, so a list recording records the list
    listing = listed_models(_listing_client(first, second), GEMINI)
    assert listing is not None and listing.ids == frozenset({"gemini-2.5-flash", "gemini-2.5-pro"})
    assert listing.tools is None and listing.prices is None  # Google's list says nothing of tools or prices
    assert listing.shows("gemini-2.5-pro") and not listing.shows("embedding-001")


def _listing_client(*pages: Any) -> Client:
    client, _, _ = scripted(*pages)
    client.lists_models = True
    return client


def test_a_list_refused_is_key_refused_and_a_list_that_fails_is_none():
    with pytest.raises(KeyRefused):
        listed_models(_listing_client((401, {"error": {"message": "bad key"}})), GEMINI)
    assert listed_models(_listing_client(*[(500, {})] * 3), GEMINI) is None
    assert listed_models(_listing_client({"models": []}), GEMINI) is None


def test_make_client_hands_back_the_native_client_on_the_row_and_the_sdks_elsewhere(monkeypatch):
    import openai

    monkeypatch.setenv("SAMT_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", SECRET)
    client = make_client()
    assert isinstance(client, Client) and client.base_url == BASE and client.api_key == SECRET
    assert SECRET not in repr(client)
    monkeypatch.setenv("SAMT_PROVIDER", "openai")
    monkeypatch.setenv("OPENAI_API_KEY", SECRET)
    # By name: a boundary test re-imports `openai`, so the class this module
    # holds and the one `make_client`'s copy builds from can differ.
    sdk = make_client()
    assert type(sdk).__name__ == "OpenAI" and type(sdk).__module__.startswith("openai") and not isinstance(sdk, Client)
    monkeypatch.delenv("GEMINI_API_KEY")
    monkeypatch.setenv("SAMT_PROVIDER", "gemini")
    with pytest.raises(ProposerError, match="no key for Google Gemini: none in the environment and none stored"):
        make_client()


def test_the_probe_and_the_doctors_line_read_a_native_call():
    from samt import doctor
    from samt.doctor import Status

    client, _, _ = scripted(native("call"))
    result = probe("gemini-2.5-flash", client)
    assert result.usage == {"in": 120, "out": 49, "reasoning": 40} and result.cost is None
    assert result.answered_by == "gemini-2.5-flash" and result.provider is None and result.retries == 0
    client, _, _ = scripted(native("call"))
    check = doctor.live("gemini-2.5-flash", client=client, selection=SELECTION)
    assert check.status is Status.OK
    assert check.detail.startswith("answered in the shape samt needs; whether gemini holds replies to that shape is not known; 120 tokens in, 49 out")
    assert "$" not in check.detail and check.cost is None
    client, _, _ = scripted(native("prose"))
    check = doctor.live("gemini-2.5-flash", client=client, selection=SELECTION)
    assert check.status is Status.FAIL and "answered in prose" in check.detail and check.tokens == {"in": 30, "out": 8}


def test_a_recording_keeps_the_translated_completion_in_the_transcript_shape():
    from samt import measure

    client, _, _ = scripted(native("call"))
    recording = Recording(client)
    recording.chat.completions.create(**chat_completion_body(probe_request("m"), GEMINI))
    (kept,) = recording.kept
    assert kept["usage"]["prompt_tokens"] == 120 and kept["usage"]["completion_tokens"] == 49
    assert kept["choices"][0]["message"]["tool_calls"][0]["function"]["name"] == PROBE_TOOL
    assert measure.typical_of([recording.kept]) is not None
    assert recording.attempts is client.attempts and recording.attempts.sent == 1


# --- the recorded responses, typed by the user --------------------------------------------

RECORD_PROBE = "SAMT_PROVIDER=gemini SAMT_RECORD=1 uv run pytest tests/test_doctor.py -k record_a_probe -s"
RECORD_PROPOSAL = "SAMT_PROVIDER=gemini SAMT_RECORD=1 uv run pytest tests/test_gemini.py -k record_a_gemini_proposal -s"
RECORD_LIST = "SAMT_PROVIDER=gemini SAMT_RECORD=1 uv run pytest tests/test_gemini.py -k record_a_gemini_list -s"
RECORD = {"probe": RECORD_PROBE, "proposal": RECORD_PROPOSAL, "list": RECORD_LIST}
SHAPE = {"probe": "candidates", "proposal": "candidates", "list": "models"}
"""The key a recording of each kind must hold: a response of another shape
-- an error body, or the wrong call's reply -- is refused by the recording
test and by the replay, by name, never by content (found 2026-10-13: a
list recording held the proposal)."""
SAMPLE = "planted"
"""The shipped sample project the proposal is recorded over: the one with
the planted lie, so a Gemini proposal is seen against the product's own
acceptance test. Its text leaves the machine; the user's project never does."""


def shaped(name: str, response: Any) -> str | None:
    """Why `response` is not a `name` recording, or None when it is: the
    key it lacks, or an error body's status word -- never its message, which
    could carry anything the server echoed back."""
    if not isinstance(response, Mapping):
        return "the response is not a JSON object"
    if "error" in response:
        error = response["error"] if isinstance(response["error"], Mapping) else {}
        word = error.get("status") or error.get("code")
        return f"the response is an error body ({word}); nothing recorded"
    if SHAPE[name] not in response:
        return f"the response has no `{SHAPE[name]}` key (keys: {', '.join(sorted(response))}); not a {name}"
    return None


def recorded(name: str) -> dict[str, Any]:
    path = FIXTURES / f"{name}.json"
    if not path.exists():
        pytest.skip(f"no recorded {name}; run: {RECORD[name]}")
    data = json.loads(path.read_text(encoding="utf-8"))
    assert "recorded" in data and data["status"] == 200, name
    problem = shaped(name, data["response"])
    assert problem is None, f"{path.name}: {problem}; record it again: {RECORD[name]}"
    return data


def test_the_recorded_probe_is_a_call_the_probe_reads():
    data = recorded("probe")
    done = completion(data["response"], model=data["model"])
    assert tool_arguments(done, PROBE_TOOL, out_of_room="x") == {"ready": True}
    assert usage_of(done) is not None and cost_of(done) is None
    assert data["response"]["usageMetadata"]["promptTokenCount"] == done.usage.prompt_tokens


def _sample(tmp_path: Path) -> tuple[Path, Any, str]:
    import shutil

    from samt.loader import load
    from samt.measure import GOLDENS
    from samt.snapshot import render, take

    root = tmp_path / SAMPLE
    shutil.copytree(GOLDENS / SAMPLE, root)
    return root, load(root), render(take(root))


def test_the_recorded_proposal_passes_the_same_gate_as_every_other_wires(tmp_path: Path):
    from test_proposer import FakeClient

    from samt.models import Verdict
    from samt.proposer import propose
    from samt.verifier import verify

    data = recorded("proposal")
    root, inputs, text = _sample(tmp_path)
    proposed = propose(text, inputs, client=FakeClient(completion(data["response"], model=data["model"])), model=data["model"])
    assert proposed.claims, (proposed.rejected, proposed.pruned)
    verdicts = {result.verdict for result in verify(proposed.claims, inputs.state, root)}
    assert verdicts <= set(Verdict)


def test_the_recorded_list_names_the_recorded_model():
    data = recorded("list")
    found = [m for m in data["response"]["models"] if "generateContent" in (m.get("supportedGenerationMethods") or ())]
    assert any(gemini.model_name(m["name"]) == data["model"] for m in found), data["model"]


def test_a_recording_of_the_wrong_shape_is_refused_by_name_never_by_content():
    assert shaped("list", {"candidates": []}) == "the response has no `models` key (keys: candidates); not a list"
    assert shaped("probe", {"error": {"code": 400, "message": "API key not valid. Please pass a valid API key.", "status": "INVALID_ARGUMENT"}}) == "the response is an error body (INVALID_ARGUMENT); nothing recorded"
    assert shaped("proposal", {"error": {"code": "authentication", "message": "secret-bearing text"}}) == "the response is an error body (authentication); nothing recorded"
    assert shaped("list", "not json") == "the response is not a JSON object"
    assert shaped("list", {"models": []}) is None and shaped("probe", native("call")) is None


import os  # noqa: E402


def _write_recording(name: str, selection: Any, model: str, response: Any) -> None:
    """One native fixture, refused when the response is not the shape the
    replay reads (`shaped`) and when any key's value is in it."""
    from datetime import datetime, timezone

    problem = shaped(name, response)
    assert problem is None, problem
    when = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    payload = {"provider": "gemini", "base_url": selection.base_url, "model": model, "recorded": when, "status": 200, "response": response}
    payload_text = json.dumps(payload, indent=2) + "\n"
    for key in providers.KEY_NAMES:
        value = os.environ.get(key)
        assert not value or value not in payload_text
    (FIXTURES / f"{name}.json").write_text(payload_text, encoding="utf-8")
    print(f"\nrecorded {FIXTURES / f'{name}.json'}")


def _live_selection() -> tuple[Any, str, Client]:
    from samt.proposer import resolve_model

    selection = providers.select()
    assert selection.provider.wire == "gemini", "set SAMT_PROVIDER=gemini"
    model = resolve_model()
    client = make_client(selection)
    assert isinstance(client, Client)
    return selection, model, client


@pytest.mark.skipif(not os.environ.get("SAMT_RECORD"), reason=f"opt-in: hits the network and spends money. Run: {RECORD_PROPOSAL}")
def test_record_a_gemini_proposal(tmp_path: Path):
    """Not a test of behaviour: one sanctioned live proposal over the shipped
    sample project `planted`, written as the native fixture the replay test
    above reads. Typed by the user with `SAMT_PROVIDER=gemini`; the sample's
    text goes to Google, nothing of the user's project does."""
    selection, model, client = _live_selection()
    _, inputs, text = _sample(tmp_path)
    body = chat_completion_body(build_request(text, inputs, model), selection.provider)
    done = complete(body, client, selection=selection)
    _write_recording("proposal", selection, model, client.raw)
    print(f"proposal from {done.model}: {usage_of(done)}; maxOutputTokens sent: {body['max_tokens']}; finish: {done.choices[0].finish_reason}")


@pytest.mark.skipif(not os.environ.get("SAMT_RECORD"), reason=f"opt-in: hits the network. Run: {RECORD_LIST}")
def test_record_a_gemini_list():
    """Not a test of behaviour: one read of the model list -- no model call,
    no prompt, nothing spent -- written as the native fixture the replay
    test above reads."""
    selection, model, client = _live_selection()
    found = client.list()
    _write_recording("list", selection, model, client.raw)
    print(f"{len(found)} models take generateContent; the recorded model is listed: {any(each.id == model for each in found)}")
