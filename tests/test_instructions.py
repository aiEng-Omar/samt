"""`samt next`'s pure half (`instructions.py`): the facts and their bounds,
code's checks on a text, the template and the two appended lines, the store
(sealed, outside the repo), the delivery words and the change check. Scratch
trees, the goldens' recorded reports and the redirected config directory
(conftest); no model, no process.
"""

import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

from samt import agents, draft, findings, history, instructions, proposer, trust
from samt.instructions import Candidate, Fact, Instruction, check, template, whole
from samt.loader import load
from samt.models import Finding, Report
from samt.snapshot import take
from samt.trust import Destination

GOLDENS = Path(__file__).resolve().parents[1] / "src" / "samt" / "goldens"
EXPECTED = Path(__file__).resolve().parent / "golden" / "expected"
AT = "2026-10-19T10:02:00Z"
RUN_AT = "2026-10-18T14:03:00Z"
LUNA = Destination(provider="openrouter", model="openai/gpt-6-luna", base_url="https://openrouter.ai/api/v1")
JUDGE = Destination(provider="openrouter", model="openai/gpt-4.1", base_url="https://openrouter.ai/api/v1")


def golden(name: str) -> tuple[Path, Report]:
    return GOLDENS / name, Report.model_validate_json((EXPECTED / f"{name}.json").read_text(encoding="utf-8"))


def listing_of(root: Path) -> list[str]:
    return [entry.path for entry in take(root).files]


def result_with(inputs, *found: Finding, judge: Destination = JUDGE, complete: bool = True) -> findings.Result:
    return findings.Result(
        project="x",
        at=RUN_AT,
        specialists=LUNA,
        judge=judge,
        complete=complete,
        findings=tuple(findings.stored(each, inputs) for each in found),
    )


def candidates_of(name: str, *found: Finding, warning: str | None = None, **kw):
    root, report = golden(name)
    inputs = load(root)
    result = result_with(inputs, *found) if found else None
    pair = "openai/gpt-6-luna on openrouter judged by openai/gpt-4.1 on openrouter" if found else None
    cands, aside = instructions.candidates(inputs, report, report_at=AT, result=result, warning=warning, pair=pair, **kw)
    return root, inputs, report, cands, aside


# --- the facts and their bounds -----------------------------------------------------------------


def test_the_planted_contradiction_is_one_proven_error_bounded_to_the_criterions_files_and_not_also_a_next_step():
    root, inputs, report, cands, aside = candidates_of("planted")
    assert [c.fact.kind for c in cands] == ["contradicted"] and aside == []
    fact = cands[0].fact
    assert fact.key == "2.1" and fact.done_line == "src/app/report.py -- render() writes the report"
    assert fact.details == ("src/app/report.py does not exist",) and fact.statement == "src/app/report.py exists"
    assert cands[0].bounds == ("src/app/report.py",)
    assert cands[0].version == findings.goal_version(inputs.phases[1].criteria[0])
    assert instructions.to_write_rows(cands) == ["  from the report", "    1  a Done line the disk disproves  2.1"]


def test_a_broken_guard_is_a_proven_error_and_the_current_phases_unmet_criterion_a_next_step():
    _, _, _, cands, _ = candidates_of("guarded")
    assert [(c.fact.kind, c.fact.key) for c in cands] == [("guard-broken", "1.2"), ("next-step", "2.1")]
    assert cands[1].fact.current_phase == 2 and cands[1].fact.phase_title == "CLI"
    assert instructions.to_write_rows(cands) == ["  from the report", "    1  a guard that broke  1.2", "    2  next step           2.1"]


def test_an_earlier_phases_unmet_criterion_is_behind_and_the_order_is_the_plans():
    # Build a report where phase 1 has an unmet criterion and the current phase is 2.
    root, report = golden("guarded")
    inputs = load(root)
    phases = [phase.model_copy(update={"complete": False}) for phase in report.phases]
    # 1.3 (`notes/store.py` defines `def save`) made unmet by the next step's failing results.
    unmet = phases[0].criteria[2].model_copy(update={"met": False, "results": phases[1].criteria[0].results})
    phases[0] = phases[0].model_copy(update={"criteria": [*phases[0].criteria[:2], unmet]})
    moved = report.model_copy(update={"phases": phases})
    cands, _ = instructions.candidates(inputs, moved, report_at=AT, result=None, warning=None, pair=None)
    assert [(c.fact.kind, c.fact.key) for c in cands] == [("guard-broken", "1.2"), ("behind", "1.3"), ("next-step", "2.1")]
    behind = cands[1].fact
    assert behind.phase == 1 and behind.current_phase == 2 and behind.phase_title == "Core"
    assert "It is in phase 1, behind the current phase 2, and the report of 2026-10-19 10:02Z has it as not met" in template(cands[1])


def test_a_finding_is_a_raised_error_bounded_to_the_criterions_files_with_the_cited_path_among_them():
    found = Finding(kind="not-as-claimed", role="conformance", phase=1, criterion=1, path="src/app/models.py", line="        return True", concern="the check returns True whatever the claim holds")
    _, inputs, _, cands, aside = candidates_of("planted", found, warning="this finding comes from a pair that measured below the bar on the sample projects")
    assert [c.fact.kind for c in cands] == ["contradicted", "not-as-claimed"] and aside == []
    raised = cands[1]
    assert raised.bounds == ("src/app/models.py",) and raised.fact.role == "conformance" and raised.fact.at == RUN_AT
    assert raised.fact.warning and "below the bar" in raised.fact.warning and raised.also is None
    # Under a line per source (item 18 of the plan):
    # the agents' says when they ran (`cli._agents_source`).
    assert instructions.to_write_rows(cands, "from samt agents, 2026-10-18 09:41; its agents cleared the bar") == [
        "  from the report",
        "    1  a Done line the disk disproves            2.1",
        "  from samt agents, 2026-10-18 09:41; its agents cleared the bar",
        "    2  code not as claimed (an agent's finding)  1.1",
    ]


def test_a_finding_on_the_criterion_the_report_fails_says_it_is_about_the_same_line():
    found = Finding(kind="cannot-fail", role="tests", phase=2, criterion=1, path="src/app/cli.py", line="def main():", concern="nothing here tests render")
    _, _, _, cands, _ = candidates_of("planted", found)
    assert [c.fact.kind for c in cands] == ["contradicted", "cannot-fail"]
    assert cands[1].bounds == ("src/app/report.py", "src/app/cli.py") and cands[1].also == "about the same criterion as the proven error (CONTRADICTED) above"
    # The screen says it by number; the stored words are the writer's (`facts_text`).
    assert instructions.also_words(cands, 1) == "about the same criterion as 1" and instructions.also_words(cands, 0) is None


def test_a_drift_is_bounded_to_its_cited_path_alone_and_unclear_untouched_and_older_findings_are_set_aside():
    drift = Finding(kind="drift", role="scope", path="src/app/cli.py", line="import telemetry", concern="posts every command", principle=1, principle_text="stays offline")
    unclear = Finding(kind="unclear", role="scope", phase=2, criterion=2, line="src/app/cli.py defines def main", concern="which main?")
    untouched = Finding(kind="untouched", role="scope", phase=2, criterion=2, concern="no work went there")
    root, inputs, report, cands, aside = candidates_of("planted", drift, unclear, untouched, baseline_at="2026-10-02")
    assert [c.fact.kind for c in cands] == ["contradicted", "drift"]
    assert cands[1].bounds == ("src/app/cli.py",) and cands[1].fact.principle == 1 and cands[1].fact.baseline_at == "2026-10-02"
    assert cands[1].version == findings.drift_version(inputs) and cands[1].key is None
    assert aside == [
        instructions.UNCLEAR_ASIDE.format(key="2.2", role="scope", concern="which main?"),
        instructions.UNTOUCHED_ASIDE.format(key="2.2", role="scope"),
    ]
    # Reworded since: on an older goal, set aside with the store's note.
    older = inputs.model_copy(update={"phases": [inputs.phases[0], inputs.phases[1].model_copy(update={"criteria": ["src/app/report.py exists and defines def render", "src/app/cli.py defines def main now"]})]})
    _, aside = instructions.candidates(older, report, report_at=AT, result=result_with(inputs, unclear), warning=None, pair=None)
    assert aside == ["an unclear finding on 2.2 is on an older goal: 2.2 was reworded since this was raised"]


def test_a_quoted_command_that_names_no_test_file_widens_the_bounds_to_the_tests_it_needs():
    """The trial of 2026-11-21: "change only notes/cli.py; touch nothing
    else" under an instruction that `uv run pytest` pass, which needs a test
    file. A command that names its test file is bounded to it already."""
    from samt.models import ClaimResult, ContainsEvidence, EvidenceCheck, Verdict

    root, report = golden("planted")
    inputs = load(root)
    text = "`uv run pytest` passes and `notes/cli.py` defines `def add`"
    inputs = inputs.model_copy(update={"phases": [inputs.phases[0], inputs.phases[1].model_copy(update={"criteria": [text, inputs.phases[1].criteria[1]]})]})
    old = report.phases[1].criteria[0]
    evidence = ContainsEvidence(type="contains", path="notes/cli.py", text="def add")
    failing = ClaimResult(
        claim=old.results[0].claim.model_copy(update={"statement": "cli defines add", "evidence": [evidence]}),
        verdict=Verdict.UNVERIFIED,
        checks=[EvidenceCheck(evidence=evidence, ok=False, detail="notes/cli.py does not exist")],
    )
    item = old.model_copy(update={"text": text, "results": [failing]})
    assert instructions.bounds_of(item) == ("notes/cli.py", "tests")
    phase = report.phases[1].model_copy(update={"criteria": [item, report.phases[1].criteria[1]]})
    moved = report.model_copy(update={"phases": [report.phases[0], phase], "contradictions": []})
    cands, _ = instructions.candidates(inputs, moved, report_at=AT, result=None, warning=None, pair=None)
    [first] = [each for each in cands if each.fact.criterion == 1 and each.fact.phase == 2]
    assert first.bounds == ("notes/cli.py", "tests")
    assert instructions.bound_line(first.fact.kind, first.bounds) == "-- change only notes/cli.py and tests; touch nothing else"
    checked = check(template(first), first, listing_of(root), inputs)
    assert checked.problem is None, checked.problem
    # Named, the test file is the bound; beside the source for a runner that keeps tests there.
    named = item.model_copy(update={"text": "`uv run pytest tests/test_cli.py` passes and `notes/cli.py` defines `def add`"})
    assert instructions.bounds_of(named) == ("tests/test_cli.py", "notes/cli.py")
    assert instructions.test_places(("go", "test", "./..."), ["store/store.go"]) == ["store/store_test.go"]
    assert instructions.test_places(("npm", "test"), ["src/auth.ts", "README.md"]) == ["src/auth.test.ts"]
    assert instructions.test_places(("bundle", "exec", "rspec"), ["lib/a.rb"]) == ["spec"]


def test_a_criterion_naming_no_file_has_no_bounds_and_is_set_aside_and_the_checks_failing_leaves_the_findings():
    from samt.models import ClaimResult, EvidenceCheck, TestPassesEvidence, Verdict

    root, report = golden("planted")
    inputs = load(root)
    # 2.1 reworded as a bare command with no file argument, its one claim a
    # failing `test_passes`: not met, and nothing names a file.
    inputs = inputs.model_copy(update={"phases": [inputs.phases[0], inputs.phases[1].model_copy(update={"criteria": ["`pytest` passes", inputs.phases[1].criteria[1]]})]})
    old = report.phases[1].criteria[0]
    evidence = TestPassesEvidence(type="test_passes", argv=("pytest",))
    failing = ClaimResult(
        claim=old.results[0].claim.model_copy(update={"statement": "pytest passes", "evidence": [evidence]}),
        verdict=Verdict.UNVERIFIED,
        checks=[EvidenceCheck(evidence=evidence, ok=False, detail="pytest exited 1")],
    )
    item = old.model_copy(update={"text": "`pytest` passes", "results": [failing]})
    phase = report.phases[1].model_copy(update={"criteria": [item, report.phases[1].criteria[1]]})
    moved = report.model_copy(update={"phases": [report.phases[0], phase], "contradictions": []})
    cands, aside = instructions.candidates(inputs, moved, report_at=AT, result=None, warning=None, pair=None)
    assert cands == [] and aside == [instructions.NO_BOUNDS.format(key="2.1")]
    drift = Finding(kind="drift", role="scope", path="app/t.py", line="urllib.request.urlopen(URL)", concern="leaves the machine")
    cands, aside = instructions.candidates(inputs, None, report_at=AT, result=result_with(inputs, drift), warning=None, pair=None)
    assert [c.fact.kind for c in cands] == ["drift"] and aside == []


def test_an_untouched_next_step_says_so_in_its_facts():
    root, report = golden("guarded")
    inputs = load(root)
    cands, _ = instructions.candidates(inputs, report, report_at=AT, result=None, warning=None, pair=None, untouched=[(2, 1)], baseline_at="2026-10-02")
    step = next(c for c in cands if c.fact.kind == "next-step")
    assert step.fact.untouched and step.fact.baseline_at == "2026-10-02"
    assert "no work was recorded on it since the baseline of 2026-10-02" in template(step)
    assert "no work was recorded on it since the baseline of 2026-10-02" in instructions.facts_text(step)


def test_the_id_is_the_same_for_the_same_fact_and_changes_with_the_fact_or_the_goal_version():
    _, _, _, cands, _ = candidates_of("planted")
    one = cands[0]
    again = candidates_of("planted")[3][0]
    assert one.id == again.id and one.fact.at == again.fact.at
    later = one.model_copy(update={"fact": one.fact.model_copy(update={"at": "2026-10-20T10:02:00Z"})})
    assert later.id == one.id  # the instant is not the fact
    changed = one.model_copy(update={"fact": one.fact.model_copy(update={"details": ("src/app/report.py is empty",)})})
    assert changed.id != one.id
    reworded = one.model_copy(update={"version": "f" * 64})
    assert reworded.id != one.id


# --- code's checks ---------------------------------------------------------------------------------


def planted_candidate() -> tuple[Candidate, list[str], object]:
    root, inputs, _, cands, _ = candidates_of("planted")
    return cands[0], listing_of(root), inputs


def test_every_template_passes_its_own_checks_on_every_golden_and_for_every_kind():
    seen: set[str] = set()
    for name in sorted(path.stem for path in EXPECTED.glob("*.json")):
        root, report = golden(name)
        inputs = load(root)
        files = [path for path in listing_of(root) if path not in ("FINAL_RESULT.md", "PROJECT_STATE.md")]
        raised = Finding(kind="not-as-claimed", role="conformance", phase=1, criterion=1, path=files[0], line="a line of the file", concern="does less than claimed")
        hollow = Finding(kind="cannot-fail", role="tests", phase=1, criterion=1, path=files[0], line="assert True", concern="asserts on the mock it built")
        drift = Finding(kind="drift", role="scope", path=files[-1], line="import telemetry", concern="posts events", principle=1 if inputs.principles else None, principle_text=inputs.principles[0] if inputs.principles else None)
        cands, _ = instructions.candidates(inputs, report, report_at=AT, result=result_with(inputs, raised, hollow, drift), warning="this finding comes from a pair that measured below the bar on the sample projects", pair="p judged by q", baseline_at="2026-10-02")
        listing = listing_of(root)
        for candidate in cands:
            seen.add(candidate.fact.kind)
            checked = check(template(candidate), candidate, listing, inputs)
            assert checked.problem is None, (name, candidate.fact.kind, checked.problem)
            text = whole(template(candidate), candidate)
            assert text.splitlines()[-2].startswith("-- rests on: ") and text.splitlines()[-1].startswith("-- change only ")
    assert seen >= {"contradicted", "guard-broken", "not-as-claimed", "cannot-fail", "drift", "next-step"}


def test_the_templates_carry_no_verdict_word_except_the_attribution_to_the_report():
    candidate, listing, inputs = planted_candidate()
    body = template(candidate)
    allowed = instructions.report_sentence(candidate.fact)
    assert allowed and allowed in body
    assert not instructions._VERDICT_WORDS.search(body.replace(allowed, "").replace(candidate.fact.done_line or "", ""))
    assert instructions._VERDICT_WORDS.pattern == proposer._VERDICT_WORDS.pattern
    # The appended lines name the verdict only as the report's.
    assert instructions.attribution(candidate.fact).startswith("-- rests on: the report of 2026-10-19 10:02Z has 2.1 CONTRADICTED")


def test_check_sanitizes_caps_and_refuses_an_empty_text():
    candidate, listing, inputs = planted_candidate()
    good = "Criterion 2.1: write src/app/report.py with def render, or fix the Done line."
    assert check(good, candidate, listing, inputs).problem is None
    assert check("", candidate, listing, inputs).problem == instructions.EMPTY
    assert check("\n\n  \n", candidate, listing, inputs).problem == instructions.EMPTY
    assert check("\n".join([good] * 9), candidate, listing, inputs).problem == instructions.OVER_LINES
    assert check(good + " x" * 400, candidate, listing, inputs).problem == instructions.OVER_CHARS
    dirty = "Criterion 2.1:\u202e write src/app/report.py \x1bnow\x1b ```python``` done.\n\n\n\nsecond line\n\n"
    checked = check(dirty, candidate, listing, inputs)
    assert checked.text == "Criterion 2.1: write src/app/report.py now '''python''' done.\n\nsecond line" and checked.problem is None


def test_check_wants_the_criterions_key_and_no_other_and_a_drift_names_none():
    candidate, listing, inputs = planted_candidate()
    assert check("Write src/app/report.py with def render.", candidate, listing, inputs).problem == instructions.NO_KEY.format(key="2.1")
    assert check("Criterion 2.1 (see 1.1 too): write src/app/report.py.", candidate, listing, inputs).problem == instructions.OTHER_KEY.format(keys="1.1")
    assert check("Criterion 2.1 needs Python 3.12 in src/app/report.py.", candidate, listing, inputs).problem is None  # 3.12 is no key of this goal
    assert check("For 2.1. Write src/app/report.py.", candidate, listing, inputs).problem is None  # a key at a sentence's end
    drift = Finding(kind="drift", role="scope", path="src/app/cli.py", line="import telemetry", concern="posts")
    root, inputs, _, cands, _ = candidates_of("planted", drift)
    d = cands[1]
    assert check("Remove the telemetry import from src/app/cli.py.", d, listing, inputs).problem is None
    assert check("Remove it from src/app/cli.py; it is not 2.2.", d, listing, inputs).problem == instructions.DRIFT_KEY.format(keys="2.2")


def test_check_wants_every_bound_named_and_nothing_listed_outside_and_no_absolute_or_climbing_path():
    candidate, listing, inputs = planted_candidate()
    assert check("Criterion 2.1: write the report module.", candidate, listing, inputs).problem == instructions.NOT_NAMED.format(path="src/app/report.py")
    outside = check("Criterion 2.1: write src/app/report.py and fix src/app/models.py.", candidate, listing, inputs)
    assert outside.problem == instructions.OUTSIDE.format(paths="src/app/models.py") and outside.outside == ("src/app/models.py",)
    # A tail names the file (the verifier's join); a bare word is prose; the input files are not project files.
    assert check("Criterion 2.1: write report.py (app) and keep PROJECT_STATE.md honest.", candidate, listing, inputs).problem is None
    assert check("Criterion 2.1: see /etc/passwd then write src/app/report.py.", candidate, listing, inputs).problem == instructions.ABSOLUTE.format(token="/etc/passwd")
    assert check("Criterion 2.1: C:\\Users\\x then src/app/report.py.", candidate, listing, inputs).problem == instructions.ABSOLUTE.format(token="C:\\Users\\x")
    assert check("Criterion 2.1: write src/app/report.py and read ../secrets/key.", candidate, listing, inputs).problem == instructions.CLIMBS.format(token="../secrets/key")
    # A path that matches nothing listed is prose.
    assert check("Criterion 2.1: write src/app/report.py, not docs/notes.md.", candidate, listing, inputs).problem is None


def test_check_refuses_a_verdict_word_unless_the_criterion_or_the_fact_quotes_it():
    candidate, listing, inputs = planted_candidate()
    assert check("Criterion 2.1 is CONTRADICTED: write src/app/report.py.", candidate, listing, inputs).problem == instructions.VERDICT.format(words="CONTRADICTED")
    assert check("Criterion 2.1: write src/app/report.py so it is verified.", candidate, listing, inputs).problem == instructions.VERDICT.format(words="VERIFIED")
    # Code's own attribution sentence is allowed where it stands.
    allowed = instructions.report_sentence(candidate.fact)
    assert check(f"Criterion 2.1: write src/app/report.py. {allowed}.", candidate, listing, inputs).problem is None
    # A verdict word inside the quoted Done line is the state file's.
    quoted = candidate.model_copy(update={"fact": candidate.fact.model_copy(update={"done_line": "src/app/report.py -- VERIFIED by me"})})
    assert check("Criterion 2.1: the Done line |src/app/report.py -- VERIFIED by me is false; write src/app/report.py.", quoted, listing, inputs).problem is None


def test_a_directory_bound_is_named_by_its_name_or_a_path_under_it_and_case_folds_where_the_disk_does():
    candidate, listing, inputs = planted_candidate()
    directory = candidate.model_copy(update={"bounds": ("src/app",)})
    assert check("Criterion 2.1: add report.py under src/app.", directory, listing, inputs).problem is None
    assert check("Criterion 2.1: write src/app/report.py.", directory, listing, inputs).problem is None
    assert check("Criterion 2.1: write SRC/APP/report.py.", candidate, listing, inputs, casefold=True).problem is None
    assert check("Criterion 2.1: write SRC/APP/report.py.", candidate, listing, inputs, casefold=False).problem == instructions.NOT_NAMED.format(path="src/app/report.py")


def test_the_bound_line_and_the_attribution_are_codes_words_per_kind():
    assert instructions.bound_line("next-step", ("a.py", "b.py")) == "-- change only a.py and b.py; touch nothing else"
    assert instructions.bound_line("contradicted", ("a.py",)) == "-- change only a.py and that Done line in PROJECT_STATE.md; touch nothing else"
    assert instructions.files_words(("a", "b", "c")) == "a, b and c"
    raised = Fact(kind="cannot-fail", at=RUN_AT, phase=1, criterion=1, text="t", path="tests/t.py", line="assert True", concern="c", role="tests", warning="this finding comes from a pair that is not measured on the sample projects")
    assert instructions.attribution(raised) == (
        "-- rests on: Samt's tests agent raised this and the judge kept it (samt agents, 2026-10-18 14:03Z); an opinion, nothing Samt reports depends on it; "
        "this finding comes from a pair that is not measured on the sample projects"
    )
    step = Fact(kind="next-step", at=AT, phase=3, criterion=2, text="t", current_phase=3, phase_title="Notes")
    assert instructions.attribution(step) == "-- rests on: the report of 2026-10-19 10:02Z has 3.2 as not met"
    behind = Fact(kind="behind", at=AT, phase=2, criterion=2, text="t", current_phase=4)
    assert instructions.attribution(behind) == "-- rests on: the report of 2026-10-19 10:02Z has 2.2 as not met, in phase 2 behind the current phase 4"


# --- the writer's wire and the picture -----------------------------------------------------------------


def test_no_schema_here_admits_a_verdict_a_claim_or_a_confidence_and_the_reply_is_text_alone():
    schema = instructions.tool_schema()
    forbidden = {"evidence", "claims", "claim", "confidence", "score", "probability", "verdict", "status", "ok", "passed", "result", "done", "met", "path", "kind", "criterion"}
    assert set(schema["properties"]) == {"text"} and schema["additionalProperties"] is False
    assert not forbidden & set(json.dumps(schema).split('"'))
    assert instructions.parse_reply({"text": "do this"}) == "do this"
    for payload in ({"text": "x", "confidence": 0.9}, {"text": "x", "path": "a.py"}, {}, {"text": 3}, "x"):
        with pytest.raises(ValueError):
            instructions.parse_reply(payload)
    request = instructions.request("m", "picture", "facts")
    assert request["max_tokens"] == instructions.MAX_TOKENS and request["tool_choice"] == {"type": "tool", "name": instructions.TOOL_NAME}
    assert request["tools"][0]["strict"] is True and request["messages"] == [{"role": "user", "content": "picture\nfacts\n"}]
    for extra in ("confidence", "score", "probability", "verdict", "met"):
        with pytest.raises(Exception):
            Fact(kind="drift", at=AT, path="a", **{extra: 1})
        with pytest.raises(Exception):
            Instruction.model_validate({"project": "p", "id": "a" * 64, "kind": "drift", "bounds": ["a"], "fact": {"kind": "drift", "at": AT}, "version": "b" * 64, "text": "t", "template": True, "state": "pending", "at": AT, extra: 1})


def test_the_picture_is_the_goal_the_report_and_the_findings_summary_and_the_goal_text_is_the_agents():
    root, report = golden("planted")
    inputs = load(root)
    from samt.report import render_text  # the picture pastes the screen's lines, without --details

    assert instructions.goal_text(inputs) == agents.goal_text(inputs, principles=True)
    found = Finding(kind="not-as-claimed", role="conformance", phase=1, criterion=1, path="src/app/models.py", line="return True", concern="hollow")
    text = instructions.picture(inputs, render_text(report), report_at=AT, checks_why=None, result=result_with(inputs, found), pair="p judged by q", standing="the pair cleared the bar")
    assert text.startswith("# goal\n") and "# the report of 2026-10-19 10:02Z, as samt . printed it" in text
    assert render_text(report).rstrip("\n") in text
    assert "# samt agents, the newest stored run (2026-10-18 14:03Z; p judged by q; the pair cleared the bar; opinions, nothing above depends on them)" in text
    assert "conformance raised not-as-claimed on 1.1 hollow\n    -- src/app/models.py: |return True" in text
    none = instructions.picture(inputs, None, report_at=AT, checks_why="rate limit", result=None, pair=None, standing=None)
    assert "# the report: the checks could not run (rate limit)" in none and f"# samt agents: {instructions.NO_AGENTS_RUN}" in none


def test_read_paragraph_reads_as_the_drafts_describe_does():
    for lines in (["a", "b", "", "c"], ["", "x"], ["only"], ["  spaced  ", "two"]):
        for reader in (instructions.read_paragraph, draft._paragraph):
            queue = list(lines)

            def ask(prompt: str) -> str:
                if not queue:
                    raise EOFError
                return queue.pop(0)

            assert reader(ask) == instructions.read_paragraph(lambda p, q=list(lines): q.pop(0) if q else (_ for _ in ()).throw(EOFError()))


# --- the store ----------------------------------------------------------------------------------------


def stored_instruction(root: Path, candidate: Candidate, *, state: str = "pending", at: str = AT, stamps: dict[str, str] | None = None) -> Instruction:
    return Instruction(
        project=trust.key(root),
        id=candidate.id,
        kind=candidate.fact.kind,
        phase=candidate.fact.phase,
        criterion=candidate.fact.criterion,
        bounds=candidate.bounds,
        fact=candidate.fact,
        version=candidate.version,
        text=whole(template(candidate), candidate),
        template=True,
        stamps=stamps or {},
        state=state,  # type: ignore[arg-type]
        at=at,
    )


def test_an_instruction_round_trips_sealed_under_the_redirected_config_dir_and_a_hand_edit_reads_as_none(tmp_path: Path):
    root, inputs, _, cands, _ = candidates_of("planted")
    project = tmp_path / "proj"
    project.mkdir()
    one = stored_instruction(project, cands[0])
    path = instructions.write(project, one)
    where = instructions.directory(project)
    assert path.parent == where and where.is_relative_to(trust.config_dir()) and not where.is_relative_to(project)
    assert (path.with_suffix(".seal")).exists()
    entries, notes = instructions.read(project)
    assert [each for _, each in entries] == [one] and notes == []
    assert instructions.pending(project) == entries
    assert instructions.kept_line(project) == f"samt next keeps its instructions in {where}, outside the project; samt history does not read them"
    # Edited by hand: not one samt wrote, and never delivered.
    path.write_bytes(path.read_bytes().replace(b"touch nothing else", b"touch anything"))
    entries, notes = instructions.read(project)
    assert entries == [] and len(notes) == 1 and "not an instruction samt can confirm it wrote" in notes[0]
    assert instructions.pending(project) == []
    # Another project's: skipped.
    other = tmp_path / "other"
    other.mkdir()
    instructions.write(other, stored_instruction(other, cands[0]))
    foreign = instructions.directory(other)
    for file in foreign.iterdir():
        (where / file.name).write_bytes(file.read_bytes())
    entries, notes = instructions.read(project)
    assert entries == [] and any("another project's" in note or "not an instruction samt can confirm" in note for note in notes)


def test_the_store_is_pruned_to_the_windows_keep_and_the_rounds_and_caps_are_the_findings(tmp_path: Path):
    assert instructions.KEEP == history.KEEP == findings.KEEP
    assert instructions.ROUNDS == findings.ROUNDS == 1
    assert instructions.LINE_CHARS == findings.LINE_CHARS
    root, inputs, _, cands, _ = candidates_of("planted")
    project = tmp_path / "proj"
    project.mkdir()
    for second in range(4):
        instructions.write(project, stored_instruction(project, cands[0], at=f"2026-10-19T10:02:0{second}Z"), keep=3)
    entries, _ = instructions.read(project)
    assert [each.at for _, each in entries] == ["2026-10-19T10:02:01Z", "2026-10-19T10:02:02Z", "2026-10-19T10:02:03Z"]


def test_mark_rewrites_sealed_and_state_lines_say_delivered_cancelled_and_pending(tmp_path: Path):
    root, inputs, _, cands, _ = candidates_of("planted")
    project = tmp_path / "proj"
    project.mkdir()
    path = instructions.write(project, stored_instruction(project, cands[0]))
    [(_, pending)] = instructions.pending(project)
    delivered = instructions.mark(project, path, pending, state="delivered", at="2026-10-19T10:41:00Z")
    assert delivered.state == "delivered" and delivered.changed_at == "2026-10-19T10:41:00Z"
    entries, notes = instructions.read(project)
    assert notes == [] and entries[0][1] == delivered and instructions.pending(project) == []
    lines = instructions.state_lines(entries)
    assert lines == ["delivered: a Done line the disk disproves on 2.1, approved 2026-10-19 10:02, was handed to your coding agent at 2026-10-19 10:41"]
    cancelled = instructions.mark(project, path, pending, state="cancelled", at="2026-10-19T10:41:00Z", reason="src/app/report.py changed")
    assert instructions.state_lines([(path, cancelled)]) == [
        "cancelled and returned to you: a Done line the disk disproves on 2.1, approved 2026-10-19 10:02 -- src/app/report.py changed; it is a candidate again from the facts as they are now"
    ]
    assert instructions.state_lines([(path, pending)]) == ["pending: a Done line the disk disproves on 2.1, approved 2026-10-19 10:02, waits for your coding agent's next stop; not proposed again"]
    assert instructions.state_lines([(path, delivered.model_copy(update={"reported": True}))]) == []



def test_the_screen_names_every_kind_in_the_users_words_and_the_writer_keeps_its_own():
    # Step 7 of the plan: `screen_kind` on the screen, `kind_words`
    # in the writer's facts (on the wire, unchanged), both over the closed table.
    from samt import screen

    assert set(instructions.SCREEN_KINDS) == set(instructions.KINDS)
    for kind in instructions.KINDS:
        assert screen.banned(instructions.screen_kind(kind)) == [], kind
    assert instructions.kind_words("contradicted") == "proven error (CONTRADICTED)"
    assert instructions.screen_kind("contradicted") == "a Done line the disk disproves"
    assert screen.banned(instructions.NOTHING_TO_WRITE) == [] and screen.banned(instructions.NO_BOUNDS) == []


# --- the delivery ------------------------------------------------------------------------------------


def test_drifted_sees_a_changed_added_or_gone_bound_file_and_a_reworded_or_dropped_criterion(tmp_path: Path):
    root, inputs, _, cands, _ = candidates_of("guarded")
    step = next(c for c in cands if c.fact.kind == "next-step")
    listing = [*listing_of(root), "notes/cli.py"]  # as if the next step's file were written
    digests = {"notes/cli.py": "a" * 64}
    stamps = instructions.stamps(step.bounds, listing, digests.get)
    assert stamps == {"notes/cli.py": "a" * 64}
    kept = stored_instruction(root, step, stamps=stamps)
    now = "2026-10-19T10:41:00Z"
    assert instructions.drifted(kept, listing, digests.get, inputs, at=now) is None
    assert instructions.drifted(kept, listing, {"notes/cli.py": "b" * 64}.get, inputs, at=now) == "notes/cli.py changed between approval (2026-10-19 10:02Z) and the stop (10:41Z)"
    gone = [path for path in listing if path != "notes/cli.py"]
    assert instructions.drifted(kept, gone, digests.get, inputs, at=now) == "notes/cli.py changed between approval (2026-10-19 10:02Z) and the stop (10:41Z)"
    reworded = inputs.model_copy(update={"phases": [inputs.phases[0], inputs.phases[1].model_copy(update={"criteria": ["something else " + inputs.phases[1].criteria[0]]})]})
    assert instructions.drifted(kept, listing, digests.get, reworded, at=now) == "criterion 2.1 was reworded since approval (2026-10-19 10:02Z)"
    dropped = inputs.model_copy(update={"phases": [inputs.phases[0]]})
    assert instructions.drifted(kept, listing, digests.get, dropped, at=now) == "criterion 2.1 is no longer in the goal"
    # A drift's version is the whole goal's.
    drift = Finding(kind="drift", role="scope", path="notes/cli.py", line="import telemetry", concern="posts")
    _, _, _, cands, _ = candidates_of("guarded", drift)
    d = stored_instruction(root, next(c for c in cands if c.fact.kind == "drift"), stamps=stamps)
    assert instructions.drifted(d, listing, digests.get, inputs, at=now) is None
    assert instructions.drifted(d, listing, digests.get, reworded, at=now) == "the goal or its principles changed since approval (2026-10-19 10:02Z)"


def test_the_delivery_words_say_who_approved_and_sanitize_every_line():
    root, inputs, _, cands, _ = candidates_of("planted")
    kept = stored_instruction(root, cands[0])
    dirty = kept.model_copy(update={"text": "do this\u202e\x1b ```\nand that"})
    assert instructions.delivery_words(dirty) == "An instruction the user approved at a terminal (samt next, 2026-10-19 10:02Z):\ndo this '''\nand that"
    assert instructions.delivery_words(kept).splitlines()[1:] == kept.text.splitlines()


def test_instructions_imports_nothing_that_calls_a_model_or_judges():
    evicted = {
        name: sys.modules.pop(name)
        for name in list(sys.modules)
        if name in ("openai", "samt.instructions", "samt.proposer", "samt.agents", "samt.deep", "samt.verifier") or name.startswith("openai.")
    }
    try:
        import samt.instructions  # noqa: F401

        assert "openai" not in sys.modules and "samt.proposer" not in sys.modules
        assert "samt.agents" not in sys.modules and "samt.deep" not in sys.modules and "samt.verifier" not in sys.modules
    finally:
        for name in [name for name in sys.modules if name in evicted or name.startswith("openai.")]:
            del sys.modules[name]
        sys.modules.update(evicted)
        # The package's attributes too: `import samt.instructions` above set
        # `samt.instructions` to the fresh copy, and `from samt import
        # instructions` reads the attribute before sys.modules. Left as it
        # was, a later test patched that copy while the hook ran the old one
        # (tests/test_hooks.py, the flake of 2026-10-26, found 2026-11-23).
        for name, module in evicted.items():
            parent, _, child = name.rpartition(".")
            if parent in sys.modules:
                setattr(sys.modules[parent], child, module)
    import samt

    assert samt.instructions is sys.modules["samt.instructions"]
    source = (Path(__file__).resolve().parents[1] / "src" / "samt" / "instructions.py").read_text(encoding="utf-8")
    assert not re.search(r"^\s*(from|import) samt\.(proposer|agents|deep|verifier)", source, re.M)
    assert "subprocess" not in source


def test_the_local_line_says_the_utc_time_an_instruction_holds_in_this_machine_s_time(monkeypatch, capsys):
    """Item 10 of the plan (decided 2026-11-04): the
    text keeps UTC, which the coding agent reads; one line beneath it, outside
    its markers, converts the time, the date too where the day differs, and
    says nothing where there is nothing to convert. The copy by hand stays
    the text alone."""
    from datetime import timedelta, timezone

    import samt.cli
    import samt.watch

    text = "Fix the login.\n-- rests on: the report of 2026-11-04 18:55Z has 2.1 as not met"
    monkeypatch.setattr("samt.screen.ZONE", timezone(timedelta(hours=-8)))
    assert instructions.local_line(text) == (
        "18:55Z above is 10:55 here; the text keeps UTC, which your coding agent reads"
    )
    assert instructions.local_line(text.replace("18:55Z", "03:10Z")) == (
        "2026-11-04 03:10Z above is 2026-11-03 19:10 here; the text keeps UTC, which your coding agent reads"
    )
    assert instructions.local_line("Fix the login.") is None
    # Said beneath the text's closing marker, never inside it.
    samt.cli._say_text(text, source="the model's text")
    said = capsys.readouterr().err.splitlines()
    assert said[-2:] == [samt.cli.NEXT_TEXT_END, instructions.local_line(text)]
    # The copy by hand is what is between its markers: the line is beneath them.
    talked = samt.watch.Talked(
        command="samt next",
        lines=(samt.cli.NEXT_COPY_BEGIN, *text.splitlines(), samt.cli.NEXT_COPY_END, instructions.local_line(text)),
    )
    assert samt.watch.copy_block(talked) == text
    # A machine on UTC: nothing to convert, nothing said.
    monkeypatch.setattr("samt.screen.ZONE", timezone.utc)
    assert instructions.local_line(text) is None


def test_to_write_with_a_long_cited_path_passes_no_line_past_80_columns():
    """Item 18 of the plan: a drift's cited path
    sized the source column and pushed `from samt agents` past 80, onto a
    line of its own at the far right. Each source is a line of its own over
    its rows, and the rows have no source column."""
    path = "src/app/reporting/exporters/telemetry_and_metrics/uploader.py"
    drift = Finding(kind="drift", role="scope", path=path, line="import telemetry", concern="posts every command", principle=1, principle_text="stays offline")
    *_, cands, _ = candidates_of("planted", drift)
    lines = instructions.to_write_rows(cands, "from samt agents, 2026-10-18 09:41; its agents cleared the bar")
    assert lines == [
        "  from the report",
        "    1  a Done line the disk disproves            2.1",
        "  from samt agents, 2026-10-18 09:41; its agents cleared the bar",
        "    2  drift from the goal (an agent's finding)",
        f"       {path}",
    ]
    assert max(len(line) for line in lines) <= 80
