"""The closed loop (item 4 of the plan, built 2026-11-17).

In Automatic mode, when a coding agent stops after a turn that changed
files, the stop hook runs the check and, within the daily budget, the
agents, and hands back what they found -- up to `loop.LOOP_ROUNDS` rounds a
task -- then lets the agent stop and says why. Two layers here: the hook's
answers over a fake round (`hooks.Loop`), and the round itself through `samt
hooks --stop-hook`, the check answered by the recorded proposer reply and
the agents by scripted replies. Offline: no model, no provider, the config
directory redirected by conftest.
"""

import json
import os
import threading
import time
from pathlib import Path

import pytest
from test_agents import finding, look, read, report, rule
from test_chat import ScriptedClient
from test_cli import use_client
from test_hooks import CLEARED_JUDGE, LUNA, claimed, cleared, sampled, stdin_for, stored_run
from test_proposer import KEY_ENV, recorded
from test_watch import judged
from typer.testing import CliRunner

import samt.cli
import samt.measure
import samt.setup
from samt import findings, history, hooks, ledger, loop, measure, trust
from samt.cli import hooks_app
from samt.hooks import BLOCK_REASON, COPILOT_ANSWER_KEYS, STOP_ANSWER_KEYS, Loop, RoundOutcome, stop_hook_check
from samt.proposer import MODEL_ENV
from datetime import date

from samt.sync import plan as plan_sync
from samt.sync import write as write_sync
from samt.trust import Consent, Price, save

runner = CliRunner()
NAMES = tuple(agent.name for agent in hooks.AGENTS)
AT = "2026-11-16T14:20:05Z"
SPEND = loop.Spend(0.04, 0.11, 0.40)


def fake(*outcomes: RoundOutcome, gate: bool = True, calls: list | None = None) -> Loop:
    """A loop whose rounds answer `outcomes` in turn (the last repeats)."""
    seen = calls if calls is not None else []

    def run(root: Path, deadline: float) -> RoundOutcome:
        seen.append(deadline)
        return outcomes[min(len(seen) - 1, len(outcomes) - 1)]

    return Loop(gate=lambda root: gate, run=run, spend=lambda root: SPEND, newest=samt.cli.loop_newest)


def ran(report=None, agents: str = loop.AGENTS_RAN) -> RoundOutcome:
    return RoundOutcome(ran=True, at=AT, report=report, agents=agents, spend=SPEND)


def answer_of(result: tuple[int, str | None]) -> dict:
    code, text = result
    assert code == 0
    return json.loads(text) if text else {}


# --- the rule and the store -----------------------------------------------------------


def test_three_rounds_a_task_and_once_a_finding_are_two_numbers():
    assert loop.LOOP_ROUNDS == 3
    assert findings.ROUNDS == 1
    assert loop.LOOP_DEADLINE < loop.LOOP_TIMEOUT


def test_the_count_is_sealed_outside_the_project_and_a_foreign_one_reads_as_none(tmp_path):
    root = sampled(tmp_path / "p")
    loop.write(root, "s1", 2, stop="x")
    assert loop.read(root, "s1").rounds == 2
    assert loop.directory(root).is_relative_to(trust.config_dir())
    path = loop.directory(root) / loop._name("s1")
    path.write_bytes(path.read_bytes().replace(b'"rounds":2', b'"rounds":0'))
    assert loop.read(root, "s1") is None
    assert loop.read(root, "another session") is None


# --- the hook over a fake round ---------------------------------------------------------


@pytest.mark.parametrize("agent", NAMES)
def test_outside_automatic_the_answer_is_todays_byte_for_byte(tmp_path, agent):
    root = sampled(tmp_path)
    write_sync(plan_sync(root, date.today()))
    (root / "src" / "app" / "new.py").write_text("x = 1\n", encoding="utf-8")  # behind: a sync reason
    cleared()
    stored_run(root, claimed())
    calls: list = []
    today = stop_hook_check(root, stdin_for(agent, root), closed=fake(ran(), gate=False, calls=calls))
    findings_back = findings.latest(root).model_copy(update={"findings": tuple(f.model_copy(update={"delivered": 0}) for f in findings.latest(root).findings)})
    path, _ = findings.newest(root)
    findings.mark_delivered(root, path, findings_back, [])  # the count back to 0, to ask again
    assert today == stop_hook_check(root, stdin_for(agent, root))
    assert calls == []
    assert stop_hook_check(root, stdin_for(agent, root, stop_hook_active=True), closed=fake(ran(), gate=False)) == (0, None)


def test_a_turn_that_changed_nothing_is_todays_answer_and_the_count_clears(tmp_path):
    root = sampled(tmp_path)
    loop.write(root, "abc123", 2, stop="earlier")
    quiet = fake(RoundOutcome(ran=False))
    assert stop_hook_check(root, stdin_for("claude", root), closed=quiet) == (0, None)
    assert loop.read(root, "abc123").rounds == 0
    assert stop_hook_check(root, stdin_for("claude", root, stop_hook_active=True), closed=quiet) == (0, None)


def test_three_rounds_block_then_the_agent_may_stop_with_what_is_still_open(tmp_path):
    root = sampled(tmp_path)
    run = judged(root)  # the planted lie: a Done line the disk disproves
    history.write(root, run.report, source="cli", run_tests=False, model=None)
    closed = fake(ran(run.report))
    words = []
    for number in (1, 2, 3):
        answer = answer_of(stop_hook_check(root, stdin_for("claude", root, stop_hook_active=number > 1), closed=closed))
        assert set(answer) <= STOP_ANSWER_KEYS and answer["decision"] == "block"
        first, second = answer["reason"].split("\n\n")[:2]
        assert first == f"samt checked after your turn (round {number} of 3; samt check, 2026-11-16 14:20Z)."
        assert second.startswith("The report has a Done line the disk disproves, 2.1:\n  | src/app/report.py — render() writes the report\n  the disk: ")
        assert answer["systemMessage"] == f"samt: round {number} of 3: checked, the agents ran ($0.04); today $0.11 of $0.40"
        words.append(answer)
    after = answer_of(stop_hook_check(root, stdin_for("claude", root, stop_hook_active=True), closed=closed))
    assert after == {"systemMessage": "samt: 3 rounds sent back, so the agent may stop; still open: 2.1's Done line"}
    assert loop.read(root, "abc123").rounds == 0
    # A new task (stop_hook_active false) starts at round 1 again.
    again = answer_of(stop_hook_check(root, stdin_for("claude", root), closed=closed))
    assert "(round 1 of 3;" in again["reason"]


def test_the_parts_come_in_order_and_a_finding_goes_once_across_rounds(tmp_path):
    root = sampled(tmp_path)
    write_sync(plan_sync(root, date.today()))
    (root / "src" / "app" / "new.py").write_text("x = 1\n", encoding="utf-8")
    cleared()
    stored_run(root, claimed())
    run = judged(root)
    closed = fake(ran(run.report))
    reason = answer_of(stop_hook_check(root, stdin_for("claude", root), closed=closed))["reason"]
    parts = reason.split("\n\n")
    assert parts[0].startswith("samt checked after your turn (round 1 of 3")
    assert parts[1] == BLOCK_REASON
    assert parts[2].startswith("The report has a Done line the disk disproves, 2.1:")
    assert parts[3].startswith("Samt's agents (models, not checks;")
    # Round 2: the finding is not delivered again; the contradiction still is.
    second = answer_of(stop_hook_check(root, stdin_for("claude", root, stop_hook_active=True), closed=closed))["reason"]
    assert "Samt's agents" not in second and "round 2 of 3" in second
    assert [each.delivered for each in findings.latest(root).findings] == [1]


def test_a_round_with_nothing_to_send_back_lets_the_agent_stop_and_clears_the_count(tmp_path):
    root = sampled(tmp_path)
    loop.write(root, "abc123", 1, stop="earlier")
    nothing = fake(ran(None))
    answer = answer_of(stop_hook_check(root, stdin_for("claude", root, stop_hook_active=True), closed=nothing))
    assert answer == {"systemMessage": "samt: checked after this turn; nothing to send back; today $0.11 of $0.40"}
    assert loop.read(root, "abc123").rounds == 0


def test_the_budget_lines_for_the_agents_and_for_the_check(tmp_path):
    root = sampled(tmp_path)
    run = judged(root)
    short = RoundOutcome(ran=True, at=AT, report=run.report, agents=loop.AGENTS_BUDGET, spend=loop.Spend(0.0, 0.35, 0.40))
    answer = answer_of(stop_hook_check(root, stdin_for("claude", root), closed=fake(short)))
    assert answer["decision"] == "block"
    assert answer["systemMessage"] == "samt: today's budget does not cover the agents' first calls ($0.35 of $0.40); checked only"
    no_check = RoundOutcome(ran=True, agents=loop.CHECK_BUDGET, spend=loop.Spend(0.0, 0.39, 0.40))
    assert answer_of(stop_hook_check(root, stdin_for("claude", root), closed=fake(no_check))) == {
        "systemMessage": "samt: today's budget does not cover the check ($0.39 of $0.40); nothing run"
    }


def test_copilot_gets_its_line_on_stderr_and_no_system_message(tmp_path):
    root = sampled(tmp_path)
    run = judged(root)
    said: list[str] = []
    answer = answer_of(stop_hook_check(root, stdin_for("copilot", root), closed=fake(ran(run.report)), err=said.append))
    assert set(answer) <= COPILOT_ANSWER_KEYS and answer["decision"] == "block"
    assert said == ["samt: round 1 of 3: checked, the agents ran ($0.04); today $0.11 of $0.40"]


def test_every_failure_in_the_round_is_todays_answer(tmp_path):
    root = sampled(tmp_path)
    write_sync(plan_sync(root, date.today()))
    (root / "src" / "app" / "new.py").write_text("x = 1\n", encoding="utf-8")

    def broken(root: Path, deadline: float) -> RoundOutcome:
        raise RuntimeError("a provider error")

    def broken_gate(root: Path) -> bool:
        raise RuntimeError("a trust file that does not read")

    today = stop_hook_check(root, stdin_for("claude", root))
    assert json.loads(today[1])["reason"] == BLOCK_REASON
    assert stop_hook_check(root, stdin_for("claude", root), closed=Loop(gate=lambda r: True, run=broken)) == today
    assert stop_hook_check(root, stdin_for("claude", root), closed=Loop(gate=broken_gate, run=broken)) == today


def test_a_count_that_cannot_be_written_sends_nothing_from_the_round(monkeypatch, tmp_path):
    root = sampled(tmp_path)
    run = judged(root)

    def cannot(*args, **kwargs):
        raise OSError("read-only")

    monkeypatch.setattr(loop, "write", cannot)
    # Today's answer instead: nothing about the round, no block from it.
    assert stop_hook_check(root, stdin_for("claude", root), closed=fake(ran(run.report))) == (0, None)


def test_two_runs_of_one_stop_make_one_round_and_the_second_is_silent(tmp_path):
    root = sampled(tmp_path)
    run = judged(root)
    calls: list = []

    def slow(root_: Path, deadline: float) -> RoundOutcome:
        calls.append(deadline)
        time.sleep(0.5)
        return ran(run.report)

    closed = Loop(gate=lambda r: True, run=slow, spend=lambda r: SPEND)
    stdin = stdin_for("claude", root)
    results: list = []
    threads = [threading.Thread(target=lambda: results.append(stop_hook_check(root, stdin, closed=closed))) for _ in range(2)]
    for each in threads:
        each.start()
    for each in threads:
        each.join()
    assert len(calls) == 1
    assert sorted(result[1] is None for result in results) == [False, True]


def test_a_later_stop_of_the_same_payload_is_a_round_on_a_clock_that_did_not_move(tmp_path, monkeypatch):
    """Found 2026-11-21: the second run was told apart by two wall-clock
    stamps, and on a clock that steps in ticks (15.6 ms on Windows) a later
    stop made within the tick of the one before read as its second run and
    got no answer -- the order-dependent failure of the budget-lines test
    after test_watch. Only a run that waited for the lock is a second run."""
    root = sampled(tmp_path)
    run = judged(root)
    calls: list = []
    monkeypatch.setattr(time, "time", lambda: 1795300000.0)
    stdin = stdin_for("claude", root)
    first = answer_of(stop_hook_check(root, stdin, closed=fake(ran(run.report), calls=calls)))
    later = answer_of(stop_hook_check(root, stdin, closed=fake(ran(run.report), calls=calls)))
    assert len(calls) == 2
    assert first["decision"] == later["decision"] == "block"
    assert "(round 1 of 3;" in later["reason"]


def test_the_deadline_handed_to_the_round_is_the_stops_start_plus_the_rounds_own(tmp_path):
    root = sampled(tmp_path)
    calls: list = []
    before = time.time()
    stop_hook_check(root, stdin_for("claude", root), closed=fake(ran(None), calls=calls))
    assert before + loop.LOOP_DEADLINE <= calls[0] <= time.time() + loop.LOOP_DEADLINE


def test_the_report_parts_are_attributed_and_sanitized(tmp_path):
    root = sampled(tmp_path)
    run = judged(root)
    [part] = loop.report_parts(run.report)
    lines = part.splitlines()
    assert lines[0] == "The report has a Done line the disk disproves, 2.1:"
    assert lines[1] == "  | src/app/report.py — render() writes the report"
    assert lines[2].startswith("  the disk: ") and "\x1b" not in part
    assert loop.still_open(run.report) == ["2.1's Done line"]
    assert loop.report_parts(None) == [] and loop.still_open(None) == []


# --- the round itself, through `samt hooks --stop-hook` ------------------------------------

LISTED = Price(input_per_million=0.1, output_per_million=0.4)
CONFORMANCE = (look(read("src/app/models.py")), report(finding("not-as-claimed", "1.1", "src/app/models.py", "def check(self):", "the check returns True whatever the claim holds")))
TESTS = (report(),)
SCOPE = (report(),)
JUDGE = (rule({"id": "1", "ruling": "keep", "why": "the body is a constant"}),)


@pytest.fixture(autouse=False)
def automatic(monkeypatch, tmp_path):
    """The sample project in Automatic mode with a budget, its destination
    confirmed, OpenRouter listing a price, the same-model pair cleared, and
    the recorded checks reply then scripted agents replies where the
    provider would be."""
    monkeypatch.setenv(KEY_ENV, "sk-or-test-not-a-real-key")
    monkeypatch.delenv(MODEL_ENV, raising=False)
    monkeypatch.setattr(samt.setup, "terminal", lambda: False)
    monkeypatch.setattr(samt.measure, "AGENTS_MEASURED", {})
    monkeypatch.setattr(samt.cli, "listed_price", lambda model, provider, client=None: LISTED)
    root = sampled(tmp_path / "p")
    where = samt.cli.destination(root)
    save(root, Consent(mode="automatic", daily_limit_usd=10.0, destination=where))
    good = measure.AgentsRun(at="2026-11-17T10:00:00Z", run="run1", admitted=12, hits=12, planted=12, found=12, calls=200, cost=1.0)
    measure.save_pair(measure.Pair(specialists=where, judge=where, goldens=measure.agents_digest(), runs=(good, good.model_copy(update={"run": "run2"}))))
    client = ScriptedClient(recorded(), *CONFORMANCE, *TESTS, *SCOPE, *JUDGE)
    use_client(monkeypatch, client)
    return root


def stop(root: Path, **changes) -> tuple[dict, str]:
    result = runner.invoke(hooks_app, [str(root), "--stop-hook"], input=stdin_for("claude", root, **changes))
    assert result.exit_code == 0, result.stderr
    return (json.loads(result.stdout) if result.stdout.strip() else {}), result.stderr


def test_a_changed_file_runs_the_check_then_the_agents_and_hands_back_both(automatic):
    root = automatic
    answer, _ = stop(root)
    assert answer["decision"] == "block"
    parts = answer["reason"].split("\n\n")
    assert parts[0].startswith("samt checked after your turn (round 1 of 3; samt check, ")
    assert any(part.startswith("The report has a Done line the disk disproves") for part in parts)
    assert parts[-1].startswith("Samt's agents (models, not checks;") and "not-as-claimed" in parts[-1]
    assert answer["systemMessage"].startswith("samt: round 1 of 3: checked, the agents ran ($")
    assert len(history.read(root)[0]) == 1
    lines = ledger.read(root)[0]
    assert {entry.source for entry in lines} == {"hook"}
    assert [entry.kind for entry in lines if entry.kind != "read"][:2] == ["propose", "investigate"]
    assert findings.latest(root) is not None and findings.latest(root).complete


def test_no_file_changed_since_the_newest_check_runs_nothing_and_spends_nothing(automatic):
    root = automatic
    stop(root)
    spent = len(ledger.read(root)[0])
    entries = len(history.read(root)[0])
    later = time.time() - 1
    # Every file older than the check: the agent's turn changed nothing.
    for path in root.rglob("*"):
        if path.is_file():
            os.utime(path, (later - 60, later - 60))
    answer, _ = stop(root, stop_hook_active=True)
    assert answer == {}
    assert len(ledger.read(root)[0]) == spent and len(history.read(root)[0]) == entries


def test_a_pair_below_the_bar_spends_nothing_on_the_agents(automatic, monkeypatch):
    root = automatic
    monkeypatch.setattr(samt.cli.agents_module, "pair_standing", lambda where, judge: measure.BELOW)
    answer, _ = stop(root)
    assert answer["systemMessage"].startswith("samt: round 1 of 3: checked ($")
    assert "investigate" not in [entry.kind for entry in ledger.read(root)[0]]
    assert findings.latest(root) is None


def test_the_first_calls_not_fitting_what_is_left_is_the_budget_line(automatic, monkeypatch):
    root = automatic
    save(root, trust.load(root)[0].model_copy(update={"daily_limit_usd": 0.02}))
    answer, _ = stop(root)
    assert answer["systemMessage"].startswith("samt: today's budget does not cover the agents' first calls ($")
    assert "investigate" not in [entry.kind for entry in ledger.read(root)[0]]


def whole_run_most(root: Path) -> float:
    """The agents' most as `samt agents`' Cost item counts it: what the
    round's gate held against the budget until 2026-11-21."""
    consent, _ = trust.load(root)
    model = samt.cli.resolution(None, root).model
    where = samt.cli.destination(root)
    judging = samt.cli.judge_wire(root, consent, None, None, specialists=model)
    judging, _ = samt.cli.default_judge(root, consent, where, judging, specialists=model)
    _, _, (_, most) = samt.cli.agents_cost_item(
        root, consent, samt.cli.load(root), samt.cli.take(root), None, None, roles=samt.cli.agents_module.ROLES,
        model=model, selection=samt.cli.selected(root), judging=judging, where=where, run_tests=True, checks_model=False,
    )
    return most


def spent_today(root: Path) -> float:
    return sum(entry.cost or 0.0 for entry in ledger.read(root)[0])


def test_a_budget_under_the_whole_runs_most_still_runs_the_agents_call_by_call(automatic):
    # The walkthrough: a $0.30 budget, $0.00 spent, and the agents' most
    # $0.55 while a run costs about a cent -- the agents never ran. Here
    # the same shape at the fixture's price: a budget under the whole run's
    # most, over every call's own.
    root = automatic
    save(root, trust.load(root)[0].model_copy(update={"daily_limit_usd": 0.05}))
    assert whole_run_most(root) > 0.05
    answer, _ = stop(root)
    assert answer["systemMessage"].startswith("samt: round 1 of 3: checked, the agents ran ($")
    assert findings.latest(root).complete
    assert spent_today(root) <= 0.05


def roles_called(root: Path) -> list[str]:
    return [entry.role for entry in ledger.read(root)[0] if entry.kind == "investigate"]


def test_the_run_stops_at_the_first_call_that_does_not_fit_and_says_what_it_skipped(automatic, monkeypatch):
    # Each call's most here rounds up to a cent and each costs a tenth of
    # one: after the check and three calls, $0.0039 is spent, and the next
    # call's cent no longer fits $0.013.
    root = automatic
    monkeypatch.setattr(samt.cli, "agents_first_calls", lambda *args, **kwargs: 0.0)
    save(root, trust.load(root)[0].model_copy(update={"daily_limit_usd": 0.013}))
    answer, _ = stop(root)
    assert answer["systemMessage"].startswith(
        "samt: round 1 of 3: checked, the agents stopped at today's budget (scope and the judge not run) ($"
    )
    assert roles_called(root) == ["conformance", "conformance", "tests"]
    assert spent_today(root) <= 0.013
    stored = findings.latest(root)
    assert not stored.complete and set(stored.failed) == {"scope"}
    assert stored.failed["scope"].startswith("not run: today's budget does not cover its next call (at most $")
    assert stored.judge_failed.startswith("not run: ")


def test_a_call_refused_mid_conversation_cuts_that_role_short(automatic, monkeypatch):
    root = automatic
    monkeypatch.setattr(samt.cli, "agents_first_calls", lambda *args, **kwargs: 0.0)
    save(root, trust.load(root)[0].model_copy(update={"daily_limit_usd": 0.011}))
    answer, _ = stop(root)
    assert "the agents stopped at today's budget (conformance cut short; tests, scope and the judge not run)" in answer["systemMessage"]
    assert roles_called(root) == ["conformance"]
    assert spent_today(root) <= 0.011


def test_the_stopped_words():
    assert loop.stopped_words(None, ["judge"]) == "the judge not run"
    assert loop.stopped_words("tests", ["scope", "judge"]) == "tests cut short; scope and the judge not run"
    assert loop.stopped_words("judge", []) == "the judge cut short"
    spend = loop.Spend(0.0, 0.05, 0.30)
    assert loop.user_line(1, loop.AGENTS_STOPPED, spend, sent=False, stopped="the judge not run") == (
        "samt: checked after this turn; the agents stopped at today's budget (the judge not run); nothing to send back; today $0.05 of $0.30"
    )


def test_past_the_deadline_the_agents_are_not_started(automatic, monkeypatch):
    root = automatic
    monkeypatch.setattr(loop, "LOOP_DEADLINE", 1)
    answer, _ = stop(root)
    assert "the agents not started: the hook's time ran short" in answer["systemMessage"]
    assert "investigate" not in [entry.kind for entry in ledger.read(root)[0]]


@pytest.mark.parametrize("mode", ["manual", "balanced"])
def test_manual_and_balanced_have_no_loop(automatic, mode):
    root = automatic
    save(root, trust.load(root)[0].model_copy(update={"mode": mode}))
    answer, _ = stop(root)
    assert answer == {} or "systemMessage" not in answer
    assert ledger.read(root)[0] == []


def test_paused_at_the_stop_has_no_round(automatic):
    root = automatic
    trust.pause(root)
    answer, _ = stop(root)
    assert ledger.read(root)[0] == [] and "samt checked" not in answer.get("reason", "")


def test_the_status_says_the_loop_in_automatic_mode(automatic):
    root = automatic
    assert runner.invoke(hooks_app, [str(root), "--install", "--agent", "claude"]).exit_code == 0
    text = " ".join(runner.invoke(hooks_app, [str(root)]).stdout.split())
    assert hooks.LOOP_WORDS in text and "never a model" not in text.split("claude stop hook")[1].split("codex stop hook")[0]
