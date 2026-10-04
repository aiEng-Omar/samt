"""The checks code builds from the goal's own quoted heads (`cli._anchoring`).

A criterion that quotes a definition head for a file -- `` `src/auth.py`
defines `def login` `` -- states a pair code can read (`models.symbol_anchors`).
Whether that pair is checked used to depend on the model remembering to claim
it: found live on this repo's 18.1, where the claim carried the command and
forgot the head, and the line could not be met. It is the coverage problem
again, solved the same way: by construction. Code builds the `contains`, the
verifier judges it like any claim, and a head the model did claim is not
checked twice.

No model, no command: a goal in memory, files in `tmp_path`, the real verifier.
"""

from pathlib import Path

from samt.cli import _anchoring
from samt.models import Claim, Inputs, Phase, ProjectState, Verdict
from samt.report import GUARD_BROKEN, MET, NOT_MET, SYMBOL_NOT_CLAIMED, build, tag
from samt.verifier import verify

LOGIN = "`src/auth.py` defines `def login`: a user signs in"


def goal(*criteria: str, done: tuple[str, ...] = ()) -> Inputs:
    return Inputs(
        phases=[Phase(title="Phase 1", criteria=list(criteria))],
        state=ProjectState(current_phase="", done=list(done), structure_notes="", next_step="", protected_rules=""),
    )


def write(root: Path, path: str, text: str) -> None:
    target = root / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")


def claim(criterion: int, *evidence: dict) -> Claim:
    return Claim(statement="the model's sentence", evidence=list(evidence), phase=1, criterion=criterion)


def exists(path: str) -> dict:
    return {"type": "file_exists", "path": path}


def contains(path: str, text: str) -> dict:
    return {"type": "contains", "path": path, "text": text}


def judged(root: Path, inputs: Inputs, proposed: list[Claim], listed: list[str], **kwargs):
    """What a run does: the model's claims, then code's, through the verifier."""
    anchoring = _anchoring(root, inputs, proposed, listed=listed, **kwargs)
    results = verify([*proposed, *anchoring.claims], inputs.state, root, None)
    return anchoring, build(results, inputs)


# --- built from the line, judged like any claim ---------------------------------------


def test_a_head_the_model_never_claimed_is_built_checked_and_met(tmp_path: Path):
    write(tmp_path, "src/auth.py", "def login(user):\n    return True\n")
    inputs = goal(LOGIN)
    anchoring, report = judged(tmp_path, inputs, [claim(1, exists("src/auth.py"))], ["src/auth.py"])
    [built] = anchoring.claims
    assert (built.phase, built.criterion, built.statement) == (1, 1, "src/auth.py contains def login")
    line = report.phases[0].criteria[0]
    assert line.met and tag(line) == MET
    assert [result.verdict for result in line.results] == [Verdict.VERIFIED, Verdict.VERIFIED]


def test_a_symbol_line_is_met_when_the_model_said_nothing_at_all(tmp_path: Path):
    write(tmp_path, "src/auth.py", "def login(user):\n    return True\n")
    _, report = judged(tmp_path, goal(LOGIN), [], ["src/auth.py"])
    assert report.phases[0].criteria[0].met and report.current_phase is None


def test_a_head_that_is_gone_fails_and_contradicts_the_done_line_whatever_the_model_said(tmp_path: Path):
    # The planted lie, caught with no claim from the model about the symbol.
    write(tmp_path, "src/auth.py", "def check_password(user):\n    return True\n")
    inputs = goal(LOGIN, done=("src/auth.py -- login(), done",))
    for proposed in ([], [claim(1, exists("src/auth.py"))]):
        _, report = judged(tmp_path, inputs, proposed, ["src/auth.py"])
        line = report.phases[0].criteria[0]
        assert not line.met and tag(line) == NOT_MET
        [accused] = report.contradictions
        assert accused.contradicted_item == "src/auth.py -- login(), done"
        assert accused.checks[0].detail == "src/auth.py does not contain 'def login'"


def test_a_file_that_is_not_there_is_a_plain_failure_not_a_missing_check(tmp_path: Path):
    inputs = goal(LOGIN, done=("src/auth.py -- login(), done",))
    anchoring, report = judged(tmp_path, inputs, [], [])
    assert [built.statement for built in anchoring.claims] == ["src/auth.py contains def login"]
    assert anchoring.notes == ()
    line = report.phases[0].criteria[0]
    assert tag(line) == NOT_MET
    [accused] = report.contradictions
    assert accused.checks[0].detail == "src/auth.py does not exist"
    # With no Done line claiming it, it is simply not built yet.
    _, quiet = judged(tmp_path, goal(LOGIN), [], [])
    assert quiet.contradicted == 0 and quiet.unverified == 1


def test_every_quoted_head_of_a_line_rides_on_one_claim(tmp_path: Path):
    write(tmp_path, "a.py", "class A:\n    pass\n")
    write(tmp_path, "b.py", "def b():\n    pass\n")
    inputs = goal("`a.py` defines `class A` and `def gone`, and `b.py` defines `def b`")
    anchoring, report = judged(tmp_path, inputs, [], ["a.py", "b.py"])
    [built] = anchoring.claims
    assert built.statement == "a.py contains class A; a.py contains def gone; b.py contains def b"
    [result] = report.phases[0].criteria[0].results
    assert result.verdict is Verdict.UNVERIFIED
    assert [check.ok for check in result.checks] == [True, False, True]


def test_a_guard_is_checked_by_code_and_a_todo_line_is_not(tmp_path: Path):
    write(tmp_path, "src/auth.py", "def other():\n    pass\n")
    inputs = goal(f"guard: {LOGIN}", f"TODO {LOGIN}")
    anchoring, report = judged(tmp_path, inputs, [], ["src/auth.py"])
    assert [(built.phase, built.criterion) for built in anchoring.claims] == [(1, 1)]
    assert tag(report.phases[0].criteria[0]) == GUARD_BROKEN
    assert report.phases[0].criteria[1].results == []


def test_prose_in_backticks_builds_nothing(tmp_path: Path):
    write(tmp_path, "src/auth.py", "def login(user):\n    return True\n")
    inputs = goal(
        "`src/auth.py` exists: `r` signs in, `--run` is typed, `samt .` loads nothing, it reads `[unexamined]`",
        "`src/auth.py` exists: clean under the `type checker`, no `function calling`, no `struct layout`",
    )
    anchoring = _anchoring(tmp_path, inputs, [], listed=["src/auth.py"])
    assert anchoring.claims == () and anchoring.notes == ()


# --- merged, not duplicated -----------------------------------------------------------


def test_a_head_the_model_claimed_is_not_checked_twice(tmp_path: Path):
    write(tmp_path, "src/auth.py", "def login(user):\n    return True\n")
    inputs = goal(LOGIN)
    for evidence in (
        contains("src/auth.py", "def login"),
        contains("src/auth.py", "login"),  # the bare name the gate also accepts
        contains("./src/auth.py", "def login"),  # the same file, by the join's rule
        contains("auth.py", "def login"),
    ):
        assert _anchoring(tmp_path, inputs, [claim(1, evidence)], listed=["src/auth.py"]).claims == ()


def test_only_the_heads_the_model_left_out_are_built(tmp_path: Path):
    write(tmp_path, "a.py", "class A:\n    def run(self):\n        pass\n")
    inputs = goal("`a.py` defines `class A` and `def run`")
    anchoring = _anchoring(tmp_path, inputs, [claim(1, contains("a.py", "class A"))], listed=["a.py"])
    assert [built.statement for built in anchoring.claims] == ["a.py contains def run"]


def test_a_claim_under_another_criterion_or_another_file_covers_nothing(tmp_path: Path):
    write(tmp_path, "src/auth.py", "def login(user):\n    return True\n")
    inputs = goal(LOGIN, "`src/other.py` exists")
    elsewhere = [claim(2, contains("src/auth.py", "def login")), claim(1, contains("src/other.py", "def login"))]
    anchoring = _anchoring(tmp_path, inputs, elsewhere, listed=["src/auth.py"])
    assert [built.statement for built in anchoring.claims] == ["src/auth.py contains def login"]


# --- which file ------------------------------------------------------------------------


def test_a_bare_name_binds_to_the_one_listed_file_it_is_the_tail_of(tmp_path: Path):
    write(tmp_path, "src/app/models.py", "class Claim:\n    pass\n")
    inputs = goal("models.py defines `class Claim`")
    anchoring, report = judged(tmp_path, inputs, [], ["src/app/models.py", "tests/test_models.py"])
    assert [built.statement for built in anchoring.claims] == ["src/app/models.py contains class Claim"]
    assert report.phases[0].criteria[0].met


def test_a_path_that_is_there_as_written_needs_no_listing(tmp_path: Path):
    write(tmp_path, "models.py", "class Claim:\n    pass\n")
    write(tmp_path, "src/models.py", "")
    anchoring = _anchoring(tmp_path, goal("`models.py` defines `class Claim`"), [], listed=["models.py", "src/models.py"])
    assert [built.statement for built in anchoring.claims] == ["models.py contains class Claim"]


def test_a_name_that_is_several_files_builds_nothing_and_says_which(tmp_path: Path):
    # The one thing [symbol not claimed] still means: code could not tell
    # which file the line is about, so nobody looked -- and nothing is accused.
    write(tmp_path, "src/a/models.py", "class Claim:\n    pass\n")
    write(tmp_path, "src/b/models.py", "")
    inputs = goal("models.py defines `class Claim`", done=("models.py -- Claim, done",))
    listed = ["src/a/models.py", "src/b/models.py"]
    proposed = [claim(1, exists("src/a/models.py"))]
    anchoring, report = judged(tmp_path, inputs, proposed, listed)
    assert anchoring.claims == ()
    assert anchoring.notes == (
        "1.1: `class Claim` in models.py not checked: models.py is 2 files "
        "(src/a/models.py, src/b/models.py); write the path in full",
    )
    line = report.phases[0].criteria[0]
    assert not line.met and tag(line) == SYMBOL_NOT_CLAIMED
    assert report.contradicted == 0


def test_many_candidates_are_named_up_to_three(tmp_path: Path):
    listed = [f"p{n}/models.py" for n in range(5)]
    for path in listed:
        write(tmp_path, path, "")
    [note] = _anchoring(tmp_path, goal("models.py defines `class Claim`"), [], listed=listed).notes
    assert note.endswith("models.py is 5 files (p0/models.py, p1/models.py, p2/models.py and 2 more); write the path in full")


def test_a_file_a_cut_short_walk_did_not_find_is_not_called_missing(tmp_path: Path):
    # Not knowing is not proof: a walk that stopped early cannot say the file
    # is absent, and a check on a path that only looks absent could accuse.
    inputs = goal("models.py defines `class Claim`", done=("models.py -- Claim, done",))
    anchoring, report = judged(tmp_path, inputs, [], [], truncated=True)
    assert anchoring.claims == ()
    assert anchoring.notes == (
        "1.1: `class Claim` in models.py not checked: models.py was not found, and the walk of the "
        "project was cut short; write the path in full",
    )
    assert report.contradicted == 0 and report.unverified == 0
