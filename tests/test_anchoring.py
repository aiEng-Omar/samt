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

import pytest

from samt import bearing
from samt.cli import ReplayRunner, _anchoring
from samt.models import Claim, Inputs, Phase, ProjectState, Verdict
from samt.report import COMMAND_NOT_CLAIMED, GUARD_BROKEN, MET, NOT_MET, SYMBOL_NOT_CLAIMED, build, tag
from samt.verifier import Run as CommandRun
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


# --- a quoted command: built from the line too, where commands may run -----------------
#
# Found live on 2026-10-05, on this repo's own goal. On 15.1 the model listed
# three file claims first, so the cap dropped the fourth -- the one carrying the
# criterion's own command. On 18.2 it wrote `tests/golden/` where the line quotes
# `tests/golden`, so grounding dropped the command. Both lines read [command not
# claimed] on a command the goal itself states. A quoted command is the goal's,
# like a quoted head: code builds its check, and whether a command line can be
# met no longer depends on a model's order, count or spelling.

SUITE = "`pytest tests/test_auth.py` passes: a user signs in"
ARGV = ("pytest", "tests/test_auth.py")


def command(*argv: str) -> dict:
    return {"type": "test_passes", "argv": list(argv)}


def passing(*argvs: tuple[str, ...]) -> ReplayRunner:
    """A runner that spawns nothing: each argv answered as a run that exited 0."""
    return ReplayRunner(tuple(CommandRun(argv=argv, exit_code=0, output="ok") for argv in argvs))


def ran(root: Path, inputs: Inputs, proposed: list[Claim], runner, listed: tuple[str, ...] = ()):
    """A run where commands may run: the model's claims, then code's."""
    anchoring = _anchoring(root, inputs, proposed, listed=list(listed), run_tests=True)
    results = verify([*proposed, *anchoring.claims], inputs.state, root, runner)
    return anchoring, build(results, inputs, run_enabled=True), results


def test_a_command_the_model_never_claimed_is_built_run_and_met(tmp_path: Path):
    write(tmp_path, "src/auth.py", "def login(user):\n    return True\n")
    anchoring, report, _ = ran(tmp_path, goal(SUITE), [claim(1, exists("src/auth.py"))], passing(ARGV))
    [built] = anchoring.claims
    assert (built.phase, built.criterion, built.statement) == (1, 1, "pytest tests/test_auth.py exits 0")
    assert [evidence.type for evidence in built.evidence] == ["test_passes"]
    line = report.phases[0].criteria[0]
    assert line.met and tag(line) == MET


def test_a_command_line_is_met_when_the_model_said_nothing_at_all(tmp_path: Path):
    _, report, _ = ran(tmp_path, goal(SUITE), [], passing(ARGV))
    assert report.phases[0].criteria[0].met and report.current_phase is None


def test_a_command_the_model_claimed_is_not_run_as_a_second_check(tmp_path: Path):
    anchoring = _anchoring(tmp_path, goal(SUITE), [claim(1, command(*ARGV))], listed=[], run_tests=True)
    assert anchoring.claims == ()


def test_a_command_claimed_under_another_criterion_or_spelled_differently_covers_nothing(tmp_path: Path):
    inputs = goal(SUITE, "`pytest tests/test_auth.py tests/test_more.py` passes")
    elsewhere = [claim(2, command(*ARGV)), claim(1, command("pytest", "tests/test_auth.py", "-q"))]
    anchoring = _anchoring(tmp_path, inputs, elsewhere, listed=[], run_tests=True)
    assert [(built.criterion, built.statement) for built in anchoring.claims] == [
        (1, "pytest tests/test_auth.py exits 0"),
        (2, "pytest tests/test_auth.py tests/test_more.py exits 0"),
    ]


def test_every_quoted_command_of_a_line_rides_on_one_claim_and_a_repeat_is_one_check(tmp_path: Path):
    inputs = goal("`pytest tests/a.py` passes, `uv run pytest tests/b.py` passes, and `pytest tests/a.py` again")
    anchoring = _anchoring(tmp_path, inputs, [], listed=[], run_tests=True)
    [built] = anchoring.claims
    assert built.statement == "pytest tests/a.py exits 0; uv run pytest tests/b.py exits 0"


def test_only_the_commands_the_model_left_out_are_built(tmp_path: Path):
    inputs = goal("`pytest tests/a.py` passes and `pytest tests/b.py` passes")
    anchoring = _anchoring(tmp_path, inputs, [claim(1, command("pytest", "tests/a.py"))], listed=[], run_tests=True)
    assert [built.statement for built in anchoring.claims] == ["pytest tests/b.py exits 0"]


def test_without_run_tests_no_command_is_built(tmp_path: Path):
    # A capability that is off is not offered: the line is [not run], and a
    # claim that could only say "not run" beneath it would be noise.
    for kwargs in ({}, {"run_tests": False}):
        assert _anchoring(tmp_path, goal(SUITE), [], listed=[], **kwargs).claims == ()


def test_a_todo_line_builds_no_command_and_a_guard_does(tmp_path: Path):
    inputs = goal(f"guard: {SUITE}", f"TODO {SUITE}")
    anchoring = _anchoring(tmp_path, inputs, [], listed=[], run_tests=True)
    assert [(built.phase, built.criterion) for built in anchoring.claims] == [(1, 1)]


def test_a_command_outside_backticks_or_off_the_runner_list_builds_nothing(tmp_path: Path):
    # What [command not claimed] still means: the line reads like a command
    # result, and code found no runner's command quoted in backticks.
    inputs = goal("pytest tests/test_auth.py passes", "`npm run build` exits 0", "`samt .` exits 0")
    assert _anchoring(tmp_path, inputs, [], listed=[], run_tests=True).claims == ()
    write(tmp_path, "src/auth.py", "")
    _, report, _ = ran(tmp_path, goal("pytest tests/test_auth.py passes"), [claim(1, exists("src/auth.py"))], passing())
    assert tag(report.phases[0].criteria[0]) == COMMAND_NOT_CLAIMED


def test_a_paired_line_gets_its_head_and_its_command_as_two_claims_and_one_probe(tmp_path: Path):
    write(tmp_path, "src/auth.py", "def login(user):\n    return True\n")
    inputs = goal("`pytest tests/test_auth.py` passes and `src/auth.py` defines `def login`")
    anchoring, report, results = ran(tmp_path, inputs, [], passing(ARGV), listed=("src/auth.py",))
    assert [built.statement for built in anchoring.claims] == [
        "src/auth.py contains def login",
        "pytest tests/test_auth.py exits 0",
    ]
    assert report.phases[0].criteria[0].met
    assert bearing.pairs(results, inputs) == [bearing.Pair(1, 1, ARGV, "src/auth.py", "def login")]


def test_a_built_command_that_fails_is_judged_like_any_claim(tmp_path: Path):
    failed = CommandRun(argv=ARGV, exit_code=1, output="1 failed", retry=CommandRun(argv=ARGV, exit_code=1, output="1 failed"))
    inputs = goal(SUITE, done=("tests/test_auth.py -- the sign-in tests pass",))
    _, report, _ = ran(tmp_path, inputs, [], ReplayRunner((failed,)))
    line = report.phases[0].criteria[0]
    assert not line.met and tag(line) == NOT_MET
    [accused] = report.contradictions
    assert accused.contradicted_item == "tests/test_auth.py -- the sign-in tests pass"


# --- what is left for a model ---------------------------------------------------------
#
# `Anchoring.open` lists the criteria a model still has something to say about.
# When it is empty, every check the goal asks for was built by code from the
# goal's own words, and a run calls no model (`cli.full_run`).


def left_open(root: Path, *criteria: str, listed: tuple[str, ...] = ("src/auth.py",), run_tests: bool = True):
    return _anchoring(root, goal(*criteria), [], listed=list(listed), run_tests=run_tests).open


def test_a_line_whose_heads_and_commands_code_built_leaves_nothing_for_a_model(tmp_path: Path):
    write(tmp_path, "src/auth.py", "def login(user):\n    return True\n")
    paired = "`pytest tests/test_auth.py` passes and `src/auth.py` defines `def login`"
    assert left_open(tmp_path, LOGIN, SUITE, paired, f"guard: {LOGIN}") == ()
    # A file mentioned in passing, outside backticks, is prose: nothing to claim.
    assert left_open(tmp_path, f"{LOGIN}, as README.md says and report.py shows") == ()


def test_prose_nothing_anchors_is_left_for_a_model(tmp_path: Path):
    assert left_open(tmp_path, LOGIN, "a user can sign in") == ((1, 2),)
    assert left_open(tmp_path, "`r` signs in and `samt .` loads nothing") == ((1, 1),)


def test_a_quoted_file_no_head_binds_to_is_left_for_a_model(tmp_path: Path):
    # `path` exists is a shape `samt init` documents, and only a model's
    # file_exists claims it: code builds no check for a bare path.
    assert left_open(tmp_path, "`src/auth.py` exists: a user signs in") == ((1, 1),)
    assert left_open(tmp_path, f"{LOGIN} and `README.md` exists") == ((1, 1),)


def test_a_command_code_cannot_read_is_left_for_a_model(tmp_path: Path):
    unquoted = "pytest tests/test_auth.py passes and `src/auth.py` defines `def login`"
    assert left_open(tmp_path, unquoted) == ((1, 1),)
    assert left_open(tmp_path, "`npm run build` exits 0") == ((1, 1),)


def test_a_head_code_could_not_bind_is_left_for_a_model(tmp_path: Path):
    listed = ("src/a/models.py", "src/b/models.py")
    assert left_open(tmp_path, "models.py defines `class Claim`", listed=listed) == ((1, 1),)


def test_what_the_proposer_would_not_be_asked_is_not_left_for_it(tmp_path: Path):
    # A TODO is never asked about; a command line is not asked about without
    # the flag (`proposer.askable`): [placeholder] and [not run], no model.
    assert left_open(tmp_path, f"TODO {LOGIN}", "TODO: write this") == ()
    assert left_open(tmp_path, SUITE, "pytest passes", run_tests=False) == ()
    assert left_open(tmp_path, SUITE, "pytest passes", run_tests=True) == ((1, 2),)


# --- a goal in any script (piece 9 of the plan) ---------------
#
# Until 2026-10-13 a head had to start with an ASCII letter: `def حساب_المجموع`
# was prose, code built no check for it, and a Done line about a file that had
# lost it was never accused. A name is now whatever the language allows; the
# accusation is the same accusation in every script.

TOTAL = "`متجر/سلة.py` يعرّف `def حساب_المجموع`: يُحسب مجموع السلة"


def test_a_non_ascii_head_is_built_checked_and_met(tmp_path: Path):
    write(tmp_path, "متجر/سلة.py", "def حساب_المجموع(أسعار):\n    return sum(أسعار)\n")
    anchoring, report = judged(tmp_path, goal(TOTAL), [], ["متجر/سلة.py"])
    [built] = anchoring.claims
    assert built.statement == "متجر/سلة.py contains def حساب_المجموع"
    assert report.phases[0].criteria[0].met and anchoring.open == ()


@pytest.mark.parametrize(
    ("path", "line", "source"),
    [
        ("متجر/سلة.py", TOTAL, "def حساب_الضريبة(مجموع):\n    return مجموع\n"),
        (
            "web/receipt.ts",
            "`web/receipt.ts` يعرّف `export function اعرض_الإيصال`: يظهر الإيصال",
            "export function اعرض_الملخص(): string {\n  return ''\n}\n",
        ),
    ],
    ids=["python", "typescript"],
)
def test_a_non_ascii_head_that_is_gone_still_accuses_the_done_line(tmp_path: Path, path: str, line: str, source: str):
    # Nothing that weakens an accusation: the head is renamed on disk, the
    # Done line names its file, and the report has it CONTRADICTED -- with no
    # model's claim about the symbol, in Python and in a tree-sitter language.
    write(tmp_path, path, source)
    done = f"{path} -- كُتبت الدالة"
    inputs = goal(line, done=(done,))
    for proposed in ([], [claim(1, exists(path))]):
        _, report = judged(tmp_path, inputs, proposed, [path])
        assert tag(report.phases[0].criteria[0]) == NOT_MET
        [accused] = report.contradictions
        assert accused.contradicted_item == done
        head = line.split("`")[3]
        assert accused.checks[0].detail == f"{path} does not contain {head!r}"


def test_a_quoted_command_the_token_rules_refuse_is_a_note_never_a_check(tmp_path: Path):
    line = "`pytest tests/اختبار_السلة.py` ينجح و`متجر/سلة.py` يعرّف `def حساب_المجموع`"
    write(tmp_path, "متجر/سلة.py", "def حساب_المجموع(أسعار):\n    return sum(أسعار)\n")
    anchoring = _anchoring(tmp_path, goal(line), [], listed=["متجر/سلة.py"], run_tests=True)
    assert [evidence.type for built in anchoring.claims for evidence in built.evidence] == ["contains"]
    assert anchoring.notes == (
        "1.1: `pytest tests/اختبار_السلة.py` not run: `tests/اختبار_السلة.py` holds a character "
        "no command token may carry; rename the file or quote a command without it",
    )
    # The line still reads as a command result, so a model is asked about it,
    # as for any command code could not build; without --run-tests nothing is
    # said, because nothing would have run.
    assert anchoring.open == ((1, 1),)
    assert _anchoring(tmp_path, goal(line), [], listed=["متجر/سلة.py"], run_tests=False).notes == ()
