"""Case on the file system Samt was pointed at.

The rule: Samt spells a path the way the file system does. Where the file
system folds case -- Windows, macOS as shipped, a Windows drive mounted under
WSL -- `Shop/Models.py` and `shop/models.py` are one file, and Samt's two
string comparisons say so too: the CONTRADICTED join accuses a Done line
spelled in another case than the failing check's path, and the investigator's
lookup finds the listed file under a model's spelling and serves it under the
listed one. Where the file system does not fold -- Linux -- they are two
names: a Done line about one says nothing about the other, and a lookup finds
only the spelling the walk listed. Decided once per run by `loader.casefolds`
from the disk under the root, never from the OS's name, so every test here is
keyed on that answer and the one file passes on every runner of the matrix,
saying what each file system does.

What the verifier's own file checks say was never Samt's to decide: a
`file_exists` on `Shop/Models.py` is VERIFIED where the disk folds and
UNVERIFIED where it does not, and a Done line spelled `Shop/Models.py` over a
check that failed on that spelling is CONTRADICTED on both -- on Linux the
file as named is not there. Pinned below as the file system's answer.

Before 2026-10-12 the join and the lookup compared exact strings on every OS,
so on Windows and macOS a case-different Done line was a missed accusation
and a case-different model path a refused read; never a false CONTRADICTED.
"""

import os
import sys
from pathlib import Path, PurePosixPath

import pytest
from typer.testing import CliRunner

from samt import reads
from samt.cli import app
from samt.models import Claim, ClaimResult, EvidenceCheck, ProjectState, Verdict
from samt.snapshot import take
from samt.models import same_tail
from samt.loader import casefolds
from samt.verifier import CommandRunner, discount, joins, names, settle, verify, verify_claim
from samt.views import contradictions, done_lines, evidence_parts, gaps_of
from samt.report import build

from test_verifier import UNITTEST, PASSING, write_tests


def write(root: Path, path: str, text: str = "") -> Path:
    location = root / path
    location.parent.mkdir(parents=True, exist_ok=True)
    location.write_bytes(text.encode("utf-8"))
    return location


def state(done: list[str]) -> ProjectState:
    return ProjectState(current_phase="Phase 1", done=done, structure_notes="", next_step="", protected_rules="")


def claim(kind: str, path: str, text: str | None = None) -> Claim:
    evidence = {"type": kind, "path": path} if text is None else {"type": kind, "path": path, "text": text}
    return Claim(statement=f"{path} {kind}", evidence=[evidence], phase=1, criterion=1)


@pytest.fixture
def project(tmp_path: Path) -> Path:
    """One file, `shop/models.py`, spelled in lower case on the disk."""
    root = tmp_path / "project"
    write(root, "shop/models.py", "def total(amount):\n    return amount\n")
    write(root, "README.md", "# shop\n")
    return root


@pytest.fixture
def folds(project: Path) -> bool:
    """Whether the disk under `tmp_path` folds case: the one fact every
    expectation here is keyed on, read from the disk and not from the OS."""
    return casefolds(project)


# --- loader.casefolds: the disk's answer -------------------------------------


def test_casefolds_is_what_the_disk_does_with_a_case_swapped_name(tmp_path: Path):
    written = write(tmp_path, "a.py", "x = 1\n")
    twin = tmp_path / "A.PY"
    try:
        same = os.path.samefile(written, twin)
    except OSError:
        same = False
    assert casefolds(tmp_path) is same
    if sys.platform == "win32":
        assert casefolds(tmp_path)  # NTFS folds; the join and the lookup must too


def test_casefolds_asks_the_root_itself_before_anything_under_it(tmp_path: Path):
    root = tmp_path / "Proj"
    root.mkdir()
    assert casefolds(root) is casefolds(tmp_path)


def test_casefolds_looks_past_a_root_name_with_no_letter_to_its_entries(tmp_path: Path):
    root = tmp_path / "2026"
    write(root, "shop/models.py", "")
    assert casefolds(root) is casefolds(tmp_path)


def test_casefolds_with_no_letter_anywhere_is_the_os_rule(tmp_path: Path):
    root = tmp_path / "1"
    (root / "2").mkdir(parents=True)
    assert casefolds(root) is (os.path.normcase("A") != "A")


def test_casefolds_never_raises(tmp_path: Path):
    assert casefolds(tmp_path / "missing") is False
    assert casefolds(write(tmp_path, "file.txt")) is False


# --- same_tail: the one comparison, with and without the fold --------------------


def test_same_tail_folds_only_when_told():
    short, long = PurePosixPath("Models.py"), PurePosixPath("shop/models.py")
    assert not same_tail(short, long)
    assert same_tail(short, long, casefold=True)
    assert same_tail(long, short, casefold=True)
    # Component-wise either way: a folded suffix match is still not a join.
    assert not same_tail(PurePosixPath("test_models.py"), long, casefold=True)
    assert not same_tail(PurePosixPath(""), long, casefold=True)


# --- the CONTRADICTED join ---------------------------------------------------------

SCENARIOS = [
    # (what, Done lines, claim, verdict where the disk folds, verdict where it does not)
    pytest.param(
        ["`Shop/Models.py` -- the shop model"],
        claim("contains", "shop/models.py", "def nope"),
        Verdict.CONTRADICTED,
        Verdict.UNVERIFIED,
        id="done-line-in-another-case-than-the-listed-path",
    ),
    pytest.param(
        ["`shop/models.py` -- the shop model"],
        claim("contains", "Shop/Models.py", "def nope"),
        Verdict.CONTRADICTED,
        Verdict.UNVERIFIED,
        id="evidence-in-another-case-than-the-done-line",
    ),
    pytest.param(
        ["`Shop/Models.py` -- the shop model"],
        claim("file_exists", "Shop/Models.py"),
        Verdict.VERIFIED,
        Verdict.CONTRADICTED,
        id="file-exists-under-the-other-case-is-the-disks-answer",
    ),
    pytest.param(
        [],
        claim("file_exists", "Shop/Models.py"),
        Verdict.VERIFIED,
        Verdict.UNVERIFIED,
        id="no-done-line-nothing-to-accuse",
    ),
    pytest.param(
        ["`Shop/Models.py` -- the shop model"],
        claim("contains", "Shop/Models.py", "def nope"),
        Verdict.CONTRADICTED,
        Verdict.CONTRADICTED,
        id="same-spelling-on-both-sides-is-accused-everywhere",
    ),
    pytest.param(
        ["`shop/models.py` -- the shop model"],
        claim("contains", "SHOP/MODELS.PY", "def total"),
        Verdict.VERIFIED,
        Verdict.UNVERIFIED,
        id="a-passing-check-accuses-nothing-in-any-case",
    ),
]


@pytest.mark.parametrize(("done", "asked", "folded", "exact"), SCENARIOS)
def test_the_join_follows_the_disk(project: Path, folds: bool, done, asked, folded, exact):
    expected = folded if folds else exact
    [result] = verify([asked], state(done), project)
    assert result.verdict is expected, result.checks
    assert verify_claim(asked, state(done), project).verdict is expected
    if expected is Verdict.CONTRADICTED:
        assert result.contradicted_item == done[0]
    else:
        assert result.contradicted_item is None


def test_on_a_disk_that_tells_case_apart_two_spellings_are_two_files(project: Path, folds: bool):
    if folds:
        pytest.skip("this disk folds case: `Shop/Models.py` and `shop/models.py` cannot both exist")
    write(project, "Shop/Models.py", "# nothing here\n")
    done = state(["`Shop/Models.py` -- the shop model"])
    # The failing check is on the other file: the line says nothing about it.
    result = verify_claim(claim("contains", "shop/models.py", "def nope"), done, project)
    assert result.verdict is Verdict.UNVERIFIED and result.contradicted_item is None
    # The line's own file, failing: accused.
    result = verify_claim(claim("contains", "Shop/Models.py", "def total"), done, project)
    assert result.verdict is Verdict.CONTRADICTED
    # And a read of each spelling is a read of its own file.
    shelf = reads.shelf(project, take(project))
    assert "def total" in reads.read_file(shelf, "shop/models.py").text
    assert "nothing here" in reads.read_file(shelf, "Shop/Models.py").text


def test_joins_and_names_take_the_fold_the_verifier_used(project: Path):
    asked = claim("contains", "shop/models.py", "def nope")
    result = verify_claim(asked, state([]), project, casefold=False)
    assert result.verdict is Verdict.UNVERIFIED
    item = "`Shop/Models.py` -- the shop model"
    assert not joins(item, result) and joins(item, result, casefold=True)
    assert not names(item, asked) and names(item, asked, casefold=True)


def test_the_re_issued_verdicts_fold_on_the_root_they_are_given(project: Path, folds: bool):
    done = state(["`Shop/Models.py` -- the shop model"])
    asked = claim("contains", "shop/models.py", "def nope")
    results = verify([asked], done, project)
    expected = Verdict.CONTRADICTED if folds else Verdict.UNVERIFIED
    assert results[0].verdict is expected
    # Nothing moved: `settle` re-issues the same verdict from the same root.
    assert settle(results, [], done, project)[0].verdict is expected
    # The file moved: inconclusive, UNVERIFIED on every disk.
    assert settle(results, ["shop/models.py"], done, project)[0].verdict is Verdict.UNVERIFIED
    # No probe found anything: `discount` re-issues the same verdict.
    assert discount(results, [], done, project)[0].verdict is expected


def test_a_hollow_probe_leaves_a_folded_accusation_standing(tmp_path: Path):
    from test_verifier import probed

    if not casefolds(tmp_path):
        pytest.skip("this disk tells case apart: the Done line names another file")
    write_tests(tmp_path, PASSING)
    (tmp_path / "core.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
    asked = Claim(
        statement="the tests pass and core.py defines sub",
        evidence=[
            {"type": "test_passes", "argv": list(UNITTEST)},
            {"type": "contains", "path": "core.py", "text": "def sub"},
        ],
        phase=1,
        criterion=1,
    )
    done = state(["`Core.py` -- add and sub"])
    [result] = verify([asked], done, tmp_path, CommandRunner(tmp_path, timeout=60))
    assert result.verdict is Verdict.CONTRADICTED
    [again] = discount([result], [probed("hollow")], done, tmp_path)
    assert again.verdict is Verdict.CONTRADICTED and again.checks[0].inconclusive


# --- the investigator's lookup ----------------------------------------------------


@pytest.mark.parametrize("spelled", ["Shop/Models.py", "SHOP/MODELS.PY", "shop/Models.py"])
def test_a_read_in_another_case_finds_the_listed_file_where_the_disk_folds(project: Path, folds: bool, spelled: str):
    shelf = reads.shelf(project, take(project))
    assert shelf.casefold is folds
    result = reads.read_file(shelf, spelled)
    if folds:
        assert result.refused is None
        assert result.target == "shop/models.py"  # the listed spelling, for the ledger and the quotes
        assert "def total(amount):" in result.text
        assert set(result.shown) == {"shop/models.py"}
    else:
        assert result.refused == reads.UNLISTED and result.shown == {}


def test_a_listing_and_a_search_in_another_case_follow_the_same_rule(project: Path, folds: bool):
    shelf = reads.shelf(project, take(project))
    listed = reads.list_dir(shelf, "SHOP")
    found = reads.search(shelf, "def total", under="Shop")
    if folds:
        assert listed.refused is None and listed.target == "shop" and "models.py" in listed.text
        assert found.refused is None and found.target == "def total under shop"
        assert "shop/models.py:1| def total(amount):" in found.text
    else:
        assert listed.refused == reads.UNLISTED
        assert found.refused == reads.UNLISTED


def test_a_folded_lookup_still_serves_only_what_the_walk_listed(project: Path, folds: bool):
    write(project, ".env", "SECRET=1\n")
    write(project, ".git/config", "[remote]\n")
    shelf = reads.shelf(project, take(project))
    assert reads.read_file(shelf, ".ENV").refused == (reads.CREDENTIALS if folds else reads.UNLISTED)
    assert reads.read_file(shelf, ".GIT/config").refused == reads.UNLISTED
    assert reads.read_file(shelf, "SHOP/missing.py").refused == reads.UNLISTED
    assert reads.list_dir(shelf, "SHOP/MODELS.PY").refused == (
        "a file: read it instead" if folds else reads.UNLISTED
    )


# --- the views: the gap shown is the one the join matched ---------------------------


def test_the_contradiction_view_shows_the_folded_gap(project: Path):
    asked = claim("contains", "shop/models.py", "def nope")
    item = "`Shop/Models.py` -- the shop model"
    result = verify_claim(asked, state([item]), project, casefold=True)
    assert result.verdict is Verdict.CONTRADICTED
    assert gaps_of(item, result) == ()
    assert gaps_of(item, result, casefold=True) == ("Shop/Models.py",)
    parts = evidence_parts(asked.evidence[0], ("Shop/Models.py",), casefold=True)
    assert ("shop/models.py", "gap") in parts
    assert ("shop/models.py", "gap") not in evidence_parts(asked.evidence[0], ("Shop/Models.py",))


def test_the_state_view_places_a_claim_beside_a_line_in_another_case(project: Path):
    from samt.loader import load

    write(project, "FINAL_RESULT.md", "# goal\n\n## Phase 1 -- Models\n- `shop/models.py` defines `def nope`\n")
    write(project, "PROJECT_STATE.md", STATE.replace("`shop/models.py` -- the model, with nope", "`Shop/Models.py` -- the model"))
    inputs = load(project)
    asked = claim("contains", "shop/models.py", "def nope")
    done = inputs.state.done
    results = [verify_claim(asked, inputs.state, project, casefold=False)]
    report = build(results, inputs)
    assert [line.marks for line in done_lines(done, report)] == [()]
    assert [len(line.marks) for line in done_lines(done, report, casefold=True)] == [1]
    results = [verify_claim(asked, inputs.state, project, casefold=True)]
    report = build(results, inputs)
    _, rows = contradictions(report, inputs, casefold=True)
    assert len(rows) == 1 and ("Shop/Models.py", "gap") in rows[0][0][1]


# --- the moving tree: a stamp is keyed by spelling too -----------------------------------


def test_changed_knows_a_path_spelled_in_another_case_where_the_disk_folds(project: Path, folds: bool):
    from samt.snapshot import changed, fingerprint

    before = fingerprint(project, ["shop/models.py"])
    after = fingerprint(project, ["shop/models.py", "Shop/Models.py"])
    # Without the fold the other spelling reads as a file that appeared.
    assert changed(before, after, truncated=False) == (["Shop/Models.py"] if folds else [])
    # With it, the same file, unchanged: nothing moved.
    assert changed(before, after, truncated=False, casefold=folds) == []
    write(project, "shop/models.py", "def total(amount):\n    return amount * 2\n")
    after = fingerprint(project, ["shop/models.py", "Shop/Models.py"])
    assert changed(before, after, truncated=False, casefold=folds) == (
        ["Shop/Models.py", "shop/models.py"] if folds else ["shop/models.py"]
    )


def test_settle_matches_a_moved_path_by_the_disks_rule(project: Path, folds: bool):
    done = state(["`shop/models.py` -- the shop model"])
    results = verify([claim("contains", "Shop/Models.py", "def nope")], done, project)
    # The walked file moved; the failing check spells it in another case.
    [settled] = settle(results, ["shop/models.py"], done, project)
    if folds:
        assert settled.verdict is Verdict.UNVERIFIED and settled.checks[0].inconclusive
    else:
        assert settled == results[0]  # another file moved; this check stands


def test_the_tree_lands_a_case_different_mark_on_the_walked_file_where_the_disk_folds(project: Path, folds: bool):
    from samt.loader import load
    from samt.tree import build as build_tree

    write(project, "FINAL_RESULT.md", GOAL)
    write(project, "PROJECT_STATE.md", STATE)
    inputs = load(project)
    report = build([verify_claim(claim("contains", "Shop/Models.py", "def nope"), inputs.state, project)], inputs)
    snapshot = take(project)
    plain = build_tree(snapshot, report)
    folded = build_tree(snapshot, report, casefold=folds)
    paths = lambda built: {file.path: (file.on_disk, len(file.marks)) for file in _files(built.root)}
    assert paths(plain)["Shop/Models.py"] == (False, 1)  # a ghost beside the real file
    if folds:
        assert "Shop/Models.py" not in paths(folded) and paths(folded)["shop/models.py"] == (True, 1)
    else:
        assert paths(folded) == paths(plain)


def _files(directory):
    for file in directory.files:
        yield file
    for sub in directory.dirs:
        yield from _files(sub)


# --- end to end: a goal that quotes a file in another case than the disk ----------------

runner = CliRunner()

GOAL = "# goal\n\n## Phase 1 -- Models\n- `Shop/Models.py` defines `def nope`: the model has it\n"
STATE = (
    "# state\n\n## Current phase\nPhase 1\n\n## Done\n- `shop/models.py` -- the model, with nope\n\n"
    "## Structure notes\n-\n\n## Next step\n-\n\n## Protected rules\n-\n"
)


def test_samt_dot_accuses_a_case_different_done_line_only_where_the_disk_folds(project: Path, folds: bool):
    # The goal quotes the file in another case; code builds the check without
    # a model (the criterion is anchored). Where the disk folds the check runs
    # on the one file and fails, and the Done line -- spelled as the disk is --
    # is accused. Where it does not, the goal names a file that is not there:
    # the check fails on it, and the Done line about the other file is not
    # accused, so there is no CONTRADICTED to be false.
    write(project, "FINAL_RESULT.md", GOAL)
    write(project, "PROJECT_STATE.md", STATE)
    result = runner.invoke(app, [str(project)])
    assert "by code; no model call" in result.stderr, result.stderr
    if folds:
        assert result.exit_code == 1, result.stdout + result.stderr
        assert "CONTRADICTED" in result.stdout and "`shop/models.py` -- the model, with nope" in result.stdout
    else:
        assert result.exit_code == 0, result.stdout + result.stderr
        assert "CONTRADICTED" not in result.stdout
        assert "`shop/models.py` -- the model, with nope" not in result.stdout
