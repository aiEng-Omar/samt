"""Sealed tests: kept outside the repo, built into claims by code, judged by the verifier.

Three things are pinned here.

*The fourth evidence type never reaches a model.* `sealed_test` is built by
code from the user's vault. No schema handed to any model admits it, and the
gate every model-written claim passes refuses it.

*A failure stands on the file the criterion names.* The sealed file lives
outside the repo, so the evidence carries subject paths, and the CONTRADICTED
join accuses a Done line naming one of them and no other. A sealed test that
could not be run, loaded or trusted is inconclusive, never an accusation, and
its detail never says anything about the test itself.

*The vault.* Outside the project, keyed by its path, each test keyed to its
criterion's words; a file that is not the one approved is not run.

The runs at the end of the file are real: `python -m unittest` on a copy.
"""

import hashlib
import json
import sys
from pathlib import Path

import pytest
from pydantic import ValidationError

from samt import chat, deep, draft, proposer, trust, vault
from samt.models import (
    Claim,
    Inputs,
    Phase,
    ProjectState,
    SealedTestEvidence,
    Verdict,
    WireClaim,
)
from samt.proposer import ProposerError, admit_claim
from samt.report import NOT_RUN, build, tag
from samt.vault import Check, NotRun, Replay, Runner, VaultError
from samt.verifier import Run, evidence_paths, run_with_retry, settle, verify_claim

CRITERION = "`shop/pricing.py` defines `def total`: 10 percent off 12 makes it 10.8"
IDENT = vault.sealed_id(CRITERION)
CHECKS = [Check(name="test_ten_percent_off", sentence="Ten percent off twelve is 10.8.", quote="10 percent off 12 makes it 10.8")]
UNITTEST = ("python", "-m", "unittest")

PASSING = (
    "import unittest\nfrom shop.pricing import total\n\n\n"
    "class Sealed(unittest.TestCase):\n    def test_ten_percent_off(self):\n"
    "        self.assertAlmostEqual(total([5, 7], 0.1), 10.8)\n"
).encode("utf-8")
FAILING = PASSING.replace(b"10.8", b"99.0")
UNLOADABLE = b"import unittest\nfrom shop.nowhere import missing\n"


def state(*done: str) -> ProjectState:
    return ProjectState(current_phase="1", done=list(done), structure_notes="", next_step="", protected_rules="")


def sealed_claim(subjects: tuple[str, ...] = ("shop/pricing.py",)) -> Claim:
    return Claim(
        statement="the sealed test for 1.1 passes on a copy of the project",
        evidence=[SealedTestEvidence(type="sealed_test", id=IDENT, subjects=subjects)],
        phase=1,
        criterion=1,
    )


@pytest.fixture
def shop(tmp_path: Path) -> Path:
    root = tmp_path / "shop-project"
    (root / "shop").mkdir(parents=True)
    (root / "shop" / "__init__.py").write_bytes(b"")
    (root / "shop" / "pricing.py").write_bytes(
        b"def total(prices, discount=0.0):\n    return sum(prices) * (1 - discount)\n"
    )
    return root


class Fixed:
    """A sealed runner that answers with one prepared run."""

    def __init__(self, run):
        self.answer = run
        self.asked: list[str] = []

    def run(self, sealed_id: str):
        self.asked.append(sealed_id)
        return self.answer


ARGV = (*UNITTEST, vault.filename(IDENT))


def ran(code: int, output: str = "", retry: Run | None = None) -> Run:
    return Run(argv=ARGV, exit_code=code, output=output, seconds=0.1, retry=retry)


# --- the type: built by code, on no model's wire -------------------------------------


def test_sealed_evidence_is_an_id_and_subject_paths_and_nothing_of_the_test():
    evidence = SealedTestEvidence(type="sealed_test", id=IDENT, subjects=("shop/pricing.py",))
    assert sorted(evidence.model_dump()) == ["id", "subjects", "type"]
    with pytest.raises(ValidationError):
        SealedTestEvidence(type="sealed_test", id="not-an-id")
    with pytest.raises(ValidationError):
        SealedTestEvidence(type="sealed_test", id=IDENT, code="assert True")


def test_no_schema_handed_to_a_model_admits_a_sealed_test():
    goal = Inputs(phases=[Phase(title="Pricing", criteria=[CRITERION])], state=state())
    schemas = {
        "the proposer's": proposer.tool_schema(goal, run_tests=True),
        "the chat's tools": chat.tool_definitions(),
        "check_claim's claim": WireClaim.model_json_schema(),
        "the goal assistant's": draft.tool_schema(runner=True, questions_left=True),
        "the investigator's, looking": deep.tool_schema(goal, [(1, 1)], run_tests=True),
        "the investigator's, closing": deep.tool_schema(goal, [(1, 1)], run_tests=True, looking=False),
    }
    for name, schema in schemas.items():
        text = json.dumps(schema)
        assert "sealed_test" not in text and "SealedTestEvidence" not in text, name
    # A claim itself may carry one -- once code has built it.
    assert "sealed_test" in json.dumps(Claim.model_json_schema())


def test_the_gate_refuses_a_sealed_test_a_model_sends():
    goal = Inputs(phases=[Phase(title="Pricing", criteria=[CRITERION])], state=state())
    smuggled = {
        "statement": "the sealed test passes",
        "evidence": [{"type": "sealed_test", "id": IDENT, "subjects": ["shop/pricing.py"]}],
    }
    with pytest.raises(ProposerError):
        admit_claim(smuggled, (1, 1), goal, "", run_tests=True)


# --- the verifier: what a sealed run means --------------------------------------------


def test_without_a_sealed_runner_the_test_is_not_run_and_never_accuses(shop: Path):
    result = verify_claim(sealed_claim(), state("shop/pricing.py -- total(), done"), shop)
    assert result.verdict is Verdict.UNVERIFIED
    [check] = result.checks
    assert check.inconclusive and check.detail == "the sealed test was not run: pass --run-tests to run it"


def test_a_sealed_test_that_passes_is_verified(shop: Path):
    runner = Fixed(ran(0))
    result = verify_claim(sealed_claim(), state(), shop, sealed=runner)
    assert result.verdict is Verdict.VERIFIED and runner.asked == [IDENT]
    assert result.checks[0].detail == "the sealed test passed on a copy of the project"


def test_a_sealed_failure_contradicts_the_done_line_about_its_subject_and_no_other(shop: Path):
    failed = ran(1, "FAILED (failures=1)", retry=ran(1, "FAILED (failures=1)"))
    done = state("shop/cart.py -- Cart", "shop/pricing.py -- total() with the discount, done")
    result = verify_claim(sealed_claim(), done, shop, sealed=Fixed(failed))
    assert result.verdict is Verdict.CONTRADICTED
    assert result.contradicted_item == "shop/pricing.py -- total() with the discount, done"
    assert result.checks[0].detail == "the sealed test failed on a copy of the project (exited 1 twice)"


def test_a_sealed_failure_with_no_subject_can_fail_the_criterion_and_never_accuse(shop: Path):
    failed = ran(1, retry=ran(1))
    done = state("shop/pricing.py -- total(), done", "tests pass")
    result = verify_claim(sealed_claim(subjects=()), done, shop, sealed=Fixed(failed))
    assert result.verdict is Verdict.UNVERIFIED and result.contradicted_item is None
    assert evidence_paths(sealed_claim(subjects=())) == []


def test_the_detail_never_says_anything_about_the_test_itself(shop: Path):
    output = "FAIL: test_ten_percent_off (test_samt_sealed.Sealed)\nAssertionError: 12 != 10.8\nFAILED (failures=1)"
    result = verify_claim(sealed_claim(), state(), shop, sealed=Fixed(ran(1, output, retry=ran(1, output))))
    detail = result.checks[0].detail
    for leak in ("test_ten_percent_off", "AssertionError", "10.8", "12 !=", "Sealed)"):
        assert leak not in detail


def test_a_sealed_test_that_passes_on_retry_is_flaky_never_an_accusation(shop: Path):
    result = verify_claim(
        sealed_claim(), state("shop/pricing.py -- done"), shop, sealed=Fixed(ran(1, retry=ran(0)))
    )
    assert result.verdict is Verdict.UNVERIFIED and result.checks[0].inconclusive
    assert "flaky: passed on retry" in result.checks[0].detail


@pytest.mark.parametrize(
    "run",
    [
        NotRun(argv=ARGV, problem="the sealed file is not the one you approved; seal the criterion again (samt seal)"),
        Run(argv=ARGV, problem="timed out after 120s and was killed", seconds=120.0),
        # unittest reports a module it cannot import as one errored test, exit 1.
        ran(1, "ERROR: x (unittest.loader._FailedTest)", retry=ran(1, "ERROR: x (unittest.loader._FailedTest)")),
        # pytest: a collection error is exit 2, not "tests failed".
        ran(2, retry=ran(2)),
        ran(1, "No module named pytest", retry=ran(1, "No module named pytest")),
    ],
    ids=["not the file approved", "timed out", "could not be loaded", "collection error", "environment"],
)
def test_a_sealed_test_that_could_not_speak_is_inconclusive_whatever_a_done_line_says(shop: Path, run):
    result = verify_claim(sealed_claim(), state("shop/pricing.py -- done"), shop, sealed=Fixed(run))
    assert result.verdict is Verdict.UNVERIFIED and result.contradicted_item is None
    assert result.checks[0].inconclusive


def test_a_moving_tree_does_not_settle_a_sealed_check(shop: Path):
    failed = verify_claim(sealed_claim(), state(), shop, sealed=Fixed(ran(1, retry=ran(1))))
    assert settle([failed], ["shop/pricing.py"], state()) == [failed]


# --- the report: a check withheld is not a check passed ------------------------------


def test_a_sealed_criterion_is_not_run_and_never_met_where_commands_may_not_run():
    goal = Inputs(
        phases=[Phase(title="Pricing", criteria=[CRITERION, "`shop/cart.py` defines `class Cart`"])],
        state=state(),
    )
    file_claim = Claim(
        statement="shop/pricing.py defines def total",
        evidence=[{"type": "contains", "path": "shop/pricing.py", "text": "def total"}],
        phase=1,
        criterion=1,
    )
    from samt.models import ClaimResult, EvidenceCheck

    verified = ClaimResult(
        claim=file_claim,
        verdict=Verdict.VERIFIED,
        checks=[EvidenceCheck(evidence=file_claim.evidence[0], ok=True, detail="there")],
    )
    plain = build([verified], goal)
    assert plain.phases[0].criteria[0].met  # no sealed test: the file evidence meets it
    withheld = build([verified], goal, sealed=[(1, 1)])
    criterion = withheld.phases[0].criteria[0]
    assert not criterion.verifiable and not criterion.met and tag(criterion) == NOT_RUN
    assert criterion.results == [verified]  # what was looked at is still shown
    allowed = build([verified], goal, run_enabled=True, sealed=[(1, 1)])
    assert allowed.phases[0].criteria[0].verifiable


# --- the vault ------------------------------------------------------------------------


def test_the_vault_is_outside_the_project_beside_the_trust_file_and_keyed_by_its_path(shop: Path):
    where = vault.directory(shop)
    assert where.parent == trust.config_dir() / "sealed" == vault.home()
    assert shop not in where.parents and where not in shop.parents
    assert where.name == hashlib.sha256(trust.key(shop).encode("utf-8")).hexdigest()[:16]
    assert vault.directory(shop.parent) != where
    assert vault.read(shop) == (vault.Index(), None)


def test_sealing_stores_the_file_and_an_index_entry_keyed_to_the_criterion_s_words(shop: Path):
    entry = vault.seal(shop, CRITERION, CHECKS, PASSING, runner=UNITTEST, model="a/b")
    assert entry.id == vault.sealed_id(CRITERION) == vault.sealed_id("  " + CRITERION.replace(" ", "  "))
    assert entry.subjects == ("shop/pricing.py",)
    assert entry.argv == (*UNITTEST, f"test_samt_sealed_{entry.id}.py")
    assert entry.sha256 == hashlib.sha256(PASSING).hexdigest()
    index, note = vault.read(shop)
    assert note is None and index.tests == (entry,) and index.project == trust.key(shop)
    assert vault.code(shop, entry) == PASSING
    assert vault.find(index, CRITERION) == entry and vault.find(index, "another line") is None
    # The index holds the plain sentences, never the code.
    assert b"assertAlmostEqual" not in (vault.directory(shop) / vault.INDEX).read_bytes()
    # Nothing of it is inside the project.
    assert sorted(path.name for path in shop.rglob("*") if path.is_file()) == ["__init__.py", "pricing.py"]


def test_sealing_the_same_words_again_replaces_the_test(shop: Path):
    vault.seal(shop, CRITERION, CHECKS, PASSING, runner=UNITTEST)
    again = vault.seal(shop, CRITERION, CHECKS, FAILING, runner=UNITTEST)
    assert vault.read(shop)[0].tests == (again,)
    assert vault.code(shop, again) == FAILING


def test_the_subjects_are_the_files_the_criterion_names_outside_its_command(shop: Path):
    (shop / "tests").mkdir()
    (shop / "tests" / "test_pricing.py").write_bytes(b"")
    paired = "`pytest tests/test_pricing.py` passes and `shop/pricing.py` defines `def total`: 10.8 after 10 percent"
    # Not the test path the command names, and not a number that looks like a path.
    assert vault.subjects_of(paired, shop) == ("shop/pricing.py",)
    assert vault.subjects_of("`pytest tests/test_pricing.py` passes", shop) == ()
    assert vault.subjects_of("`shop/missing.py` defines `def x`", shop) == ()


def test_a_test_belongs_to_its_words_not_to_a_number(shop: Path):
    entry = vault.seal(shop, CRITERION, CHECKS, PASSING, runner=UNITTEST)
    index = vault.read(shop)[0]
    moved = [Phase(title="A", criteria=["`shop/cart.py` exists"]), Phase(title="B", criteria=["x.py exists", CRITERION])]
    assert vault.for_goal(index, moved) == ([(2, 2, entry)], [])
    rewritten = [Phase(title="A", criteria=[CRITERION + " or so"])]
    assert vault.for_goal(index, rewritten) == ([], [entry])


def test_a_file_that_is_not_the_one_approved_is_refused(shop: Path):
    entry = vault.seal(shop, CRITERION, CHECKS, PASSING, runner=UNITTEST)
    file = vault.directory(shop) / vault.filename(entry.id)
    file.write_bytes(PASSING + b"\n# edited\n")
    with pytest.raises(VaultError, match="not the one you approved"):
        vault.code(shop, entry)
    file.unlink()
    with pytest.raises(VaultError, match="missing"):
        vault.code(shop, entry)


def test_removing_a_test_deletes_its_file_and_its_entry(shop: Path):
    entry = vault.seal(shop, CRITERION, CHECKS, PASSING, runner=UNITTEST)
    assert vault.remove(shop, entry.id) is True
    assert vault.read(shop)[0].tests == ()
    assert not (vault.directory(shop) / vault.filename(entry.id)).exists()
    assert vault.remove(shop, entry.id) is False


def test_an_index_that_is_not_samt_s_is_a_note_and_is_never_overwritten(shop: Path):
    where = vault.directory(shop)
    where.mkdir(parents=True)
    (where / vault.INDEX).write_bytes(b"{not json")
    index, note = vault.read(shop)
    assert index.tests == () and "not one samt wrote" in note
    with pytest.raises(VaultError):
        vault.seal(shop, CRITERION, CHECKS, PASSING, runner=UNITTEST)
    assert (where / vault.INDEX).read_bytes() == b"{not json"


# --- the runner: on a copy, for real ---------------------------------------------------


def really(root: Path) -> Runner:
    return Runner(root, vault.read(root)[0], run=lambda argv, cwd, env: run_with_retry(argv, cwd, 120, extra_env=env))


def digest(root: Path) -> dict[str, bytes]:
    return {
        path.relative_to(root).as_posix(): path.read_bytes()
        for path in sorted(root.rglob("*"))
        if path.is_file() and "__pycache__" not in path.parts
    }


def test_a_sealed_test_runs_on_a_copy_and_the_project_never_sees_it(shop: Path):
    vault.seal(shop, CRITERION, CHECKS, PASSING, runner=UNITTEST)
    before = digest(shop)
    runner = really(shop)
    try:
        result = verify_claim(sealed_claim(), state(), shop, sealed=runner)
        [(identifier, run)] = runner.ran
    finally:
        assert runner.close() == ()
    assert result.verdict is Verdict.VERIFIED, result.checks[0].detail
    assert identifier == IDENT and run.exit_code == 0
    assert digest(shop) == before


def test_a_real_sealed_failure_is_run_twice_and_contradicts_the_subject_s_line(shop: Path):
    vault.seal(shop, CRITERION, CHECKS, FAILING, runner=UNITTEST)
    runner = really(shop)
    try:
        done = state("shop/pricing.py -- total() with the discount, done")
        result = verify_claim(sealed_claim(), done, shop, sealed=runner)
        [(_, run)] = runner.ran
    finally:
        runner.close()
    assert result.verdict is Verdict.CONTRADICTED
    assert run.exit_code == 1 and run.retry is not None and run.retry.exit_code == 1
    assert result.checks[0].detail == "the sealed test failed on a copy of the project (exited 1 twice)"


def test_a_real_test_that_cannot_be_loaded_is_inconclusive(shop: Path):
    vault.seal(shop, CRITERION, CHECKS, UNLOADABLE, runner=UNITTEST)
    runner = really(shop)
    try:
        result = verify_claim(sealed_claim(), state("shop/pricing.py -- done"), shop, sealed=runner)
    finally:
        runner.close()
    assert result.verdict is Verdict.UNVERIFIED and result.checks[0].inconclusive


def test_a_tampered_file_and_an_unknown_id_are_not_run(shop: Path):
    entry = vault.seal(shop, CRITERION, CHECKS, PASSING, runner=UNITTEST)
    (vault.directory(shop) / vault.filename(entry.id)).write_bytes(FAILING)
    spawned: list[tuple] = []
    runner = Runner(shop, vault.read(shop)[0], run=lambda *args: spawned.append(args))
    tampered = runner.run(entry.id)
    unknown = runner.run("0" * 16)
    assert isinstance(tampered, NotRun) and "not the one you approved" in tampered.problem
    assert isinstance(unknown, NotRun) and unknown.problem == "no sealed test is kept for this criterion"
    assert spawned == [] and runner.ran == () and runner.close() == ()


def test_each_sealed_test_runs_once_and_the_copy_is_removed(shop: Path):
    vault.seal(shop, CRITERION, CHECKS, PASSING, runner=UNITTEST)
    copies: list[Path] = []

    def recording(argv, cwd, env):
        copies.append(Path(cwd))
        assert (Path(cwd) / vault.filename(IDENT)).is_file()
        return ran(0)

    runner = Runner(shop, vault.read(shop)[0], run=recording)
    assert runner.run(IDENT) is runner.run(IDENT)
    assert len(copies) == 1 and copies[0].exists() and copies[0] != shop
    assert not (copies[0] / vault.filename(IDENT)).exists()  # taken back out after the run
    runner.close()
    assert not copies[0].exists()


def test_a_replay_answers_from_the_last_look_and_runs_nothing():
    last = ran(0)
    replay = Replay([(IDENT, last)])
    assert replay.run(IDENT) is last and replay.ran == () and replay.close() == ()
    fresh = replay.run("0" * 16)
    assert isinstance(fresh, NotRun) and fresh.problem == vault.NOT_RERUN




# --- canaries -------------------------------------------------------------------------


def canaried(shop: Path) -> tuple[vault.Sealed, str]:
    canary = vault.new_canary()
    return vault.seal(shop, CRITERION, CHECKS, PASSING, runner=UNITTEST, canary=canary), canary


def test_a_canary_is_random_and_carries_the_mark_the_search_looks_for():
    first, second = vault.new_canary(), vault.new_canary()
    assert first != second
    for canary in (first, second):
        assert canary.startswith(vault.CANARY_PREFIX) and len(canary) > len(vault.CANARY_PREFIX) + 16
        # One word, safe on a comment line in any encoding.
        assert canary.isascii() and canary.replace("-", "").isalnum()


def test_sealing_records_the_canary_and_an_index_written_before_canaries_still_reads(shop: Path):
    entry, canary = canaried(shop)
    assert entry.canary == canary and vault.read(shop)[0].tests == (entry,)
    where = vault.directory(shop) / vault.INDEX
    document = json.loads(where.read_bytes())
    del document["tests"][0]["canary"]
    where.write_bytes(json.dumps(document).encode("utf-8"))
    index, note = vault.read(shop)
    assert note is None and index.tests[0].canary is None
    # A test with no canary has nothing to be found by.
    assert vault.leaks(shop, index, ["shop/pricing.py"]) == []


def test_a_canary_copied_into_the_project_is_found_with_its_test_and_its_file(shop: Path):
    entry, canary = canaried(shop)
    index = vault.read(shop)[0]
    paths = ["shop/__init__.py", "shop/pricing.py", "notes.bin", "shop/copied.py"]
    assert vault.leaks(shop, index, paths) == []
    # Bytes, not text: a file that is not UTF-8 is searched like any other.
    (shop / "notes.bin").write_bytes(b"\xff\xfe\x00" + canary.encode("ascii") + b"\x00")
    (shop / "shop" / "copied.py").write_bytes(b"# " + canary.encode("ascii") + b"\nimport unittest\n")
    assert vault.leaks(shop, index, paths) == [(entry, "notes.bin"), (entry, "shop/copied.py")]
    # Only the files it was handed: the walk decides what the project is.
    assert vault.leaks(shop, index, ["shop/pricing.py"]) == []


def test_the_mark_alone_or_a_canary_that_is_not_this_project_s_is_not_a_hit(shop: Path):
    _, canary = canaried(shop)
    index = vault.read(shop)[0]
    (shop / "a.txt").write_bytes(vault.CANARY_PREFIX.encode("ascii") + b" is what samt calls it\n")
    (shop / "b.txt").write_bytes(vault.new_canary().encode("ascii"))
    (shop / "c.txt").write_bytes(canary[:-1].encode("ascii"))
    assert vault.leaks(shop, index, ["a.txt", "b.txt", "c.txt"]) == []


def test_the_search_skips_what_it_cannot_read_and_never_raises(shop: Path):
    entry, canary = canaried(shop)
    index = vault.read(shop)[0]
    (shop / "big.txt").write_bytes(b"x" * 64 + canary.encode("ascii"))
    (shop / "small.txt").write_bytes(canary.encode("ascii"))
    found = vault.leaks(shop, index, ["gone.txt", "shop", "big.txt", "small.txt", "../outside.txt"], max_bytes=64)
    assert found == [(entry, "small.txt")]


def test_each_sealed_test_is_found_by_its_own_canary(shop: Path):
    first, canary = canaried(shop)
    other = vault.new_canary()
    second = vault.seal(shop, CRITERION + " exactly", CHECKS, PASSING, runner=UNITTEST, canary=other)
    (shop / "one.txt").write_bytes(other.encode("ascii"))
    (shop / "both.txt").write_bytes(canary.encode("ascii") + b"\n" + other.encode("ascii"))
    found = vault.leaks(shop, vault.read(shop)[0], ["one.txt", "both.txt"])
    assert found == [(first, "both.txt"), (second, "one.txt"), (second, "both.txt")]
# --- the boundary ---------------------------------------------------------------------


def test_the_vault_reaches_no_model_and_no_verdict():
    for name in list(sys.modules):
        if name in ("samt.vault", "samt.proposer", "samt.verifier") or name == "openai" or name.startswith("openai."):
            del sys.modules[name]
    import samt.vault  # noqa: F401

    assert "openai" not in sys.modules
    assert "samt.proposer" not in sys.modules
    assert "samt.verifier" not in sys.modules
