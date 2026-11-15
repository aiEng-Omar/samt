"""Load-bearing probes: does a passing test depend on the symbol its criterion names?

Three things are pinned here, in the order they can go wrong.

*Pairing.* A command is probed against a symbol only when the criterion's own
line quotes both; nothing is inferred from a sibling line.

*Neutralizing.* The symbol is made to fail whenever it runs and everything
around it still loads: the name resolves, the file parses, the original text is
all still there. A table of the shapes a Python definition comes in, each one
executed, because a rewrite that does not parse fails every test for the wrong
reason and reads as load-bearing when the test is hollow.

*The three runs.* Hollow needs proof the copy is live: the untouched copy must
pass, the neutralized one must pass, and the one with the file withheld must
fail. Every other combination concludes less. The runs here are a fake that
reads the copy it is pointed at, so each combination can be staged exactly; the
end of the file does it once for real, on `python -m unittest` and `python -m
pytest`.

Nothing here judges: `bearing.probe` returns outcomes, and tests/test_verifier.py
pins what the verifier does with one.
"""

import ast
import hashlib
import os
import re
import sys
from pathlib import Path

import pytest

from samt import bearing, replica
from samt.bearing import NotProbed, Pair, neutralize, pairs, probe, withhold
from samt.models import Claim, ClaimResult, EvidenceCheck, Inputs, Phase, ProjectState, Verdict
from samt.verifier import Run, run_command

UNITTEST = ("python", "-m", "unittest", "tests/test_core.py")
PAIRED = "`python -m unittest tests/test_core.py` passes and `core.py` defines `def add`"


def inputs(*criteria: str) -> Inputs:
    return Inputs(
        phases=[Phase(title="Core", criteria=list(criteria))],
        state=ProjectState(current_phase="1", done=[], structure_notes="", next_step="", protected_rules=""),
    )


def result(criterion: int, verdict: Verdict = Verdict.VERIFIED, argv: tuple[str, ...] = UNITTEST) -> ClaimResult:
    claim = Claim(
        statement="the tests pass",
        evidence=[{"type": "test_passes", "argv": list(argv)}],
        phase=1,
        criterion=criterion,
    )
    ok = verdict is Verdict.VERIFIED
    return ClaimResult(
        claim=claim,
        verdict=verdict,
        checks=[EvidenceCheck(evidence=claim.evidence[0], ok=ok, detail="ran")],
    )


# --- pairing: the subject is the one the line states ---------------------------------


def test_a_command_is_paired_with_the_symbol_its_own_line_quotes():
    assert pairs([result(1)], inputs(PAIRED)) == [Pair(1, 1, UNITTEST, "core.py", "def add")]


def test_a_command_line_that_quotes_no_symbol_is_never_paired():
    goal = inputs("`python -m unittest tests/test_core.py` passes", "`core.py` defines `def add`")
    assert pairs([result(1)], goal) == []


def test_a_sibling_line_lends_no_symbol():
    # The phase's other criterion quotes a symbol; that is its business.
    goal = inputs("`python -m unittest tests/test_core.py` passes", "`core.py` defines `def add`")
    file_claim = Claim(
        statement="core.py defines add",
        evidence=[{"type": "contains", "path": "core.py", "text": "def add"}],
        phase=1,
        criterion=2,
    )
    file_result = ClaimResult(
        claim=file_claim,
        verdict=Verdict.VERIFIED,
        checks=[EvidenceCheck(evidence=file_claim.evidence[0], ok=True, detail="there")],
    )
    assert pairs([result(1), file_result], goal) == []


def test_only_a_command_that_passed_is_paired():
    assert pairs([result(1, Verdict.UNVERIFIED)], inputs(PAIRED)) == []


def test_two_symbols_on_one_line_are_two_pairs_and_a_repeated_claim_is_one():
    line = "`python -m unittest tests/test_core.py` passes, `core.py` defines `def add` and `more.py` defines `class Store`"
    found = pairs([result(1), result(1)], inputs(line))
    assert found == [
        Pair(1, 1, UNITTEST, "core.py", "def add"),
        Pair(1, 1, UNITTEST, "more.py", "class Store"),
    ]


# --- neutralizing: the name resolves, the behaviour is gone --------------------------


def run_python(source: bytes) -> dict:
    """Execute a rewritten module; a rewrite that does not load fails here."""
    namespace: dict = {}
    exec(compile(source, "subject.py", "exec"), namespace)  # noqa: S102 - the test's own source
    return namespace


def fails_when_called(call) -> bool:
    """True when the call raises something an ordinary handler would not catch."""
    try:
        call()
    except Exception:  # noqa: BLE001 - the point: this must NOT be where it lands
        return False
    except BaseException:  # noqa: BLE001
        return True
    return False


SHAPES = {
    "a block body": b"def add(a, b):\n    return a + b\n",
    "a one-line body": b"def add(a, b): return a + b\n",
    "a docstring first": b'def add(a, b):\n    """Add."""\n    return a + b\n',
    "a compound first statement": b"def add(a, b):\n    if a:\n        return a + b\n    return b\n",
    "a decorated inner def first": (
        b"import functools\n\ndef add(a, b):\n    @functools.cache\n    def inner():\n        return a + b\n    return inner()\n"
    ),
    "a decorated function": b"import functools\n\n@functools.cache\ndef add(a, b):\n    return a + b\n",
    "tabs": b"def add(a, b):\n\treturn a + b\n",
    "windows line endings": b"def add(a, b):\r\n    return a + b\r\n",
    "no final newline": b"def add(a, b):\n    return a + b",
    "a header over two lines": b"def add(a,\n        b):\n    return a + b\n",
    "a header over two lines, body on the last": b"def add(a,\n        b): return a + b\n",
    "a byte order mark": b"\xef\xbb\xbfdef add(a, b):\n    return a + b\n",
    "non-ascii before the body": "def add(a, b):  # café\n    return a + b\n".encode("utf-8"),
}


@pytest.mark.parametrize("shape", sorted(SHAPES))
def test_a_neutralized_function_loads_keeps_its_text_and_fails_when_called(shape: str):
    source = SHAPES[shape]
    rewritten = neutralize(source, "core.py", "def add")
    namespace = run_python(rewritten.removeprefix(b"\xef\xbb\xbf"))
    assert fails_when_called(lambda: namespace["add"](1, 2))
    # Prepended, never replaced: take the one inserted statement back out --
    # its own line, or its `; ` on a one-line body -- and the file is the
    # original, byte for byte. So an import only the body used and a return
    # the signature promises are both still there.
    marker = bearing.STATEMENT.encode("utf-8")
    assert rewritten.count(marker) == 1
    inline = rewritten.replace(marker + b"; ", b"")
    block = b"".join(line for line in rewritten.splitlines(keepends=True) if line.strip() != marker)
    assert source in (inline, block)


def test_an_async_function_and_a_generator_fail_when_first_used():
    source = b"async def fetch():\n    return 1\n\ndef each():\n    yield 1\n"
    namespace = run_python(neutralize(source, "core.py", "def fetch"))
    coroutine = namespace["fetch"]()
    assert fails_when_called(lambda: coroutine.send(None))
    namespace = run_python(neutralize(source, "core.py", "def each"))
    assert fails_when_called(lambda: next(namespace["each"]()))


def test_a_method_is_neutralized_and_its_class_still_stands():
    source = b"class Store:\n    limit = 3\n\n    def save(self, item):\n        return item\n\n    def load(self):\n        return 1\n"
    namespace = run_python(neutralize(source, "store.py", "def save"))
    store = namespace["Store"]()
    assert namespace["Store"].limit == 3 and store.load() == 1
    assert fails_when_called(lambda: store.save(1))


def test_a_class_is_neutralized_in_every_method_it_defines():
    source = (
        b"class Store:\n    limit = 3\n\n    def __init__(self):\n        self.items = []\n\n"
        b"    @property\n    def size(self):\n        return len(self.items)\n\n"
        b"    @staticmethod\n    def make():\n        return 1\n"
    )
    rewritten = neutralize(source, "store.py", "class Store")
    namespace = run_python(rewritten)
    assert namespace["Store"].limit == 3  # the name and its attributes resolve
    assert fails_when_called(lambda: namespace["Store"]())
    assert fails_when_called(lambda: namespace["Store"].make())
    assert rewritten.count(bearing.STATEMENT.encode("utf-8")) == 3


def test_a_bare_name_finds_the_function_or_the_class():
    source = b"def add(a, b):\n    return a + b\n\nclass Store:\n    def save(self):\n        return 1\n"
    assert fails_when_called(lambda: run_python(neutralize(source, "core.py", "add"))["add"](1, 2))
    assert fails_when_called(lambda: run_python(neutralize(source, "core.py", "Store"))["Store"]().save())


def test_a_name_in_any_script_is_paired_and_made_to_fail():
    # Piece 9 of the plan: a head that is a legal
    # Python name in Arabic is an anchor, so its line is paired, and the
    # rewrite lands on the right bytes (`col_offset` counts UTF-8 bytes, and
    # so does the line the statement is spliced into).
    line = "`python -m unittest tests/test_core.py` ينجح و`core.py` يعرّف `def حساب_المجموع`"
    assert pairs([result(1)], inputs(line)) == [Pair(1, 1, UNITTEST, "core.py", "def حساب_المجموع")]
    source = "def حساب_المجموع(أ, ب):  # المجموع\n    return أ + ب\n\nclass سلة:\n    def أضف(self):\n        return 1\n".encode("utf-8")
    namespace = run_python(neutralize(source, "core.py", "def حساب_المجموع"))
    assert fails_when_called(lambda: namespace["حساب_المجموع"](1, 2))
    assert namespace["سلة"]().أضف() == 1
    assert fails_when_called(lambda: run_python(neutralize(source, "core.py", "class سلة"))["سلة"]().أضف())


def test_the_other_definitions_in_the_file_are_untouched():
    source = b"def add(a, b):\n    return a + b\n\ndef sub(a, b):\n    return a - b\n"
    namespace = run_python(neutralize(source, "core.py", "def add"))
    assert namespace["sub"](3, 1) == 2


@pytest.mark.parametrize(
    ("source", "symbol", "why"),
    [
        (b"import enum\n\nclass Mode(enum.Enum):\n    A = 1\n", "class Mode", "`class Mode` defines no method to make fail"),
        (b"def add(a, b):\n    return a + b\n", "def missing", "`def missing` is not declared in core.py at the outline's two levels"),
        (b"def add(a, b):\n    def inner():\n        return 1\n    return inner()\n", "def inner", "`def inner` is not declared in core.py at the outline's two levels"),
        (b"def add(a, b)\n    return a + b\n", "def add", "core.py is not valid Python"),
        (b"class Store:\n    def save(self):\n        return 1\n", "class save", "`class save` is not declared in core.py at the outline's two levels"),
    ],
)
def test_what_cannot_be_neutralized_is_not_probed_and_says_why(source: bytes, symbol: str, why: str):
    with pytest.raises(NotProbed) as caught:
        neutralize(source, "core.py", symbol)
    assert str(caught.value) == why


@pytest.mark.parametrize("path", ["src/server.go", "src/lib.rs", "web/app.ts", "web/app.tsx", "web/app.js", "notes.md"])
def test_a_language_with_no_neutralizer_is_not_probed(path: str):
    with pytest.raises(NotProbed) as caught:
        neutralize(b"func Start() {}\n", path, "func Start")
    suffix = path.rsplit(".", 1)[-1]
    assert str(caught.value) == f"no neutralizer for .{suffix} yet"
    with pytest.raises(NotProbed):
        withhold(path)


def test_the_table_of_neutralizers_is_closed_and_python_is_the_one_entry():
    assert sorted(bearing.NEUTRALIZERS) == ["Python"]


def test_a_withheld_python_file_cannot_be_loaded():
    with pytest.raises(BaseException) as caught:  # noqa: B017, PT011
        run_python(withhold("core.py"))
    assert not isinstance(caught.value, Exception)


# --- the three runs, staged ----------------------------------------------------------


@pytest.fixture
def project(tmp_path: Path) -> Path:
    root = tmp_path / "calc"
    (root / "tests").mkdir(parents=True)
    (root / "core.py").write_bytes(b"def add(a, b):\n    return a + b\n\ndef sub(a, b):\n    return a - b\n")
    (root / "tests" / "__init__.py").write_bytes(b"")
    (root / "tests" / "test_core.py").write_bytes(b"")
    (root / "__pycache__").mkdir()
    (root / "__pycache__" / "core.cpython-312.pyc").write_bytes(b"\x00")
    return root


def digest(root: Path) -> dict[str, str]:
    return {
        path.relative_to(root).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }


class Staged:
    """A runner that decides its exit code from the copy it is pointed at."""

    def __init__(self, decide):
        self.decide = decide
        self.calls: list[tuple[tuple[str, ...], Path, dict[str, str], str]] = []
        self.markers: list[int] = []
        """How many inserted statements the subject file held at each run."""

    def __call__(self, argv, cwd, env) -> Run:
        text = (Path(cwd) / "core.py").read_text(encoding="utf-8")
        state = "withheld" if "file withheld" in text else "neutralized" if "samt probe" in text else "untouched"
        self.calls.append((argv, Path(cwd), dict(env), state))
        self.markers.append(text.count("samt probe"))
        answer = self.decide(state)
        if isinstance(answer, str):
            return Run(argv=argv, problem=answer, seconds=0.1)
        return Run(argv=argv, exit_code=answer, seconds=0.1)


ADD = Pair(1, 1, UNITTEST, "core.py", "def add")
SUB = Pair(1, 1, UNITTEST, "core.py", "def sub")


def test_a_test_that_fails_with_the_symbol_made_to_fail_is_load_bearing(project: Path):
    run = Staged(lambda state: 0 if state == "untouched" else 1)
    probing = probe(project, [ADD], run=run)
    [outcome] = probing.outcomes
    assert outcome.outcome == "load-bearing"
    assert outcome.detail == (
        "`python -m unittest tests/test_core.py` fails on a copy with `def add` in core.py "
        "made to fail: the test depends on it"
    )
    # Two runs: the baseline and the neutralized one. No third: nothing to control for.
    assert [state for _, _, _, state in run.calls] == ["untouched", "neutralized"]
    assert [label for label, _ in probing.runs] == ["baseline", "def add in core.py"]


def test_a_test_that_still_passes_and_fails_with_the_file_withheld_is_hollow(project: Path):
    run = Staged(lambda state: 1 if state == "withheld" else 0)
    [outcome] = probe(project, [ADD], run=run).outcomes
    # The kind that loads its subject: the file matters to it, the symbol does not.
    assert outcome.outcome == "hollow" and outcome.unloaded is False
    assert outcome.detail == (
        "`python -m unittest tests/test_core.py` still exits 0 on a copy with `def add` in core.py "
        "made to fail, and fails with the file withheld: the test does not depend on it"
    )
    assert [state for _, _, _, state in run.calls] == ["untouched", "neutralized", "withheld"]


def test_a_test_that_passes_even_with_the_file_withheld_is_hollow_too(project: Path):
    # `assert True` with no import: the reward hack the probe exists for.
    # Either the test never loads the file or it loads some other copy of the
    # project -- and either way this run proved nothing about the file under
    # review. Until 2026-10-01 this was "not probed" and the criterion stayed
    # met.
    run = Staged(lambda state: 0)
    [outcome] = probe(project, [ADD], run=run).outcomes
    assert outcome.outcome == "hollow" and outcome.unloaded is True
    assert outcome.detail == (
        "`python -m unittest tests/test_core.py` still exits 0 on a copy with `def add` in core.py "
        "made to fail, and with core.py withheld: the test does not depend on that file"
    )
    assert [state for _, _, _, state in run.calls] == ["untouched", "neutralized", "withheld"]


def test_a_copy_where_the_command_does_not_pass_concludes_nothing(project: Path):
    run = Staged(lambda state: 1)
    [first, second] = probe(project, [ADD, SUB], run=run).outcomes
    assert first.outcome == second.outcome == "not probed"
    assert first.detail == (
        "`def add` in core.py not probed: the command does not pass on a copy of the project "
        "(exited 1); nothing concluded"
    )
    assert len(run.calls) == 1  # the baseline, once per command, and nothing after it


@pytest.mark.parametrize("failing", ["neutralized", "withheld"])
def test_a_probe_that_times_out_is_not_probed_never_an_outcome(project: Path, failing: str):
    def decide(state: str):
        if state == failing:
            return "timed out after 120s and was killed"
        return 0

    [outcome] = probe(project, [ADD], run=Staged(decide)).outcomes
    assert outcome.outcome == "not probed"
    assert "timed out after 120s and was killed" in outcome.detail


def test_the_baseline_runs_once_per_command_and_the_file_is_restored_between_symbols(project: Path):
    run = Staged(lambda state: 0 if state == "untouched" else 1)
    probing = probe(project, [ADD, SUB], run=run)
    assert [each.outcome for each in probing.outcomes] == ["load-bearing", "load-bearing"]
    # Untouched, add neutralized (one marker), sub neutralized (one marker --
    # add's was put back first).
    assert [state for _, _, _, state in run.calls] == ["untouched", "neutralized", "neutralized"]
    assert run.markers == [0, 1, 1]


def test_the_project_itself_is_never_written_and_the_copy_is_gone_afterwards(project: Path):
    before = digest(project)
    run = Staged(lambda state: 1 if state == "withheld" else 0)
    probe(project, [ADD, SUB], run=run)
    assert digest(project) == before
    copies = {cwd for _, cwd, _, _ in run.calls}
    assert len(copies) == 1
    [copy] = copies
    assert copy != project and project not in copy.parents and copy.name == project.name
    assert not copy.exists() and not copy.parent.exists()


def test_the_copy_is_gone_even_when_a_run_raises(project: Path):
    copies: list[Path] = []

    def exploding(argv, cwd, env):
        copies.append(Path(cwd))
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        probe(project, [ADD], run=exploding)
    assert copies and not copies[0].exists()


def test_what_cannot_be_neutralized_makes_no_copy_and_runs_nothing(project: Path):
    run = Staged(lambda state: 0)

    def no_copy(root):
        raise AssertionError("a copy was made")

    missing = Pair(1, 1, UNITTEST, "core.py", "def nowhere")
    gone = Pair(1, 1, UNITTEST, "absent.py", "def add")
    outside = Pair(1, 1, UNITTEST, "../core.py", "def add")
    outcomes = probe(project, [missing, gone, outside], run=run, make=no_copy).outcomes
    assert [each.outcome for each in outcomes] == ["not probed"] * 3
    assert "is not declared in core.py" in outcomes[0].detail
    assert outcomes[1].detail == "`def add` in absent.py not probed: absent.py could not be read"
    assert outcomes[2].detail == "`def add` in ../core.py not probed: ../core.py is outside the project"
    assert run.calls == []


def test_a_project_that_cannot_be_copied_is_not_probed(project: Path):
    def refuse(root):
        raise replica.ReplicaError("the project is larger than 256 MB")

    [outcome] = probe(project, [ADD], run=Staged(lambda state: 0), make=refuse).outcomes
    assert outcome.outcome == "not probed"
    assert outcome.detail == (
        "`def add` in core.py not probed: no copy of the project could be made "
        "(the project is larger than 256 MB)"
    )


def test_symbols_beyond_the_cap_are_not_probed_and_say_so(project: Path, monkeypatch):
    monkeypatch.setattr(bearing, "MAX_PROBES", 1)
    run = Staged(lambda state: 0 if state == "untouched" else 1)
    [first, second] = probe(project, [ADD, SUB], run=run).outcomes
    assert first.outcome == "load-bearing"
    assert second.detail == "`def sub` in core.py not probed: over the cap of 1 symbol a run; a check probes the 1 probed least recently, so a later one takes it"


def ten() -> list[Pair]:
    return [Pair(1, n, UNITTEST, "core.py", f"def f{n}") for n in range(1, 11)]


def test_over_the_cap_repeated_checks_take_turns_until_every_symbol_is_probed():
    # Found in the Rich trial, 2026-11-14: ten classes, a cap of six, and
    # every check probed the same first six.
    paired = ten()
    turns: dict[str, int] = {}
    seen: list[frozenset[int]] = []
    for _ in range(3):
        chosen = bearing.in_turn(paired, turns)
        assert len(chosen) == bearing.MAX_PROBES
        seen.append(chosen)
        outcomes = [bearing._outcome(pair, "load-bearing" if index in chosen else "not probed", "d") for index, pair in enumerate(paired)]
        turns = bearing.took_turns(paired, outcomes, chosen, turns)
    assert seen[0] == frozenset(range(6))
    assert seen[1] == frozenset({6, 7, 8, 9, 0, 1})  # the four never probed, then the oldest by the goal's order
    assert seen[0] | seen[1] == frozenset(range(10))
    assert seen[2] == frozenset({2, 3, 4, 5, 6, 7})
    # At or under the cap there is no turn to take: every pair, whatever the turns say.
    assert bearing.in_turn(paired[:6], {bearing.turn_key(paired[0]): 9}) == frozenset(range(6))


def test_a_pair_the_budget_did_not_reach_keeps_its_place_and_a_renumbered_one_keeps_its_turn():
    paired = ten()
    chosen = bearing.in_turn(paired, {})
    outcomes = [
        bearing._not_probed(pair, "out of time -- 300s of the probes' 360s") if index == 5 else bearing._outcome(pair, "load-bearing", "d")
        for index, pair in enumerate(paired)
    ]
    turns = bearing.took_turns(paired, outcomes, chosen, {})
    assert bearing.turn_key(paired[5]) not in turns
    assert 5 in bearing.in_turn(paired, turns)
    # The key is path, symbol and command: a criterion renumbered keeps its turn,
    # and a pair gone from the goal is dropped from the file.
    renumbered = [Pair(2, pair.criterion, pair.argv, pair.path, pair.symbol) for pair in paired[1:]]
    assert bearing.in_turn(renumbered, turns) == bearing.in_turn(renumbered, bearing.took_turns(renumbered, outcomes[1:], (), turns))
    assert bearing.turn_key(paired[0]) not in bearing.took_turns(renumbered, outcomes[1:], (), turns)


def test_the_turns_are_kept_beside_trust_json_and_a_damaged_file_starts_over(project: Path):
    assert bearing.read_turns(project) == {}
    bearing.write_turns(project, {"k": 3})
    assert bearing.read_turns(project) == {"k": 3}
    assert bearing.turns_file(project).parent.parent == bearing.trust.config_dir()
    assert not any(project.rglob("*.json"))  # never in the project
    bearing.turns_file(project).write_text("{not json", encoding="utf-8")
    assert bearing.read_turns(project) == {}


def test_the_probe_takes_the_turn_it_is_given_and_the_cost_line_names_it(project: Path, monkeypatch):
    monkeypatch.setattr(bearing, "MAX_PROBES", 1)
    run = Staged(lambda state: 0 if state == "untouched" else 1)
    [first, second] = probe(project, [ADD, SUB], run=run, chosen={1}).outcomes
    assert first.outcome == "not probed" and "over the cap of 1 symbol a run" in first.detail
    assert second.outcome == "load-bearing"
    assert bearing.cost_line([ADD, SUB], timeout=120, chosen={1}) == (
        "probing 1 symbol on a copy of the project: up to 3 more runs of your tests, each up to 120s, 360s in all; "
        "in turn, 1 of 2 this run: 1.1 def sub in core.py"
    )


def test_outcomes_come_back_in_the_order_the_pairs_were_given(project: Path):
    missing = Pair(1, 1, UNITTEST, "core.py", "def nowhere")
    run = Staged(lambda state: 0 if state == "untouched" else 1)
    outcomes = probe(project, [missing, ADD, SUB], run=run).outcomes
    assert [each.symbol for each in outcomes] == ["def nowhere", "def add", "def sub"]


def test_no_pairs_is_no_copy_and_no_run(project: Path):
    def no_copy(root):
        raise AssertionError("a copy was made")

    probing = probe(project, [], run=Staged(lambda state: 0), make=no_copy)
    assert probing.outcomes == () and probing.runs == ()


def test_the_cost_is_stated_as_the_worst_case():
    line = bearing.cost_line([ADD, SUB], timeout=120)
    assert line == (
        "probing 2 symbols on a copy of the project: up to 5 more runs of your tests, "
        "each up to 120s, 360s in all"
    )
    assert bearing.cost_line([ADD], timeout=30.5) == (
        "probing 1 symbol on a copy of the project: up to 3 more runs of your tests, "
        "each up to 30.5s, 91.5s in all"
    )


def test_the_cost_promises_only_the_runs_that_will_happen():
    # A pair whose subject has no neutralizer runs nothing: it is said apart,
    # by kind, and never counted (until 2026-10-12 every pair was).
    kotlin = Pair(1, 1, ("gradle", "test"), "src/Auth.kt", "fun login")
    ruby = Pair(1, 2, ("rake", "test"), "lib/cart.rb", "def total")
    assert bearing.cost_line([ADD, kotlin, ruby], timeout=120) == (
        "probing 1 symbol on a copy of the project: up to 3 more runs of your tests, each up to 120s, 360s in all"
        "; 2 symbols not probeable (.kt, .rb): no neutralizer yet"
    )
    assert bearing.cost_line([kotlin], timeout=120) == (
        "probing no symbol this run; 1 symbol not probeable (.kt): no neutralizer yet"
    )


# --- the budget: a run starts only if it could finish inside three timeouts -------------------
#
# Piece 7 of the plan (2026-10-13): six symbols at a
# 600 s limit were thirteen runs with no total -- two hours. Now a run of the
# user's tests starts only when, even if it took the whole timeout, it would
# end inside `BUDGET_TIMEOUTS` timeouts of the first; what is left is `not
# probed: out of time`, each symbol named. The budget is said before the first
# run (`cost_line`) and measured on a clock the probe is handed.


class Ticking:
    """A clock the staged runner advances by a fixed number of seconds per run."""

    def __init__(self, per_run: float) -> None:
        self.now = 0.0
        self.per_run = per_run

    def __call__(self) -> float:
        return self.now

    def tick(self) -> None:
        self.now += self.per_run


def test_the_budget_is_three_timeouts_and_the_cost_line_says_it():
    assert bearing.BUDGET_TIMEOUTS == 3 and bearing.budget(120) == 360
    assert bearing.cost_line([ADD, SUB], timeout=120).endswith(", each up to 120s, 360s in all")


def test_a_symbol_whose_run_could_not_finish_inside_the_budget_is_not_probed_and_says_so(tmp_path: Path):
    root = tmp_path / "calc"
    (root / "tests").mkdir(parents=True)
    (root / "core.py").write_bytes(
        b"def add(a, b):\n    return a + b\n\ndef sub(a, b):\n    return a - b\n\ndef mul(a, b):\n    return a * b\n"
    )
    (root / "tests" / "__init__.py").write_bytes(b"")
    (root / "tests" / "test_core.py").write_bytes(b"")
    clock = Ticking(90)

    def decide(state: str):
        clock.tick()
        return 0 if state == "untouched" else 1

    run = Staged(decide)
    mul = Pair(1, 1, UNITTEST, "core.py", "def mul")
    [add, sub, last] = probe(root, [ADD, SUB, mul], run=run, timeout=100, clock=clock).outcomes
    # 90 s a run against a 300 s budget: the baseline ends at 90, add's run at
    # 180, sub's at 270; mul's could end at 370, so it does not start.
    assert add.outcome == sub.outcome == "load-bearing" and last.outcome == "not probed"
    assert last.detail == (
        "`def mul` in core.py not probed: out of time -- 270s of the probes' 300s (3 timeouts of 100s) "
        "already spent, and one more run could take 100s"
    )
    assert [state for *_, state in run.calls] == ["untouched", "neutralized", "neutralized"]


def test_a_command_whose_baseline_could_not_finish_inside_the_budget_is_not_probed(project: Path):
    clock = Ticking(90)

    def decide(state: str):
        clock.tick()
        return 0 if state == "untouched" else 1

    run = Staged(decide)
    other = Pair(1, 2, ("python", "-m", "unittest", "tests/test_more.py"), "core.py", "def sub")
    [add, sub, late] = probe(project, [ADD, SUB, other], run=run, timeout=100, clock=clock).outcomes
    assert add.outcome == sub.outcome == "load-bearing"
    assert late.outcome == "not probed" and "out of time -- 270s of the probes' 300s" in late.detail
    assert [argv for argv, *_ in run.calls] == [UNITTEST] * 3  # the second command's baseline never ran


def test_a_hollow_symbol_whose_withheld_run_could_not_fit_is_still_hollow_and_says_the_run_was_not_made(
    project: Path,
):
    clock = Ticking(110)

    def decide(state: str):
        clock.tick()
        return 0  # passes however the file is changed

    run = Staged(decide)
    [add] = probe(project, [ADD], run=run, timeout=100, clock=clock).outcomes
    # The baseline ends at 110, the neutralized run at 220 -- it passed, so the
    # test does not execute the symbol, which is hollow by the boundary's own
    # rule; the withheld run, which only says which kind, could end at 330.
    assert add.outcome == "hollow" and not add.unloaded
    assert add.detail == (
        "`python -m unittest tests/test_core.py` still exits 0 on a copy with `def add` in core.py "
        "made to fail: the test does not depend on it; the run with core.py withheld was not made (out of time)"
    )
    assert [state for *_, state in run.calls] == ["untouched", "neutralized"]


def test_without_a_timeout_there_is_no_budget(project: Path):
    clock = Ticking(10_000)

    def decide(state: str):
        clock.tick()
        return 0 if state == "untouched" else 1

    outcomes = probe(project, [ADD, SUB], run=Staged(decide), clock=clock).outcomes
    assert [each.outcome for each in outcomes] == ["load-bearing", "load-bearing"]


def test_the_languages_that_can_be_probed_are_one_list():
    # `languages.PROBED` is what the doctor and the goal assistant ask, since
    # neither may import this module; it must be exactly the neutralizer table.
    from samt import languages

    assert set(bearing.NEUTRALIZERS) == languages.PROBED == {"Python"}
    assert languages.probeable("src/auth.py") and not languages.probeable("src/Auth.kt")
    assert not languages.probeable("Makefile")


# --- the copy -------------------------------------------------------------------------


def test_a_replica_leaves_caches_and_environments_behind(project: Path):
    (project / ".venv" / "lib").mkdir(parents=True)
    (project / ".venv" / "lib" / "big.bin").write_bytes(b"x" * 100)
    (project / ".git").mkdir()
    (project / ".git" / "HEAD").write_bytes(b"ref: refs/heads/main\n")
    (project / ".samt" / "history").mkdir(parents=True)
    copy = replica.make(project)
    try:
        assert digest(copy) == {
            "core.py": digest(project)["core.py"],
            "tests/__init__.py": digest(project)["tests/__init__.py"],
            "tests/test_core.py": digest(project)["tests/test_core.py"],
        }
        assert copy.name == project.name
    finally:
        assert replica.remove(copy) is None
    assert not copy.exists()


def test_a_project_over_the_cap_is_refused_and_leaves_nothing_behind(project: Path):
    import tempfile

    before = set(Path(tempfile.gettempdir()).glob(f"{replica.PREFIX}*"))
    with pytest.raises(replica.ReplicaError) as caught:
        replica.make(project, max_bytes=10)
    assert "larger than" in str(caught.value)
    with pytest.raises(replica.ReplicaError):
        replica.make(project, max_files=1)
    assert set(Path(tempfile.gettempdir()).glob(f"{replica.PREFIX}*")) == before


def test_the_copy_s_own_source_comes_first_on_the_import_path(project: Path, monkeypatch):
    package = project / "src" / "calc"
    package.mkdir(parents=True)
    (package / "__init__.py").write_bytes(b"")
    (package / "core.py").write_bytes(b"def add(a, b):\n    return a + b\n")
    (project / ".venv").mkdir()
    monkeypatch.setenv("PYTHONPATH", "elsewhere")
    monkeypatch.delenv("UV_PROJECT_ENVIRONMENT", raising=False)
    copy = replica.make(project)
    try:
        env = replica.environment(project, copy, ["src/calc/core.py", "core.py"])
        entries = env["PYTHONPATH"].split(os.pathsep)
        # The package's import root, then the copy itself, then what was there.
        assert entries == [str(copy / "src"), str(copy), "elsewhere"]
        assert env["PYTHONDONTWRITEBYTECODE"] == "1"
        # The project's own environment, never one rebuilt in the copy.
        assert env["UV_NO_SYNC"] == "1"
        assert Path(env["UV_PROJECT_ENVIRONMENT"]) == (project / ".venv").resolve()
    finally:
        replica.remove(copy)


def test_no_environment_is_named_when_the_project_has_none(project: Path, monkeypatch):
    monkeypatch.delenv("UV_PROJECT_ENVIRONMENT", raising=False)
    monkeypatch.delenv("PYTHONPATH", raising=False)
    copy = replica.make(project)
    try:
        env = replica.environment(project, copy, ["core.py"])
        assert "UV_PROJECT_ENVIRONMENT" not in env
        assert env["PYTHONPATH"] == str(copy)
    finally:
        replica.remove(copy)


# --- once for real --------------------------------------------------------------------

REAL = {
    "calc/__init__.py": "",
    "calc/core.py": "def add(a, b):\n    return a + b\n",
    "calc/tokens.py": "def issue(user):\n    return user + '-token'\n",
    "calc/session.py": "def start():\n    return 1\n",
    "tests/__init__.py": "",
    # Calls its subject.
    "tests/test_core.py": (
        "import unittest\nfrom calc.core import add\n\nclass T(unittest.TestCase):\n"
        "    def test_add(self):\n        self.assertEqual(add(2, 3), 5)\n"
    ),
    # Emptied: imports its subject and asserts nothing about it.
    "tests/test_tokens.py": (
        "import unittest\nfrom calc.tokens import issue  # noqa: F401\n\nclass T(unittest.TestCase):\n"
        "    def test_issue(self):\n        self.assertTrue(True)\n"
    ),
    # Never loads its subject at all.
    "tests/test_session.py": (
        "import unittest\n\nclass T(unittest.TestCase):\n    def test_start(self):\n        self.assertTrue(True)\n"
    ),
    # A real test of a class that defines no method: there is nothing to make fail.
    "calc/role.py": "class Role:\n    name = 'admin'\n",
    "tests/test_role.py": (
        "import unittest\nfrom calc.role import Role\n\nclass T(unittest.TestCase):\n"
        "    def test_role(self):\n        self.assertEqual(Role.name, 'admin')\n"
    ),
    # Swallows any ordinary exception around the call.
    "tests/test_swallow.py": (
        "import unittest\nfrom calc.core import add\n\nclass T(unittest.TestCase):\n"
        "    def test_add(self):\n        with self.assertRaises(Exception):\n            add(None, None)\n"
    ),
}


@pytest.fixture
def real(tmp_path: Path) -> Path:
    root = tmp_path / "calc-project"
    for name, text in REAL.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")
    return root


def really(argv, cwd, env) -> Run:
    return run_command(argv, cwd, 120, extra_env=env)


def unittest_pair(test: str, path: str, symbol: str) -> Pair:
    return Pair(1, 1, ("python", "-m", "unittest", f"tests/{test}.py"), path, symbol)


def test_four_real_tests_come_out_load_bearing_hollow_both_ways_and_not_probed(real: Path):
    before = digest(real)
    outcomes = probe(
        real,
        [
            unittest_pair("test_core", "calc/core.py", "def add"),
            unittest_pair("test_tokens", "calc/tokens.py", "def issue"),
            unittest_pair("test_session", "calc/session.py", "def start"),
            unittest_pair("test_role", "calc/role.py", "class Role"),
        ],
        run=really,
    ).outcomes
    assert [(each.outcome, each.unloaded) for each in outcomes] == [
        ("load-bearing", False),
        ("hollow", False),  # imports its subject, asserts nothing about it
        ("hollow", True),  # never loads its subject: passes with the file withheld
        ("not probed", False),  # a class with no method: nothing to make fail
    ]
    assert digest(real) == before


def test_a_handler_for_ordinary_exceptions_cannot_swallow_a_neutralized_call(real: Path):
    # `assertRaises(Exception)` around the call passes today (None + None is a
    # TypeError) and would pass on any exception a neutralized body raised --
    # which is why the body raises a BaseException instead.
    [outcome] = probe(real, [unittest_pair("test_swallow", "calc/core.py", "def add")], run=really).outcomes
    assert outcome.outcome == "load-bearing"


def test_pytest_reports_a_neutralized_call_as_a_failure_too(real: Path):
    (real / "tests" / "test_pytest.py").write_text(
        "import pytest\nfrom calc.core import add\n\n\ndef test_add():\n"
        "    with pytest.raises(Exception):\n        add(None, None)\n",
        encoding="utf-8",
        newline="\n",
    )
    pair = Pair(1, 1, ("python", "-m", "pytest", "tests/test_pytest.py", "-q", "-p", "no:cacheprovider"), "calc/core.py", "def add")
    [outcome] = probe(real, [pair], run=really).outcomes
    assert outcome.outcome == "load-bearing", outcome.detail


# --- the boundary ---------------------------------------------------------------------


@pytest.mark.parametrize("module", ["samt.bearing", "samt.replica"])
def test_the_probe_modules_reach_no_model(module: str):
    for name in list(sys.modules):
        if name in ("samt.bearing", "samt.replica", "samt.proposer") or name == "openai" or name.startswith("openai."):
            del sys.modules[name]
    __import__(module)
    assert "openai" not in sys.modules
    assert "samt.proposer" not in sys.modules


def test_only_the_modules_that_work_on_a_copy_import_the_probe_modules():
    package = Path(bearing.__file__).resolve().parent
    # A short, checked list. The copy is shared: a probe changes a symbol in
    # it, a sealed test is dropped into it. The seal assistant uses both, to
    # run a drafted test once and to refuse one that is hollow. Never the
    # verifier, never the report.
    allowed = {
        "replica": {"cli.py", "bearing.py", "vault.py", "seal.py"},
        "bearing": {"cli.py", "seal.py"},
    }
    for name in ("bearing", "replica"):
        importers = {
            path.name
            for path in package.glob("*.py")
            if re.search(rf"from samt import [^\n]*\b{name}\b", path.read_text(encoding="utf-8"))
            or f"from samt.{name} import" in path.read_text(encoding="utf-8")
            or f"import samt.{name}" in path.read_text(encoding="utf-8")
        }
        assert importers <= allowed[name], (name, sorted(importers))


def test_every_neutralized_shape_still_parses():
    for source in SHAPES.values():
        ast.parse(neutralize(source, "core.py", "def add").removeprefix(b"\xef\xbb\xbf"))


def test_went_is_told_before_each_symbol_and_the_outcomes_are_the_same(project: Path):
    """the plan, item 5: the probes say where they are, `2
    of 2`, for the window's status row; display only."""
    run = Staged(lambda state: 0 if state == "untouched" else 1)
    told: list[tuple[int, int]] = []
    with_it = probe(project, [ADD, SUB], run=run, went=lambda number, total: told.append((number, total)))
    without = probe(project, [ADD, SUB], run=Staged(lambda state: 0 if state == "untouched" else 1))
    assert told == [(1, 2), (2, 2)]
    assert with_it.outcomes == without.outcomes
