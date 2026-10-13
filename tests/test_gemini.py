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

from tests.test_proposer import sample_project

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
