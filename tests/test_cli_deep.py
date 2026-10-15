"""`samt . --deep` from the command line: the flag, the price, the ledger, the gate.

`tests/test_deep.py` pins the investigator on its own. These tests pin what
the CLI wraps around it -- everything the consent boundary asks of a paid
call, asked of a run that makes up to five: the price and what leaves the
machine said before the first call, the gate before every call, a ledger line
as each call returns and one per read, and a report whatever happens after
the first call is paid for.

Offline, with a scripted client where the provider would be. The project is
the one `tests/test_proposer.py` records against: three criteria written as
prose, so all three are open, and a Done line naming a file that is not there.
"""

import json
from pathlib import Path
from typing import Any

import openai
import pytest
from test_trust import OPENROUTER
from typer.testing import CliRunner

import samt.cli
from samt import deep, ledger, measure, reads, trust
from samt.cli import EXIT_CONTRADICTED, EXIT_NO_REPORT, EXIT_OK, app, full_run, investigator, mcp_app, recheck
from samt.models import Report, Verdict
from samt.proposer import KEY_ENV, MODEL, MODEL_ENV
from samt.trust import Consent, save
from test_chat import ScriptedClient
from test_cli import NO_MODEL, _Untouchable, anchored_project, declared_options, plain, tagged, use_client
from test_deep import claim, contains, exists, find, look, ls, propose, read
from test_proposer import PLANTED, sample_project, write

runner = CliRunner()

QUOTE = "def check(self):"
"""A whole line of `src/app/models.py` that the outline does not show: the
head there is `def check`."""

PROPOSAL = {
    "1.1": [
        claim("the model is declared", contains("src/app/models.py", "class Claim")),
        claim("it has a check", contains("src/app/models.py", QUOTE)),
    ],
    "2.1": [claim("the report module is there", exists(PLANTED))],
    "2.2": [claim("the README is there", exists("README.md"))],
}
SCRIPT = (look(read("src/app/models.py"), ls("src/app")), propose(PROPOSAL))


@pytest.fixture(autouse=True)
def _offline(monkeypatch):
    monkeypatch.delenv(KEY_ENV, raising=False)


@pytest.fixture
def planted(tmp_path: Path) -> Path:
    root, _, _ = sample_project(tmp_path)
    return root


def kinds(root: Path) -> list[str]:
    return [entry.kind for entry in ledger.read(root)[0]]


# --- the run -----------------------------------------------------------------------------


def test_a_deep_run_prints_the_same_report_and_catches_the_planted_lie(monkeypatch, planted: Path):
    use_client(monkeypatch, ScriptedClient(*SCRIPT))
    result = runner.invoke(app, [str(planted), "--deep"])
    assert result.exit_code == EXIT_CONTRADICTED, result.stderr
    assert "CONTRADICTED" in result.stdout and PLANTED in result.stdout
    assert "1.1 [met]" in result.stdout and "2.1 [NOT met]" in result.stdout and "2.2 [met]" in result.stdout
    assert "VERIFIED      it has a check" in result.stdout
    assert "Not proposed" not in result.stdout


def test_the_json_report_is_the_same_contract(monkeypatch, planted: Path):
    use_client(monkeypatch, ScriptedClient(*SCRIPT))
    result = runner.invoke(app, [str(planted), "--deep", "--json"])
    assert result.exit_code == EXIT_CONTRADICTED, result.stderr
    report = Report.model_validate(json.loads(result.stdout))
    assert report.schema_version == 10 and report.contradicted == 1
    assert "deep" not in result.stdout and "quoted" not in result.stdout


def test_the_price_and_what_leaves_the_machine_are_said_before_the_first_call(monkeypatch, planted: Path):
    import sys

    said: list[str] = []

    class Listening(ScriptedClient):
        def create(self, **kwargs: Any) -> Any:
            # What is on the stream at the moment a request goes out.
            sys.stderr.flush()
            said.append(sys.stderr.buffer.getvalue().decode("utf-8"))
            return super().create(**kwargs)

    use_client(monkeypatch, Listening(*SCRIPT))
    result = runner.invoke(app, [str(planted), "--deep"])
    lines = result.stderr.splitlines()
    assert (
        f"samt: calling {tagged(MODEL)} via openrouter at https://openrouter.ai/api/v1: "
        "up to 5 model calls; today $0.00 so far; priced by the provider"
    ) in lines
    assert (
        f"samt: deep: up to 20 reads of this project within 120s -- at most 120.0 kB of file text "
        f"is sent to {MODEL}'s provider"
    ) in lines
    assert (
        "samt: deep: that text can include secrets written into source code: only .env and "
        "key-shaped files are withheld, by name"
    ) in lines
    # Before the call, never only after: all three were on the stream when
    # the first request went out.
    before_first = said[0]
    for needle in ("up to 5 model calls", "at most 120.0 kB of file text", "secrets written into source code"):
        assert needle in before_first, needle
    assert "deep 1/5" not in before_first


def test_each_round_and_the_summary_are_said(monkeypatch, planted: Path):
    use_client(monkeypatch, ScriptedClient(*SCRIPT))
    result = runner.invoke(app, [str(planted), "--deep"])
    lines = [line for line in result.stderr.splitlines() if line.startswith("samt: deep")]
    # Three price lines first (the reads, the secrets, the observing decision), then the rounds.
    assert lines[2].startswith("samt: deep: observations ")
    assert lines[3].startswith("samt: deep 1/5: read src/app/models.py (") and "; list src/app (" in lines[3]
    assert lines[4].startswith("samt: deep: 2 model calls of 5, 2 of 20 requests, ")
    assert lines[4].endswith("of text from 1 file sent")
    # Stdout is the report and nothing else.
    assert "deep" not in result.stdout


def test_every_call_and_every_read_is_a_ledger_line_and_the_proposal_is_not_counted_twice(monkeypatch, planted: Path):
    use_client(monkeypatch, ScriptedClient(*SCRIPT))
    runner.invoke(app, [str(planted), "--deep"])
    entries, skipped = ledger.read(planted)
    assert skipped == 0 and [entry.kind for entry in entries] == ["investigate", "read", "read", "investigate"]
    first, model_read, listing, last = entries
    assert first.model == last.model == MODEL and first.cost == last.cost == 0.001
    assert (model_read.tool, model_read.target, model_read.refused) == ("read_file", "src/app/models.py", None)
    assert (listing.tool, listing.target) == ("list_dir", "src/app") and listing.size > 0
    day = ledger.today(planted)
    assert (day.calls, day.reads, day.unknown) == (2, 2, 0) and day.spent == pytest.approx(0.002)


def test_a_refused_read_is_recorded_with_its_reason_and_no_text(monkeypatch, planted: Path):
    write(planted, ".env", "API_TOKEN=HIDDEN_ENV_VALUE\n")
    script = (look(read(".env"), read("../../etc/pass\x1bwd"), find("HIDDEN_")), propose(PROPOSAL))
    use_client(monkeypatch, ScriptedClient(*script))
    result = runner.invoke(app, [str(planted), "--deep"])
    assert result.exit_code == EXIT_CONTRADICTED, result.stderr
    looked = [entry for entry in ledger.read(planted)[0] if entry.kind == "read"]
    assert [(e.tool, e.target, e.refused) for e in looked] == [
        ("read_file", ".env", reads.CREDENTIALS),
        ("read_file", "../../etc/pass?wd", reads.OUTSIDE),
        ("search", "HIDDEN_", None),
    ]
    text = ledger.file(planted).read_text(encoding="utf-8")
    assert "HIDDEN_ENV_VALUE" not in text and "\x1b" not in text
    assert "HIDDEN_ENV_VALUE" not in result.stderr and "HIDDEN_ENV_VALUE" not in result.stdout
    assert "refused read .env (withheld: a file that holds credentials is never read)" in result.stderr


def test_the_run_is_recorded_in_history_with_the_model_and_the_summed_cost(monkeypatch, planted: Path):
    use_client(monkeypatch, ScriptedClient(*SCRIPT))
    runner.invoke(app, [str(planted), "--deep"])
    (entry,) = (planted / ".samt" / "history").glob("*.json")
    recorded = json.loads(entry.read_text(encoding="utf-8"))
    assert recorded["model"] == MODEL and recorded["source"] == "cli"
    assert recorded["tokens"] == {"in": 200, "out": 20} and recorded["cost"] == pytest.approx(0.002)
    assert "def check(self):" in json.dumps(recorded)  # a quote is shown like any contains text


# --- where it does not apply ------------------------------------------------------------------


def test_a_goal_code_checks_end_to_end_never_invokes_it(monkeypatch, tmp_path: Path):
    root = anchored_project(tmp_path)
    use_client(monkeypatch, _Untouchable())
    plain_run = runner.invoke(app, [str(root), "--run-tests"])
    deep_run = runner.invoke(app, [str(root), "--run-tests", "--deep"])
    assert deep_run.exit_code == plain_run.exit_code == EXIT_OK, deep_run.stderr
    assert deep_run.stdout == plain_run.stdout
    assert deep_run.stderr.count(f"{NO_MODEL} (2)") == 1
    assert "deep" not in deep_run.stderr and "calling" not in deep_run.stderr
    assert set(kinds(root)) == {"command"}


def test_a_goal_with_nothing_to_ask_never_invokes_it(monkeypatch, planted: Path):
    write(planted, "FINAL_RESULT.md", "# goal\n\n## Phase 1\n- TODO write the goal\n")
    use_client(monkeypatch, _Untouchable())
    result = runner.invoke(app, [str(planted), "--deep"])
    assert result.exit_code == EXIT_OK, result.stderr
    assert "deep" not in result.stderr and "calling" not in result.stderr and kinds(planted) == []


def test_it_is_asked_about_the_open_criteria_alone(monkeypatch, planted: Path):
    write(
        planted,
        "FINAL_RESULT.md",
        "# goal\n\n## Phase 1 -- Models\n- `src/app/models.py` defines `class Claim`: a claim has a shape\n"
        "- The claim can check itself\n",
    )
    client = ScriptedClient(
        look(read("src/app/models.py")),
        propose({"1.2": [claim("it has a check", contains("src/app/models.py", QUOTE))]}),
    )
    use_client(monkeypatch, client)
    result = runner.invoke(app, [str(planted), "--deep"])
    assert result.exit_code == EXIT_OK, result.stderr
    assert "1.1 [met]" in result.stdout and "1.2 [met]" in result.stdout
    assert "Not proposed" not in result.stdout and "[not proposed]" not in result.stdout
    opening = client.calls[0]["messages"][1]["content"]
    assert "1.2 The claim can check itself" in opening and "a claim has a shape" not in opening
    [tool] = client.calls[0]["tools"]
    claims = tool["function"]["parameters"]["$defs"]["Propose"]["properties"]["claims"]
    assert list(claims["properties"]) == ["1.2"]
    # 1.1 was checked by code from its own words, and by nothing else.
    assert "VERIFIED      it has a check" in result.stdout
    assert result.stdout.count("src/app/models.py contains class Claim") == 1


def test_without_the_flag_the_plain_proposer_is_called_as_before(monkeypatch, planted: Path):
    from test_proposer import FakeClient, proposal, tool_call
    from test_cli import PROPOSAL as PLAIN

    client = FakeClient(tool_call(PLAIN))
    use_client(monkeypatch, client)
    result = runner.invoke(app, [str(planted)])
    assert result.exit_code == EXIT_CONTRADICTED, result.stderr
    assert "deep" not in result.stderr and "calling" in result.stderr and "up to" not in result.stderr
    assert kinds(planted) == ["propose"]
    [body] = client.calls
    assert body["tools"][0]["function"]["name"] == "propose_claims" and "timeout" not in body


# --- typed, and only typed --------------------------------------------------------------------


def test_the_flag_is_on_the_one_command_and_says_what_it_is():
    assert declared_options(app).get("--deep") is True
    helped = plain(runner.invoke(app, ["--help"]).output)
    assert "--deep" in helped and "xperimental" not in helped  # the live transcript passed the measure
    assert "secrets written into source code" in helped and "Every verdict is still decided by code" in helped
    assert "--deep" not in declared_options(mcp_app)


def test_nothing_but_the_typed_flag_turns_it_on(monkeypatch, planted: Path):
    # No environment variable, no setup answer and no file in the project:
    # a repo must not opt itself in.
    from test_proposer import FakeClient, tool_call
    from test_cli import PROPOSAL as PLAIN

    for name in ("SAMT_DEEP", "SAMT_INVESTIGATE", "SAMT_MODE"):
        monkeypatch.setenv(name, "1")
    write(planted, ".env", "SAMT_DEEP=1\nSAMT_INVESTIGATE=true\n")
    write(planted, ".samt/config.json", '{"deep": true}')
    save(planted, Consent(mode="automatic", daily_limit_usd=5.0, run_tests=True, destination=OPENROUTER))
    use_client(monkeypatch, FakeClient(tool_call(PLAIN)))
    result = runner.invoke(app, [str(planted)])
    assert "deep" not in result.stderr.replace("SAMT_DEEP", "") and "propose" in kinds(planted)
    assert "investigate" not in kinds(planted) and "read" not in kinds(planted)


def test_no_other_entry_point_knows_the_word():
    src = Path(samt.cli.__file__).resolve().parent
    for name in ("server.py", "watch.py", "hooks.py", "chat.py", "setup.py", "trust.py", "env.py", "doctor.py"):
        source = (src / name).read_text(encoding="utf-8")
        assert "investigator(" not in source and "deep_module" not in source and "--deep" not in source, name


# --- the gate, before every call ----------------------------------------------------------------


def test_off_a_terminal_it_is_refused_in_manual_and_balanced_with_nothing_spent(monkeypatch, planted: Path, no_terminal):
    use_client(monkeypatch, _Untouchable())
    for consent in (Consent(), Consent(mode="balanced")):
        save(planted, consent)
        result = runner.invoke(app, [str(planted), "--deep"])
        assert result.exit_code == EXIT_NO_REPORT
        assert f"samt: no model call: {ledger.NO_TERMINAL}, and {consent.mode} mode" in result.stderr
        assert "calling" not in result.stderr and "deep" not in result.stderr and result.stdout == ""
    assert ledger.read(planted) == ([], 0) and not (planted / ".samt").exists()


def test_off_a_terminal_in_automatic_mode_it_goes_under_the_limit(monkeypatch, planted: Path, no_terminal):
    save(planted, Consent(mode="automatic", daily_limit_usd=5.0, destination=OPENROUTER))
    use_client(monkeypatch, ScriptedClient(*SCRIPT))
    result = runner.invoke(app, [str(planted), "--deep"])
    assert result.exit_code == EXIT_CONTRADICTED, result.stderr
    assert "up to 5 model calls; today $0.00 so far of $5.00" in result.stderr
    assert kinds(planted) == ["investigate", "read", "read", "investigate"]


def test_a_limit_reached_mid_run_stops_the_looking_and_the_report_is_still_printed(monkeypatch, planted: Path, no_terminal):
    save(planted, Consent(mode="automatic", daily_limit_usd=0.015, destination=OPENROUTER))
    client = ScriptedClient(
        look(read("src/app/models.py"), cost=0.01),
        look(ls("src/app"), cost=0.01),
        propose(PROPOSAL, cost=0.01),
    )
    use_client(monkeypatch, client)
    result = runner.invoke(app, [str(planted), "--deep"])
    # Two calls were paid for; the third was never sent.
    assert len(client.calls) == 2 and kinds(planted) == ["investigate", "read", "investigate", "read"]
    assert result.exit_code == EXIT_OK, result.stderr
    assert "1.1 [not proposed]" in result.stdout and "2.1 [not proposed]" in result.stdout
    assert "Not proposed: 3 of 3 criteria got no claim from the model -- 1.1, 2.1, 2.2" in result.stdout
    assert (
        "samt: warning: the investigation stopped after 2 model calls without a proposal: "
        f"{ledger.NO_TERMINAL}, and today's $0.02 reached the $0.01 daily limit"
    ) in result.stderr
    assert "nothing was proposed for 1.1, 2.1, 2.2" in result.stderr
    assert "no model call:" not in result.stderr  # that line is for a run that spent nothing


def test_one_unpriced_call_stops_an_automatic_run_at_the_next_call(monkeypatch, planted: Path, no_terminal):
    save(planted, Consent(mode="automatic", daily_limit_usd=5.0, destination=OPENROUTER))
    client = ScriptedClient(look(read("src/app/models.py"), cost=None), propose(PROPOSAL))
    use_client(monkeypatch, client)
    result = runner.invoke(app, [str(planted), "--deep"])
    assert len(client.calls) == 1 and result.exit_code == EXIT_OK, result.stderr
    assert "the provider sent no price for 1 model call today" in result.stderr
    assert "1.1 [not proposed]" in result.stdout


def test_a_pause_typed_elsewhere_stops_the_next_call_even_at_a_terminal(monkeypatch, planted: Path):
    save(planted, Consent(mode="balanced"))

    class Pausing(ScriptedClient):
        def create(self, **kwargs: Any) -> Any:
            if not self.calls:
                trust.pause(planted)  # `samt pause`, from another terminal, mid-call
            return super().create(**kwargs)

    client = Pausing(*SCRIPT)
    use_client(monkeypatch, client)
    result = runner.invoke(app, [str(planted), "--deep"])
    assert len(client.calls) == 1 and kinds(planted) == ["investigate", "read", "read"]
    assert result.exit_code == EXIT_OK, result.stderr
    assert (
        "samt: warning: the investigation stopped after 1 model call without a proposal: "
        "paused -- `samt resume` to continue; nothing was proposed for 1.1, 2.1, 2.2"
    ) in result.stderr
    assert "1.1 [not proposed]" in result.stdout


def test_at_a_terminal_a_limit_never_blocks_a_typed_run(monkeypatch, planted: Path):
    save(planted, Consent(mode="automatic", daily_limit_usd=0.0005, destination=OPENROUTER))
    use_client(monkeypatch, ScriptedClient(*SCRIPT))
    result = runner.invoke(app, [str(planted), "--deep"])
    assert result.exit_code == EXIT_CONTRADICTED, result.stderr
    assert kinds(planted).count("investigate") == 2


# --- failures: before anything is paid, an error; after, a report -------------------------------


def test_no_key_is_an_error_before_anything_is_sent(planted: Path):
    result = runner.invoke(app, [str(planted), "--deep"])
    assert result.exit_code == EXIT_NO_REPORT and result.stdout == ""
    assert "No OpenRouter credentials found" in result.stderr and kinds(planted) == []


def test_a_provider_failure_on_the_first_call_is_an_error_with_nothing_recorded(monkeypatch, planted: Path):
    use_client(monkeypatch, ScriptedClient(openai.APIConnectionError(request=None)))  # type: ignore[arg-type]
    result = runner.invoke(app, [str(planted), "--deep"])
    assert result.exit_code == EXIT_NO_REPORT and result.stdout == ""
    assert "samt: Could not reach OpenRouter" in result.stderr and kinds(planted) == []


def test_a_provider_failure_after_a_paid_call_still_prints_the_report(monkeypatch, planted: Path):
    use_client(
        monkeypatch,
        ScriptedClient(look(read("src/app/models.py")), openai.APIConnectionError(request=None)),  # type: ignore[arg-type]
    )
    result = runner.invoke(app, [str(planted), "--deep"])
    assert result.exit_code == EXIT_OK, result.stderr
    assert "Not proposed: 3 of 3 criteria" in result.stdout
    assert "the investigation stopped after 1 model call without a proposal: Could not reach OpenRouter" in result.stderr
    assert kinds(planted) == ["investigate", "read"]
    # The run is still a run: recorded, with what it cost.
    (entry,) = (planted / ".samt" / "history").glob("*.json")
    assert json.loads(entry.read_text(encoding="utf-8"))["cost"] == pytest.approx(0.001)


def test_a_ledger_that_cannot_be_written_is_a_warning_and_the_run_goes_on(monkeypatch, planted: Path):
    use_client(monkeypatch, ScriptedClient(*SCRIPT))
    monkeypatch.setattr(ledger, "append", lambda *args, **kwargs: "ledger not written: disk full")
    result = runner.invoke(app, [str(planted), "--deep"])
    assert result.exit_code == EXIT_CONTRADICTED, result.stderr
    assert result.stderr.count("samt: warning: ledger not written: disk full") == 4


# --- a quote on a re-check: stale, never an accusation --------------------------------------------


def deep_run(monkeypatch, root: Path, *script: Any):
    use_client(monkeypatch, ScriptedClient(*script))
    consent = Consent()
    return full_run(
        root,
        run_tests=False,
        timeout=5,
        warn=lambda line: None,
        investigate=investigator(root, consent, run_tests=False, tell=lambda line: None, warn=lambda line: None),
    )


def result_for(run, text: str):
    [found] = [
        result
        for phase in run.report.phases
        for criterion in phase.criteria
        for result in criterion.results
        if any(getattr(check.evidence, "text", None) == text for check in result.checks)
    ]
    return found


def test_a_quoted_line_that_is_edited_away_is_unverified_on_every_later_look(monkeypatch, planted: Path):
    # The Done line names src/app/models.py. A failed `contains` there is an
    # accusation -- unless it is a quote, which is a reading taken at a moment.
    first = deep_run(monkeypatch, planted, *SCRIPT)
    assert first.investigated and first.proposed.quoted == [(1, 1, "src/app/models.py", QUOTE)]
    assert result_for(first, QUOTE).verdict is Verdict.VERIFIED
    write(planted, "src/app/models.py", "class Claim:\n    def check(self, strict=False):\n        return True\n")
    again = recheck(first, planted, run_tests=False, timeout=5)
    later = recheck(again, planted, run_tests=False, timeout=5)  # the second look still knows it was a quote
    for run in (again, later):
        stale = result_for(run, QUOTE)
        assert stale.verdict is Verdict.UNVERIFIED and stale.contradicted_item is None
        assert stale.checks[0].detail == (
            "the line quoted from src/app/models.py when it was read is no longer there; run again"
        )
        assert run.report.contradicted == first.report.contradicted == 1  # the planted lie, and nothing new
        assert run.report.phases[0].criteria[0].met is False
        assert run.investigated and run.proposed.quoted == first.proposed.quoted


def test_the_file_a_quote_came_from_being_deleted_is_the_failure_it_always_was(monkeypatch, planted: Path):
    first = deep_run(monkeypatch, planted, *SCRIPT)
    (planted / "src" / "app" / "models.py").unlink()
    again = recheck(first, planted, run_tests=False, timeout=5)
    gone = result_for(again, QUOTE)
    assert gone.verdict is Verdict.CONTRADICTED
    assert gone.contradicted_item is not None and "src/app/models.py" in gone.contradicted_item
    assert gone.checks[0].detail == "src/app/models.py does not exist"


def test_a_plain_run_s_head_still_accuses_when_it_is_gone(monkeypatch, planted: Path):
    # The other half of the rule: nothing changed for a claim that is not a
    # quote. `def check` is an outline head; removed, it contradicts.
    script = (look(read("src/app/models.py")), propose({**PROPOSAL, "1.1": [claim("x", contains("src/app/models.py", "def check"))]}))
    first = deep_run(monkeypatch, planted, *script)
    assert first.proposed.quoted == []
    write(planted, "src/app/models.py", "class Claim:\n    pass\n")
    again = recheck(first, planted, run_tests=False, timeout=5)
    assert result_for(again, "def check").verdict is Verdict.CONTRADICTED


def test_a_deep_run_s_spend_is_not_written_a_second_time(monkeypatch, planted: Path):
    run = deep_run(monkeypatch, planted, *SCRIPT)
    before = kinds(planted)
    assert samt.cli.spend(planted, run, source="cli") == ()
    assert kinds(planted) == before and "propose" not in before


# --- observations: `--observe`, on top of `--deep` ---------------------------------------------
#
# The observation boundary, as the CLI keeps it: a typed flag that needs the
# other typed flag, a price line before the first call, the kept ones on
# stderr under a header of their own, and -- the one that matters -- the same
# report, the same JSON, the same history entry and the same exit code with
# them and without them.

from test_deep import observation, observe  # noqa: E402

OPINION = "the criterion speaks of a check, and this line is the only thing the class does"
OBSERVED = observation("1.1", OPINION, path="src/app/models.py", line=QUOTE)
OBSERVING = (look(read("src/app/models.py"), ls("src/app")), observe(PROPOSAL, [OBSERVED]))
HEADER = "samt: observations (1, the investigator's opinions; nothing above depends on them):"


def observation_lines_of(stderr: str) -> list[str]:
    return [line for line in stderr.splitlines() if "observation" in line]


@pytest.mark.parametrize("flag", ["--observe", "--no-observe"])
def test_either_observe_flag_needs_deep_and_is_refused_before_anything_is_spent(monkeypatch, planted: Path, flag: str):
    use_client(monkeypatch, _Untouchable())
    result = runner.invoke(app, [str(planted), flag])
    assert result.exit_code == EXIT_NO_REPORT
    assert result.stderr.splitlines() == [
        "samt: --observe and --no-observe need --deep: observations come from the investigator's reads"
    ]
    assert result.stdout == "" and kinds(planted) == []
    assert not (planted / ".samt").exists()


def test_the_kept_observations_are_printed_on_stderr_under_their_own_header(monkeypatch, planted: Path):
    use_client(monkeypatch, ScriptedClient(*OBSERVING))
    result = runner.invoke(app, [str(planted), "--deep", "--observe"])
    assert result.exit_code == EXIT_CONTRADICTED, result.stderr
    lines = result.stderr.splitlines()
    at = lines.index(HEADER)
    assert lines[at + 1] == f"samt: observation: 1.1 {OPINION}"
    assert lines[at + 2] == f"samt:     -- src/app/models.py: |{QUOTE}"
    # Last on stderr: after the record's lines, apart from everything else.
    assert at + 3 == len(lines)
    # Nothing on stdout, and no verdict word on any observation line.
    assert "observ" not in result.stdout
    for line in lines[at:]:
        assert not any(verdict.value in line for verdict in Verdict) and " met" not in line, line


def test_with_and_without_the_flag_the_report_the_json_and_the_exit_are_the_same_bytes(monkeypatch, planted: Path):
    use_client(monkeypatch, ScriptedClient(*SCRIPT))
    plain_text = runner.invoke(app, [str(planted), "--deep"])
    use_client(monkeypatch, ScriptedClient(*OBSERVING))
    observed_text = runner.invoke(app, [str(planted), "--deep", "--observe"])
    assert observed_text.stdout == plain_text.stdout and observed_text.exit_code == plain_text.exit_code
    assert HEADER in observed_text.stderr and HEADER not in plain_text.stderr
    assert not [line for line in plain_text.stderr.splitlines() if line.startswith("samt: observation")]
    use_client(monkeypatch, ScriptedClient(*SCRIPT))
    plain_json = runner.invoke(app, [str(planted), "--deep", "--json"])
    use_client(monkeypatch, ScriptedClient(*OBSERVING))
    observed_json = runner.invoke(app, [str(planted), "--deep", "--observe", "--json"])
    assert observed_json.stdout == plain_json.stdout and "observ" not in observed_json.stdout
    assert HEADER in observed_json.stderr  # stderr, so `--json` stays one document


def test_a_history_entry_is_the_same_with_and_without_the_flag(monkeypatch, planted: Path):
    use_client(monkeypatch, ScriptedClient(*SCRIPT))
    runner.invoke(app, [str(planted), "--deep"])
    use_client(monkeypatch, ScriptedClient(*OBSERVING))
    runner.invoke(app, [str(planted), "--deep", "--observe"])
    entries = sorted((planted / ".samt" / "history").glob("*.json"))
    assert len(entries) == 2
    first, second = (json.loads(entry.read_text(encoding="utf-8")) for entry in entries)
    first.pop("at"), second.pop("at")
    assert first == second
    assert "observ" not in json.dumps(second) and OPINION not in json.dumps(second)


def test_a_dropped_observation_is_a_warning_and_a_kept_one_is_not(monkeypatch, planted: Path):
    unread = observation("1.1", "cites a line nobody read", path="README.md", line="a line that was never shown")
    use_client(monkeypatch, ScriptedClient(OBSERVING[0], observe(PROPOSAL, [unread, OBSERVED])))
    result = runner.invoke(app, [str(planted), "--deep", "--observe"])
    lines = result.stderr.splitlines()
    assert f"samt: warning: observation on 1.1 dropped: {deep.NOT_SHOWN}" in lines
    assert lines.index(HEADER) > lines.index(f"samt: warning: observation on 1.1 dropped: {deep.NOT_SHOWN}")
    assert sum(1 for line in lines if OPINION in line) == 1  # printed once, as an observation, not as a warning


def test_a_run_with_nothing_observed_prints_no_section(monkeypatch, planted: Path):
    use_client(monkeypatch, ScriptedClient(OBSERVING[0], observe(PROPOSAL, [])))
    result = runner.invoke(app, [str(planted), "--deep", "--observe"])
    assert result.exit_code == EXIT_CONTRADICTED
    assert [line for line in observation_lines_of(result.stderr) if "deep: observations on" not in line] == []


def test_the_price_line_names_observations_before_the_first_call(monkeypatch, planted: Path):
    import sys

    said: list[str] = []

    class Listening(ScriptedClient):
        def create(self, **kwargs: Any) -> Any:
            sys.stderr.flush()
            said.append(sys.stderr.buffer.getvalue().decode("utf-8"))
            return super().create(**kwargs)

    use_client(monkeypatch, Listening(*OBSERVING))
    result = runner.invoke(app, [str(planted), "--deep", "--observe"])
    line = (
        "samt: deep: observations on -- up to 3, the investigator's opinions, "
        "printed on stderr apart from the report and never in it"
    )
    assert line in result.stderr.splitlines() and line in said[0]
    # Without the flag the default destination decides: the default model
    # through OpenRouter is measured below the bar, so the line says off and
    # why, and the capability is not offered.
    monkeypatch.delenv(MODEL_ENV, raising=False)
    assert measure.shipped(OPENROUTER) == measure.BELOW and OPENROUTER.model == MODEL
    use_client(monkeypatch, ScriptedClient(*SCRIPT))
    lines = runner.invoke(app, [str(planted), "--deep"]).stderr.splitlines()
    assert line not in lines
    assert f"samt: {deep.observing(OPENROUTER, None).line}" in lines
    assert (
        f"samt: deep: observations off -- {MODEL} on openrouter measured below the bar on its recorded runs; "
        "--observe turns them on"
    ) in lines


def test_a_measured_model_that_cleared_observes_by_default_and_no_observe_turns_it_off(monkeypatch, planted: Path):
    import sys

    cleared = next(each.model for each, entry in measure.MEASURED.items() if entry.standing == measure.CLEARED)
    monkeypatch.setenv(MODEL_ENV, cleared)
    said: list[str] = []

    class Listening(ScriptedClient):
        def create(self, **kwargs: Any) -> Any:
            sys.stderr.flush()
            said.append(sys.stderr.buffer.getvalue().decode("utf-8"))
            return super().create(**kwargs)

    # No flag: on, said before the first call with the reason, and the section printed.
    use_client(monkeypatch, Listening(*OBSERVING))
    result = runner.invoke(app, [str(planted), "--deep"])
    assert result.exit_code == EXIT_CONTRADICTED, result.stderr
    line = f"samt: {deep.ON}; on by default: {cleared} on openrouter cleared the bar on every recorded run"
    assert line in result.stderr.splitlines() and line in said[0]
    assert HEADER in result.stderr.splitlines()
    assert f"samt: observation: 1.1 {OPINION}" in result.stderr.splitlines()
    # `--no-observe`: off, said, and a sent observation is withheld in silence.
    use_client(monkeypatch, ScriptedClient(*OBSERVING))
    result = runner.invoke(app, [str(planted), "--deep", "--no-observe"])
    assert result.exit_code == EXIT_CONTRADICTED, result.stderr
    assert "samt: deep: observations off -- --no-observe" in result.stderr.splitlines()
    assert [each for each in observation_lines_of(result.stderr) if not each.startswith("samt: deep: observations")] == []
    # The same report either way: the decision moves nothing but stderr.
    use_client(monkeypatch, ScriptedClient(*OBSERVING))
    on = runner.invoke(app, [str(planted), "--deep", "--json"])
    use_client(monkeypatch, ScriptedClient(*OBSERVING))
    off = runner.invoke(app, [str(planted), "--deep", "--no-observe", "--json"])
    assert on.stdout == off.stdout and on.exit_code == off.exit_code and "observ" not in on.stdout


def test_a_run_below_the_bar_here_turns_a_shipped_cleared_off_and_the_line_before_the_first_call_says_why(monkeypatch, planted: Path):
    import sys

    cleared = next(each for each, entry in measure.MEASURED.items() if entry.standing == measure.CLEARED)
    monkeypatch.setenv(MODEL_ENV, cleared.model)
    good = measure.Run(at="2026-10-09T10:00:00Z", run="run1", admitted=4, hits=4, planted=4, found=4, calls=40, cost=None)
    bad = good.model_copy(update={"run": "run2", "hits": 1})
    measure.save(measure.Entry(destination=cleared, goldens=measure.digest(), observe=(good, bad)))
    said: list[str] = []

    class Listening(ScriptedClient):
        def create(self, **kwargs: Any) -> Any:
            sys.stderr.flush()
            said.append(sys.stderr.buffer.getvalue().decode("utf-8"))
            return super().create(**kwargs)

    use_client(monkeypatch, Listening(*OBSERVING))
    result = runner.invoke(app, [str(planted), "--deep"])
    assert result.exit_code == EXIT_CONTRADICTED, result.stderr
    line = (
        f"samt: deep: observations off -- {cleared.model} on openrouter measured below the bar on your recorded runs; "
        "the standing shipped with samt has it clearing the bar, but the stricter decides: your runs are newer and on "
        "your machine, and a provider can change a model under the same name; --observe turns them on"
    )
    assert line in result.stderr.splitlines() and line in said[0]
    assert [each for each in observation_lines_of(result.stderr) if not each.startswith("samt: deep: observations")] == []
    # `--observe` typed is the user's act and still turns them on.
    use_client(monkeypatch, ScriptedClient(*OBSERVING))
    result = runner.invoke(app, [str(planted), "--deep", "--observe"])
    assert result.exit_code == EXIT_CONTRADICTED, result.stderr
    assert f"samt: observation: 1.1 {OPINION}" in result.stderr.splitlines()


def test_an_unmeasured_model_is_off_by_default_and_says_so(monkeypatch, planted: Path):
    monkeypatch.setenv(MODEL_ENV, "nobody/measured-this")
    use_client(monkeypatch, ScriptedClient(*OBSERVING))
    result = runner.invoke(app, [str(planted), "--deep"])
    assert result.exit_code == EXIT_CONTRADICTED, result.stderr
    assert "samt: deep: observations off -- nobody/measured-this on openrouter is not measured; samt measure says how it does on the sample projects; --observe turns them on" in result.stderr.splitlines()
    assert [each for each in observation_lines_of(result.stderr) if not each.startswith("samt: deep: observations")] == []
    # `--observe` still turns them on.
    use_client(monkeypatch, ScriptedClient(*OBSERVING))
    result = runner.invoke(app, [str(planted), "--deep", "--observe"])
    assert HEADER in result.stderr.splitlines()


def test_the_observe_flags_are_on_the_one_command_and_nowhere_else():
    assert declared_options(app).get("--observe") is True and declared_options(app).get("--no-observe") is True
    helped = plain(runner.invoke(app, ["--help"]).output)
    assert "--observe" in helped and "opinion" in helped and "stderr" in helped and "on by default only for a model" in helped
    assert "--observe" not in declared_options(mcp_app) and "--no-observe" not in declared_options(mcp_app)
    src = Path(samt.cli.__file__).resolve().parent
    for name in (
        "server.py", "watch.py", "hooks.py", "chat.py", "setup.py", "trust.py", "env.py", "doctor.py",
        "history.py", "report.py", "verifier.py", "sync.py", "init.py", "draft.py", "seal.py",
    ):
        source = (src / name).read_text(encoding="utf-8")
        assert "--observe" not in source and "observation_lines" not in source, name
        assert "import Observation" not in source and "Observation(" not in source and ".observations" not in source, name
    # The doctor boundary says neither flag is in doctor.py's source; its
    # measured line's failure words come from `measure` (2026-10-10).
    assert "--deep" not in (src / "doctor.py").read_text(encoding="utf-8")


def test_nothing_but_the_typed_flag_or_the_measured_model_turns_observing_on(monkeypatch, planted: Path):
    # The model is the one lever besides the flag (`SAMT_MODEL`, shell or
    # `.env`); no switch of its own exists anywhere.
    monkeypatch.delenv(MODEL_ENV, raising=False)
    for name in ("SAMT_OBSERVE", "SAMT_OBSERVATIONS", "SAMT_DEEP"):
        monkeypatch.setenv(name, "1")
    write(planted, ".env", "SAMT_OBSERVE=1\n")
    write(planted, ".samt/config.json", '{"observe": true}')
    save(planted, Consent(mode="automatic", daily_limit_usd=5.0, run_tests=True, destination=OPENROUTER))
    use_client(monkeypatch, ScriptedClient(*OBSERVING))
    result = runner.invoke(app, [str(planted), "--deep"])
    assert result.exit_code == EXIT_CONTRADICTED, result.stderr
    lines = observation_lines_of(result.stderr)
    assert lines == [f"samt: {deep.observing(OPENROUTER, None).line}"]  # off, said why; the sent one withheld in silence
    assert not deep.observing(OPENROUTER, None).on


def test_a_plain_run_says_once_when_its_destination_was_never_measured(monkeypatch, planted: Path):
    # One line beside the price, a fact about the model and nothing a verdict
    # rests on: the same report, the same exit code, with or without it.
    from test_proposer import FakeClient, tool_call

    monkeypatch.setenv(MODEL_ENV, "nobody/measured-this")
    use_client(monkeypatch, FakeClient(tool_call(PROPOSAL)))
    result = runner.invoke(app, [str(planted), "--json"])
    assert result.exit_code == EXIT_CONTRADICTED, result.stderr
    lines = result.stderr.splitlines()
    note = "samt: note: nobody/measured-this on openrouter is not measured; samt measure says how it does on the sample projects"
    assert lines.count(note) == 1
    assert lines.index(note) == next(i for i, line in enumerate(lines) if line.startswith("samt: calling ")) + 1
    assert "measure" not in result.stdout
    # The default destination ships a standing, so nothing is said.
    monkeypatch.delenv(MODEL_ENV)
    use_client(monkeypatch, FakeClient(tool_call(PROPOSAL)))
    again = runner.invoke(app, [str(planted), "--json"])
    assert again.exit_code == EXIT_CONTRADICTED and not [line for line in again.stderr.splitlines() if line.startswith("samt: note: ")]
    assert again.stdout == result.stdout


def test_the_run_carries_them_and_a_recheck_keeps_them_unread(monkeypatch, planted: Path):
    use_client(monkeypatch, ScriptedClient(*OBSERVING))
    consent = Consent()
    warned: list[str] = []
    run = full_run(
        planted,
        run_tests=False,
        timeout=5,
        warn=warned.append,
        investigate=investigator(planted, consent, run_tests=False, observe=True, tell=lambda line: None, warn=warned.append),
    )
    [kept] = run.proposed.observations
    assert (kept.phase, kept.criterion, kept.concern, kept.path, kept.line) == (1, 1, OPINION, "src/app/models.py", QUOTE)
    assert not any(OPINION in line for line in (*run.warnings, *warned))
    again = recheck(run, planted, run_tests=False, timeout=5)
    assert again.proposed.observations == run.proposed.observations
    assert again.report == run.report


# --- more than one investigator: `--investigators N` ------------------------------------------------
#
# N independent investigations, one after another, never seeing each other;
# then agreement in code: evidence at least K of N proposed, observations at
# least K of N raised. The price says N times the budget before the first
# call, every call and every read says which investigator made it, the
# report's shape does not move, and N=1 is the run without the flag.


from samt.proposer import UNAGREED  # noqa: E402


def scripts(*proposals: dict[str, Any]) -> tuple[Any, ...]:
    """One investigator per proposal: look at models.py, then propose it."""
    return tuple(item for payload in proposals for item in (look(read("src/app/models.py"), ls("src/app")), propose(payload)))


ALONE = {**PROPOSAL, "2.2": [claim("the README is there", exists("README.md")), claim("a guess", exists("docs/guide.md"))]}
"""The proposal with one more piece only this investigator makes."""


def test_investigators_needs_deep_and_a_count_past_the_cap_is_refused(monkeypatch, planted: Path):
    use_client(monkeypatch, _Untouchable())
    result = runner.invoke(app, [str(planted), "--investigators", "2"])
    assert result.exit_code == EXIT_NO_REPORT
    assert result.stderr.splitlines() == [f"samt: {samt.cli.INVESTIGATORS_NEED_DEEP}"]
    for count in ("0", "4"):
        result = runner.invoke(app, [str(planted), "--deep", "--investigators", count])
        assert result.exit_code == EXIT_NO_REPORT, count
    assert kinds(planted) == [] and not (planted / ".samt").exists()


def test_one_investigator_is_the_run_without_the_flag_byte_for_byte(monkeypatch, tmp_path: Path):
    # Two copies of the project, so neither run sees the other's spend or history.
    first, _, _ = sample_project(tmp_path / "without")
    second, _, _ = sample_project(tmp_path / "with-one")
    use_client(monkeypatch, ScriptedClient(*SCRIPT))
    without = runner.invoke(app, [str(first), "--deep"])
    use_client(monkeypatch, ScriptedClient(*SCRIPT))
    with_one = runner.invoke(app, [str(second), "--deep", "--investigators", "1"])
    assert with_one.stdout == without.stdout
    assert with_one.stderr.replace(str(second), "ROOT") == without.stderr.replace(str(first), "ROOT")
    assert with_one.exit_code == without.exit_code == EXIT_CONTRADICTED
    assert [entry.investigator for entry in ledger.read(second)[0]] == [None] * 4


def test_three_investigators_agree_on_the_lie_and_a_guess_by_one_is_not_a_check(monkeypatch, planted: Path):
    use_client(monkeypatch, ScriptedClient(*scripts(PROPOSAL, ALONE, PROPOSAL)))
    result = runner.invoke(app, [str(planted), "--deep", "--investigators", "3"])
    assert result.exit_code == EXIT_CONTRADICTED, result.stderr
    assert "CONTRADICTED" in result.stdout and PLANTED in result.stdout
    assert "1.1 [met]" in result.stdout and "2.1 [NOT met]" in result.stdout and "2.2 [met]" in result.stdout
    assert "docs/guide.md" not in result.stdout
    lines = result.stderr.splitlines()
    assert any(
        line.startswith("samt: warning:") and "docs/guide.md" in line and UNAGREED.format(count=1, n=3, k=2) in line
        for line in lines
    )
    # The price, before anything: the calls and the text as a ceiling over all three.
    assert any(line.endswith("up to 15 model calls; today $0.00 so far; priced by the provider") for line in lines)
    assert (
        f"samt: deep: 3 investigators, one after another, each up to 20 reads within 120s -- "
        f"at most 120.0 kB of file text each, 360.0 kB in all, is sent to {MODEL}'s provider"
    ) in lines
    # Each round and each summary names its investigator; then the agreement, counted in evidence.
    assert any(line.startswith("samt: deep 2/3: call 1/5: read src/app/models.py (") for line in lines)
    assert any(line.startswith("samt: deep 3/3: 2 model calls of 5, ") for line in lines)
    assert "samt: deep: agreed -- 4 pieces of evidence proposed by at least 2 of 3 investigators admitted; 1 proposed by fewer dropped" in lines
    # Every call and every read says which investigator made it.
    entries = [entry for entry in ledger.read(planted)[0] if entry.kind in ("investigate", "read")]
    assert [entry.investigator for entry in entries] == [1, 1, 1, 1, 2, 2, 2, 2, 3, 3, 3, 3]
    assert ledger.today(planted).investigators == (2, 2, 2)
    # History: one model, the tokens and the cost summed over the three.
    (entry,) = (planted / ".samt" / "history").glob("*.json")
    recorded = json.loads(entry.read_text(encoding="utf-8"))
    assert recorded["model"] == MODEL and recorded["cost"] == pytest.approx(0.006) and recorded["tokens"] == {"in": 600, "out": 60}


def test_an_investigator_never_sees_another_s_reads_or_proposal(monkeypatch, planted: Path):
    first = (look(read("README.md")), propose(PROPOSAL))
    second = (look(read("src/app/models.py")), propose(PROPOSAL))
    client = ScriptedClient(*first, *second)
    use_client(monkeypatch, client)
    result = runner.invoke(app, [str(planted), "--deep", "--investigators", "2"])
    assert result.exit_code == EXIT_CONTRADICTED, result.stderr
    assert len(client.calls) == 4
    # The README's text re-entered the first investigator's second call, and
    # reached the second investigator in no call of its own.
    assert "# app" in json.dumps(client.calls[1])
    assert "# app" not in json.dumps(client.calls[2:])
    assert QUOTE not in json.dumps(client.calls[:2]) and QUOTE in json.dumps(client.calls[3])
    # The same opening for both: what differs is what each chose to read.
    assert client.calls[0]["messages"] == client.calls[2]["messages"]


def test_a_pause_lands_on_the_next_investigators_first_call(monkeypatch, planted: Path):
    save(planted, Consent(mode="balanced"))

    class Pausing(ScriptedClient):
        def create(self, **kwargs: Any) -> Any:
            if len(self.calls) == 1:
                trust.pause(planted)  # `samt pause` elsewhere, during the first investigator's second call
            return super().create(**kwargs)

    client = Pausing(*scripts(PROPOSAL, PROPOSAL))
    use_client(monkeypatch, client)
    result = runner.invoke(app, [str(planted), "--deep", "--investigators", "2"])
    assert len(client.calls) == 2 and kinds(planted) == ["investigate", "read", "read", "investigate"]
    assert result.exit_code == EXIT_OK, result.stderr
    assert (
        "samt: warning: investigator 2: the investigation stopped after 0 model calls without a proposal: "
        "paused -- `samt resume` to continue; nothing was proposed for 1.1, 2.1, 2.2"
    ) in result.stderr
    assert "samt: warning: investigator 2 made no proposal; agreement is still 2 of 2" in result.stderr
    # The first investigator proposed, and nothing it proposed was agreed:
    # dropped, with the warnings saying why, and never a lie accused on one
    # investigator's word.
    assert "1.1 [dropped]" in result.stdout and "2.1 [dropped]" in result.stdout and "CONTRADICTED" not in result.stdout
    assert any(UNAGREED.format(count=1, n=2, k=2) in line for line in result.stderr.splitlines())


def test_observations_two_investigators_raised_are_printed_under_a_header_that_says_so(monkeypatch, planted: Path):
    alone = observation("2.2", "an opinion only the first investigator has", path="src/app/models.py", line=QUOTE)
    again = observation("1.1", "the same place, in other words", path="src/app/models.py", line=QUOTE)
    first = (OBSERVING[0], observe(PROPOSAL, [OBSERVED, alone]))
    second = (OBSERVING[0], observe(PROPOSAL, [again]))
    use_client(monkeypatch, ScriptedClient(*first, *second))
    result = runner.invoke(app, [str(planted), "--deep", "--observe", "--investigators", "2"])
    assert result.exit_code == EXIT_CONTRADICTED, result.stderr
    lines = result.stderr.splitlines()
    header = "samt: observations (1, raised by at least 2 of 2 investigators; nothing above depends on them):"
    at = lines.index(header)
    assert lines[at + 1] == f"samt: observation: 1.1 {OPINION}"
    assert lines[at + 2] == f"samt:     -- src/app/models.py: |{QUOTE}"
    assert at + 3 == len(lines)
    assert f"samt: warning: observation on 2.2 dropped: {deep.UNAGREED.format(count=1, n=2, k=2)}" in lines
    assert f"samt: warning: observation on 1.1 dropped: {deep.AGAIN.format(number=2)}" in lines
    # No count beside an observation: the only digits on its line are the criterion's.
    assert not any(ch.isdigit() for ch in lines[at + 1].removeprefix("samt: observation: 1.1 "))
    assert "observ" not in result.stdout
    use_client(monkeypatch, ScriptedClient(*SCRIPT))
    assert runner.invoke(app, [str(planted), "--deep"]).stdout == result.stdout


def test_without_the_flag_two_investigators_observe_nothing_and_say_why(monkeypatch, planted: Path):
    # The measured default ships two single runs: one sample of two, not enough.
    monkeypatch.delenv(MODEL_ENV, raising=False)
    use_client(monkeypatch, ScriptedClient(*OBSERVING, *OBSERVING))
    result = runner.invoke(app, [str(planted), "--deep", "--investigators", "2"])
    assert result.exit_code == EXIT_CONTRADICTED, result.stderr
    assert observation_lines_of(result.stderr) == [
        f"samt: deep: observations off -- {MODEL} on openrouter with 2 investigators is not measured enough: its one "
        "sample of 2 runs cleared the bar, but one sample can be luck; samt measure --runs 4 makes 2; --observe turns them on"
    ]
    assert measure.standing_for(OPENROUTER, 2).word == measure.ONCE


def test_two_more_runs_recorded_here_make_the_second_sample_and_turn_two_investigators_on(monkeypatch, planted: Path):
    import sys

    cleared = next(each for each, entry in measure.MEASURED.items() if entry.standing == measure.CLEARED)
    monkeypatch.setenv(MODEL_ENV, cleared.model)
    perfect = tuple((name, 1, 1, sorted(paths)[0]) for name, planted_ in sorted(measure.PLANTED.items()) for paths in planted_.values())
    good = measure.Run(at="2026-10-14T10:00:00Z", run="run3", admitted=5, hits=5, planted=5, found=5, calls=40, cost=None, kept=perfect)
    measure.save(measure.Entry(destination=cleared, goldens=measure.digest(), observe=(good, good.model_copy(update={"run": "run4"}))))
    said: list[str] = []

    class Listening(ScriptedClient):
        def create(self, **kwargs: Any) -> Any:
            sys.stderr.flush()
            said.append(sys.stderr.buffer.getvalue().decode("utf-8"))
            return super().create(**kwargs)

    use_client(monkeypatch, Listening(*OBSERVING, *OBSERVING))
    result = runner.invoke(app, [str(planted), "--deep", "--investigators", "2"])
    assert result.exit_code == EXIT_CONTRADICTED, result.stderr
    line = (
        f"samt: {deep.ON}; on by default: {cleared.model} on openrouter with 2 investigators cleared the bar on all 2 "
        "recorded samples of 2 runs"
    )
    assert line in result.stderr.splitlines() and line in said[0]
    header = "samt: observations (1, raised by at least 2 of 2 investigators; nothing above depends on them):"
    assert header in result.stderr.splitlines()
    assert f"samt: observation: 1.1 {OPINION}" in result.stderr.splitlines()
    # One investigator is still the shipped standing, decided as before.
    use_client(monkeypatch, ScriptedClient(*OBSERVING))
    one = runner.invoke(app, [str(planted), "--deep"])
    assert f"samt: {deep.ON}; on by default: {cleared.model} on openrouter cleared the bar on every recorded run" in one.stderr.splitlines()


def test_the_investigators_flag_is_on_the_one_command_and_nowhere_else():
    assert declared_options(app).get("--investigators") is True
    helped = plain(runner.invoke(app, ["--help"]).output)
    assert "--investigators" in helped and "never see each other" in helped and "at least 2" in helped
    assert "--investigators" not in declared_options(mcp_app)
    src = Path(samt.cli.__file__).resolve().parent
    for name in (
        "server.py", "watch.py", "hooks.py", "chat.py", "setup.py", "trust.py", "env.py", "doctor.py",
        "history.py", "report.py", "verifier.py", "sync.py", "init.py", "draft.py", "seal.py",
    ):
        source = (src / name).read_text(encoding="utf-8")
        assert "investigators" not in source and "merge_proposals" not in source and "agreed(" not in source, name
