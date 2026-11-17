"""`samt next` from the command line: the refusals, the screen, the
question, the checks, the writer with a scripted client, code's checks and
the template, the four answers, the store, the copy block, the ledger kind,
the exit code. Offline: the recorded proposer reply answers the checks' call,
then one scripted reply per writer call, in order.

The project is the one `tests/test_proposer.py` records against: three
criteria written as prose and a Done line naming a file that is not there, so
the checks' report says CONTRADICTED -- one Done line the disk disproves, and
one next step (2.2) -- and this command still exits 0.

The screen is the shape of docs/boundaries/screens.md since step 7 of
the plan (2026-10-24): the four items before the one question,
the checks in one line, `To write`, each instruction under its title, and
`Result` last. Most assertions read the screen flattened (`flat`), so a
sentence is pinned whatever the width wrapped it at.
"""

import json
import re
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

import samt.cli
import samt.measure
import samt.setup
from samt import findings, history, instructions, ledger, screen, trust
from samt.cli import (
    EXIT_NO_REPORT,
    EXIT_OK,
    NEXT_APPROVED_NO_HOOK,
    NEXT_COPY_BEGIN,
    NEXT_COPY_END,
    NEXT_DELETED,
    NEXT_NEEDS_TERMINAL,
    NEXT_NOT_RUN,
    NEXT_PAUSED,
    NEXT_STOPPED,
    NEXT_TITLE,
    app,
    history_app,
    main,
    next_app,
)
from samt.hooks import stop_hook_check
from samt.proposer import MODEL_ENV, ProposerError  # at import, before any boundary test evicts and re-imports the proposer
from samt.report import render_text
from samt.trust import Price

runner = CliRunner()

CONTRADICTED_2_1 = (
    "Criterion 2.1 asks for src/app/report.py with def render, and PROJECT_STATE.md claims it is done. "
    "The report has that claim failing: the file is not on disk. Either write src/app/report.py with a render "
    "function, or correct the Done line that claims it."
)
NEXT_2_2 = "Criterion 2.2 is the next step of phase 2: make README.md document the report command, in README.md."
CHECKS_LINE = "The checks: 1 Done line contradicted (2.1), 2 of 3 criteria not met (2.1, 2.2); phase 2 of 2"
LISTED = Price(input_per_million=0.1, output_per_million=0.4)
"""A price OpenRouter lists for the model, so the figures show: the list is
read once per process in a real run and never in a test."""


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
    phase's next step -- two candidates, one Done line the disk disproves
    and one next step."""
    root, _, _ = sample_project(where)
    (root / "README.md").unlink()
    return root


def written(text: str) -> Any:
    """One writer reply: the tool called with `{text}`."""
    return reply({"text": text}, tool=instructions.TOOL_NAME)


def next_run(monkeypatch, root: Path, *args: str, client: ScriptedClient | None = None, answers: str = "y\na\na\n") -> Any:
    client = client or ScriptedClient(recorded(), written(CONTRADICTED_2_1), written(NEXT_2_2))
    use_client(monkeypatch, client)
    return runner.invoke(next_app, [str(root), *args], input=answers)


def flat(result: Any) -> str:
    """stderr as one line of words: a sentence the width wrapped is whole."""
    return " ".join(result.stderr.split())


def words(text: str) -> str:
    return " ".join(text.split())


def stored(root: Path) -> list[instructions.Instruction]:
    return [each for _, each in instructions.read(root)[0]]


def kinds(root: Path) -> list[str]:
    return [entry.kind for entry in ledger.read(root)[0]]


# --- refusals before anything is spent ------------------------------------------------------


def test_off_a_terminal_it_is_refused_with_nothing_spent(monkeypatch, planted: Path):
    monkeypatch.setattr(samt.setup, "interactive", lambda: False)
    result = next_run(monkeypatch, planted, client=ScriptedClient())
    assert result.exit_code == EXIT_NO_REPORT and result.stderr.splitlines() == [f"samt: {NEXT_NEEDS_TERMINAL}"]
    # The one message every paid command prints there (rule 7 of docs/boundaries/screens.md).
    assert NEXT_NEEDS_TERMINAL == screen.said("needs_terminal", command="next")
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
    assert result.exit_code == EXIT_NO_REPORT and result.stderr.splitlines() == [f"samt: {NEXT_PAUSED}"]
    assert NEXT_PAUSED == screen.said("paused")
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


# --- the screen and the question ------------------------------------------------------------


def test_the_screen_is_the_four_items_before_the_question_and_n_spends_nothing(monkeypatch, planted: Path):
    result = next_run(monkeypatch, planted, client=ScriptedClient(), answers="n\n")
    assert result.exit_code == EXIT_OK, result.stderr
    lines = result.stderr.splitlines()
    assert lines[0] == NEXT_TITLE
    items = [line for line in lines[1:] if re.match(r"^  [A-Z][a-z]+:", line)]
    assert [line.split(":")[0].strip() for line in items] == list(screen.LABELS)
    text = flat(result)
    assert (
        "Does: the checks first (1 model call, no test command: pass --run-tests), then one model call per "
        "instruction the checks find, each priced first; you approve, edit or delete each"
    ) in text
    assert "on OpenRouter (https://openrouter.ai/api/v1)" in text
    assert re.search(
        r"Sent: for the checks, the file tree and symbol names, never file contents; for each instruction, the report, "
        r"the goal and its facts \(about \d+ bytes\), no other file text",
        text,
    ), text
    assert "Cost: " in text and "today $0.00 so far" in text
    # The four items and nothing else before the question (decided 2026-10-26):
    # what becomes of an approved instruction is said when one is approved.
    assert [line for line in lines[1:-1] if not line.startswith(" " * screen.COLUMN)] == items
    assert "stop hook" not in text
    # The price line's facts are the items: no `calling` line before the question.
    assert "samt: calling " not in result.stderr
    assert lines[-1] == f"samt: {NEXT_NOT_RUN}" and NEXT_NOT_RUN == screen.said("not_run")
    assert "Run the checks and write? [y/N]" in result.stdout
    assert "Current phase" not in result.stdout and ledger.read(planted)[0] == [] and history.read(planted)[0] == []


def test_with_a_recorded_run_and_a_stop_hook_the_screen_counts_what_it_can_name(monkeypatch, planted: Path):
    first = next_run(monkeypatch, planted, answers="y\n\n")
    assert first.exit_code == EXIT_OK, first.stderr
    from samt.cli import hooks_app

    assert runner.invoke(hooks_app, [str(planted), "--install", "--agent", "claude"]).exit_code == EXIT_OK
    result = next_run(monkeypatch, planted, client=ScriptedClient(), answers="n\n")
    text = flat(result)
    assert re.search(r"the report, the goal and its facts \(about [\d.]+ kB\)", text), text
    # 2.1 is CONTRADICTED and not met, 2.2 not met: two instructions it can already name.
    assert "then one model call per instruction (2 known so far), each priced first" in text
    assert "stop hook" not in text


def test_details_says_how_the_most_was_counted_and_the_picture_in_tokens(monkeypatch, planted: Path):
    # Rule 11: the token figure and the ceiling's derivation moved to --details.
    monkeypatch.setattr(samt.cli, "listed_price", lambda model, provider, client=None: LISTED)
    default = next_run(monkeypatch, planted, client=ScriptedClient(), answers="n\n")
    detailed = next_run(monkeypatch, planted, "--details", client=ScriptedClient(), answers="n\n")
    for each in ("the picture the writer is shown: about", "0 instructions known so far", "cost, at most about", "no run is recorded yet, so the report's size"):
        assert each not in flat(default) and each in flat(detailed), each


# --- the run: the checks, the candidates, the writer, the four answers --------------------------


def test_the_checks_are_one_line_the_report_is_on_stdout_under_details_and_the_exit_is_zero(monkeypatch, planted: Path, tmp_path: Path):
    result = next_run(monkeypatch, planted, "--details")
    assert result.exit_code == EXIT_OK, result.stderr
    # The same bytes as `samt . --details` prints, under --details (decided
    # 2026-10-21, question 1): stdout after the first prompt and before the
    # first answer's.
    root = planted_like(tmp_path / "same")
    use_client(monkeypatch, ScriptedClient(recorded()))
    plain = runner.invoke(app, [str(root), "--details"])
    _, _, rest = result.stdout.partition("[y/N] ")
    rest, _, _ = rest.partition("Approve, edit")
    assert plain.exit_code == 1 and rest == plain.stdout and "CONTRADICTED" in rest
    # Without the flag: the one line, the report recorded, nothing on stdout but the questions.
    quiet_root = planted_like(tmp_path / "quiet")
    quiet = next_run(monkeypatch, quiet_root)
    assert quiet.exit_code == EXIT_OK, quiet.stderr
    assert "Current phase" not in quiet.stdout and len(history.read(quiet_root)[0]) == 1
    assert flat(quiet).count(CHECKS_LINE) == 1  # once, last in the result (decided 2026-10-25)
    lines = quiet.stderr.splitlines()
    to_write = lines.index("To write")
    # Under a line per source (item 18 of the plan).
    assert lines[to_write + 1 : to_write + 4] == [
        "  from the report",
        "    1  a Done line the disk disproves  2.1",
        "    2  next step                       2.2",
    ]
    assert "[1 of 2]  a Done line the disk disproves, 2.1" in lines and "[2 of 2]  next step, 2.2" in lines
    # Each approved text is stored whole: the body, the attribution, the bound.
    kept = stored(quiet_root)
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
    # The copy block, twice, and the result's count, then the checks' line last.
    assert quiet.stderr.count(NEXT_COPY_BEGIN) == 2 and quiet.stderr.count(NEXT_COPY_END) == 2
    result_ = lines.index("Result")
    assert words(" ".join(lines[result_ + 1 :])).startswith("2 instructions written by the model; 2 approved, 0 deleted ")
    assert words(" ".join(lines[result_ + 1 :])).endswith(CHECKS_LINE)
    assert kinds(quiet_root) == ["propose", "next", "next"]


WHOLE_SCREEN = """\
samt next: writes instructions for your coding agent from what samt found
  Does:   the checks first (1 model call, no test command: pass --run-tests),
          then one model call per instruction the checks find, each priced
          first; you approve, edit or delete each
  Model:  openai/gpt-6-luna on OpenRouter (https://openrouter.ai/api/v1)
  Sent:   for the checks, the file tree and symbol names, never file contents;
          for each instruction, the report, the goal and its facts (about 469
          bytes), no other file text
  Cost:   at most $0.01, priced by the provider; today $0.00 so far
<warnings>
To write
  from the report
    1  a Done line the disk disproves  2.1
    2  next step                       2.2
  2 instructions, one model call each, at most $0.01 more; the first is written
  now.
[1 of 2]  a Done line the disk disproves, 2.1
  calling openai/gpt-6-luna: call 1 of at most 2; at most $0.01, priced by the
  provider; today under a cent so far
---- the model's text, then samt's two lines ----
<2.1>
----
  approved; samt keeps it outside this project until a samt stop hook is
  installed (`samt hooks --install`), and it is below to copy by hand
---- the instruction, to copy by hand: from here ----
<2.1>
---- to here ----
[2 of 2]  next step, 2.2
  calling openai/gpt-6-luna: call 2 of at most 2; at most $0.01, priced by the
  provider; today under a cent so far
---- the model's text, then samt's two lines ----
<2.2>
----
  deleted; not proposed again while its fact stands
Result
  2 instructions written by the model; 1 approved, 1 deleted
  Recorded in .samt/history, new and git-ignored; `samt history` reads it
  The checks: 1 Done line contradicted (2.1), 2 of 3 criteria not met (2.1,
  2.2); phase 2 of 2
"""


def test_the_whole_screen_as_the_user_sees_it(monkeypatch, planted: Path):
    # The reader's transcript (the plan, Part 5): every stderr
    # line of a run that approves the first and deletes the second, with a
    # model chosen and a listed price so the figures show. The checks'
    # own warnings (the gate's, as `samt .` prints them) and each instruction's
    # three lines are folded into one placeholder each; the instants into one.
    monkeypatch.setenv(MODEL_ENV, "openai/gpt-6-luna")
    monkeypatch.setattr(samt.cli, "listed_price", lambda model, provider, client=None: LISTED)
    result = next_run(monkeypatch, planted, answers="y\na\nd\n")
    assert result.exit_code == EXIT_OK, result.stderr
    first, second = stored(planted)
    shown = result.stderr
    for text, name in ((first.text, "<2.1>"), (second.text, "<2.2>")):
        shown = shown.replace(text + "\n", name + "\n")
    lines = shown.splitlines()
    warned = [index for index, line in enumerate(lines) if line.startswith("samt: warning: ")]
    assert warned == list(range(warned[0], warned[-1] + 1)) and len(warned) == 4
    lines[warned[0] : warned[-1] + 1] = ["<warnings>"]
    assert lines == WHOLE_SCREEN.splitlines()
    # The questions are prompts, on stdout, one before the checks and one per instruction.
    assert result.stdout.count("Run the checks and write? [y/N] ") == 1
    assert result.stdout.count("Approve, edit, delete, or Enter to stop [a/e/d]: ") == 2
    assert "Write the first?" not in result.stdout + result.stderr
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
    assert words(seen[0]).startswith(NEXT_TITLE) and "Cost: " in seen[0] and "today $0.00 so far" in words(seen[0])
    # Each writer call: its own line, `session_call`'s, with this call's number.
    assert "calling openai/gpt-6-luna" in words(seen[1]) and "call 1 of at most 2;" in words(seen[1]) and "To write" in seen[1]
    assert "call 2 of at most 2;" in words(seen[2])
    # The writer sees the picture then the facts, one forced strict tool with one field.
    body = client.calls[1]
    tool = body["tools"][0]["function"]
    assert tool["name"] == instructions.TOOL_NAME and tool["strict"] is True and list(tool["parameters"]["properties"]) == ["text"]
    assert body["tool_choice"]["function"]["name"] == instructions.TOOL_NAME and body["max_tokens"] == instructions.MAX_TOKENS
    user = body["messages"][1]["content"]
    assert user.index("# goal") < user.index("# the report of") < user.index("# samt agents") < user.index("# the instruction's facts")
    assert render_text(history.read(planted)[0][0].report) in user  # the screen's lines, without --details
    assert "the Done line the report accuses: |" in user and f"the bounds (name each, and no other file): {PLANTED}" in user
    # The writer's facts keep the kind words they were recorded on (the wire is frozen).
    assert "# the instruction's facts: a proven error (CONTRADICTED)" in user


def test_a_text_that_fails_a_check_shows_the_template_with_the_reason(monkeypatch, planted: Path):
    outside = "Criterion 2.1: write src/app/report.py and also fix src/app/models.py while there."
    verdict = "Criterion 2.1 is CONTRADICTED: write src/app/report.py."
    other = "Criterion 2.1 and 1.1: write src/app/report.py."
    unnamed = "Criterion 2.1: write the report module."
    client = ScriptedClient(recorded(), written(outside), written(verdict))
    result = next_run(monkeypatch, planted, client=client, answers="y\n\n")
    text = flat(result)
    assert "the model's text failed: names src/app/models.py, outside the instruction's bounds; the template is shown" in text
    assert "---- the template, then samt's two lines ----" in result.stderr
    assert "Either make src/app/report.py do what 2.1 says, or correct that Done line." in result.stderr
    assert words(NEXT_STOPPED) in text
    assert (
        "Result 1 shown as samt's fixed text (the model's text failed: names src/app/models.py, outside the "
        "instruction's bounds); 0 approved, 0 deleted, 2 not reached"
    ) in text
    for text_, why in ((verdict, "carries a verdict word (CONTRADICTED)"), (other, "names another criterion of the goal, 1.1"), (unnamed, f"does not name {PLANTED}")):
        root = planted_like(planted.parent / why[:5].strip().replace(" ", "_"))
        result = next_run(monkeypatch, root, client=ScriptedClient(recorded(), written(text_)), answers="y\n\n")
        assert f"the model's text failed: {why}" in flat(result), why


def test_a_failed_call_a_reply_that_is_not_the_tool_and_a_hold_each_show_the_template(monkeypatch, planted: Path):
    client = ScriptedClient(recorded(), ProposerError("openrouter reported an error: boom"), prose("I would rather talk."))
    result = next_run(monkeypatch, planted, client=client, answers="y\na\na\n")
    assert result.exit_code == EXIT_OK, result.stderr
    text = flat(result)
    assert "the model's call failed: openrouter reported an error: boom; the template is shown" in text
    assert "the model's reply failed: " in text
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

    result = next_run(monkeypatch, root, client=Pausing(recorded(), written(CONTRADICTED_2_1)), answers="y\na\na\n")
    assert result.exit_code == EXIT_OK and len(calls) == 1
    assert re.search(r"no model call: paused[^;]*; the template is shown", flat(result)), flat(result)


def test_template_makes_no_writer_call_and_every_text_is_the_template(monkeypatch, planted: Path):
    client = ScriptedClient(recorded())
    result = next_run(monkeypatch, planted, "--template", client=client)
    assert result.exit_code == EXIT_OK, result.stderr
    text = flat(result)
    assert "then every instruction as samt's fixed text (--template: no model call for them)" in text
    assert "; for the checks only (--template)" in text and "2 instructions, each samt's fixed text (--template); the first is shown now." in text
    assert "samt: calling" not in result.stderr and "calling " not in text
    assert len(client.calls) == 1 and kinds(planted) == ["propose"]
    kept = stored(planted)
    assert len(kept) == 2 and all(each.template and each.destination is None for each in kept)
    assert kept[0].text.startswith("Criterion 2.1 says: ")
    assert "2 shown as samt's fixed text (--template); 2 approved, 0 deleted" in text


def test_an_edit_may_widen_the_bounds_when_confirmed_and_the_other_checks_still_apply(monkeypatch, planted: Path):
    edit = "Criterion 2.1: write src/app/report.py with def render, and import Claim from src/app/models.py."
    # The edit names a listed path outside the bounds: the bounds are listed
    # as they would be and confirmed; then a second edit carries a verdict
    # word and is asked again; Enter on an empty edit keeps the shown text.
    answers = "y\ne\n" + edit + "\ny\ne\nCriterion 2.1 is VERIFIED in src/app/report.py and src/app/models.py.\ne\n\na\nd\n"
    result = next_run(monkeypatch, planted, answers=answers)
    assert result.exit_code == EXIT_OK, result.stderr
    text = flat(result)
    assert "bounds: src/app/report.py, and now src/app/models.py" in text
    assert "the edit failed: carries a verdict word (VERIFIED): an instruction relays a verdict as the report's, in the line code appends, never as its own; type it again" in text
    assert "---- your text, then samt's two lines ----" in result.stderr
    # The title is said again above each text shown again.
    assert result.stderr.splitlines().count("[1 of 2]  a Done line the disk disproves, 2.1") == 4
    first = stored(planted)[0]
    assert first.bounds == (PLANTED, "src/app/models.py") and not first.template and first.destination is None
    assert first.text.splitlines()[0] == edit
    assert first.text.splitlines()[-1] == f"-- change only {PLANTED} and src/app/models.py and that Done line in PROJECT_STATE.md; touch nothing else"
    assert set(first.stamps) == {PLANTED, "src/app/models.py"}


def test_a_deleted_candidate_is_not_proposed_again_while_its_fact_stands_and_a_pending_one_waits(monkeypatch, planted: Path):
    first = next_run(monkeypatch, planted, answers="y\na\nd\n")
    assert first.exit_code == EXIT_OK, first.stderr
    assert words(NEXT_APPROVED_NO_HOOK) in flat(first) and words(NEXT_DELETED) in flat(first)
    second = next_run(monkeypatch, planted, client=ScriptedClient(recorded()), answers="y\n")
    assert second.exit_code == EXIT_OK, second.stderr
    text = flat(second)
    assert re.search(r"pending: a Done line the disk disproves on 2\.1, approved [^,]+, waits for your coding agent's next stop; not proposed again", text), text
    assert "1 candidate you deleted earlier stands unchanged and is not proposed again" in text
    assert f"To write {instructions.NOTHING_TO_WRITE}" in text
    assert "Approve, edit" not in second.stdout and kinds(planted).count("next") == 2
    # Nothing written: the result is the record and the checks' line.
    assert text.endswith(f"Result Recorded in .samt/history (2 runs kept) {CHECKS_LINE}")
    # The fact changes -- 2.2 is reworded, so its goal version differs -- and
    # the deleted candidate returns.
    goal = (planted / "FINAL_RESULT.md").read_text(encoding="utf-8")
    write(planted, "FINAL_RESULT.md", goal.replace("README.md documents the report command", "README.md documents the report command and its flags"))
    third = next_run(monkeypatch, planted, client=ScriptedClient(recorded(), written(NEXT_2_2)), answers="y\n\n")
    assert "    1  next step  2.2" in third.stderr.splitlines(), third.stderr
    assert "you deleted earlier" not in third.stderr


def test_the_checks_failing_after_the_question_is_a_line_and_the_findings_still_come(monkeypatch, planted: Path, tmp_path: Path):
    from test_hooks import claimed, cleared, stored_run

    cleared()
    stored_run(planted, claimed())
    client = ScriptedClient(ProposerError("openrouter rate limit reached. Wait, then retry."), written("Criterion 1.1 says the check method is real; Samt's conformance agent raised that it returns True whatever holds. Check src/app/models.py and make the check mean something."))
    result = next_run(monkeypatch, planted, client=client, answers="y\na\n")
    assert result.exit_code == EXIT_OK, result.stderr
    text = flat(result)
    assert "The checks could not run: openrouter rate limit reached" in text and "no instruction came from the report this run, and the writer was told" in text
    # The rows under their source's line: when the agents ran, in this
    # machine's time, and how they did (item 18; beneath the rows since
    # 2026-10-26, over them since 2026-11-05).
    lines = result.stderr.splitlines()
    at = lines.index("  from samt agents, 2026-10-18 09:41; its agents cleared the bar")
    assert lines[at + 1] == "    1  code not as claimed (an agent's finding)  1.1"
    assert "The agents' findings:" not in text
    assert "Current phase" not in result.stdout and history.read(planted)[0] == []
    kept = stored(planted)
    assert len(kept) == 1 and kept[0].kind == "not-as-claimed" and kept[0].bounds == ("src/app/models.py",)
    assert "-- rests on: Samt's conformance agent raised this and the judge kept it (samt agents, 2026-10-18 09:41Z); an opinion, nothing Samt reports depends on it" in kept[0].text
    assert "the pair measured below" not in kept[0].text
    # The picture said the checks could not run.
    assert "# the report: the checks could not run (openrouter rate limit reached" in client.calls[1]["messages"][1]["content"]
    # The result ends on the checks' line, the one place it is said (decided 2026-10-25).
    assert text.endswith("and the writer was told") and text.count("The checks could not run") == 1


def test_a_finding_from_agents_below_the_bar_is_a_candidate_said_true_above_it_and_inside_it(monkeypatch, planted: Path):
    from test_hooks import LUNA, claimed, stored_run

    stored_run(planted, claimed(), judge=LUNA)
    # The models and the whole sentence: --details' (rule 11). Enter stops at
    # the first instruction, so nothing is stored or deleted before the run below.
    detailed = next_run(monkeypatch, planted, "--template", "--details", client=ScriptedClient(recorded()), answers="y\n\n")
    assert (
        "The agents' findings: openai/gpt-6-luna on openrouter, judged by the same model; the agents and their "
        "judge are not measured on the sample projects."
    ) in flat(detailed)
    result = next_run(monkeypatch, planted, "--template", client=ScriptedClient(recorded()), answers="y\nd\na\n\n")
    assert result.exit_code == EXIT_OK, result.stderr
    text = flat(result)
    # Decided 2026-10-24 (step 7): one sentence per standing, true for each,
    # a body line under the instruction's title and never a `warning:`.
    lines = result.stderr.splitlines()
    title = lines.index("[2 of 3]  code not as claimed (an agent's finding), 1.1")
    assert words(" ".join(lines[title + 1 : title + 3])) == "this finding is from agents and a judge that are not measured on the sample projects"
    assert "warning: this finding" not in result.stderr and "delivered" not in words(" ".join(lines[title + 1 : title + 3]))
    assert "  from samt agents, 2026-10-18 09:41; its agents are not measured" in lines
    assert "The agents' findings:" not in text
    kept = stored(planted)
    raised = [each for each in kept if each.kind == "not-as-claimed"]
    # The delivered text keeps the wire's words.
    assert len(raised) == 1 and raised[0].text.splitlines()[-2].endswith("; this finding comes from a pair that is not measured on the sample projects")


@pytest.mark.parametrize(
    ("standing", "said_"),
    [
        (samt.measure.ONCE, "this finding is from agents and a judge that cleared the bar once on the sample projects, and one run can be luck"),
        (samt.measure.BELOW, "this finding is from agents and a judge that measured below the bar on the sample projects"),
    ],
)
def test_each_standing_below_cleared_is_said_in_its_own_true_words(monkeypatch, planted: Path, standing: str, said_: str):
    from test_hooks import LUNA, claimed, stored_run

    stored_run(planted, claimed(), judge=LUNA)
    monkeypatch.setattr(samt.cli.agents_module, "pair_standing", lambda specialists, judge: standing)
    result = next_run(monkeypatch, planted, "--template", client=ScriptedClient(recorded()), answers="y\nd\n\n")
    assert said_ in flat(result), flat(result)


def test_unclear_and_untouched_findings_and_older_goal_findings_are_set_aside(monkeypatch, planted: Path):
    from test_hooks import CLEARED_JUDGE, cleared, stored_run, unclear
    from samt.models import Finding

    cleared()
    untouched = Finding(kind="untouched", role="scope", phase=2, criterion=2, concern="no work went to it")
    stored_run(planted, unclear(), untouched)
    write(planted, "FINAL_RESULT.md", (planted / "FINAL_RESULT.md").read_text(encoding="utf-8").replace("README.md documents the report command", "README.md documents the report command in full"))
    result = next_run(monkeypatch, planted, "--template", client=ScriptedClient(recorded()), answers="y\n\n")
    text = flat(result)
    assert "set aside: an unclear finding on 2.2 is on an older goal" in text
    assert "set aside: an untouched finding on 2.2 is on an older goal" in text


def test_the_store_is_outside_the_repo_sealed_and_history_says_where(monkeypatch, planted: Path):
    result = next_run(monkeypatch, planted, "--template", client=ScriptedClient(recorded()))
    assert result.exit_code == EXIT_OK, result.stderr
    where = instructions.directory(planted)
    assert where.is_relative_to(trust.config_dir()) and not where.is_relative_to(planted)
    files = sorted(path.name for path in where.iterdir())
    assert len(files) == 4 and sum(name.endswith(".seal") for name in files) == 2
    # The store's path is --details' on this screen, and `samt history`'s kept line.
    assert str(where) not in result.stderr
    detailed = next_run(monkeypatch, planted_like(planted.parent / "detailed"), "--template", "--details", client=ScriptedClient(recorded()))
    assert f"stored in {instructions.directory(planted.parent / 'detailed')}" in flat(detailed)
    shown = runner.invoke(history_app, [str(planted)])
    assert f"samt: samt next keeps its instructions in {where}, outside the project; samt history does not read them" in shown.stderr
    assert "instruction" not in shown.stdout.lower()
    payload = json.loads(runner.invoke(history_app, [str(planted), "--json"]).stdout)
    assert "instructions" not in payload and "next" not in payload


def test_the_approved_instruction_reaches_the_coding_agent_once_through_the_stop_hook(monkeypatch, planted: Path):
    result = next_run(monkeypatch, planted, answers="y\na\nd\n")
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
    assert re.search(r"delivered: a Done line the disk disproves on 2\.1, approved ", flat(later)), flat(later)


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


# --- the daily budget (item 3 of the plan) ----------------------------


def budgeted_project(monkeypatch, root: Path, limit: float) -> None:
    from samt.trust import Consent, save

    monkeypatch.setattr(samt.cli, "listed_price", lambda model, provider, client=None: LISTED)
    save(root, Consent(mode="automatic", daily_limit_usd=limit, destination=samt.cli.destination(root)))


def test_within_the_budget_the_first_question_is_a_line_and_each_approval_is_still_asked(monkeypatch, planted: Path):
    budgeted_project(monkeypatch, planted, 10.0)
    result = next_run(monkeypatch, planted, answers="a\na\n")
    assert result.exit_code == EXIT_OK, result.stderr
    assert samt.cli.NEXT_QUESTION not in result.stdout
    assert re.search(r"Within today's budget: \$0\.00 of \$10\.00 spent, at most \$\d+\.\d\d more\. Starting\.", flat(result))
    # Approve, edit or delete is the user's order: asked for each, as before.
    assert result.stdout.count(samt.cli.NEXT_ANSWER) == 2
    assert [each.state for each in stored(planted)] == ["pending", "pending"]  # approved, waiting for the stop hook


def test_instructions_the_first_figure_did_not_count_ask_before_they_are_written(monkeypatch, planted: Path):
    # The first figure counted the checks alone (no run recorded, no
    # findings stored); the checks then find two instructions, and what
    # they cost no longer fits: samt asks before writing them.
    budgeted_project(monkeypatch, planted, 0.01)
    result = next_run(monkeypatch, planted, answers="n\n")
    assert result.exit_code == EXIT_OK, result.stderr
    assert "Within today's budget" in flat(result)
    assert samt.cli.NEXT_MORE_QUESTION in result.stdout and samt.cli.NEXT_ANSWER not in result.stdout
    assert result.stderr.splitlines()[-1] == f"samt: {NEXT_NOT_RUN}"
    assert stored(planted) == [] and "next" not in kinds(planted)
