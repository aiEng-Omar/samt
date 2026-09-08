"""The distance view counts the report's tags and draws them; these tests check
that every count is a count of the report's own words, that the bar can never
lose a segment that exists, that a terminal too narrow for the bar keeps the
numbers, and that before a run nothing on the view reads as checked.

`views.distance` is pure, so this runs without a terminal: the planted sample
project judged from hand-written claims (test_watch's `judged`, no proposer
anywhere) and every golden project's pinned `--json` report.
"""

import re
from collections import Counter
import subprocess
import sys
from itertools import product
from pathlib import Path

import pytest

from samt.loader import load
from samt.models import (
    ContainsEvidence,
    FileExistsEvidence,
    Inputs,
    Phase,
    ProjectState,
    Report,
    TestPassesEvidence,
    Verdict,
)
from samt.tree import UNEXAMINED, Mark
from samt.verifier import joins
from samt.report import MET, NOT_MET, phase_label, phase_lines, phase_title, tag
from samt.views import (
    CELL,
    MAX_CELLS,
    MIN_CELLS,
    NO_PROJECT,
    NAMES_NO_FILE,
    NO_RUN,
    UNEXAMINED_TAGS,
    Contradiction,
    Counts,
    DoneLine,
    bar,
    contradictions,
    done_lines,
    evidence_parts,
    gaps_of,
    highlight,
    rows_text,
    state,
    cells_for,
    distance,
    segments,
    text,
)
from test_proposer import sample_project
from test_watch import judged

VERDICT_WORD = re.compile(r"\b(CONTRADICTED|UNVERIFIED|VERIFIED)\b")

REPO = Path(__file__).resolve().parents[1]
GOLDEN = REPO / "tests" / "golden"
GOLDEN_NAMES = sorted(path.stem for path in (GOLDEN / "expected").glob("*.json"))


@pytest.fixture
def planted(tmp_path: Path) -> Path:
    root, _, _ = sample_project(tmp_path)
    return root


def golden(name: str) -> Report:
    return Report.model_validate_json(
        (GOLDEN / "expected" / f"{name}.json").read_text(encoding="utf-8")
    )


# --- the counts are the report's tags ------------------------------------------------


@pytest.mark.parametrize("name", GOLDEN_NAMES)
def test_every_count_is_a_count_of_the_reports_tags(name: str):
    report = golden(name)
    for phase in report.phases:
        counts = Counts.of(phase)
        tags = [tag(criterion) for criterion in phase.criteria]
        assert counts.total == len(phase.criteria)
        assert counts.met == sum(1 for c in phase.criteria if c.met) == tags.count(MET)
        assert counts.not_met == tags.count(NOT_MET)
        assert counts.unexamined == sum(1 for t in tags if t in UNEXAMINED_TAGS)
        assert sum(count for _, count in counts.tags) == counts.unexamined
        assert all(word in UNEXAMINED_TAGS for word, _ in counts.tags)
        # Three buckets cover every tag the report can give: nothing falls between.
        assert all(t == MET or t == NOT_MET or t in UNEXAMINED_TAGS for t in tags)


@pytest.mark.parametrize("name", GOLDEN_NAMES)
def test_the_label_and_the_counts_on_screen_are_the_reports(name: str):
    report = golden(name)
    lines = text(distance(report, None, 80))
    for phase in report.phases:
        current = phase.number == report.current_phase
        heading = f"Phase {phase.number} -- {phase_title(phase)}  [{phase_label(phase, current)}]"
        assert heading in lines
        # The same label the report screen prints at the end of its heading.
        assert phase_lines(phase, current)[0].endswith(f"[{phase_label(phase, current)}]")
        counts = Counts.of(phase)
        assert (
            f"  met {counts.met}  not met {counts.not_met}  unexamined {counts.unexamined}"
            in lines
        )
    assert not any(VERDICT_WORD.search(line) for line in lines)


def test_the_planted_lie_is_one_not_met_in_the_current_phase(planted: Path):
    run = judged(planted)
    lines = text(distance(run.report, run.inputs, 80))
    assert "Phase 1 -- Data model  [complete]" in lines
    assert "Phase 2 -- Report  [current]" in lines
    # The sample's phase 2: the lie (CONTRADICTED) and the gap (UNVERIFIED).
    assert lines[lines.index("Phase 2 -- Report  [current]") + 1] == "  met 0  not met 2  unexamined 0"
    (drawn,) = [line for line in lines if line.startswith("  [")]
    assert drawn == "  [" + CELL["not_met"] * 40 + "]"
    # The golden planted project: one met beside the lie, two equal segments.
    lines = text(distance(golden("planted"), None, 80))
    assert "  met 1  not met 1  unexamined 0" in lines
    (drawn,) = [line for line in lines if line.startswith("  [")]
    assert drawn == "  [" + CELL["met"] * 20 + CELL["not_met"] * 20 + "]"


def test_the_unexamined_are_listed_by_the_reports_tag():
    report = golden("unverifiable")
    lines = text(distance(report, None, 80))
    assert "  unexamined: 1 [not run: pass --run-tests]" in lines
    (drawn,) = [line for line in lines if line.startswith("  [")]
    assert drawn == "  [" + CELL["met"] * 20 + CELL["unexamined"] * 20 + "]"


# --- the bar ---------------------------------------------------------------------------


def test_every_nonzero_segment_gets_a_cell_and_the_cells_sum_to_the_width():
    for met, not_met, unexamined in product(range(0, 7), repeat=3):
        counts = Counts(met=met, not_met=not_met, unexamined=unexamined)
        for cells in range(MIN_CELLS, MAX_CELLS + 1):
            drawn = segments(counts, cells)
            if counts.total == 0:
                assert drawn == (0, 0, 0)
                continue
            assert sum(drawn) == cells, (counts, cells, drawn)
            for value, width in zip((met, not_met, unexamined), drawn):
                assert (width >= 1) == (value >= 1), (counts, cells, drawn)
            # Proportion holds to within the one cell the floor may cost.
            for value, width in zip((met, not_met, unexamined), drawn):
                assert abs(width - value * cells / counts.total) <= 2, (counts, cells, drawn)


def test_the_bar_is_one_run_per_segment_in_its_kind():
    line = bar(Counts(met=3, not_met=1, unexamined=0), 12)
    assert line == (("[", "sep"), ("#########", "met"), ("xxx", "not_met"), ("]", "sep"))
    assert "".join(run for run, _ in line) == "[#########xxx]"


def test_the_bar_shrinks_with_the_window_and_the_counts_never_leave():
    report = golden("planted")
    assert cells_for(200) == MAX_CELLS
    assert cells_for(MAX_CELLS + 4) == MAX_CELLS
    assert cells_for(30) == 26
    assert cells_for(MIN_CELLS + 4) == MIN_CELLS
    assert cells_for(MIN_CELLS + 3) == 0
    wide = text(distance(report, None, 200))
    assert any(line == "  [" + "#" * 20 + "x" * 20 + "]" for line in wide)
    narrow = text(distance(report, None, 30))
    (drawn,) = [line for line in narrow if line.startswith("  [")]
    assert len(drawn) == 2 + 26 + 2
    tiny = text(distance(report, None, 12))
    assert not any(line.startswith("  [") for line in tiny)
    assert "  met 1  not met 1  unexamined 0" in tiny
    assert any("too narrow for the bar" in line for line in tiny)


def test_no_bar_and_every_phase_complete_when_the_goal_is_reached():
    report = golden("complete")
    assert report.current_phase is None
    lines = text(distance(report, None, 80))
    assert not any(line.startswith("  [") for line in lines)
    assert not any("bar" in line for line in lines)
    assert [line for line in lines if line.startswith("Phase ")] == [
        "Phase 1 -- Core  [complete]",
        "Phase 2 -- Package  [complete]",
    ]


# --- before a run ----------------------------------------------------------------------


def test_before_a_run_the_goal_is_shown_with_no_count_and_no_label(planted: Path):
    lines = text(distance(None, load(planted), 80))
    assert lines[0] == NO_RUN
    assert "Phase 1 -- Data model" in lines and "Phase 2 -- Report" in lines
    assert "  1 criterion -- not checked yet" in lines
    assert "  2 criteria -- not checked yet" in lines
    assert not any("[" in line or "met" in line for line in lines)
    assert text(distance(None, None, 80)) == [NO_PROJECT]


def test_the_counts_parts_dim_a_zero_and_the_text_is_the_parts_joined():
    counts = Counts(met=2, not_met=0, unexamined=1)
    kinds = [kind for _, kind in counts.parts()]
    assert kinds == ["met", "sep", "note", "sep", "unexamined"]
    assert text([counts.parts()]) == ["met 2  not met 0  unexamined 1"]


# --- the boundary --------------------------------------------------------------------


def test_views_imports_neither_the_proposer_the_cli_nor_a_widget_library():
    script = (
        "import sys, samt.views; "
        "loaded = {name for name in sys.modules if name.startswith(('samt.', 'textual', 'watchdog', 'openai'))}; "
        "bad = loaded & {'samt.proposer', 'samt.snapshot', 'samt.cli', "
        "'samt.watch', 'samt.history', 'samt.chat', 'samt.server'} "
        "| {n for n in loaded if not n.startswith('samt.')}; "
        "assert not bad, sorted(bad)"
    )
    subprocess.run([sys.executable, "-c", script], check=True)


# --- the state view: Done lines beside the claims the verifier's join ties to them ----


def make_inputs(done: list[str], phases=None) -> Inputs:
    return Inputs(
        phases=phases or [Phase(title="Data model", criteria=["src/app/models.py exists"])],
        state=ProjectState(
            current_phase="Phase 2",
            done=done,
            structure_notes="",
            next_step="",
            protected_rules="",
        ),
    )


def golden_inputs(name: str) -> Inputs:
    return load(GOLDEN / name)


def derived_line_pairs(report: Report, done: list[str]) -> Counter:
    """(line index, verdict) straight from the report and the verifier's join:
    a CONTRADICTED on the line the report named, any other verdict on every
    line `joins` ties the claim to."""
    pairs: Counter = Counter()
    for phase in report.phases:
        for criterion in phase.criteria:
            for result in criterion.results:
                if result.verdict is Verdict.CONTRADICTED:
                    pairs[(done.index(result.contradicted_item), result.verdict)] += 1
                    continue
                for index, item in enumerate(done):
                    if joins(item, result.claim):
                        pairs[(index, result.verdict)] += 1
    return pairs


def shown_line_pairs(lines) -> Counter:
    pairs: Counter = Counter()
    for line in lines:
        for mark in line.marks:
            pairs[(line.index, mark.verdict)] += 1
    return pairs


@pytest.mark.parametrize("name", GOLDEN_NAMES)
def test_every_verdict_beside_a_done_line_is_one_the_join_ties_to_it(name: str):
    report, inputs = golden(name), golden_inputs(name)
    done = inputs.state.done
    lines = done_lines(done, report)
    assert [line.text for line in lines] == done
    assert shown_line_pairs(lines) == derived_line_pairs(report, done)
    for line in lines:
        # A tag and a verdict never share a line; the tag is why there is no verdict.
        if line.tag is not None:
            assert not line.marks
            assert not any(VERDICT_WORD.search(t) for t in text(line.right()))
        else:
            assert line.marks
    # The join agreement that makes the view honest: for every contradiction,
    # the first line `joins` ties the claim to is the line the report accused.
    for result in report.contradictions:
        first = next(item for item in done if joins(item, result.claim))
        assert first == result.contradicted_item


def test_the_join_agreement_holds_on_the_sample_too(planted: Path):
    run = judged(planted)
    done = run.inputs.state.done
    for result in run.report.contradictions:
        assert next(item for item in done if joins(item, result.claim)) == result.contradicted_item
    assert shown_line_pairs(done_lines(done, run.report)) == derived_line_pairs(run.report, done)


def test_the_planted_lie_sits_beside_the_line_it_contradicts(planted: Path):
    run = judged(planted)
    header, rows = state(run.report, run.inputs, run.inputs)
    lines = rows_text(header, rows)
    (accused,) = [result.contradicted_item for result in run.report.contradictions]
    lie = lines.index(f"> {accused}")
    assert lines[lie + 1] == "names: src/app/report.py"
    assert lines[lie + 2] == "    claims: 1 CONTRADICTED"
    assert lines[lie + 3].startswith("    CONTRADICTED  2.1  ")
    assert lines[lie + 4] == "      - src/app/report.py does not exist"
    assert lines[lie + 5] == "      - src/app/report.py could not be read as text"
    assert not any("confirmed" in line.lower() for line in lines)


def test_a_line_naming_no_file_is_tagged_and_never_carries_a_verdict(planted: Path):
    run = judged(planted)
    inputs = make_inputs(["297 tests pass", "wrote the docs", *run.inputs.state.done])
    lines = done_lines(inputs.state.done, run.report)
    assert lines[0].names == () and lines[0].tag == NAMES_NO_FILE and not lines[0].marks
    assert lines[1].tag == NAMES_NO_FILE
    assert text(lines[0].right())[0] == NAMES_NO_FILE
    assert "can never contradict" in text(lines[0].right())[1]
    # The lie still lands on its own line, now the last.
    assert lines[3].marks and lines[3].marks[0].verdict is Verdict.CONTRADICTED


def test_a_line_no_claim_named_is_unexamined_never_blank(planted: Path):
    run = judged(planted)
    inputs = make_inputs(["docs/guide.md -- written", *run.inputs.state.done])
    (unexamined, *_) = done_lines(inputs.state.done, run.report)
    assert unexamined.names == ("docs/guide.md",)
    assert unexamined.tag == UNEXAMINED and not unexamined.marks
    right = text(unexamined.right())
    assert right[0] == UNEXAMINED and "not approval" in right[1]


def test_a_contradicted_claim_lands_only_on_the_line_the_report_accused(planted: Path):
    run = judged(planted)
    # Two lines name the lie's file; the verifier accused the first. The
    # second must not carry the accusation the report did not make.
    done = [*run.inputs.state.done, "src/app/report.py -- also mentioned here"]
    lines = done_lines(done, run.report)
    assert [m.verdict for m in lines[1].marks] == [Verdict.CONTRADICTED]
    assert lines[2].names == ("src/app/report.py",) and not lines[2].marks
    assert lines[2].tag == UNEXAMINED


def test_marks_beside_a_line_are_worst_first():
    line = DoneLine(
        index=0,
        text="x.py",
        names=("x.py",),
        marks=(
            Mark(Verdict.VERIFIED, (1, 1), "a"),
            Mark(Verdict.CONTRADICTED, (1, 2), "b", ("gone",)),
        ),
    )
    lines = done_lines(["x.py"], None)
    assert lines[0].marks == ()
    assert text(line.right())[0] == "claims: 1 CONTRADICTED, 1 VERIFIED"


def test_the_state_views_empty_states(planted: Path):
    header, rows = state(None, None, None)
    assert text(header) == [NO_PROJECT] and rows == []
    header, rows = state(None, None, make_inputs([]))
    lines = text(header)
    assert lines[0] == NO_RUN and rows == []
    assert lines[-1].startswith("Done is empty")
    header, rows = state(None, None, load(planted))
    assert text(header)[0] == NO_RUN
    assert all(text(right)[0] == UNEXAMINED for _, right in rows)
    assert not any(VERDICT_WORD.search(line) for line in rows_text(header, rows))


def test_the_state_view_says_when_the_done_section_changed_beneath_the_verdicts(planted: Path):
    run = judged(planted)
    now = make_inputs([*run.inputs.state.done, "one more line"])
    header, rows = state(run.report, run.inputs, now)
    assert any("changed since these verdicts (3 lines on disk now)" in line for line in text(header))
    assert len(rows) == 2  # the judged list, not the new one
    header, _ = state(run.report, run.inputs, run.inputs)
    assert not any("changed since" in line for line in text(header))


# --- the contradiction view: the line, the disk, the gap --------------------------------


def test_the_planted_contradiction_shows_the_gap_on_both_sides(planted: Path):
    run = judged(planted)
    header, rows = contradictions(run.report, run.inputs)
    assert text(header)[0].startswith("1 contradiction:")
    ((left, right),) = rows
    (accused,) = [result.contradicted_item for result in run.report.contradictions]
    assert text(left) == [
        "[2.1] PROJECT_STATE.md says done:",
        f"> {accused}",
        "names: src/app/report.py",
    ]
    assert ("src/app/report.py", "gap") in left[1]
    assert ("src/app/report.py", "gap") in left[2]
    assert text(right) == [
        "disk says:",
        "file src/app/report.py",
        "  - src/app/report.py does not exist",
        "src/app/report.py contains 'def render'",
        "  - src/app/report.py could not be read as text",
        "claim: src/app/report.py exists and defines def render",
    ]
    assert ("src/app/report.py", "gap") in right[1]
    assert ("src/app/report.py", "gap") in right[3]


@pytest.mark.parametrize("name", GOLDEN_NAMES)
def test_every_contradiction_row_is_the_reports_and_its_gap_is_the_joins(name: str):
    report, inputs = golden(name), golden_inputs(name)
    header, rows = contradictions(report, inputs)
    assert len(rows) == len(report.contradictions)
    for result, (left, right) in zip(report.contradictions, rows):
        assert text(left)[1] == f"> {result.contradicted_item}"
        gaps = gaps_of(result.contradicted_item, result)
        assert gaps and all(joins(gap, result.claim) for gap in gaps)
        failed = [check.detail for check in result.checks if not check.ok]
        assert [line[4:] for line in text(right) if line.startswith("  - ")] == failed
    if not report.contradictions:
        lines = text(header)
        assert lines[0].startswith("no contradiction in this report")
        assert lines[1].startswith(f"of {len(inputs.state.done)} Done lines, ")


def test_the_contradiction_views_empty_states():
    header, rows = contradictions(None, None)
    assert text(header) == [NO_RUN] and rows == []
    report = golden("complete")
    header, rows = contradictions(report, make_inputs(["a.py -- done", "the tests pass"]))
    assert rows == []
    assert text(header)[1] == "of 2 Done lines, 1 name a file and could have been; 1 name no file and never can be"


def test_highlight_marks_every_occurrence_and_leaves_an_absent_token_plain():
    assert highlight("a.py then a.py again", ("a.py",)) == (
        ("a.py", "gap"),
        (" then ", "done"),
        ("a.py", "gap"),
        (" again", "done"),
    )
    assert highlight("src\\app\\x.py -- done", ("src/app/x.py",)) == (("src\\app\\x.py -- done", "done"),)
    assert highlight("", ()) == (("", "done"),)


def test_evidence_in_words_marks_the_path_the_join_matched():
    gaps = ("tests/test_core.py",)
    assert evidence_parts(FileExistsEvidence(type="file_exists", path="tests/test_core.py"), gaps) == (
        ("file ", "note"),
        ("tests/test_core.py", "gap"),
    )
    assert evidence_parts(ContainsEvidence(type="contains", path="src/x.py", text="def f"), gaps) == (
        ("src/x.py", "statement"),
        (" contains ", "note"),
        ("'def f'", "statement"),
    )
    command = TestPassesEvidence(type="test_passes", argv=("pytest", "-q", "tests/test_core.py"))
    assert evidence_parts(command, gaps) == (
        ("command ", "note"),
        ("pytest", "statement"),
        (" ", "sep"),
        ("-q", "statement"),
        (" ", "sep"),
        ("tests/test_core.py", "gap"),
    )


def test_rows_text_stacks_left_above_right():
    header = [(("h", "note"),)]
    rows = [(((("l1", "done"),), (("l2", "note"),)), ((("r1", "note"),),))]
    assert rows_text(header, rows) == ["h", "", "l1", "l2", "    r1"]
