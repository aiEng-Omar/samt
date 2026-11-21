"""The chat's pick (item 5 of the plan, built 2026-11-17).

"run the agents", "check", "what next" typed in the ask field start that
action. One call picks from a fixed list of samt's actions -- strict function
calling, one tool, one enum field -- and it sees the typed words alone, so
project text can never pick an action. `answer` goes on to today's turn.
Offline: every reply scripted, no provider reached.
"""

import json
from pathlib import Path
from typing import Any

import httpx2
import openai
import pytest
from test_chat import ScriptedClient, prose
from test_proposer import completion_with, sample_project, tool_call
from test_watch import Input, Tier, finished, judged, make_app, settle

import samt.cli
import samt.watch
from samt import chat
from samt.chat import PICK_ACTIONS, PICK_SYSTEM, PICK_TOOL, Pick, Turn, pick
from samt.cli import Talk
from samt.proposer import MODEL
from samt.trust import Consent


@pytest.fixture
def planted(tmp_path: Path) -> Path:
    root, _, _ = sample_project(tmp_path)
    return root


def picked(action: str) -> Any:
    return tool_call({"action": action}, name=PICK_TOOL)


# --- the call -------------------------------------------------------------------------


def test_the_request_is_one_strict_tool_one_enum_field_and_the_typed_words_alone():
    client = ScriptedClient(picked("agents"))
    result = pick("run the agents", client=client, model=MODEL)
    assert result == Pick(action="agents", calls=1, tokens=result.tokens, cost=result.cost)
    [body] = client.calls
    assert body["messages"] == [{"role": "system", "content": PICK_SYSTEM}, {"role": "user", "content": "run the agents"}]
    [tool] = body["tools"]
    function = tool["function"]
    assert function["name"] == PICK_TOOL and function["strict"] is True
    assert function["parameters"] == {
        "type": "object",
        "properties": {"action": {"type": "string", "enum": list(PICK_ACTIONS)}},
        "required": ["action"],
        "additionalProperties": False,
    }
    assert body["tool_choice"] == {"type": "function", "function": {"name": PICK_TOOL}}
    assert body["max_tokens"] == chat.PICK_MAX_TOKENS


def test_the_actions_are_the_plans_seven_and_the_prompt_names_each():
    assert PICK_ACTIONS == ("check", "look_again", "agents", "next", "sync", "next_step", "answer")
    for action in PICK_ACTIONS:
        assert f"- {action}:" in PICK_SYSTEM


@pytest.mark.parametrize("action", PICK_ACTIONS)
def test_each_action_comes_back_as_itself(action):
    assert pick("x", client=ScriptedClient(picked(action)), model=MODEL).action == action


def test_outside_the_enum_no_tool_call_or_a_provider_error_is_no_action():
    outside = pick("deploy it", client=ScriptedClient(picked("deploy")), model=MODEL)
    assert outside.action is None and outside.calls == 1 and "not one of samt's actions" in outside.error
    extra = pick("x", client=ScriptedClient(tool_call({"action": "check", "and": "more"}, name=PICK_TOOL)), model=MODEL)
    assert extra.action is None
    no_call = pick("check", client=ScriptedClient(prose("check")), model=MODEL)
    assert no_call.action is None and "sent no pick" in no_call.error
    wrong = pick("check", client=ScriptedClient(tool_call({"action": "check"}, name="report")), model=MODEL)
    assert wrong.action is None
    request = httpx2.Request("POST", "https://openrouter.ai/api/v1/chat/completions")
    failed = pick("check", client=ScriptedClient(openai.APIConnectionError(request=request)), model=MODEL)
    assert failed.action is None and failed.calls == 0 and failed.error.startswith("could not tell what to do")
    assert failed.error.endswith("nothing was started")


def test_the_phrasings_cover_every_action_and_other_languages():
    actions = {action for _, action in chat.PHRASINGS}
    assert actions == set(PICK_ACTIONS)
    assert 18 <= len(chat.PHRASINGS) <= 24
    assert any(not typed.isascii() for typed, _ in chat.PHRASINGS)
    assert ("should I run the agents?", "answer") in chat.PHRASINGS


def test_only_a_destination_whose_picks_were_recorded_all_right_is_measured():
    # Recorded by the user on 2026-11-19: 21 of 21 right.
    assert chat.PICK_MEASURED == frozenset({"openrouter--openai--gpt-6-luna"})
    luna = samt.cli.Destination(provider="openrouter", model="openai/gpt-6-luna", base_url="https://openrouter.ai/api/v1")
    assert chat.measured(luna)
    assert not chat.measured(luna.model_copy(update={"model": "openai/gpt-4.1"}))
    assert not chat.measured(luna.model_copy(update={"provider": "local", "base_url": "http://localhost:11434/v1"}))


# --- the window ------------------------------------------------------------------------


def scripted_pick(client: ScriptedClient, seen: list[str]):
    def picking(typed: str, **kwargs: Any) -> Pick:
        seen.append(typed)
        return pick(typed, client=client, model=MODEL)

    return picking


async def type_and_enter(app, pilot, text: str) -> None:
    field = app.query_one("#ask", Input)
    field.focus()
    field.value = text
    await pilot.press("enter")


@pytest.mark.anyio
async def test_the_window_sends_the_pick_nothing_but_the_typed_words(planted: Path):
    # A session whose report, screen and history are full: none of it reaches the pick.
    client = ScriptedClient(picked("answer"), picked("answer"))
    asked: list = []

    def fake_ask(question, history, view, *, progress=lambda n: None, **kwargs):
        asked.append((question, history))
        progress(1)
        return Turn(question=question, answer="the report has 2.1 as contradicted", error=None, calls=1, tools_used=())

    seen: list[str] = []
    app, _, _ = make_app(planted, ask=fake_ask, pick=scripted_pick(client, seen))
    async with app.run_test(size=(100, 30)) as pilot:
        await settle(app, pilot, lambda: finished(app, Tier.LOOK) == 1)
        await pilot.press("C")
        await settle(app, pilot, lambda: app.session.runs == 1)
        await type_and_enter(app, pilot, "why is 2.1 wrong?")
        await settle(app, pilot, lambda: finished(app, Tier.CHAT) == 1)
        await type_and_enter(app, pilot, "and now?")
        await settle(app, pilot, lambda: finished(app, Tier.CHAT) == 2)
    for body in client.calls:
        assert [message["role"] for message in body["messages"]] == ["system", "user"]
        assert body["messages"][0]["content"] == PICK_SYSTEM
        text = json.dumps(body)
        assert "src/app/report.py" not in text and "contradicted" not in text.lower().replace("contradicted\\", "")
    assert [body["messages"][1]["content"] for body in client.calls] == ["why is 2.1 wrong?", "and now?"]
    # `answer`: today's turn, with today's history, the pick's call counted before it.
    assert asked == [("why is 2.1 wrong?", ()), ("and now?", (("why is 2.1 wrong?", "the report has 2.1 as contradicted"),))]
    assert app.session.chat_calls == 4


def picked_line(app) -> str:
    """The transcript's newest `picked` line: a result line may follow it."""
    return next(text for kind, text in reversed(app.session.transcript) if kind == "picked")


def started_commands(monkeypatch) -> list[tuple[str, bool]]:
    """Each command the window starts for a picked action, with the budget
    its talk carries -- the agents' and next's bodies replaced by a body that
    records and ends, so nothing reaches a provider."""
    seen: list[tuple[str, bool]] = []

    def body_for(name: str):
        def body(root: Path, talk: Talk) -> None:
            seen.append((name, talk.budget))

        return body

    monkeypatch.setattr(samt.watch, "agents_run", lambda *a, **k: ("samt agents", body_for("agents")))
    monkeypatch.setattr(samt.watch, "next_run", lambda *a, **k: ("samt next", body_for("next")))
    return seen


@pytest.mark.anyio
@pytest.mark.parametrize("action", ["agents", "next"])
async def test_a_paid_action_picked_by_an_unmeasured_model_starts_its_row_and_asks(monkeypatch, planted: Path, action):
    seen = started_commands(monkeypatch)
    monkeypatch.setattr(samt.watch, "pick_measured", lambda destination: False)
    client = ScriptedClient(picked(action))
    app, _, _ = make_app(planted, pick=scripted_pick(client, []), consent=Consent(mode="automatic", daily_limit_usd=10.0))
    async with app.run_test(size=(100, 30)) as pilot:
        await settle(app, pilot, lambda: finished(app, Tier.LOOK) == 1)
        await type_and_enter(app, pilot, "run the agents" if action == "agents" else "write the next instruction")
        await settle(app, pilot, lambda: bool(seen))
        assert app.session.screen == action
        line = picked_line(app)
        assert line.startswith(f"→ {samt.watch.PICK_WORDS[action]} (picked from what you typed; 1 call")
        assert line.endswith("(asks: picks by this model are not measured yet)")
    assert seen == [(action, False)]


@pytest.mark.anyio
async def test_a_measured_model_s_paid_pick_carries_the_budget(monkeypatch, planted: Path):
    seen = started_commands(monkeypatch)
    monkeypatch.setattr(samt.watch, "pick_measured", lambda destination: True)
    client = ScriptedClient(picked("agents"))
    app, _, _ = make_app(planted, pick=scripted_pick(client, []))
    async with app.run_test(size=(100, 30)) as pilot:
        await settle(app, pilot, lambda: finished(app, Tier.LOOK) == 1)
        await type_and_enter(app, pilot, "run the agents")
        await settle(app, pilot, lambda: bool(seen))
        assert "not measured" not in picked_line(app)
    assert seen == [("agents", True)]


@pytest.mark.anyio
async def test_free_picks_start_at_once(planted: Path):
    client = ScriptedClient(picked("look_again"), picked("sync"))
    app, calls, _ = make_app(planted, pick=scripted_pick(client, []))
    async with app.run_test(size=(100, 30)) as pilot:
        await settle(app, pilot, lambda: finished(app, Tier.LOOK) == 1)
        await type_and_enter(app, pilot, "look again")
        await settle(app, pilot, lambda: finished(app, Tier.LOOK) == 2)
        assert picked_line(app).startswith("→ Look again (picked from what you typed; 1 call")
        assert app.session.transcript[-1] == ("result", samt.watch.NO_REPORT_RESULT)
        await type_and_enter(app, pilot, "sync the state file")
        await settle(app, pilot, lambda: app.session.talks.get("home") is not None and app.session.talks["home"].code is not None)
        assert app.session.talks["home"].command == "samt sync --write"
        assert app.session.transcript[-1] == ("result", "samt's part of PROJECT_STATE.md is up to date. h shows Home.")
    assert calls == []  # neither is a check


@pytest.mark.anyio
async def test_a_check_picked_starts_when_free_and_asks_for_shift_c_when_paid(monkeypatch, planted: Path):
    monkeypatch.setattr(samt.watch, "pick_measured", lambda destination: False)
    client = ScriptedClient(picked("check"), picked("check"))
    app, calls, _ = make_app(planted, pick=scripted_pick(client, []))
    async with app.run_test(size=(100, 30)) as pilot:
        await settle(app, pilot, lambda: finished(app, Tier.LOOK) == 1)
        app.session.model_needed = False  # the goal checked by code end to end: free
        await type_and_enter(app, pilot, "check")
        await settle(app, pilot, lambda: app.session.runs == 1)
        assert calls == [planted]
        assert app.session.transcript[-1] == ("result", samt.watch.report_result(app.session))
        app.session.model_needed = True  # a model call: unmeasured, so it asks
        await type_and_enter(app, pilot, "check again")
        await settle(app, pilot, lambda: finished(app, Tier.CHAT) == 2)
        await pilot.pause()
        assert app.session.runs == 1 and calls == [planted]
        assert app.session.transcript[-1][1].endswith("(asks: press shift+c to check, 1 model call)")


@pytest.mark.anyio
@pytest.mark.parametrize("fits", [True, False])
async def test_a_measured_model_s_paid_check_starts_within_the_budget_and_asks_past_it(monkeypatch, planted: Path, fits):
    # The check's most is faked: the real figure reads the provider's list.
    monkeypatch.setattr(samt.watch, "pick_measured", lambda destination: True)
    monkeypatch.setattr(samt.watch, "check_most", lambda root: 0.01)
    monkeypatch.setattr(samt.watch, "within_budget", lambda root, most: fits and most == 0.01)
    client = ScriptedClient(picked("check"))
    app, calls, _ = make_app(planted, pick=scripted_pick(client, []))
    async with app.run_test(size=(100, 30)) as pilot:
        await settle(app, pilot, lambda: finished(app, Tier.LOOK) == 1)
        app.session.model_needed = True
        await type_and_enter(app, pilot, "check")
        await settle(app, pilot, lambda: finished(app, Tier.CHAT) == 1)
        if fits:
            await settle(app, pilot, lambda: app.session.runs == 1)
            assert "asks" not in picked_line(app)
        else:
            await pilot.pause()
            assert app.session.runs == 0
            assert app.session.transcript[-1][1].endswith("(asks: press shift+c to check, 1 model call)")
    assert calls == ([planted] if fits else [])


@pytest.mark.anyio
async def test_a_pick_that_could_not_tell_starts_nothing_and_says_so(planted: Path):
    client = ScriptedClient(picked("deploy"))
    app, calls, _ = make_app(planted, pick=scripted_pick(client, []))
    async with app.run_test(size=(100, 30)) as pilot:
        await settle(app, pilot, lambda: finished(app, Tier.LOOK) == 1)
        await type_and_enter(app, pilot, "deploy it")
        await settle(app, pilot, lambda: finished(app, Tier.CHAT) == 1)
        kind, text = app.session.transcript[-1]
        assert kind == "error" and text.startswith("could not tell what to do from what you typed")
        assert app.session.talking is None and app.session.chat_calls == 1
    assert calls == []


def test_the_window_s_turn_counts_the_pick_before_the_answer():
    pick_ = Pick(action="answer", calls=1, tokens={"in": 10, "out": 2}, cost=0.001)
    turn = Turn(question="q", answer="a", error=None, calls=2, tools_used=(), tokens={"in": 100, "out": 20}, cost=0.002)
    merged = samt.watch.merged(pick_, turn)
    assert merged.calls == 3 and merged.tokens == {"in": 110, "out": 22} and merged.cost == pytest.approx(0.003)
    assert samt.watch.merged(Pick(action="answer", calls=1, cost=None), turn).cost is None


# --- the budget door the window uses --------------------------------------------------


def test_a_talk_without_the_budget_makes_budgeted_ask(monkeypatch, planted: Path):
    from samt import ledger
    from samt.trust import save

    monkeypatch.setattr(samt.cli, "listed_price", lambda model, provider, client=None: None)
    save(planted, Consent(mode="automatic", daily_limit_usd=10.0, destination=samt.cli.destination(planted)))
    consent = samt.cli.load_trust(planted)[0]
    said: list[str] = []
    assert samt.cli.budgeted(planted, consent, 0.01, lambda *a, **k: said.append(a[0])) is True
    assert samt.cli.budgeted(planted, consent, 0.01, lambda *a, **k: said.append(a[0]), others=False) is False
    assert ledger.within(consent, ledger.today(planted), 0.01, samt.cli.wire(planted))


# --- the result line beneath a picked action (the walkthrough, 2026-11-21) ---------------


@pytest.mark.anyio
async def test_a_picked_check_ends_with_one_plain_line_that_says_the_result(monkeypatch, planted: Path):
    # The transcript said only "-- report updated --".
    monkeypatch.setattr(samt.watch, "pick_measured", lambda destination: False)
    client = ScriptedClient(picked("check"))
    app, calls, _ = make_app(planted, pick=scripted_pick(client, []))
    async with app.run_test(size=(100, 30)) as pilot:
        await settle(app, pilot, lambda: finished(app, Tier.LOOK) == 1)
        app.session.model_needed = False
        await type_and_enter(app, pilot, "where are we, check it")
        await settle(app, pilot, lambda: app.session.runs == 1)
        await pilot.pause()
        kinds = [kind for kind, _ in app.session.transcript]
        assert kinds[-2:] == ["picked", "result"] or kinds[-3:] == ["picked", "info", "result"]
        kind, text = app.session.transcript[-1]
        # The sample project: 2.1's Done line contradicted, and its criteria counted.
        assert text.startswith("The report has 1 Done line the disk disproves (2.1); ")
        assert text.endswith(". p shows the details.")
        assert app.session.picked_result is None
        # A check typed afterwards gets no line: only what the chat started does.
        count = len(app.session.transcript)
        await pilot.press("escape")
        await pilot.press("C")
        await settle(app, pilot, lambda: app.session.runs == 2)
        assert all(kind != "result" for kind, _ in app.session.transcript[count:])


def a_report_of(planted: Path, counts: tuple[int, int, int, int], *, unbuilt: bool = False) -> samt.watch.Session:
    run = judged(planted)
    run = run.__class__(**{**run.__dict__, "report": run.report.model_copy(update={"contradictions": []})})
    s = samt.watch.Session(root=planted, run_tests=False, consent=Consent(mode="balanced"))
    s.run = run
    s.steps = samt.watch.StepFacts(unbuilt=unbuilt)
    return s


def test_the_result_line_says_the_reports_counts_in_its_own_words(monkeypatch, planted: Path):
    monkeypatch.setattr(samt.watch, "tag", lambda criterion: "[NOT met]")
    monkeypatch.setattr(samt.watch, "criteria_counts", lambda report: (0, 3, 0, 3))
    # The walkthrough's own example.
    assert samt.watch.report_result(a_report_of(planted, (0, 3, 0, 3), unbuilt=True)) == (
        "The report has 3 of 3 criteria not met: nothing is built yet. p shows the details."
    )
    assert samt.watch.report_result(a_report_of(planted, (0, 3, 0, 3))) == "The report has 3 of 3 criteria not met. p shows the details."
    monkeypatch.setattr(samt.watch, "criteria_counts", lambda report: (2, 1, 1, 4))
    assert samt.watch.report_result(a_report_of(planted, (2, 1, 1, 4))) == (
        "The report has 2 of 4 criteria met, 1 not met, 1 unexamined. p shows the details."
    )
    monkeypatch.setattr(samt.watch, "criteria_counts", lambda report: (4, 0, 0, 4))
    assert samt.watch.report_result(a_report_of(planted, (4, 0, 0, 4))) == "The report has all 4 criteria met. p shows the details."
    no_run = samt.watch.Session(root=planted, run_tests=False)
    assert samt.watch.report_result(no_run) == "No report yet: shift+c checks."


def test_a_commands_result_line_says_how_it_ended_and_where_the_rest_is(planted: Path):
    s = samt.watch.Session(root=planted, run_tests=False)
    assert samt.watch.result_words(s, "sync", 0) == "samt's part of PROJECT_STATE.md is up to date. h shows Home."
    assert samt.watch.result_words(s, "sync", 1) == "samt sync ended with exit code 1. h shows what it said."
    assert samt.watch.result_words(s, "next", 0) == "samt next finished. n shows what it wrote."
    assert samt.watch.result_words(s, "next", None) == "samt next ended with an internal error. n shows what it said."
    assert samt.watch.result_words(s, "agents", 0) == "samt agents finished. a shows its result."
    s.agents = samt.watch.Agents(moment="14:05", standing="cleared")
    assert samt.watch.result_words(s, "agents", 0) == "The agents' result has no findings. a shows it."
    s.agents = samt.watch.Agents(moment="14:05", standing="cleared", opinions=(object(), object()))
    assert samt.watch.result_words(s, "agents", 0) == "The agents' result has 2 findings, opinions and not verdicts. a shows them."


@pytest.mark.anyio
async def test_the_agents_result_line_waits_for_the_look_that_reads_their_store(monkeypatch, planted: Path):
    seen = started_commands(monkeypatch)
    monkeypatch.setattr(samt.watch, "pick_measured", lambda destination: True)
    client = ScriptedClient(picked("agents"))
    app, _, _ = make_app(planted, pick=scripted_pick(client, []))
    async with app.run_test(size=(100, 30)) as pilot:
        await settle(app, pilot, lambda: finished(app, Tier.LOOK) == 1)
        await type_and_enter(app, pilot, "run the agents")
        await settle(app, pilot, lambda: bool(seen))
        await settle(app, pilot, lambda: app.session.transcript[-1][0] == "result")
        assert app.session.transcript[-1] == ("result", samt.watch.result_words(app.session, "agents", 0))
        assert app.session.picked_result is None
