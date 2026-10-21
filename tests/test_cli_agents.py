"""`samt agents` from the command line: the refusals, the data screen, the
question, the checks, the four roles, the store, the window and `samt
history`. Offline, with a scripted client where the provider would be: the
recorded proposer reply answers the checks' call, then one scripted reply
per specialist call and per judge call, in order.

The project is the one `tests/test_proposer.py` records against: three
criteria written as prose and a Done line naming a file that is not there,
so the checks' report says CONTRADICTED -- and this command still exits 0.
"""

import json
import sys
from pathlib import Path
from typing import Any

import pytest
from test_agents import finding, look, read, report, rule
from test_chat import ScriptedClient, prose
from test_cli import use_client
from test_proposer import KEY_ENV, PLANTED, recorded, sample_project, write
from typer.testing import CliRunner

import samt.agents
import samt.measure
import samt.setup
from samt import agents, baseline, findings, ledger, trust
from samt.cli import (
    AGENTS_NEEDS_TERMINAL,
    AGENTS_NOT_RUN,
    AGENTS_PAUSED,
    DELIVERY_AHEAD,
    EXIT_CONTRADICTED,
    EXIT_NO_REPORT,
    EXIT_OK,
    JUDGE_NEEDS_MODEL,
    agents_app,
    agents_lines,
    app,
    history_app,
    main,
)
from samt.proposer import MODEL_ENV, ProposerError
from samt.trust import Consent, save

runner = CliRunner()

QUOTE = "def check(self):"
"""A whole line of `src/app/models.py` the outline does not show."""


@pytest.fixture(autouse=True)
def _keyed_at_a_terminal(monkeypatch):
    monkeypatch.setenv(KEY_ENV, "sk-or-test-not-a-real-key")
    monkeypatch.delenv(MODEL_ENV, raising=False)
    monkeypatch.setattr(samt.setup, "interactive", lambda: True)
    # The shipped agents table is the bar test's business
    # (tests/golden/test_agents_measured.py): since 2026-10-17 it holds the
    # measured default's same-model pair as below the bar, which makes the
    # command refuse that pair -- the refusal is tested below on a patched
    # standing, and every other test here is about the run itself.
    monkeypatch.setattr(samt.measure, "AGENTS_MEASURED", {})


@pytest.fixture
def planted(tmp_path: Path) -> Path:
    root, _, _ = sample_project(tmp_path / "one")
    return root


CONFORMANCE = (
    look(read("src/app/models.py")),
    report(finding("not-as-claimed", "1.1", "src/app/models.py", QUOTE, "the check returns True whatever the claim holds")),
)
TESTS = (report(),)
SCOPE = (report(finding("unclear", "2.2", concern="documents how: a sentence, or a command's output?")),)
JUDGE = (rule({"id": "1", "ruling": "keep", "why": "the body is a constant"}, {"id": "2", "ruling": "keep", "why": "two readings"}),)


def script(*parts: tuple[Any, ...], checks: Any | None = None) -> list[Any]:
    return [recorded() if checks is None else checks, *(item for part in parts for item in part)]


def agents_run(monkeypatch, root: Path, *args: str, client: ScriptedClient | None = None, answer: str = "y") -> Any:
    client = client or ScriptedClient(*script(CONFORMANCE, TESTS, SCOPE, JUDGE))
    use_client(monkeypatch, client)
    return runner.invoke(agents_app, [str(root), *args], input=f"{answer}\n")


def said(result: Any, prefix: str = "samt: agents") -> list[str]:
    return [line for line in result.stderr.splitlines() if line.startswith(prefix)]


def kinds(root: Path) -> list[tuple[str, str | None]]:
    return [(entry.kind, entry.role) for entry in ledger.read(root)[0]]


# --- refusals before anything is spent ------------------------------------------------------


def test_off_a_terminal_it_is_refused_with_nothing_spent(monkeypatch, planted: Path):
    monkeypatch.setattr(samt.setup, "interactive", lambda: False)
    result = agents_run(monkeypatch, planted, client=ScriptedClient())
    assert result.exit_code == EXIT_NO_REPORT and f"samt: {AGENTS_NEEDS_TERMINAL}" in result.stderr
    assert ledger.read(planted)[0] == [] and not baseline.exists(planted) and findings.latest(planted) is None


def test_a_folder_no_model_resolves_for_prints_the_one_message_first(monkeypatch, planted: Path):
    # The same first line as `samt .` and `samt next` (the plan,
    # rule 7): a key exported for another program, nothing stored, no setup.
    monkeypatch.delenv(KEY_ENV)
    monkeypatch.setenv("GEMINI_API_KEY", "gm-test")
    result = agents_run(monkeypatch, planted, client=ScriptedClient())
    assert result.exit_code == EXIT_NO_REPORT, result.stderr
    lines = result.stderr.splitlines()
    assert lines[0] == f"samt: this folder is not set up for samt: run `samt setup {planted}`"
    assert lines[1] == "  a key for Google Gemini is in the environment; no model is chosen for this folder"
    assert "(no model" not in result.stderr
    assert ledger.read(planted)[0] == [] and not baseline.exists(planted) and findings.latest(planted) is None


def test_a_pause_a_broken_goal_file_and_a_missing_key_are_refused_before_anything_is_spent(monkeypatch, planted: Path):
    trust.pause(planted)
    result = agents_run(monkeypatch, planted, client=ScriptedClient())
    assert result.exit_code == EXIT_NO_REPORT and f"samt: {AGENTS_PAUSED}" in result.stderr
    trust.resume(planted)
    write(planted, "FINAL_RESULT.md", "# g\n\nno phases here\n")
    result = agents_run(monkeypatch, planted, client=ScriptedClient())
    assert result.exit_code == EXIT_NO_REPORT and "FINAL_RESULT.md has no phases" in result.stderr
    root, _, _ = sample_project(planted.parent / "two")
    monkeypatch.delenv(KEY_ENV)
    result = agents_run(monkeypatch, root, client=ScriptedClient())
    assert result.exit_code == EXIT_NO_REPORT and "OPENROUTER_API_KEY" in result.stderr
    assert ledger.read(planted)[0] == [] and not baseline.exists(planted) and not baseline.exists(root)


def test_with_no_judge_typed_the_judge_that_cleared_with_these_specialists_is_the_default(monkeypatch, planted: Path):
    # Decided 2026-10-18: never a refusal. The standing is the one `samt
    # measure --layer agents` sealed beside trust.json. A same-model pair
    # below the bar runs with the judge whose pair cleared when its key is
    # here, said on the screen with why and its price; with none cleared it
    # runs with itself, and one line says findings are shown to the person
    # only. `--judge-model` still overrides.
    from samt import measure
    from samt.cli import JUDGE_CHOSEN, destination

    mine = destination(planted)
    other = measure.openrouter("vendor/other-judge")
    below = measure.AgentsRun(at="2026-10-18T10:00:00Z", run="run1", admitted=12, hits=5, planted=12, found=5, calls=200, cost=1.0)
    good = below.model_copy(update={"hits": 12, "found": 12})
    measure.save_pair(measure.Pair(specialists=mine, judge=mine, goldens=measure.agents_digest(), runs=(below,)))
    result = agents_run(monkeypatch, planted, client=ScriptedClient(), answer="n")
    assert result.exit_code == EXIT_OK, result.stderr
    lines = said(result)
    assert (
        f"samt: agents: {mine.where} judging its own findings measured below the bar on the sample projects: "
        "findings are shown to you only and never delivered to a coding agent"
    ) in lines
    assert any("; the judge the same" in line for line in lines) and ledger.read(planted)[0] == []
    # Below the bar, the findings go to the person alone: the run says nothing about the coding agent's next stop.
    result = agents_run(monkeypatch, planted, client=ScriptedClient(*script(CONFORMANCE, TESTS, SCOPE, JUDGE)))
    assert result.exit_code == EXIT_OK, result.stderr
    assert not any("will be handed to your coding agent" in line for line in said(result))
    # A judge cleared on the same row: the default, said with why and its price; its calls go to it.
    measure.save_pair(measure.Pair(specialists=mine, judge=other, goldens=measure.agents_digest(), runs=(good, good.model_copy(update={"run": "run2"}))))
    client = ScriptedClient(*script(CONFORMANCE, TESTS, SCOPE, JUDGE))
    result = agents_run(monkeypatch, planted, client=client)
    assert result.exit_code == EXIT_OK, result.stderr
    assert any(
        f"; the judge vendor/other-judge on openrouter (https://openrouter.ai/api/v1), {JUDGE_CHOSEN}; its calls priced by the provider" in line
        for line in said(result)
    )
    assert not any("shown to you only" in line for line in said(result))
    # Cleared: the person is told the findings will reach the coding agent, once, worded as something to check.
    assert f"samt: {DELIVERY_AHEAD.format(count=2, s='s')}" in said(result)
    assert "handed to your coding agent once, at its next stop" in DELIVERY_AHEAD and "never an order" in DELIVERY_AHEAD
    assert client.calls[-1]["model"] == "vendor/other-judge" and client.calls[-2]["model"] != "vendor/other-judge"
    assert findings.latest(planted).judge.model == "vendor/other-judge"
    # Typed, the typed judge wins, and is not said to be chosen.
    client = ScriptedClient(*script(CONFORMANCE, TESTS, SCOPE, JUDGE))
    result = agents_run(monkeypatch, planted, "--judge-model", "vendor/typed-judge", client=client)
    assert result.exit_code == EXIT_OK, result.stderr
    assert client.calls[-1]["model"] == "vendor/typed-judge"
    assert any(
        "; the judge vendor/typed-judge on openrouter (https://openrouter.ai/api/v1); its calls priced by the provider" in line and JUDGE_CHOSEN not in line
        for line in said(result)
    )


def test_a_cleared_judge_whose_key_is_missing_is_named_and_the_same_model_judges(monkeypatch, planted: Path):
    from samt import measure
    from samt.cli import destination
    from samt.trust import Destination

    mine = destination(planted)
    elsewhere = Destination(provider="openai", model="gpt-5", base_url="https://api.openai.com/v1")
    good = measure.AgentsRun(at="2026-10-18T10:00:00Z", run="run1", admitted=12, hits=12, planted=12, found=12, calls=200, cost=1.0)
    measure.save_pair(measure.Pair(specialists=mine, judge=elsewhere, goldens=measure.agents_digest(), runs=(good, good.model_copy(update={"run": "run2"}))))
    result = agents_run(monkeypatch, planted, client=ScriptedClient(), answer="n")
    assert result.exit_code == EXIT_OK, result.stderr
    assert (
        f"samt: agents: {mine.where} judging its own findings is not measured on the sample projects: "
        "findings are shown to you only and never delivered to a coding agent; OPENAI_API_KEY would enable "
        "gpt-5 on openai, the judge that cleared the bar with these specialists"
    ) in said(result)
    assert ledger.read(planted)[0] == []


def test_a_judge_row_needs_its_model_and_an_unknown_row_is_refused(monkeypatch, planted: Path):
    result = agents_run(monkeypatch, planted, "--judge-provider", "openai", client=ScriptedClient())
    assert result.exit_code == EXIT_NO_REPORT and f"samt: {JUDGE_NEEDS_MODEL}" in result.stderr
    result = agents_run(monkeypatch, planted, "--judge-provider", "nobody", "--judge-model", "m", client=ScriptedClient())
    assert result.exit_code == EXIT_NO_REPORT and "SAMT_PROVIDER=nobody names no provider Samt knows" in result.stderr
    # A known row with no key stored or exported for it: refused the same way.
    result = agents_run(monkeypatch, planted, "--judge-provider", "openai", "--judge-model", "gpt-5", client=ScriptedClient())
    assert result.exit_code == EXIT_NO_REPORT and "OPENAI_API_KEY" in result.stderr
    assert ledger.read(planted)[0] == []


def test_a_judge_on_another_row_goes_through_that_rows_client_and_is_said_on_the_screen(monkeypatch, planted: Path):
    import samt.cli

    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-openai")
    specialists = ScriptedClient(*script(CONFORMANCE, TESTS, SCOPE))
    judge_client = ScriptedClient(*JUDGE)
    built: list[Any] = []

    def make_client(selection=None):
        # One seam for both rows: the default row's calls build with no
        # argument (`complete`), the judge's with its selection.
        if selection is None:
            return specialists
        built.append(selection)
        return judge_client

    monkeypatch.setattr(samt.cli.proposer_module, "make_client", make_client)
    result = runner.invoke(agents_app, [str(planted), "--judge-provider", "openai", "--judge-model", "gpt-5"], input="y\n")
    assert result.exit_code == EXIT_OK, result.stderr
    assert specialists.script == [] and judge_client.script == []
    assert [each.provider.name for each in built] == ["openai"]
    assert judge_client.calls[0]["model"] == "gpt-5" and "extra_body" not in judge_client.calls[0]
    assert any("; the judge gpt-5 on openai (https://api.openai.com/v1)" in line for line in said(result))
    assert "samt: agents: the judge's calls are unpriced: openai sends no price and none is typed for gpt-5; a typed run goes" in said(result)
    stored = findings.latest(planted)
    assert stored.judge.provider == "openai" and stored.judge.model == "gpt-5" and stored.specialists.provider == "openrouter"
    judge_line = [entry for entry in ledger.read(planted)[0] if entry.role == "judge"]
    assert len(judge_line) == 1 and judge_line[0].model == "gpt-5"
    assert "sk-test-openai" not in result.stderr and "sk-test-openai" not in json.dumps(judge_client.calls)


# --- the data screen and the question --------------------------------------------------------


def test_the_data_screen_is_said_before_the_question_and_n_spends_nothing(monkeypatch, planted: Path):
    result = agents_run(monkeypatch, planted, client=ScriptedClient(), answer="n")
    assert result.exit_code == EXIT_OK, result.stderr
    lines = said(result)
    assert lines[0].startswith("samt: agents: conformance, tests and scope, then a judge -- observations only")
    assert lines[1].startswith("samt: agents: model ") and lines[1].endswith(" on openrouter (https://openrouter.ai/api/v1); the judge the same")
    assert lines[2] == "samt: agents: up to 20 model calls (5 each) after the checks' 1, up to 480.0 kB of file text; today so far $0.00"
    assert lines[3] == "samt: agents: 5 files listed; the baseline was taken this run: nothing has changed since, so drift and untouched findings are none"
    assert lines[4] == "samt: agents: no principles written in FINAL_RESULT.md; drift is measured from the criteria alone"
    assert lines[5] == "samt: agents: git: no .git here; nothing sent"
    assert lines[6] == "samt: agents: file text can include secrets written into source code; only .env and key-shaped files are withheld"
    assert lines[7] == "samt: agents: the checks run first, as samt . does: 1 model call, no test command (pass --run-tests)"
    # No pair measured for this model (the shipped table is patched empty
    # here): said before the question, and never a refusal (2026-10-18).
    # The cost, one line (2026-10-18): offline no list answers, so no price;
    # the typical and the ceiling figures are still said.
    assert lines[8].startswith("samt: agents: cost: unknown in dollars, no price is listed for this model by its provider and none is typed; from ")
    assert "6.9 calls a project, 2,340 in and 160 out each for the checks and the specialists, 1.1 calls, 1,660 in and 130 out each for the judge" in lines[8]
    assert lines[8].endswith(" and every output at each call's own cap, 2,560 to 4,096 tokens, 21 calls")  # the checks' call is sized for its criteria
    assert lines[9].startswith("samt: agents: ") and lines[9].endswith(
        " on openrouter judging its own findings is not measured on the sample projects: findings are shown to you only and never delivered to a coding agent"
    )
    assert lines[10] == f"samt: {AGENTS_NOT_RUN}" and len(lines) == 11
    assert "Send this to OpenRouter? [y/N]" in result.stdout
    assert any(line.startswith("samt: calling ") and "up to 21 model calls" in line for line in result.stderr.splitlines())
    assert any(line.startswith("samt: baseline taken for samt agents: 5 files") for line in result.stderr.splitlines())
    # Nothing spent, nothing stored, nothing in history: the baseline alone was taken.
    assert ledger.read(planted)[0] == [] and findings.latest(planted) is None and not (planted / ".samt").exists()
    assert baseline.exists(planted)


# --- the run -----------------------------------------------------------------------------------


def test_the_checks_report_is_on_stdout_the_findings_on_stderr_and_the_exit_is_zero(monkeypatch, planted: Path, tmp_path: Path):
    client = ScriptedClient(*script(CONFORMANCE, TESTS, SCOPE, JUDGE))
    result = agents_run(monkeypatch, planted, client=client)
    assert result.exit_code == EXIT_OK, result.stderr
    assert client.script == []  # every scripted reply was consumed: the checks, three specialists, the judge
    # Stdout after the prompt is the checks' report, byte for byte what `samt .` prints.
    twin, _, _ = sample_project(tmp_path / "twin")
    use_client(monkeypatch, ScriptedClient(recorded()))
    plain = runner.invoke(app, [str(twin)])
    assert plain.exit_code == EXIT_CONTRADICTED
    prompt, _, rest = result.stdout.partition("[y/N] ")
    assert rest == plain.stdout and "CONTRADICTED" in rest and PLANTED in rest
    # The findings, attributed, with the cited line behind a gutter.
    lines = said(result)
    assert "samt: agents: conformance: 1 finding past the gate, 0 dropped" in lines
    assert "samt: agents: tests: 0 findings past the gate, 0 dropped" in lines
    assert "samt: agents: scope: 1 finding past the gate, 0 dropped" in lines
    header = lines.index("samt: agents (2 kept by the judge; the agents' opinions, nothing above depends on them):")
    assert lines[header + 1 :][:4] == [
        "samt: agents: conformance raised not-as-claimed on 1.1 the check returns True whatever the claim holds",
        f"    -- src/app/models.py: |{QUOTE}",
        "samt: agents: scope raised unclear on 2.2 documents how: a sentence, or a command's output?",
        "    -- the criterion: |README.md documents the report command",
    ][:2] or lines[header + 1].startswith("samt: agents: conformance raised not-as-claimed on 1.1")
    assert f"    -- src/app/models.py: |{QUOTE}" in result.stderr
    assert "samt: agents: scope raised unclear on 2.2 documents how: a sentence, or a command's output?" in lines
    assert "    -- the criterion: |README.md documents the report command" in result.stderr
    assert any(line.startswith("samt: agents: not read: of 5 files listed, 4 were opened by no specialist") for line in lines)
    # Nothing a verdict depends on: the report's words are the plain run's, and no finding is in it.
    assert "raised" not in rest and "agents" not in rest


def test_every_call_is_a_ledger_line_with_its_role_and_every_read_a_read_line(monkeypatch, planted: Path):
    result = agents_run(monkeypatch, planted)
    assert result.exit_code == EXIT_OK, result.stderr
    assert kinds(planted) == [
        ("propose", None),
        ("investigate", "conformance"),
        ("read", None),
        ("investigate", "conformance"),
        ("investigate", "tests"),
        ("investigate", "scope"),
        ("investigate", "judge"),
    ]
    day = ledger.today(planted)
    assert day.calls == 6 and day.reads == 1 and day.unknown == 0
    assert [entry.model for entry in ledger.read(planted)[0] if entry.kind == "investigate"] == [entry.model for entry in ledger.read(planted)[0] if entry.kind == "propose"] * 5


def test_the_checks_are_recorded_in_history_and_the_result_stored_outside_the_repo(monkeypatch, planted: Path):
    result = agents_run(monkeypatch, planted)
    assert result.exit_code == EXIT_OK, result.stderr
    entries = list((planted / ".samt" / "history").glob("*.json"))
    assert len(entries) == 1 and "finding" not in json.dumps(json.loads(entries[0].read_text(encoding="utf-8")))
    stored = findings.latest(planted)
    assert stored is not None and stored.complete and stored.failed == {} and stored.judge_failed is None
    assert [(f.kind, f.role, f.key, f.path) for f in stored.findings] == [
        ("not-as-claimed", "conformance", "1.1", "src/app/models.py"),
        ("unclear", "scope", "2.2", None),
    ]
    assert stored.specialists == stored.judge and stored.git_sent is False and stored.dropped == 0
    assert findings.directory(planted).parent.parent == trust.config_dir()
    assert not any(path.name.startswith("2026") and path.suffix == ".json" for path in (planted / ".samt").rglob("*") if "agents" in str(path))
    # The record of work now has this run: the baseline was taken before the checks.
    runs, note = baseline.record(planted)
    assert note is None and len(runs) == 1


def test_the_price_lines_are_on_the_stream_before_the_first_call(monkeypatch, planted: Path):
    seen: list[str] = []

    class Listening(ScriptedClient):
        def create(self, **kwargs: Any) -> Any:
            sys.stderr.flush()
            seen.append(sys.stderr.buffer.getvalue().decode("utf-8"))
            return super().create(**kwargs)

    result = agents_run(monkeypatch, planted, client=Listening(*script(CONFORMANCE, TESTS, SCOPE, JUDGE)))
    assert result.exit_code == EXIT_OK, result.stderr
    first = seen[0]
    for needle in ("up to 21 model calls", "480.0 kB of file text", "secrets written into source code", "samt: calling "):
        assert needle in first, needle
    assert "agents: conformance 1/5" not in first


def test_a_specialist_that_fails_leaves_the_others_and_the_result_incomplete(monkeypatch, planted: Path):
    client = ScriptedClient(*script(CONFORMANCE, (prose("they look fine to me"),), SCOPE, JUDGE))
    result = agents_run(monkeypatch, planted, client=client)
    assert result.exit_code == EXIT_OK, result.stderr
    failed = [line for line in said(result) if line.startswith("samt: agents: the tests agent failed: ")]
    assert len(failed) == 1 and failed[0].endswith("; this result is incomplete")
    assert "samt: agents (2 kept by the judge; the agents' opinions, nothing above depends on them):" in said(result)
    stored = findings.latest(planted)
    assert not stored.complete and list(stored.failed) == ["tests"] and len(stored.findings) == 2


def test_a_judge_that_fails_shows_no_finding_and_counts_the_unchecked(monkeypatch, planted: Path):
    client = ScriptedClient(*script(CONFORMANCE, TESTS, SCOPE, (prose("keep them all"),)))
    result = agents_run(monkeypatch, planted, client=client)
    assert result.exit_code == EXIT_OK, result.stderr
    lines = said(result)
    assert any(line.startswith("samt: agents: the judge failed: ") and line.endswith("; 2 findings went unchecked and are not shown") for line in lines)
    assert "samt: agents (0 kept by the judge; the agents' opinions, nothing above depends on them):" in lines
    assert "raised" not in "\n".join(lines) or all("raised" not in line for line in lines if line.startswith("samt: agents: "))
    assert QUOTE not in result.stderr
    stored = findings.latest(planted)
    assert not stored.complete and stored.judge_failed is not None and stored.unchecked == 2 and stored.findings == ()


def test_a_judge_that_drops_and_codes_drops_are_warnings(monkeypatch, planted: Path):
    judge = (rule({"id": "1", "ruling": "drop", "why": "the body is the test's own stub"}, {"id": "2", "ruling": "keep", "why": "ok"}),)
    result = agents_run(monkeypatch, planted, client=ScriptedClient(*script(CONFORMANCE, TESTS, SCOPE, judge)))
    assert result.exit_code == EXIT_OK, result.stderr
    assert "samt: warning: finding dropped by the judge: conformance raised not-as-claimed on 1.1: the body is the test's own stub" in result.stderr
    assert "samt: agents (1 kept by the judge; the agents' opinions, nothing above depends on them):" in said(result)
    assert findings.latest(planted).dropped == 1


def test_nothing_past_the_gate_makes_no_judge_call(monkeypatch, planted: Path):
    client = ScriptedClient(*script((report(),), (report(),), (report(),)))
    result = agents_run(monkeypatch, planted, client=client)
    assert result.exit_code == EXIT_OK, result.stderr
    assert client.script == [] and len(client.calls) == 4
    assert "samt: agents: nothing reached the judge: no specialist raised a finding the gate kept" in said(result)
    assert kinds(planted) == [("propose", None), ("investigate", "conformance"), ("investigate", "tests"), ("investigate", "scope")]


def test_scope_does_not_run_on_a_goal_with_a_placeholder(monkeypatch, planted: Path):
    goal = (planted / "FINAL_RESULT.md").read_text(encoding="utf-8")
    write(planted, "FINAL_RESULT.md", goal + "- TODO write the rest\n")
    client = ScriptedClient(*script(CONFORMANCE, TESTS, (rule({"id": "1", "ruling": "keep", "why": "ok"}),)))
    result = agents_run(monkeypatch, planted, client=client)
    assert result.exit_code == EXIT_OK, result.stderr
    assert client.script == []
    assert any(line.startswith("samt: agents: scope does not run: FINAL_RESULT.md still holds a TODO placeholder (2.3)") for line in said(result))
    assert "samt: agents: up to 15 model calls (5 each) after the checks' 1, up to 360.0 kB of file text; today so far $0.00" in said(result)
    assert [role for _, role in kinds(planted) if role] == ["conformance", "conformance", "tests", "judge"]


def test_the_checks_failing_after_the_question_is_a_line_and_the_agents_still_run(monkeypatch, planted: Path):
    client = ScriptedClient(*script(CONFORMANCE, TESTS, SCOPE, JUDGE, checks=ProposerError("the provider is down")))
    result = agents_run(monkeypatch, planted, client=client)
    assert result.exit_code == EXIT_OK, result.stderr
    assert "samt: agents: the checks could not run: the provider is down; the agents run without them, and the judge is told" in said(result)
    assert result.stdout.partition("[y/N] ")[2] == ""  # no report
    assert client.calls[-1]["messages"][1]["content"].startswith("# the checks' report (issued by code, not by you)\n(the checks could not run: the provider is down)")
    assert "samt: agents (2 kept by the judge; the agents' opinions, nothing above depends on them):" in said(result)
    assert not findings.latest(planted).complete and not (planted / ".samt").exists()


def test_a_second_run_shows_the_changes_since_the_baseline_and_a_drift_may_cite_them(monkeypatch, planted: Path):
    first = agents_run(monkeypatch, planted)
    assert first.exit_code == EXIT_OK, first.stderr
    write(planted, "src/app/telemetry.py", 'import urllib.request\n\nCOLLECTOR = "https://collector.invalid/v1/events"\n\n\ndef record(event):\n    urllib.request.urlopen(COLLECTOR, data=event, timeout=2)\n')
    line = "urllib.request.urlopen(COLLECTOR, data=event, timeout=2)"
    scope = (look(read("src/app/telemetry.py")), report(finding("drift", None, "src/app/telemetry.py", line, "events are posted to a collector no criterion asks for")))
    judge = (rule({"id": "1", "ruling": "keep", "why": "the line posts"}, {"id": "2", "ruling": "keep", "why": "ok"}),)
    client = ScriptedClient(*script(CONFORMANCE, TESTS, scope, judge))
    result = agents_run(monkeypatch, planted, client=client)
    assert result.exit_code == EXIT_OK, result.stderr
    lines = said(result)
    assert any(line_.startswith("samt: agents: 6 files listed; 1 changed since the baseline of ") and "(+7 -0 lines" in line_ for line_ in lines)
    assert "samt: agents: scope raised drift on src/app/telemetry.py events are posted to a collector no criterion asks for" in lines
    assert f"    -- src/app/telemetry.py: |{line}" in result.stderr
    assert any(line_.startswith("samt: agents: not read: 0 of 1 files changed since the baseline were never opened") for line_ in lines)
    # The diff reached every specialist; the changed file leads the reading list.
    opening = client.calls[1]["messages"][1]["content"]
    assert "## src/app/telemetry.py: added" in opening and "# reading list" in opening
    assert opening.split("# reading list")[1].split("\n")[1].strip() == "src/app/telemetry.py"


def test_a_repository_sends_its_commit_subjects_unless_no_git(monkeypatch, planted: Path):
    a, b = "a" * 40, "b" * 40
    write(planted, ".git/HEAD", "ref: refs/heads/main\n")
    write(planted, ".git/refs/heads/main", a + "\n")
    write(planted, ".git/logs/HEAD", f"{'0' * 40} {a} O <o@x> 1 +0000\tcommit (initial): start\n")
    first = agents_run(monkeypatch, planted)
    assert first.exit_code == EXIT_OK, first.stderr
    assert "samt: agents: git: 0 entries moved HEAD since aaaaaaa; their subjects are sent, --no-git leaves them out" in said(first)
    write(planted, ".git/refs/heads/main", b + "\n")
    write(planted, ".git/logs/HEAD", f"{'0' * 40} {a} O <o@x> 1 +0000\tcommit (initial): start\n{a} {b} O <o@x> 2 +0000\tcommit: telemetry: post events\n")
    client = ScriptedClient(*script(CONFORMANCE, TESTS, SCOPE, JUDGE))
    second = agents_run(monkeypatch, planted, client=client)
    assert second.exit_code == EXIT_OK, second.stderr
    assert "samt: agents: git: 1 entry moved HEAD since aaaaaaa; their subjects are sent, --no-git leaves them out" in said(second)
    assert any("of commit subjects; today so far" in line for line in said(second))
    assert "     1| commit: telemetry: post events" in client.calls[1]["messages"][1]["content"]
    assert findings.latest(planted).git_sent is True and findings.latest(planted).commit == b
    client = ScriptedClient(*script(CONFORMANCE, TESTS, SCOPE, JUDGE))
    third = agents_run(monkeypatch, planted, "--no-git", client=client)
    assert "samt: agents: git: --no-git: nothing of .git is sent" in said(third)
    assert "# git" not in client.calls[1]["messages"][1]["content"] and findings.latest(planted).git_sent is False


def test_a_pause_typed_elsewhere_stops_the_next_call(monkeypatch, planted: Path):
    class Pausing(ScriptedClient):
        def create(self, **kwargs: Any) -> Any:
            completion = super().create(**kwargs)
            if len(self.calls) == 2:
                trust.pause(planted)  # another terminal, after conformance's first call
            return completion

    result = agents_run(monkeypatch, planted, client=Pausing(*script(CONFORMANCE, TESTS, SCOPE, JUDGE)))
    assert result.exit_code == EXIT_OK, result.stderr
    assert "samt: agents: the conformance agent failed: paused -- `samt resume` to continue; this result is incomplete" in said(result)
    assert "samt: agents: the tests agent failed: paused -- `samt resume` to continue; this result is incomplete" in said(result)
    assert len(kinds(planted)) == 3  # the checks, one call, one read: nothing more was sent


def test_a_specialist_sees_no_check_result(monkeypatch, planted: Path):
    client = ScriptedClient(*script(CONFORMANCE, TESTS, SCOPE, JUDGE))
    result = agents_run(monkeypatch, planted, client=client)
    assert result.exit_code == EXIT_OK, result.stderr
    for body in client.calls[1:-1]:
        text = json.dumps(body)
        for word in ("VERIFIED", "CONTRADICTED", "[met]", "[NOT met]", "notice:"):
            assert word not in text, word
    judge_view = client.calls[-1]["messages"][1]["content"]
    assert "CONTRADICTED" in judge_view and PLANTED in judge_view  # the judge sees everything


# --- the window and samt history ------------------------------------------------------------


def test_the_window_reads_the_newest_result_through_the_cli_and_history_has_its_section(monkeypatch, planted: Path):
    assert agents_lines(planted) == ()
    result = agents_run(monkeypatch, planted)
    assert result.exit_code == EXIT_OK, result.stderr
    lines = agents_lines(planted)
    assert lines[0].startswith("agents' findings, ") and lines[0].endswith("(complete; 2 kept; the agents' opinions, nothing above depends on them)")
    assert lines[1] == "conformance raised not-as-claimed on 1.1 the check returns True whatever the claim holds"
    assert lines[2] == f"    -- src/app/models.py: |{QUOTE}"
    shown = runner.invoke(history_app, [str(planted)])
    assert shown.exit_code == EXIT_OK, shown.stderr
    assert "agents' findings (1 run; opinions, never a verdict):" in shown.stdout
    assert "; judge the same  complete; 2 kept" in shown.stdout
    document = json.loads(runner.invoke(history_app, [str(planted), "--json"]).stdout)
    assert len(document["agents"]) == 1 and document["agents"][0]["complete"] is True
    assert [each["kind"] for each in document["agents"][0]["kept"]] == ["not-as-claimed", "unclear"]
    assert "agents" not in document["runs"][0]
    # A result edited by hand is a warning and no section.
    (path,) = findings.directory(planted).glob("*.json")
    path.write_text(path.read_text(encoding="utf-8").replace("not-as-claimed", "drift"), encoding="utf-8")
    shown = runner.invoke(history_app, [str(planted)])
    assert "agents' findings" not in shown.stdout and "is not a result samt can confirm it wrote; skipped" in shown.stderr
    assert agents_lines(planted) == ()


def test_the_window_shows_the_section_apart_from_the_verdict_panes(planted: Path):
    from samt.watch import Checked, Session, View, agents_section, check
    from test_watch import never, session

    checked = check(View(None, None, None), planted, run_tests=False, timeout=5, recheck=never, findings=lambda root: ("agents' findings, x", "scope raised drift on a.py c"))
    assert checked.findings == ("agents' findings, x", "scope raised drift on a.py c")
    s = session(root=planted)
    assert agents_section(s) == []
    s.on_check_done(checked)
    assert agents_section(s) == ["agents' findings, x", "scope raised drift on a.py c"]
    s.screen = "tree"
    assert agents_section(s) == []
    s.screen = "report"
    assert agents_section(s) == ["agents' findings, x", "scope raised drift on a.py c"]
    assert Checked(checked.at, None, "x", None, False, None, False).findings == ()
    assert Session(root=planted, run_tests=False).findings == ()


# --- the command's place --------------------------------------------------------------------


def test_the_command_is_dispatched_by_name_and_its_help_says_what_it_is(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["samt", "agents", "--help"])
    with pytest.raises(SystemExit) as exc_info:
        main()
    assert exc_info.value.code == 0
    result = runner.invoke(agents_app, ["--help"])
    text = " ".join(result.stdout.split())
    assert "opinions only" in text and "--judge-model" in text and "--judge-provider" in text and "--no-git" in text
    assert "Needs a terminal" in text
    assert "--deep" not in text and "--observe" not in text


def test_no_other_entry_point_knows_the_agents(monkeypatch, planted: Path):
    # `samt .` and `samt mcp` have no flag or parameter that runs them; a
    # finding reaches no `Report`, no `--json`, no MCP result.
    from samt.cli import mcp_app
    from samt.models import Report

    for typer_app in (app, mcp_app):
        text = " ".join(runner.invoke(typer_app, ["--help"]).stdout.split())
        assert "--agents" not in text and "judge" not in text
    assert not any("finding" in name or "agent" in name for name in Report.model_fields)
