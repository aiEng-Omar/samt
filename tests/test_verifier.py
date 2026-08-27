"""The verifier's contract, tested against real files on a real disk.

Every test builds a throwaway project under `tmp_path` and points the verifier at
it. Nothing here touches the network or an LLM, and the last test asserts that the
module could not reach one even if it wanted to.

The CONTRADICTED tests are the important ones: they pin both directions of the
join — a done line that names the failing path *does* contradict, and one that
merely looks similar does *not*.
"""

import sys
from pathlib import Path

import pytest
from pydantic import ValidationError

from samt.models import Claim, ClaimResult, ProjectState, Verdict
from samt.verifier import verify, verify_claim


def make_state(done: list[str]) -> ProjectState:
    """A ProjectState whose only interesting field is `done`."""
    return ProjectState(
        current_phase="Phase 2",
        done=done,
        structure_notes="",
        next_step="",
        protected_rules="",
    )


EMPTY = make_state([])


def file_exists(path: str) -> Claim:
    return Claim(
        statement=f"{path} exists",
        evidence=[{"type": "file_exists", "path": path}],
        phase=1,
        criterion=1,
    )


def contains(path: str, text: str) -> Claim:
    return Claim(
        statement=f"{path} contains {text}",
        evidence=[{"type": "contains", "path": path, "text": text}],
        phase=1,
        criterion=1,
    )


@pytest.fixture
def project(tmp_path: Path) -> Path:
    """A small project: src/samt/verifier.py with a `def verify` in it."""
    (tmp_path / "src" / "samt").mkdir(parents=True)
    (tmp_path / "src" / "samt" / "verifier.py").write_text(
        "def verify(claims, state, root):\n    return []\n", encoding="utf-8"
    )
    return tmp_path


# --- file_exists --------------------------------------------------------------


def test_file_exists_verified_when_the_file_is_there(project: Path):
    result = verify_claim(file_exists("src/samt/verifier.py"), EMPTY, project)
    assert result.verdict is Verdict.VERIFIED


def test_file_exists_unverified_when_the_file_is_missing(project: Path):
    result = verify_claim(file_exists("src/samt/report.py"), EMPTY, project)
    assert result.verdict is Verdict.UNVERIFIED
    assert "does not exist" in result.checks[0].detail


def test_file_exists_accepts_a_directory(project: Path):
    # The evidence table says "path exists on disk" — a directory is a path.
    assert verify_claim(file_exists("src/samt"), EMPTY, project).verdict is Verdict.VERIFIED


# --- contains -----------------------------------------------------------------


def test_contains_verified_when_the_text_is_present(project: Path):
    result = verify_claim(contains("src/samt/verifier.py", "def verify"), EMPTY, project)
    assert result.verdict is Verdict.VERIFIED


def test_contains_unverified_when_the_text_is_absent(project: Path):
    result = verify_claim(contains("src/samt/verifier.py", "def report"), EMPTY, project)
    assert result.verdict is Verdict.UNVERIFIED
    assert "does not contain" in result.checks[0].detail


def test_contains_is_case_sensitive(project: Path):
    result = verify_claim(contains("src/samt/verifier.py", "DEF VERIFY"), EMPTY, project)
    assert result.verdict is Verdict.UNVERIFIED


def test_contains_on_a_missing_file_fails_rather_than_raising(project: Path):
    result = verify_claim(contains("src/samt/report.py", "def report"), EMPTY, project)
    assert result.verdict is Verdict.UNVERIFIED
    assert "could not be read" in result.checks[0].detail


def test_contains_on_a_directory_fails_rather_than_raising(project: Path):
    result = verify_claim(contains("src/samt", "def verify"), EMPTY, project)
    assert result.verdict is Verdict.UNVERIFIED


def test_contains_on_a_binary_file_fails_rather_than_raising(project: Path):
    (project / "logo.png").write_bytes(b"\x89PNG\r\n\x1a\n\xff\xfe\x00binary")
    result = verify_claim(contains("logo.png", "def verify"), EMPTY, project)
    assert result.verdict is Verdict.UNVERIFIED
    assert "could not be read" in result.checks[0].detail


def test_contains_finds_text_after_a_byte_order_mark(project: Path):
    (project / "bom.py").write_text("class Claim:\n", encoding="utf-8-sig")
    result = verify_claim(contains("bom.py", "class Claim"), EMPTY, project)
    assert result.verdict is Verdict.VERIFIED


# --- conjunction: every piece of evidence must pass ---------------------------


def test_all_evidence_passing_is_verified(project: Path):
    claim = Claim(
        statement="the verifier is written",
        phase=1,
        criterion=1,
        evidence=[
            {"type": "file_exists", "path": "src/samt/verifier.py"},
            {"type": "contains", "path": "src/samt/verifier.py", "text": "def verify"},
        ],
    )
    result = verify_claim(claim, EMPTY, project)
    assert result.verdict is Verdict.VERIFIED
    assert [check.ok for check in result.checks] == [True, True]


def test_one_failing_piece_of_evidence_sinks_the_claim(project: Path):
    claim = Claim(
        statement="the verifier is finished",
        phase=1,
        criterion=1,
        evidence=[
            {"type": "file_exists", "path": "src/samt/verifier.py"},
            {"type": "contains", "path": "src/samt/verifier.py", "text": "def report"},
        ],
    )
    result = verify_claim(claim, EMPTY, project)
    assert result.verdict is Verdict.UNVERIFIED
    assert [check.ok for check in result.checks] == [True, False]


# --- CONTRADICTED -------------------------------------------------------------


def test_failed_claim_on_a_done_item_is_contradicted(project: Path):
    # The planted false claim, in miniature: state says done, disk disagrees.
    state = make_state(["`src/samt/report.py` — human-readable output plus --json"])
    result = verify_claim(file_exists("src/samt/report.py"), state, project)
    assert result.verdict is Verdict.CONTRADICTED
    assert result.contradicted_item == state.done[0]


def test_contradicted_also_fires_on_failing_contains_evidence(project: Path):
    state = make_state(["`src/samt/verifier.py` — issues all three verdicts"])
    result = verify_claim(
        contains("src/samt/verifier.py", "CONTRADICTED"), state, project
    )
    assert result.verdict is Verdict.CONTRADICTED


def test_a_bare_filename_in_prose_matches_the_full_evidence_path(project: Path):
    state = make_state(["wrote report.py and wired it into the CLI"])
    result = verify_claim(file_exists("src/samt/report.py"), state, project)
    assert result.verdict is Verdict.CONTRADICTED


def test_a_similar_filename_does_not_match(project: Path):
    # The join is component-wise; a raw suffix match would wrongly fire here.
    state = make_state(["`tests/test_report.py` — 12 tests"])
    result = verify_claim(file_exists("src/samt/report.py"), state, project)
    assert result.verdict is Verdict.UNVERIFIED
    assert result.contradicted_item is None


def test_a_different_directory_with_the_same_filename_does_not_match(project: Path):
    state = make_state(["`docs/report.py` — the example in the docs"])
    result = verify_claim(file_exists("src/samt/report.py"), state, project)
    assert result.verdict is Verdict.UNVERIFIED


def test_a_passing_claim_on_a_done_item_stays_verified(project: Path):
    state = make_state(["`src/samt/verifier.py` — checks evidence against disk"])
    result = verify_claim(file_exists("src/samt/verifier.py"), state, project)
    assert result.verdict is Verdict.VERIFIED
    assert result.contradicted_item is None


def test_a_failed_claim_with_no_matching_done_item_is_unverified(project: Path):
    state = make_state(["`src/samt/loader.py` — reads both input files"])
    result = verify_claim(file_exists("src/samt/report.py"), state, project)
    assert result.verdict is Verdict.UNVERIFIED


def test_a_done_item_naming_no_file_cannot_contradict(project: Path):
    # The documented limitation: prose with no path is not a join key.
    state = make_state(["the report module is finished and tested"])
    result = verify_claim(file_exists("src/samt/report.py"), state, project)
    assert result.verdict is Verdict.UNVERIFIED


def test_windows_separators_in_a_done_item_still_match(project: Path):
    state = make_state([r"src\samt\report.py — written"])
    result = verify_claim(file_exists("src/samt/report.py"), state, project)
    assert result.verdict is Verdict.CONTRADICTED


def test_the_contradicted_item_is_reported_verbatim(project: Path):
    state = make_state(
        ["done, honest", "`src/samt/report.py` — output plus `--json`, 12 tests"]
    )
    result = verify_claim(file_exists("src/samt/report.py"), state, project)
    assert result.contradicted_item == "`src/samt/report.py` — output plus `--json`, 12 tests"


# --- evidence paths are untrusted input ---------------------------------------


@pytest.mark.parametrize(
    "path",
    [
        "../outside.txt",
        "src/../../outside.txt",
        "src/samt/../../../outside.txt",
    ],
)
def test_a_path_climbing_out_of_the_project_fails(project: Path, path: str):
    (project.parent / "outside.txt").write_text("secret", encoding="utf-8")
    result = verify_claim(file_exists(path), EMPTY, project)
    assert result.verdict is Verdict.UNVERIFIED
    assert "outside the project root" in result.checks[0].detail


def test_an_absolute_path_fails(project: Path, tmp_path_factory):
    elsewhere = tmp_path_factory.mktemp("elsewhere") / "outside.txt"
    elsewhere.write_text("secret", encoding="utf-8")
    result = verify_claim(file_exists(str(elsewhere)), EMPTY, project)
    assert result.verdict is Verdict.UNVERIFIED
    assert "outside the project root" in result.checks[0].detail


def test_a_symlink_pointing_out_of_the_project_fails(project: Path):
    target = project.parent / "outside.txt"
    target.write_text("secret", encoding="utf-8")
    link = project / "escape.txt"
    try:
        link.symlink_to(target)
    except (OSError, NotImplementedError):
        pytest.skip("this platform does not allow creating symlinks unprivileged")
    result = verify_claim(contains("escape.txt", "secret"), EMPTY, project)
    assert result.verdict is Verdict.UNVERIFIED
    assert "outside the project root" in result.checks[0].detail


def test_the_project_root_itself_is_inside_itself(project: Path):
    assert verify_claim(file_exists("."), EMPTY, project).verdict is Verdict.VERIFIED


# --- verify() over a list -----------------------------------------------------


def test_verify_returns_one_result_per_claim_in_order(project: Path):
    state = make_state(["`src/samt/report.py` — done"])
    results = verify(
        [
            file_exists("src/samt/verifier.py"),
            file_exists("src/samt/report.py"),
            file_exists("src/samt/cli.py"),
        ],
        state,
        project,
    )
    assert [result.verdict for result in results] == [
        Verdict.VERIFIED,
        Verdict.CONTRADICTED,
        Verdict.UNVERIFIED,
    ]


def test_verify_on_no_claims_returns_no_results(project: Path):
    assert verify([], EMPTY, project) == []


# --- the result model's own invariant -----------------------------------------


def test_a_contradicted_result_must_name_the_item_it_contradicts():
    with pytest.raises(ValidationError):
        ClaimResult(
            claim=file_exists("a.py"),
            verdict=Verdict.CONTRADICTED,
            checks=[
                {
                    "evidence": {"type": "file_exists", "path": "a.py"},
                    "ok": False,
                    "detail": "a.py does not exist",
                }
            ],
        )


def test_a_non_contradicted_result_may_not_name_one():
    with pytest.raises(ValidationError):
        ClaimResult(
            claim=file_exists("a.py"),
            verdict=Verdict.UNVERIFIED,
            checks=[
                {
                    "evidence": {"type": "file_exists", "path": "a.py"},
                    "ok": False,
                    "detail": "a.py does not exist",
                }
            ],
            contradicted_item="`a.py` — done",
        )


# --- the boundary -------------------------------------------------------------


def test_importing_the_verifier_pulls_in_no_llm_sdk():
    # Rule 1 made mechanical: if the SDK — or the proposer, which imports it —
    # ever appears in the verifier's import graph, the model can reach a verdict.
    for module in list(sys.modules):
        if module in ("openai", "samt.proposer") or module.startswith("openai."):
            del sys.modules[module]
    import samt.verifier  # noqa: F401

    assert "openai" not in sys.modules
    assert "samt.proposer" not in sys.modules
