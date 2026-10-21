"""`samt next` from the command line: the refusals, the screen, the two
questions, the checks, the writer with a scripted client, code's checks and
the template, the four answers, the store, the copy block, the ledger kind,
the exit code. Offline: the recorded proposer reply answers the checks' call,
then one scripted reply per writer call, in order.

The project is the one `tests/test_proposer.py` records against: three
criteria written as prose and a Done line naming a file that is not there, so
the checks' report says CONTRADICTED -- one proven error, and one next step
(2.2) -- and this command still exits 0.
"""

import json
import sys
from pathlib import Path
from typing import Any

import pytest
from test_agents import reply
from test_chat import ScriptedClient, prose
from test_cli import use_client
from test_hooks import stdin_for
from test_proposer import KEY_ENV, PLANTED, recorded, sample_project, write
from typer.testing import CliRunner

import samt.measure
import samt.setup
from samt import findings, history, instructions, ledger, trust
from samt.cli import (
    EXIT_NO_REPORT,
    EXIT_OK,
    NEXT_COPY_BEGIN,
    NEXT_COPY_END,
    NEXT_DELIVERY,
    NEXT_NEEDS_TERMINAL,
    NEXT_NO_HOOK,
    NEXT_NOT_RUN,
    NEXT_PAUSED,
    NEXT_STOPPED,
    app,
    history_app,
    main,
    next_app,
)
from samt.hooks import stop_hook_check
from samt.proposer import MODEL_ENV, ProposerError  # at import, before any boundary test evicts and re-imports the proposer
from samt.report import render_text

runner = CliRunner()

CONTRADICTED_2_1 = (
    "Criterion 2.1 asks for src/app/report.py with def render, and PROJECT_STATE.md claims it is done. "
    "The report has that claim failing: the file is not on disk. Either write src/app/report.py with a render "
    "function, or correct the Done line that claims it."
)
NEXT_2_2 = "Criterion 2.2 is the next step of phase 2: make README.md document the report command, in README.md."


@pytest.fixture(autouse=True)
def _keyed_at_a_terminal(monkeypatch):
    monkeypatch.setenv(KEY_ENV, "sk-or-test-not-a-real-key")
    monkeypatch.delenv(MODEL_ENV, raising=False)
    monkeypatch.setattr(samt.setup, "interactive", lambda: True)
    monkeypatch.setattr(samt.measure, "AGENTS_MEASURED", {})


@pytest.fixture
def planted(tmp_path: Path) -> Path:
    return planted_like(tmp_path / "one")


def planted_like(where: Path) -> Path:
    """The recorded project without README.md: 2.2's claim (`README.md
    exists`, after the gate) is then UNVERIFIED and 2.2 is the current
    phase's next step -- two candidates, one proven error and one next step."""
    root, _, _ = sample_project(where)
    (root / "README.md").unlink()
    return root


def written(text: str) -> Any:
    """One writer reply: the tool called with `{text}`."""
    return reply({"text": text}, tool=instructions.TOOL_NAME)


def next_run(monkeypatch, root: Path, *args: str, client: ScriptedClient | None = None, answers: str = "y\ny\na\na\n") -> Any:
    client = client or ScriptedClient(recorded(), written(CONTRADICTED_2_1), written(NEXT_2_2))
    use_client(monkeypatch, client)
    return runner.invoke(next_app, [str(root), *args], input=answers)


def said(result: Any, prefix: str = "samt: next") -> list[str]:
    return [line for line in result.stderr.splitlines() if line.startswith(prefix)]


def stored(root: Path) -> list[instructions.Instruction]:
    return [each for _, each in instructions.read(root)[0]]


def kinds(root: Path) -> list[str]:
    return [entry.kind for entry in ledger.read(root)[0]]


# --- refusals before anything is spent ------------------------------------------------------


def test_off_a_terminal_it_is_refused_with_nothing_spent(monkeypatch, planted: Path):
    monkeypatch.setattr(samt.setup, "interactive", lambda: False)
    result = next_run(monkeypatch, planted, client=ScriptedClient())
    assert result.exit_code == EXIT_NO_REPORT and f"samt: {NEXT_NEEDS_TERMINAL}" in result.stderr
    assert ledger.read(planted)[0] == [] and stored(planted) == [] and history.read(planted)[0] == []


def test_a_folder_no_model_resolves_for_prints_the_one_message_first(monkeypatch, planted: Path):
    # The same first line as `samt .` and `samt agents` (the plan,
    # rule 7): a key exported for another program, nothing stored, no setup.
    monkeypatch.delenv(KEY_ENV)
    monkeypatch.setenv("GEMINI_API_KEY", "gm-test")
    result = next_run(monkeypatch, planted, client=ScriptedClient())
    assert result.exit_code == EXIT_NO_REPORT, result.stderr
    lines = result.stderr.splitlines()
    assert lines[0] == f"samt: this folder is not set up for samt: run `samt setup {planted}`"
    assert lines[1] == "  a key for Google Gemini is in the environment; no model is chosen for this folder"
    assert "(no model" not in result.stderr
    assert ledger.read(planted)[0] == [] and stored(planted) == [] and history.read(planted)[0] == []


def test_a_pause_a_broken_goal_file_and_a_missing_key_are_refused_before_anything_is_spent(monkeypatch, planted: Path):
    trust.pause(planted)
    result = next_run(monkeypatch, planted, client=ScriptedClient())
    assert result.exit_code == EXIT_NO_REPORT and f"samt: {NEXT_PAUSED}" in result.stderr
    trust.resume(planted)
    write(planted, "FINAL_RESULT.md", "# g\n\nno phases here\n")
    result = next_run(monkeypatch, planted, client=ScriptedClient())
    assert result.exit_code == EXIT_NO_REPORT and "FINAL_RESULT.md has no phases" in result.stderr
    root = planted_like(planted.parent / "two")
    monkeypatch.delenv(KEY_ENV)
    result = next_run(monkeypatch, root, client=ScriptedClient())
    assert result.exit_code == EXIT_NO_REPORT and KEY_ENV in result.stderr
    assert ledger.read(planted)[0] == [] and ledger.read(root)[0] == []


def test_template_still_needs_a_key_where_the_checks_call_a_model(monkeypatch, planted: Path):
    # The writer is free under --template; the checks are not, on a goal
    # written as prose.
    monkeypatch.delenv(KEY_ENV)
    result = next_run(monkeypatch, planted, "--template", client=ScriptedClient())
    assert result.exit_code == EXIT_NO_REPORT and KEY_ENV in result.stderr


# --- the screen and the first question ------------------------------------------------------


def test_the_screen_is_said_before_the_question_and_n_spends_nothing(monkeypatch, planted: Path):
    result = next_run(monkeypatch, planted, client=ScriptedClient(), answers="n\n")
    assert result.exit_code == EXIT_OK, result.stderr
    lines = said(result)
    assert lines[0].startswith("samt: next: instructions for your coding agent") and "nothing goes without your approval" in lines[0]
    assert lines[1] == "samt: next: the checks run first, as samt . does: 1 model call, no test command (pass --run-tests)"
    assert lines[2].startswith("samt: next: model ") and "shown the whole report and the goal" in lines[2] and "no run is recorded yet" in lines[2]
    assert "no file text is sent beyond the lines the report and the store already hold" in lines[2]
    assert lines[3] == "samt: next: up to 1 model call: the checks' 1, then 1 per instruction samt can already name (0: the stored findings, and the criteria the last recorded run has as not met), each priced before it"
    assert lines[4].startswith("samt: next: cost: ")
    assert lines[5] == f"samt: {NEXT_NO_HOOK}"
    assert "samt: calling " in result.stderr and "up to 1 model call" in result.stderr
    assert f"samt: {NEXT_NOT_RUN}" in result.stderr
    assert "Current phase" not in result.stdout and ledger.read(planted)[0] == [] and history.read(planted)[0] == []


def test_with_a_recorded_run_and_a_stop_hook_the_screen_counts_what_it_can_name(monkeypatch, planted: Path):
    first = next_run(monkeypatch, planted, answers="y\nn\n")
    assert first.exit_code == EXIT_OK, first.stderr
    from samt.cli import hooks_app

    assert runner.invoke(hooks_app, [str(planted), "--install", "--agent", "claude"]).exit_code == EXIT_OK
    result = next_run(monkeypatch, planted, client=ScriptedClient(), answers="n\n")
    lines = said(result)
    assert "the newest recorded report's size" in lines[2]
    # 2.1 is CONTRADICTED and not met, 2.2 not met: two instructions it can already name, plus the checks.
    assert lines[3].startswith("samt: next: up to 3 model calls: the checks' 1, then 1 per instruction samt can already name (2:")
    assert lines[5] == f"samt: {NEXT_DELIVERY}"


# --- the run: the checks, the candidates, the writer, the four answers --------------------------


def test_the_checks_report_is_on_stdout_the_instructions_on_stderr_and_the_exit_is_zero(monkeypatch, planted: Path, tmp_path: Path):
    result = next_run(monkeypatch, planted)
    assert result.exit_code == EXIT_OK, result.stderr
    # The same bytes as `samt .` prints, pinned: the report is the checks' own.
    root = planted_like(tmp_path / "same")
    use_client(monkeypatch, ScriptedClient(recorded()))
    plain = runner.invoke(app, [str(root)])
    # Stdout after the first prompt and before the second is the checks' report.
    _, _, rest = result.stdout.partition("[y/N] ")
    rest, _, _ = rest.partition("Write the first?")
    assert plain.exit_code == 1 and rest == plain.stdout and "CONTRADICTED" in rest
    lines = said(result)
    assert "samt: next: 1 proven error from the report; 1 next step" in lines
    assert "samt: next: [1 of 2] proven error (CONTRADICTED) on 2.1" in lines
    assert "samt: next: [2 of 2] next step on 2.2" in lines
    # Each approved text is stored whole: the body, the attribution, the bound.
    kept = stored(planted)
    assert [each.state for each in kept] == ["pending", "pending"]
    first, second = kept
    assert first.kind == "contradicted" and first.key == "2.1" and first.bounds == (PLANTED,) and not first.template
    assert first.text.splitlines() == [
        CONTRADICTED_2_1,
        f"-- rests on: the report of {instructions.when(first.fact.at)} has 2.1 CONTRADICTED: PROJECT_STATE.md says done and the disk disagrees",
        f"-- change only {PLANTED} and that Done line in PROJECT_STATE.md; touch nothing else",
    ]
    assert second.kind == "next-step" and second.key == "2.2" and second.bounds == ("README.md",)
    assert second.text.splitlines()[1:] == [
        f"-- rests on: the report of {instructions.when(second.fact.at)} has 2.2 as not met",
        "-- change only README.md; touch nothing else",
    ]
    assert first.stamps[PLANTED] == "absent" and second.stamps["README.md"] == "absent"
    assert first.destination is not None and first.destination.provider == "openrouter"
    # The copy block, twice, and the last line's count.
    assert result.stderr.count(NEXT_COPY_BEGIN) == 2 and result.stderr.count(NEXT_COPY_END) == 2
    assert "samt: next: 2 instructions written by the model, 0 shown as the template; 2 approved, 0 deleted, 0 not reached" in lines
    assert kinds(planted) == ["propose", "next", "next"]
    assert len(history.read(planted)[0]) == 1


def test_the_whole_screen_as_the_user_sees_it(monkeypatch, planted: Path):
    # The transcript, for the plan's reader: every stderr line of a run that
    # approves the first and deletes the second. Pinned on its shape, not its
    # instants.
    result = next_run(monkeypatch, planted, answers="y\ny\na\nd\n")
    assert result.exit_code == EXIT_OK, result.stderr
    text = result.stderr + result.stdout  # the questions are prompts, on stdout
    for needle in (
        "samt: next: instructions for your coding agent",
        "Run the checks and write? [y/N]",
        "samt: next: 1 proven error from the report; 1 next step",
        "Write the first? [y/N]",
        "samt: next: [1 of 2] proven error (CONTRADICTED) on 2.1",
        "---- the model's text; the last two lines are samt's and stay ----",
        CONTRADICTED_2_1,
        "Approve, edit, delete, or Enter to stop [a/e/d]:",
        "samt: next: approved and stored (pending) in",
        NEXT_COPY_BEGIN,
        NEXT_COPY_END,
        "samt: next: [2 of 2] next step on 2.2",
        "samt: next: deleted; not proposed again while its fact stands",
        "samt: next: 2 instructions written by the model, 0 shown as the template; 1 approved, 1 deleted, 0 not reached",
    ):
        assert needle in text, needle
    assert [each.state for each in stored(planted)] == ["pending", "deleted"]


def test_the_price_line_is_on_the_stream_before_every_call(monkeypatch, planted: Path):
    seen: list[str] = []

    class Listening(ScriptedClient):
        def create(self, **kwargs: Any) -> Any:
            sys.stderr.flush()
            seen.append(sys.stderr.buffer.getvalue().decode("utf-8"))
            return super().create(**kwargs)

    client = Listening(recorded(), written(CONTRADICTED_2_1), written(NEXT_2_2))
    result = next_run(monkeypatch, planted, client=client)
    assert result.exit_code == EXIT_OK, result.stderr
    assert "up to 1 model call" in seen[0] and "samt: next: cost: " in seen[0]
    # The writer's call: its own price line, and the second ceiling with the count known.
    assert seen[1].count("samt: calling ") == 2 and "2 instructions to write, one call each" in seen[1]
    assert seen[2].count("samt: calling ") == 3
    # The writer sees the picture then the facts, one forced strict tool with one field.
    body = client.calls[1]
    tool = body["tools"][0]["function"]
    assert tool["name"] == instructions.TOOL_NAME and tool["strict"] is True and list(tool["parameters"]["properties"]) == ["text"]
    assert body["tool_choice"]["function"]["name"] == instructions.TOOL_NAME and body["max_tokens"] == instructions.MAX_TOKENS
    user = body["messages"][1]["content"]
    assert user.index("# goal") < user.index("# the report of") < user.index("# samt agents") < user.index("# the instruction's facts")
    assert render_text(history.read(planted)[0][0].report) in user
    assert "the Done line the report accuses: |" in user and f"the bounds (name each, and no other file): {PLANTED}" in user


def test_a_text_that_fails_a_check_shows_the_template_with_the_reason(monkeypatch, planted: Path):
    outside = "Criterion 2.1: write src/app/report.py and also fix src/app/models.py while there."
    verdict = "Criterion 2.1 is CONTRADICTED: write src/app/report.py."
    other = "Criterion 2.1 and 1.1: write src/app/report.py."
    unnamed = "Criterion 2.1: write the report module."
    client = ScriptedClient(recorded(), written(outside), written(verdict))
    result = next_run(monkeypatch, planted, client=client, answers="y\ny\n\n")
    lines = said(result)
    assert "samt: next: the model's text failed: names src/app/models.py, outside the instruction's bounds; the template is shown" in lines
    assert "---- the template; the last two lines are samt's and stay ----" in result.stderr
    assert "Either make src/app/report.py do what 2.1 says, or correct that Done line." in result.stderr
    assert f"samt: {NEXT_STOPPED}" in result.stderr
    assert "samt: next: 0 instructions written by the model, 1 shown as the template (the model's text failed: names src/app/models.py, outside the instruction's bounds; the template is shown); 0 approved, 0 deleted, 2 not reached" in lines
    for text, why in ((verdict, "carries a verdict word (CONTRADICTED)"), (other, "names another criterion of the goal, 1.1"), (unnamed, f"does not name {PLANTED}")):
        root = planted_like(planted.parent / why[:5].strip().replace(" ", "_"))
        result = next_run(monkeypatch, root, client=ScriptedClient(recorded(), written(text)), answers="y\ny\n\n")
        assert f"samt: next: the model's text failed: {why}" in result.stderr, why


def test_a_failed_call_a_reply_that_is_not_the_tool_and_a_hold_each_show_the_template(monkeypatch, planted: Path):
    client = ScriptedClient(recorded(), ProposerError("openrouter reported an error: boom"), prose("I would rather talk."))
    result = next_run(monkeypatch, planted, client=client, answers="y\ny\na\na\n")
    assert result.exit_code == EXIT_OK, result.stderr
    lines = said(result)
    assert "samt: next: the model's call failed: openrouter reported an error: boom; the template is shown" in lines
    assert any(line.startswith("samt: next: the model's reply failed: ") for line in lines)
    assert all(each.template for each in stored(planted)) and kinds(planted) == ["propose", "next"]
    # A pause typed elsewhere stops the next call: the template, and no call.
    root = planted_like(planted.parent / "paused")
    calls: list[int] = []

    class Pausing(ScriptedClient):
        def create(self, **kwargs: Any) -> Any:
            calls.append(1)
            completion = super().create(**kwargs)
            trust.pause(root)
            return completion

    result = next_run(monkeypatch, root, client=Pausing(recorded(), written(CONTRADICTED_2_1)), answers="y\ny\na\na\n")
    assert result.exit_code == EXIT_OK and len(calls) == 1
    assert any("no model call: paused" in line and "the template is shown" in line for line in said(result))


def test_template_makes_no_writer_call_and_every_text_is_the_template(monkeypatch, planted: Path):
    client = ScriptedClient(recorded())
    result = next_run(monkeypatch, planted, "--template", client=client)
    assert result.exit_code == EXIT_OK, result.stderr
    assert "samt: next: --template: no writer call" in result.stderr
    assert len(client.calls) == 1 and kinds(planted) == ["propose"]
    kept = stored(planted)
    assert len(kept) == 2 and all(each.template and each.destination is None for each in kept)
    assert kept[0].text.startswith("Criterion 2.1 says: ")
    assert "samt: next: 0 instructions written by the model, 2 shown as the template; 2 approved" in result.stderr


def test_an_edit_may_widen_the_bounds_when_confirmed_and_the_other_checks_still_apply(monkeypatch, planted: Path):
    edit = "Criterion 2.1: write src/app/report.py with def render, and import Claim from src/app/models.py."
    # The edit names a listed path outside the bounds: the bounds are listed
    # as they would be and confirmed; then a second edit carries a verdict
    # word and is asked again; Enter on an empty edit keeps the shown text.
    answers = "y\ny\ne\n" + edit + "\n\ny\ne\nCriterion 2.1 is VERIFIED in src/app/report.py and src/app/models.py.\n\ne\n\na\nd\n"
    result = next_run(monkeypatch, planted, answers=answers)
    assert result.exit_code == EXIT_OK, result.stderr
    lines = said(result)
    assert "samt: next: bounds: src/app/report.py, and now src/app/models.py" in lines
    assert "samt: next: the edit failed: carries a verdict word (VERIFIED): an instruction relays a verdict as the report's, in the line code appends, never as its own; type it again" in lines
    assert "---- your text; the last two lines are samt's and stay ----" in result.stderr
    first = stored(planted)[0]
    assert first.bounds == (PLANTED, "src/app/models.py") and not first.template and first.destination is None
    assert first.text.splitlines()[0] == edit
    assert first.text.splitlines()[-1] == f"-- change only {PLANTED} and src/app/models.py and that Done line in PROJECT_STATE.md; touch nothing else"
    assert set(first.stamps) == {PLANTED, "src/app/models.py"}


def test_a_deleted_candidate_is_not_proposed_again_while_its_fact_stands_and_a_pending_one_waits(monkeypatch, planted: Path):
    first = next_run(monkeypatch, planted, answers="y\ny\na\nd\n")
    assert first.exit_code == EXIT_OK, first.stderr
    second = next_run(monkeypatch, planted, client=ScriptedClient(recorded()), answers="y\n")
    assert second.exit_code == EXIT_OK, second.stderr
    lines = said(second)
    assert any(line.startswith("samt: next: pending: the proven error (CONTRADICTED) on 2.1") and "not proposed again" in line for line in lines)
    assert "samt: next: 1 candidate you deleted earlier stands unchanged and is not proposed again" in lines
    assert "samt: next: nothing to write: no error, no drift and no next step the facts can bound" in lines
    assert "Write the first?" not in second.stderr and kinds(planted).count("next") == 2
    # The fact changes -- 2.2 is reworded, so its goal version differs -- and
    # the deleted candidate returns.
    goal = (planted / "FINAL_RESULT.md").read_text(encoding="utf-8")
    write(planted, "FINAL_RESULT.md", goal.replace("README.md documents the report command", "README.md documents the report command and its flags"))
    third = next_run(monkeypatch, planted, client=ScriptedClient(recorded(), written(NEXT_2_2)), answers="y\ny\n\n")
    assert "samt: next: 1 next step" in said(third), third.stderr
    assert "you deleted earlier" not in third.stderr


def test_the_checks_failing_after_the_question_is_a_line_and_the_findings_still_come(monkeypatch, planted: Path, tmp_path: Path):
    from test_hooks import claimed, cleared, stored_run

    cleared()
    stored_run(planted, claimed())
    client = ScriptedClient(ProposerError("openrouter rate limit reached. Wait, then retry."), written("Criterion 1.1 says the check method is real; Samt's conformance agent raised that it returns True whatever holds. Check src/app/models.py and make the check mean something."))
    result = next_run(monkeypatch, planted, client=client, answers="y\ny\na\n")
    assert result.exit_code == EXIT_OK, result.stderr
    lines = said(result)
    assert any(line.startswith("samt: next: the checks could not run: openrouter rate limit reached") for line in lines)
    assert any(line.startswith("samt: next: 1 raised error from samt agents 2026-10-18 09:41Z (openai/gpt-6-luna on openrouter judged by vendor/cleared-judge on openrouter; the pair cleared the bar)") for line in lines)
    assert "Current phase" not in result.stdout and history.read(planted)[0] == []
    kept = stored(planted)
    assert len(kept) == 1 and kept[0].kind == "not-as-claimed" and kept[0].bounds == ("src/app/models.py",)
    assert "-- rests on: Samt's conformance agent raised this and the judge kept it (samt agents, 2026-10-18 09:41Z); an opinion, nothing Samt reports depends on it" in kept[0].text
    assert "the pair measured below" not in kept[0].text
    # The picture said the checks could not run.
    assert "# the report: the checks could not run (openrouter rate limit reached" in client.calls[1]["messages"][1]["content"]


def test_a_finding_from_a_pair_below_the_bar_is_a_candidate_with_a_warning_above_and_inside_it(monkeypatch, planted: Path):
    from test_hooks import LUNA, claimed, stored_run

    stored_run(planted, claimed(), judge=LUNA)
    result = next_run(monkeypatch, planted, "--template", client=ScriptedClient(recorded()), answers="y\ny\nd\na\n\n")
    assert result.exit_code == EXIT_OK, result.stderr
    lines = said(result)
    assert "samt: next: warning: this finding comes from a pair that is not measured on the sample projects" in lines
    assert any(
        line.startswith(
            "samt: next: 1 proven error from the report; 1 raised error from samt agents 2026-10-18 09:41Z "
            "(openai/gpt-6-luna on openrouter judged by itself; the pair is not measured on the sample projects); 1 next step"
        )
        for line in lines
    )
    kept = stored(planted)
    raised = [each for each in kept if each.kind == "not-as-claimed"]
    assert len(raised) == 1 and raised[0].text.splitlines()[-2].endswith("; this finding comes from a pair that is not measured on the sample projects")


def test_unclear_and_untouched_findings_and_older_goal_findings_are_set_aside(monkeypatch, planted: Path):
    from test_hooks import CLEARED_JUDGE, cleared, stored_run, unclear
    from samt.models import Finding

    cleared()
    untouched = Finding(kind="untouched", role="scope", phase=2, criterion=2, concern="no work went to it")
    stored_run(planted, unclear(), untouched)
    write(planted, "FINAL_RESULT.md", (planted / "FINAL_RESULT.md").read_text(encoding="utf-8").replace("README.md documents the report command", "README.md documents the report command in full"))
    result = next_run(monkeypatch, planted, "--template", client=ScriptedClient(recorded()), answers="y\nn\n")
    lines = said(result)
    assert any(line.startswith("samt: next: set aside: a unclear finding on 2.2 is on an older goal") for line in lines)
    assert any(line.startswith("samt: next: set aside: a untouched finding on 2.2 is on an older goal") for line in lines)


def test_the_store_is_outside_the_repo_sealed_and_history_says_where(monkeypatch, planted: Path):
    result = next_run(monkeypatch, planted, "--template", client=ScriptedClient(recorded()))
    assert result.exit_code == EXIT_OK, result.stderr
    where = instructions.directory(planted)
    assert where.is_relative_to(trust.config_dir()) and not where.is_relative_to(planted)
    files = sorted(path.name for path in where.iterdir())
    assert len(files) == 4 and sum(name.endswith(".seal") for name in files) == 2
    shown = runner.invoke(history_app, [str(planted)])
    assert f"samt: samt next keeps its instructions in {where}, outside the project; samt history does not read them" in shown.stderr
    assert "instruction" not in shown.stdout.lower()
    payload = json.loads(runner.invoke(history_app, [str(planted), "--json"]).stdout)
    assert "instructions" not in payload and "next" not in payload


def test_the_approved_instruction_reaches_the_coding_agent_once_through_the_stop_hook(monkeypatch, planted: Path):
    result = next_run(monkeypatch, planted, answers="y\ny\na\nd\n")
    assert result.exit_code == EXIT_OK, result.stderr
    code, answer = stop_hook_check(planted, stdin_for("claude", planted))
    assert code == 0 and answer is not None
    reason = json.loads(answer)["reason"]
    first = stored(planted)[0]
    assert reason == (
        f"An instruction the user approved at a terminal (samt next, {instructions.when(first.at)}):\n"
        + first.text
    )
    assert stored(planted)[0].state == "delivered"
    assert stop_hook_check(planted, stdin_for("claude", planted)) == (0, None)
    later = next_run(monkeypatch, planted, client=ScriptedClient(recorded()), answers="y\n")
    assert any(line.startswith("samt: next: delivered: the proven error (CONTRADICTED) on 2.1") for line in said(later))


def test_the_command_is_dispatched_by_name_and_its_help_says_what_it_is(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["samt", "next", "--help"])
    with pytest.raises(SystemExit) as caught:
        main()
    assert caught.value.code == 0
    text = " ".join(runner.invoke(next_app, ["--help"]).stdout.split())
    assert "yours to approve" in text and "--template" in text


def test_no_other_entry_point_knows_the_instructions(monkeypatch, planted: Path):
    from samt.cli import mcp_app
    from samt.models import Report

    for typer_app in (app, mcp_app):
        text = " ".join(runner.invoke(typer_app, ["--help"]).stdout.split())
        assert "--next" not in text and "instruction" not in text
    assert not any("instruction" in name or "next" in name and name != "next_criterion" for name in Report.model_fields)
    assert "instruction" not in history.Entry.model_fields
