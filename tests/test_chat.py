"""The chat narrates; these tests check it cannot judge, spend, run or write.

Three layers. The tools are pure functions over a frozen `ChatView`, so the
"free" tier is asserted with no client at all. The `ask` loop is driven by a
scripted client whose queue of completions stands in for the provider, so the
wire — tool_choice, the round cap, what history re-enters — is asserted body
by body. The boundaries (no SDK import, no `propose`, `--run-tests` from the
launch flag only) are asserted the way every other module's are.

No test here holds credentials; the autouse fixture deletes the key.
"""

import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx2
import openai
import pytest

from samt.chat import (
    MAX_CALLS,
    MAX_TOKENS,
    SCREEN_NOTES,
    ChatView,
    Turn,
    ask,
    chat_body,
    dispatch,
    exchanges,
    system_prompt,
    tool_definitions,
)
from samt.cli import Run
from samt.loader import load
from samt.measure import GOLDENS
from samt.proposer import KEY_ENV, MODEL, RUN_OFF
from samt.report import render_text
from samt.snapshot import render, take
from test_proposer import PLANTED, completion_with, sample_project, tool_call
from test_watch import judged, tree

REPO = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def _offline(monkeypatch):
    monkeypatch.delenv(KEY_ENV, raising=False)


@pytest.fixture
def planted(tmp_path: Path) -> Path:
    root, _, _ = sample_project(tmp_path)
    return root


def view(root: Path, run: Run | None = None, **overrides: Any) -> ChatView:
    base: dict[str, Any] = {
        "root": root,
        "run_tests": False,
        "timeout": 120.0,
        "run": run,
        "run_at": datetime(2026, 1, 1, 14, 30, 0) if run is not None else None,
        "rechecked_at": None,
        "inputs": load(root),
        "snapshot": take(root),
        "goal_changed": False,
        "behind": False,
        "problem": None,
    }
    return ChatView(**{**base, **overrides})


class ScriptedClient:
    """`.chat.completions.create` off a queue: one scripted item per call,
    a `ChatCompletion` returned or an exception raised, every body kept."""

    def __init__(self, *script: Any):
        self.script = list(script)
        self.calls: list[dict[str, Any]] = []
        self.chat = SimpleNamespace(completions=self)

    def create(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        item = self.script.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def prose(text: str) -> Any:
    return completion_with({"content": text}, finish_reason="stop")


def lie_claim(**overrides: Any) -> dict[str, Any]:
    """The planted lie as a chat-typed claim: Done says the file is there."""
    base = {
        "statement": f"{PLANTED} is present",
        "evidence": [{"type": "file_exists", "path": PLANTED}],
        "phase": 2,
        "criterion": 1,
    }
    return {**base, **overrides}


# --- the tools: free, over the frozen view ----------------------------------------


def test_the_report_tool_reads_the_screens_run_and_calls_no_pipeline(planted: Path):
    run = judged(planted)
    out = json.loads(dispatch("report", {}, view(planted, run)))
    assert out["text"] == render_text(run.report)
    assert out["honest"] is False and out["contradicted"] == 1
    assert out["full_run_at"] == "14:30:00" and out["verifier_looked_again_at"] is None
    assert out["run_tests"] is False


def test_the_report_tool_without_a_run_names_shift_c(planted: Path):
    """The check's key is shift+c since step 0c of the plan;
    "press r" named a key that starts nothing. The price is the window's, by
    `run_price`: no call on a goal code checks end to end, so the note claims
    none of its own."""
    out = json.loads(dispatch("report", {}, view(planted)))
    assert out["report"] is None
    assert "press shift+c to check" in out["note"] and "press r" not in out["note"]
    assert "one model call" not in out["note"]
    assert "you cannot trigger one" in out["note"].lower()


def test_goal_state_and_snapshot_answer_from_the_view(planted: Path):
    v = view(planted)
    goal = json.loads(dispatch("goal", {}, v))
    assert [phase["number"] for phase in goal["phases"]] == [1, 2]
    criterion = goal["phases"][1]["criteria"][0]
    assert PLANTED in criterion["text"] and criterion["command_shaped"] is False
    state = json.loads(dispatch("state", {}, v))
    assert any(PLANTED in item for item in state["done"])
    assert dispatch("snapshot", {}, v) == render(v.snapshot)


def test_an_unreadable_project_is_a_string_answer_not_an_exception(planted: Path):
    broken = view(planted, inputs=None, snapshot=None, problem="FINAL_RESULT.md is missing")
    for name in ("goal", "state", "snapshot", "check_claim"):
        assert "cannot read the project: FINAL_RESULT.md is missing" == dispatch(name, {}, broken)


def test_an_unknown_tool_and_bad_arguments_are_string_answers(planted: Path):
    v = view(planted)
    assert "no tool named" in dispatch("write_file", {}, v)
    assert "not valid JSON" in dispatch("report", None, v)


def test_check_claim_is_the_gate_then_the_verifier(planted: Path):
    out = json.loads(dispatch("check_claim", lie_claim(), view(planted)))
    assert out["admitted"] is True
    assert out["verdict"] == "CONTRADICTED"
    assert out["result"]["contradicted_item"] == f"{PLANTED} — render() writes the report"


def test_check_claim_rejects_a_contains_guess_with_the_reason(planted: Path):
    guess = lie_claim(
        statement="README.md documents the report",
        evidence=[{"type": "contains", "path": "README.md", "text": "definitely not a symbol"}],
        phase=2,
        criterion=2,
    )
    out = json.loads(dispatch("check_claim", guess, view(planted)))
    assert out["admitted"] is False and "outline" in out["reason"]


def test_nothing_typed_in_chat_can_run_a_command(planted: Path):
    command = lie_claim(
        statement="the suite passes",
        evidence=[{"type": "test_passes", "argv": ["pytest", "tests/"]}],
    )
    out = json.loads(dispatch("check_claim", command, view(planted, run_tests=False)))
    assert out["admitted"] is False and RUN_OFF in out["reason"]


def test_a_smuggled_run_tests_key_dies_at_the_schema(planted: Path):
    out = json.loads(dispatch("check_claim", lie_claim(run_tests=True), view(planted)))
    assert out["admitted"] is False and "does not fit the claim schema" in out["reason"]


def test_no_tool_writes(planted: Path):
    v = view(planted, judged(planted))
    before = tree(planted)
    for name, args in [
        ("report", {}),
        ("goal", {}),
        ("state", {}),
        ("snapshot", {}),
        ("check_claim", lie_claim()),
    ]:
        dispatch(name, args, v)
    assert tree(planted) == before


GOLDEN = GOLDENS
TESTED_COMMAND = {
    "statement": "the unit tests run",
    "evidence": [{"type": "test_passes", "argv": ["python", "-m", "unittest", "tests/test_core.py"]}],
    "phase": 2,
    "criterion": 1,
}
"""The `tested` golden project's own command, quoted from its criterion."""


def test_check_claim_hands_the_command_it_ran_to_the_caller():
    # Protection 6: every command Samt runs is written down. `dispatch` writes
    # nothing itself; it gives the caller the runner's record to write.
    ran = []
    out = json.loads(dispatch("check_claim", TESTED_COMMAND, view(GOLDEN / "tested", run_tests=True), ran))
    assert out["admitted"] is True and out["verdict"] == "VERIFIED"
    assert [command.argv for command in ran] == [("python", "-m", "unittest", "tests/test_core.py")]
    assert ran[0].exit_code == 0 and ran[0].seconds is not None and ran[0].started_at is not None
    # Without --run-tests no runner exists, so nothing can have run.
    nothing = []
    dispatch("check_claim", TESTED_COMMAND, view(GOLDEN / "tested", run_tests=False), nothing)
    assert nothing == []


def test_a_turn_carries_every_command_its_check_claims_ran():
    client = ScriptedClient(tool_call(TESTED_COMMAND, name="check_claim"), prose("The report has 2.1 as met."))
    turn = ask("do the tests pass?", (), view(GOLDEN / "tested", run_tests=True), client=client)
    assert turn.answer == "The report has 2.1 as met." and turn.tools_used == ("check_claim",)
    assert [command.argv for command in turn.commands] == [("python", "-m", "unittest", "tests/test_core.py")]
    assert turn.commands[0].exit_code == 0
    # A turn that ran no command says so, and a free tool never runs one.
    free = ask("what phase?", (), view(GOLDEN / "tested", run_tests=True), client=ScriptedClient(prose("Phase 2.")))
    assert free.commands == ()


# --- the prompt and the wire ------------------------------------------------------


def test_the_system_prompt_narrates_and_inlines_the_report(planted: Path):
    run = judged(planted)
    prompt = system_prompt(view(planted, run))
    assert "Relay verdicts; do not re-derive or soften them" in prompt
    assert render_text(run.report) in prompt
    assert "nothing typed in this chat can" in prompt
    assert "You cannot start a run" in prompt


def test_the_system_prompt_names_the_screen_and_shows_what_is_on_it(planted: Path):
    shown = "README.md  claims: 1 UNVERIFIED\nFINAL_RESULT.md  [unexamined]"
    prompt = system_prompt(view(planted, screen="tree", screen_text=shown))
    assert "The user is looking at the file tree" in prompt
    assert shown in prompt and "[unexamined] means no claim named the file" in prompt
    # The default view says nothing about a screen: the window fills it in.
    assert "The user is looking at" not in system_prompt(view(planted))
    # Today's five, the Phases pane's tabs and the Files pane by their old
    # names, so the prompt a turn on them is shown is unchanged; one sentence
    # for each tab of History and Settings; one for each other pane; and one
    # for the Sealed tab, which is named and never shown.
    assert set(SCREEN_NOTES) == {
        "report", "tree", "distance", "state", "contradictions", "sealed",
        "home", "agents", "next",
        "runs", "criterion", "spend",
        "setup", "health", "measure", "hooks",
    }


def test_a_turn_on_the_sealed_tab_is_told_where_the_person_is_and_shown_nothing_of_it(planted: Path):
    """Step 11 of the plan: the Sealed tab's text never
    reaches a chat turn. The window hands none (`WatchApp.screen_text`,
    `Session.chat_view`); should any arrive, the prompt still shows none."""
    from samt.chat import WITHHELD

    assert WITHHELD == {"sealed"}
    leaked = "class SealedPricing(unittest.TestCase):"
    prompt = system_prompt(view(planted, screen="sealed", screen_text=leaked))
    assert leaked not in prompt
    assert "The user is looking at the Phases pane's Sealed tab" in prompt
    assert "What it shows is withheld from you" in prompt and "never guess what a sealed test checks" in prompt
    assert "It shows, as they see it" not in prompt


def test_the_system_prompt_states_the_mode_and_the_missing_run(planted: Path):
    without = system_prompt(view(planted))
    assert "no report" in without and "press shift+c to check" in without
    assert "press r" not in without and "one model call" not in without
    with_tests = system_prompt(view(planted, run_tests=True))
    assert "--run-tests" in with_tests and "may run a test" in with_tests


def test_the_system_prompt_pins_attribution_and_altitude(planted: Path):
    """The voice rules from the first live smoke: verdicts are attributed to
    the report, never asserted as the model's own, and "where are we" is
    answered in phases and criteria, not internals. Unconditional — present
    with a run and without one."""
    for prompt in (system_prompt(view(planted, judged(planted))), system_prompt(view(planted))):
        assert "Attribute, never testify" in prompt
        assert "the report has 8.1 as met" in prompt
        assert "you ran nothing and checked nothing" in prompt
        assert "question's altitude" in prompt


def test_the_goal_changed_warning_reaches_the_prompt(planted: Path):
    prompt = system_prompt(view(planted, judged(planted), goal_changed=True))
    assert "against the old goal" in prompt
    assert "shift+c to check against the new goal" in prompt and "press r" not in prompt


def test_the_tools_offer_no_field_for_run_tests_or_a_verdict():
    schemas = json.dumps([tool["function"]["parameters"] for tool in tool_definitions()])
    assert "run_tests" not in schemas and "verdict" not in schemas.lower()


def test_chat_body_offers_tools_then_forbids_them_on_the_last_call():
    open_body = chat_body(MODEL, "s", [], final=False)
    assert open_body["tool_choice"] == "auto" and len(open_body["tools"]) == 5
    assert open_body["max_tokens"] == MAX_TOKENS
    assert open_body["extra_body"] == {"provider": {"require_parameters": True}, "usage": {"include": True}}
    assert chat_body(MODEL, "s", [], final=True)["tool_choice"] == "none"


def test_chat_body_carries_openrouters_keys_for_openrouter_alone(monkeypatch):
    from samt import providers

    for name, provider in providers.PROVIDERS.items():
        body = chat_body(MODEL, "s", [], provider=provider)
        assert ("extra_body" in body) == (name == "openrouter"), name
        assert body["tool_choice"] == "auto" and len(body["tools"]) == 5
    monkeypatch.setenv("SAMT_PROVIDER", "openai")
    assert "extra_body" not in chat_body(MODEL, "s", [])  # the selected provider when none is given


# --- the turn loop ----------------------------------------------------------------


def test_a_turn_is_prose_after_tools(planted: Path):
    client = ScriptedClient(tool_call({}, name="goal"), prose("Phase 1 is current."))
    turn = ask("what phase?", (), view(planted, judged(planted)), client=client)
    # Two calls, each counted 1/1 by the fake; no price came back, so the cost
    # is unknown rather than a sum that pretends to be whole.
    assert turn == Turn("what phase?", "Phase 1 is current.", None, 2, ("goal",), tokens={"in": 2, "out": 2}, cost=None)
    second = client.calls[1]
    roles = [message["role"] for message in second["messages"]]
    assert roles == ["system", "user", "assistant", "tool"]
    assert second["messages"][3]["content"] == dispatch("goal", {}, view(planted, judged(planted)))
    assert second["tool_choice"] == "auto"


def test_one_call_answers_when_no_tool_is_wanted(planted: Path):
    client = ScriptedClient(prose("All done."))
    turn = ask("done?", (), view(planted, judged(planted)), client=client)
    assert turn.answer == "All done." and turn.calls == 1 and turn.tools_used == ()


def test_the_round_cap_forces_an_answer(planted: Path):
    script = [tool_call({}, name="snapshot")] * (MAX_CALLS - 1) + [prose("It is there.")]
    client = ScriptedClient(*script)
    turn = ask("is it there?", (), view(planted), client=client)
    assert turn.calls == MAX_CALLS and turn.answer == "It is there."
    assert client.calls[-1]["tool_choice"] == "none"
    assert all(body["tool_choice"] == "auto" for body in client.calls[:-1])


def test_history_re_enters_as_text_only(planted: Path):
    client = ScriptedClient(prose("Still phase 1."))
    ask("still?", (("what phase?", "Phase 1."),), view(planted), client=client)
    messages = client.calls[0]["messages"]
    assert [m["role"] for m in messages] == ["system", "user", "assistant", "user"]
    assert messages[1]["content"] == "what phase?" and messages[2]["content"] == "Phase 1."


def test_no_key_is_a_turn_error_with_nothing_spent(planted: Path):
    turn = ask("hello?", (), view(planted))
    assert turn.answer is None and KEY_ENV in turn.error
    assert turn.calls == 0 and turn.tools_used == ()


def test_a_provider_failure_mid_turn_keeps_the_count(planted: Path):
    request = httpx2.Request("POST", "https://openrouter.ai/api/v1/chat/completions")
    client = ScriptedClient(
        tool_call({}, name="state"), openai.APIConnectionError(request=request)
    )
    turn = ask("who says?", (), view(planted), client=client)
    assert "Could not reach OpenRouter" in turn.error
    assert turn.calls == 1 and turn.tools_used == ("state",)


def test_an_empty_or_cut_off_answer_is_an_error_not_a_blank(planted: Path):
    empty = ask("?", (), view(planted), client=ScriptedClient(prose("")))
    assert "empty answer" in empty.error and empty.calls == 1
    cut = ask(
        "?", (), view(planted), client=ScriptedClient(completion_with({"content": "half"}, "length"))
    )
    assert "ran out of room" in cut.error


def test_a_malformed_tool_call_is_answered_not_fatal(planted: Path):
    from test_proposer import raw_tool_call

    client = ScriptedClient(raw_tool_call("{not json", name="check_claim"), prose("Sorry."))
    turn = ask("check it", (), view(planted), client=client)
    assert turn.answer == "Sorry." and turn.calls == 2
    assert "not valid JSON" in client.calls[1]["messages"][3]["content"]


def test_exchanges_keeps_pairs_and_drops_the_rest():
    transcript = (
        ("you", "one?"),
        ("samt", "yes"),
        ("info", "-- report updated 14:31:00 --"),
        ("you", "two?"),
        ("error", "no key"),
        ("you", "three?"),
        ("info", "one question at a time; wait for the answer"),
        ("samt", "still yes"),
        ("you", "unanswered"),
    )
    assert exchanges(transcript) == (("one?", "yes"), ("three?", "still yes"))


# --- boundaries -------------------------------------------------------------------


def test_importing_chat_pulls_no_ui_no_mcp_and_no_sdk_surprises():
    code = (
        "import sys; import samt.chat; "
        "bad = [m for m in ('textual', 'watchdog', 'mcp', 'samt.server', 'samt.watch') "
        "if m in sys.modules]; "
        "print(','.join(bad) or 'clean')"
    )
    done = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, cwd=REPO, check=True
    )
    assert done.stdout.strip() == "clean"


def test_chat_never_calls_propose():
    import samt.chat

    assert not hasattr(samt.chat, "propose")
    source = (REPO / "src" / "samt" / "chat.py").read_text(encoding="utf-8")
    assert "propose(" not in source


def test_a_turn_counts_the_attempts_the_sdk_retried(planted: Path):
    from test_proposer import mock_client

    turn = ask("done?", (), view(planted, judged(planted)), client=mock_client(500, prose("All done.")))
    assert turn.answer == "All done." and turn.calls == 1 and turn.retries == 1


def test_the_echo_carries_a_thought_signature_back_and_nothing_else_extra(planted: Path):
    # The Gemini row's wire puts the part's `thoughtSignature` on the tool
    # call as `thought_signature` (gemini.SIGNATURE); the echo hands it back
    # so the next turn can carry it. A call without one echoes as before.
    from test_gemini import native

    from samt import gemini

    signed = gemini.completion(native("signature"), model="m")  # one `goal` call, signed, id fc-1
    client = ScriptedClient(signed, tool_call({}, name="state"), prose("Phase 1 is current."))
    turn = ask("what phase?", (), view(planted, judged(planted)), client=client)
    assert turn.answer == "Phase 1 is current." and turn.tools_used == ("goal", "state")
    second = client.calls[1]["messages"]
    assert second[2] == {
        "role": "assistant",
        "content": None,
        "tool_calls": [
            {"id": "fc-1", "type": "function", "function": {"name": "goal", "arguments": "{}"}, "thought_signature": "c2lnbmF0dXJl"},
        ],
    }
    assert second[3]["role"] == "tool" and second[3]["tool_call_id"] == "fc-1"
    third = client.calls[2]["messages"]
    assert "thought_signature" not in third[4]["tool_calls"][0]  # the unsigned call: the echo as it always was
    assert gemini.SIGNATURE == "thought_signature"
