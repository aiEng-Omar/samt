"""One real run of samt on its own repo, replayed: prose in backticks is not a symbol.

`fixtures/self_run_20261001.json` is the `phases` of a full run recorded in
this repo's history on 2026-10-01 (commit 5022a36): every criterion's text as
it stood, the claims the model sent, the verdicts the verifier issued. The
report that run printed was wrong. 8.1 and 10.1 are command lines whose prose
backticks keys and commands -- `r`, `!`, `samt .`, `[unexamined]`, `samt
watch` -- and every such span was read as a symbol to be checked on a file, so
neither line could be met, the report stopped at phase 8 of 19 with nothing
unverified, and the thirteen junk "symbols" filled the probe cap ahead of the
one real pair, 18.1's.

These tests put the same claims and verdicts through `report.build` and
`bearing.pairs`. They read the recorded texts, never the live goal file, so
editing FINAL_RESULT.md cannot break them. No model, no command, no disk
beyond the fixture.
"""

import json
from pathlib import Path

import pytest

from samt import bearing
from samt.models import ClaimResult, Inputs, Phase, ProjectState, symbol_anchors
from samt.report import MET, SYMBOL_NOT_CLAIMED, build, tag

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "self_run_20261001.json"

JUNK = {
    (8, 1): ["r", "samt .", "t", "[unexamined]", "d", "s", "!"],
    (10, 1): ["samt .", "r", "samt watch", "samt sync", "pipeline", "samt history"],
}
"""What the run took for symbols: keys, commands, a tag and a bare word."""


@pytest.fixture(scope="module")
def recorded() -> tuple[Inputs, list[ClaimResult]]:
    phases = json.loads(FIXTURE.read_text(encoding="utf-8"))["phases"]
    inputs = Inputs(
        phases=[Phase(title=p["title"], criteria=[c["text"] for c in p["criteria"]]) for p in phases],
        state=ProjectState(current_phase="", done=[], structure_notes="", next_step="", protected_rules=""),
    )
    results = [ClaimResult.model_validate(r) for p in phases for c in p["criteria"] for r in c["results"]]
    return inputs, results


def criterion(inputs: Inputs, phase: int, number: int) -> str:
    return inputs.phases[phase - 1].criteria[number - 1]


def test_the_recording_is_the_run_that_went_wrong(recorded):
    inputs, results = recorded
    assert len(inputs.phases) == 19 and len(results) == 56
    assert all(result.verdict.value == "VERIFIED" for result in results)
    for (phase, number), spans in JUNK.items():
        for span in spans:
            assert f"`{span}`" in criterion(inputs, phase, number)


@pytest.mark.parametrize("where", sorted(JUNK))
def test_a_key_a_command_a_tag_and_a_bare_word_are_not_symbols(recorded, where):
    inputs, _ = recorded
    assert symbol_anchors(criterion(inputs, *where)) == []


def test_the_two_prose_lines_read_met_on_their_verified_command(recorded):
    inputs, results = recorded
    report = build(results, inputs, run_enabled=True, proposed=[(r.claim.phase, r.claim.criterion) for r in results])
    for phase, number in JUNK:
        line = report.phases[phase - 1].criteria[number - 1]
        assert line.met and tag(line) == MET, (phase, number)
    assert report.phases[7].complete and report.phases[9].complete


def test_on_the_models_claims_alone_one_line_is_open_and_its_tag_names_the_symbol(recorded):
    # 18.1 pairs a command with `def neutralize`, and the model's claim carried
    # the command alone. On those claims alone the line is open -- and the tag
    # has to say why: a claim ran the command, so "command not claimed" was
    # false. (The next test is what a run does about it.)
    inputs, results = recorded
    report = build(results, inputs, run_enabled=True, proposed=[(r.claim.phase, r.claim.criterion) for r in results])
    assert report.current_phase == 18 and report.next_criterion == (18, 1)
    paired = report.phases[17].criteria[0]
    assert not paired.met and tag(paired) == SYMBOL_NOT_CLAIMED
    open_lines = [
        (phase.number, line.number) for phase in report.phases for line in phase.criteria if not line.met
    ]
    assert open_lines == [(18, 1)]


def test_code_checks_the_head_the_model_forgot_and_the_goal_is_reached(recorded, tmp_path: Path):
    # Whether a quoted head is checked must not depend on the model: the pair
    # is the goal's, so code builds the check. Every other head the goal
    # quotes the model did claim, and those are not checked twice.
    from samt.cli import _anchoring
    from samt.verifier import verify

    inputs, results = recorded
    (tmp_path / "src" / "samt").mkdir(parents=True)
    (tmp_path / "src" / "samt" / "bearing.py").write_text("def neutralize(source, path, symbol):\n    ...\n", encoding="utf-8")
    anchoring = _anchoring(tmp_path, inputs, [result.claim for result in results], listed=["src/samt/bearing.py"])
    [built] = anchoring.claims
    assert (built.phase, built.criterion) == (18, 1)
    assert built.statement == "src/samt/bearing.py contains def neutralize"
    assert anchoring.notes == ()

    [checked] = verify([built], inputs.state, tmp_path, None)
    assert checked.verdict.value == "VERIFIED"
    everything = [*results, checked]
    report = build(
        everything, inputs, run_enabled=True, proposed=[(r.claim.phase, r.claim.criterion) for r in results]
    )
    paired = report.phases[17].criteria[0]
    assert paired.met and tag(paired) == MET
    # Met on its command and its head: one claim each.
    assert [[evidence.type for evidence in r.claim.evidence] for r in paired.results] == [["test_passes"], ["contains"]]
    assert report.current_phase is None and report.verified == 57
    assert len(bearing.pairs(everything, inputs)) == 1


def test_the_only_probe_queued_is_the_real_pair(recorded):
    inputs, results = recorded
    assert bearing.pairs(results, inputs) == [
        bearing.Pair(18, 1, ("uv", "run", "pytest", "tests/test_bearing.py"), "src/samt/bearing.py", "def neutralize")
    ]


def test_this_repos_own_goal_leaves_nothing_for_a_model():
    # The live goal file, not the recording: every criterion quotes its
    # command or its heads, so a full run of this repo calls no model, costs
    # nothing and reads the same tree the same way every time. A line added
    # with prose nothing anchors would quietly make the run paid again; this
    # names it. Reads the goal file and nothing else: no walk, no model.
    from samt.cli import _anchoring
    from samt.loader import load

    root = Path(__file__).parent.parent
    inputs = load(root)
    for run_tests in (True, False):
        anchoring = _anchoring(root, inputs, [], listed=[], run_tests=run_tests)
        assert anchoring.open == () and anchoring.notes == ()


def test_this_repos_own_goal_gives_an_investigation_nothing_to_do():
    # `samt . --deep` asks the question `full_run` asks (`cli._open`): with
    # nothing open, the investigator is never called, here as anywhere. So
    # the flag typed in this repo spends nothing and sends no file anywhere.
    from samt.cli import _open
    from samt.loader import load

    root = Path(__file__).parent.parent
    inputs = load(root)
    for run_tests in (True, False):
        assert _open(root, inputs, run_tests=run_tests, listed=[]) == ()
