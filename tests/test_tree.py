"""The tree screen places the report's verdicts beside files; these tests check
that it places every one where the evidence points, invents none, and never
lets a file nobody looked at read as approved.

`tree.build` is pure, so most of this runs without a terminal: the planted
sample project with the three hand-built claims from test_cli, and every
golden project with its pinned `--json` report read back as a `Report`. The
one property that matters most is the join: the multiset of (path, verdict)
pairs on screen equals the one derived from the report's results, and a
verdict word appears in no label whose path no result named.
"""

import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

import pytest

from samt.models import (
    Claim,
    ClaimResult,
    EvidenceCheck,
    FileEntry,
    Report,
    Snapshot,
    Verdict,
)
from samt.report import build as build_report
from samt.measure import GOLDENS
from samt.snapshot import take
from samt.tree import (
    PRECEDENCE,
    UNEXAMINED,
    Built,
    Dir,
    File,
    Mark,
    Tally,
    build,
    lines,
    marks_by_path,
    normalise,
)
from test_proposer import PLANTED, sample_project
from test_watch import judged

VERDICT_WORD = re.compile(r"\b(CONTRADICTED|UNVERIFIED|VERIFIED)\b")
"""Whole words: `UNVERIFIED` contains `VERIFIED`, so `in` would lie here."""

REPO = Path(__file__).resolve().parents[1]
GOLDEN = GOLDENS
EXPECTED = REPO / "tests" / "golden" / "expected"
GOLDEN_NAMES = sorted(path.stem for path in EXPECTED.glob("*.json"))


@pytest.fixture
def planted(tmp_path: Path) -> Path:
    root, _, _ = sample_project(tmp_path)
    return root


def golden(name: str) -> tuple[Snapshot, Report]:
    report = Report.model_validate_json(
        (EXPECTED / f"{name}.json").read_text(encoding="utf-8")
    )
    return take(GOLDEN / name), report


def files_of(node: Dir) -> list[File]:
    found = list(node.files)
    for sub in node.dirs:
        found.extend(files_of(sub))
    return found


def file_at(built: Built, path: str) -> File:
    (found,) = [file for file in files_of(built.root) if file.path == path]
    return found


def derived_pairs(report: Report) -> Counter:
    """(path, verdict) straight from the report, one per claim per path it names:
    a file check's path, and a sealed test's subject paths -- the files its
    failure stands on."""
    pairs: Counter = Counter()
    for phase in report.phases:
        for criterion in phase.criteria:
            for result in criterion.results:
                paths = {
                    normalise(check.evidence.path)
                    for check in result.checks
                    if hasattr(check.evidence, "path")
                } | {
                    normalise(subject)
                    for check in result.checks
                    for subject in getattr(check.evidence, "subjects", ())
                }
                for path in paths:
                    pairs[(path, result.verdict)] += 1
    return pairs


def shown_pairs(built: Built) -> Counter:
    pairs: Counter = Counter()
    for node in built.root.walk():
        for mark in node.marks:
            pairs[(node.path, mark.verdict)] += 1
    for file in files_of(built.root):
        for mark in file.marks:
            pairs[(file.path, mark.verdict)] += 1
    return pairs


# --- the planted sample: one lie, one gap, one truth ---------------------------------


def test_the_planted_lie_marks_the_file_it_names_contradicted(planted: Path):
    built = build(take(planted), judged(planted).report)
    file = file_at(built, PLANTED)
    assert not file.on_disk
    (mark,) = file.marks
    assert mark.verdict is Verdict.CONTRADICTED and mark.criterion == (2, 1)
    assert any("does not exist" in detail for detail in mark.failed)
    assert file.label() == "report.py  claims: 1 CONTRADICTED  (not on disk)"


def test_a_file_no_claim_named_is_unexamined_never_blank_never_green(planted: Path):
    built = build(take(planted), judged(planted).report)
    assert file_at(built, "src/app/__init__.py").label() == f"__init__.py  {UNEXAMINED}"
    for file in files_of(built.root):
        assert ("claims:" in file.label()) != (UNEXAMINED in file.label())
        if not file.marks:
            assert not any(verdict.value in file.label() for verdict in Verdict)


def test_a_passing_check_inside_a_failed_claim_is_not_called_fine(planted: Path):
    # The README claim has one check and it failed; the planted claim has two
    # checks, both on the missing file. Make a claim whose evidence spans a
    # file that is there and one that is not: both carry the claim's verdict,
    # and only the missing one carries a detail. The verdict is UNVERIFIED:
    # models.py is a Done line, but the join rests on the failure alone and
    # nobody claimed nope.py -- until 2026-10-01 this claim accused the line
    # about the file that was there.
    claim = Claim(
        statement="both halves",
        evidence=[
            {"type": "file_exists", "path": "src/app/models.py"},
            {"type": "file_exists", "path": "src/app/nope.py"},
        ],
        phase=1,
        criterion=1,
    )
    run = judged(planted, [claim])
    assert run.report.contradicted == 0
    built = build(take(planted), run.report)
    fine = file_at(built, "src/app/models.py")
    missing = file_at(built, "src/app/nope.py")
    assert fine.marks[0].verdict is missing.marks[0].verdict is Verdict.UNVERIFIED
    assert fine.marks[0].failed == () and missing.marks[0].failed != ()
    assert fine.label() == "models.py  claims: 1 UNVERIFIED"
    assert fine.on_disk and not missing.on_disk


def test_the_text_rendering_folds_and_opens_as_asked(planted: Path):
    built = build(take(planted), judged(planted).report)
    assert lines(built, open_files=[PLANTED]) == [
        f"{planted.name}/  files: 1 CONTRADICTED, 1 UNVERIFIED, 1 VERIFIED, 3 unexamined",
        "  src/  files: 1 CONTRADICTED, 1 VERIFIED, 1 unexamined",
        "    app/  files: 1 CONTRADICTED, 1 VERIFIED, 1 unexamined",
        "      report.py  claims: 1 CONTRADICTED  (not on disk)",
        "        CONTRADICTED  2.1  src/app/report.py exists and defines def render",
        # Two checks of one missing file say the same: said once (2026-11-21).
        "          - src/app/report.py does not exist",
        "      models.py  claims: 1 VERIFIED",
        f"      __init__.py  {UNEXAMINED}",
        "  README.md  claims: 1 UNVERIFIED",
        f"  FINAL_RESULT.md  {UNEXAMINED}",
        f"  PROJECT_STATE.md  {UNEXAMINED}",
    ]
    # Folded by hand: a directory not in `expanded` is one line.
    assert lines(built, expanded=[]) == [lines(built)[0], "  src/  files: 1 CONTRADICTED, 1 VERIFIED, 1 unexamined"] + lines(built)[-3:]


# --- every golden project: the join, pinned as a property ---------------------------


@pytest.mark.parametrize("name", GOLDEN_NAMES)
def test_every_verdict_on_screen_is_one_the_report_issued_on_that_path(name: str):
    snapshot, report = golden(name)
    built = build(snapshot, report)
    assert shown_pairs(built) == derived_pairs(report)
    marked = {path for path, _ in derived_pairs(report)}
    for file in files_of(built.root):
        words = {Verdict(word) for word in VERDICT_WORD.findall(file.label())}
        if file.path not in marked:
            assert words == set(), file.label()
        else:
            assert words == {mark.verdict for mark in file.marks}


@pytest.mark.parametrize("name", GOLDEN_NAMES)
def test_a_directory_carries_counts_of_files_and_never_a_bare_verdict(name: str):
    snapshot, report = golden(name)
    built = build(snapshot, report)
    for node in built.root.walk():
        below = files_of(node)
        assert node.tally.total == len(below)
        assert node.tally.unexamined == sum(1 for file in below if not file.marks)
        assert node.label().startswith(f"{node.name}/  files: ")
        assert "unexamined" in node.label()
        for text, kind in node.parts():
            if kind in {verdict.value for verdict in Verdict}:
                count, word = text.split(" ")
                assert count.isdigit() and word == kind
        assert node.expanded_by_default == any(file.marks for file in below)


@pytest.mark.parametrize("name", GOLDEN_NAMES)
def test_labels_are_their_parts_and_the_order_is_worst_first(name: str):
    snapshot, report = golden(name)
    built = build(snapshot, report)
    for node in built.root.walk():
        assert "".join(text for text, _ in node.parts()) == node.label()
        for group in (node.dirs, node.files):
            ranks = [PRECEDENCE.index(n.worst) if n.worst else len(PRECEDENCE) for n in group]
            assert ranks == sorted(ranks)
            for a, b in zip(group, group[1:]):
                if a.worst == b.worst:
                    assert a.name.lower() <= b.name.lower()
        for file in node.files:
            assert "".join(text for text, _ in file.parts()) == file.label()
            for mark in file.marks:
                assert "".join(text for text, _ in mark.parts()) == mark.label()


def test_a_command_claim_is_counted_on_the_legend_and_placed_on_no_file(planted: Path):
    command = Claim(
        statement="the tests pass",
        evidence=[{"type": "test_passes", "argv": ("pytest",)}],
        phase=1,
        criterion=1,
    )
    report = judged(planted, [command]).report  # no runner: inconclusive, UNVERIFIED
    built = build(take(planted), report)
    assert built.command_claims == 1 and marks_by_path(report) == ({}, 1)
    assert "1 command claim placed on no file (a command names no file)" in built.legend
    assert all(not file.marks for file in files_of(built.root))
    assert shown_pairs(built) == derived_pairs(report) == Counter()


def test_a_claim_mixing_a_file_and_a_command_lands_on_the_file_only():
    # The recorded `planted_tests` project: `tests/test_core.py` exists and the
    # command fails, so the claim is CONTRADICTED -- on the file it names, and
    # the argv token naming the same file adds nothing.
    snapshot, report = golden("planted_tests")
    built = build(snapshot, report)
    assert built.command_claims == 0
    assert not any("command claim" in line for line in built.legend)
    file = file_at(built, "tests/test_core.py")
    assert [mark.verdict for mark in file.marks] == [Verdict.CONTRADICTED]
    assert shown_pairs(built) == derived_pairs(report)


# --- before a run, without a disk, with a cap ----------------------------------------


def test_before_a_run_every_file_is_unexamined_and_the_legend_says_so(planted: Path):
    built = build(take(planted), None)
    assert all(not file.marks for file in files_of(built.root))
    assert built.root.tally == Tally(unexamined=5)
    assert any("not checked yet" in line and UNEXAMINED in line for line in built.legend)
    assert not any(node.expanded_by_default for node in built.root.walk() if node.path)


def test_without_a_snapshot_the_tree_is_the_reports_paths_and_says_the_disk_is_unread(planted: Path):
    built = build(None, judged(planted).report)
    assert built.root.name == "." and not any(file.on_disk for file in files_of(built.root))
    assert {file.path for file in files_of(built.root)} == {"src/app/models.py", PLANTED, "README.md"}
    assert any("has not been read" in line for line in built.legend)
    empty = build(None, None)
    assert files_of(empty.root) == [] and empty.root.tally == Tally()


def test_a_capped_walk_is_said_on_the_legend():
    snapshot = Snapshot(
        root="big",
        files=[FileEntry(path="a.py"), FileEntry(path="b.py")],
        truncated=True,
        notes=["listing stopped at 2 files"],
    )
    built = build(snapshot, None)
    assert "the walk left things out: listing stopped at 2 files" in built.legend
    # A per-file outline note is about symbols, not the file list: nothing to say.
    outlined_short = Snapshot(root="s", files=[FileEntry(path="a.py", note="not outlined: budget spent")], truncated=True)
    assert not any("left things out" in line for line in build(outlined_short, None).legend)


def test_a_directory_named_as_evidence_carries_its_own_claims(planted: Path):
    claim = Claim(
        statement="the package directory exists",
        evidence=[{"type": "file_exists", "path": "src/app"}],
        phase=1,
        criterion=1,
    )
    report = judged(planted, [claim]).report
    built = build(take(planted), report)
    (app_dir,) = [node for node in built.root.walk() if node.path == "src/app"]
    assert app_dir.marks[0].verdict is Verdict.VERIFIED
    assert app_dir.label() == "app/  files: 2 unexamined  claims: 1 VERIFIED"
    assert shown_pairs(built) == derived_pairs(report)


def test_normalise_gives_the_snapshots_shape():
    assert normalise("src\\app\\x.py") == "src/app/x.py"
    assert normalise("./src/x.py") == "src/x.py"
    assert normalise("src/x.py") == "src/x.py"


def test_a_backslashed_evidence_path_still_lands_on_the_snapshots_file(planted: Path):
    claim = Claim(
        statement="models, spelled the Windows way",
        evidence=[{"type": "contains", "path": "src\\app\\models.py", "text": "class Claim"}],
        phase=1,
        criterion=1,
    )
    built = build(take(planted), judged(planted, [claim]).report)
    file = file_at(built, "src/app/models.py")
    assert file.on_disk and [mark.verdict for mark in file.marks] == [Verdict.VERIFIED]


# --- the boundary ------------------------------------------------------------------


def test_tree_imports_neither_the_verifier_the_proposer_the_report_nor_a_widget_library():
    script = (
        "import sys, samt.tree; "
        "loaded = {name for name in sys.modules if name.startswith(('samt.', 'textual', 'watchdog', 'openai'))}; "
        "bad = loaded & {'samt.verifier', 'samt.proposer', 'samt.report', 'samt.snapshot', "
        "'samt.cli', 'samt.watch', 'samt.history'} | {n for n in loaded if not n.startswith('samt.')}; "
        "assert not bad, sorted(bad)"
    )
    subprocess.run([sys.executable, "-c", script], check=True)


def test_the_report_module_builds_what_the_tree_reads(planted: Path):
    # `Report` is the tree's only source of verdicts: a report built by report.py
    # from the verifier's results, or read back from `--json`, gives the same tree.
    run = judged(planted)
    again = build_report(
        [result for phase in run.report.phases for c in phase.criteria for result in c.results],
        run.inputs,
    )
    assert build(take(planted), again) == build(take(planted), run.report)
    reread = Report.model_validate_json(run.report.model_dump_json())
    assert build(take(planted), reread) == build(take(planted), run.report)
