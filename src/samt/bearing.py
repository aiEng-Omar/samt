"""Load-bearing probes: does a passing test depend on the symbol its criterion names?

A passing `test_passes` check says a command exited 0. It does not say the test
depends on the thing the criterion is about: a test can be emptied and still
pass. A probe asks the question on a throwaway copy of the project (`replica.py`):
make the symbol fail whenever it runs, run the command again, see whether the
test notices. This module makes the probes and decides nothing -- it returns
outcomes, and `verifier.discount` is where a hollow one reaches a verdict
(UNVERIFIED, never CONTRADICTED). docs/boundaries/probe.md is the contract;
the four decisions it records live here as code.

**The subject is the one the line states** (`pairs`). A command is paired with
a symbol only when the criterion's own line quotes both: `` `pytest
tests/test_auth.py` passes and `src/auth.py` defines `def login` ``. Read by
`models.symbol_anchors`, with no model. Nothing is inferred from a sibling line.

**Neutralize by making the symbol fail, never by deleting or emptying it**
(`neutralize`). Delete a symbol and every import of it breaks, so every test
fails for the wrong reason and a hollow test reads as load-bearing. Replace its
body and a compiled language breaks the same way. So the body's first statement
*becomes* an unconditional failure and the rest of the body stays: the name
resolves, the file still parses, any execution of the symbol fails. In Python
the failure is a `BaseException`, which a test's own `pytest.raises(Exception)`
cannot turn into a pass. What this measures is "the test executes the symbol",
not "the test asserts on its result" -- the weaker claim, and the one code can
defend. `NEUTRALIZERS` is a closed table by language: Python today.

**A test that still passes with its symbol made to fail is hollow** (`probe`).
Three kinds of run. *Baseline*, once per command: the untouched copy must exit
0, or the copy is not a faithful place to ask. *Neutralized*, once per symbol: a
failure means the test executes the symbol -- load-bearing; a pass means it does
not -- hollow. *Withheld*, only when the neutralized run passed: the whole
subject file is made unloadable, to say which kind of hollow. A failure now
means the test loads the file and ignores the symbol. A pass means that on the
copy it does not depend on the file at all (`Probed.unloaded`) -- the test
emptied to `assert True` with its import gone, the reward hack this module
exists for. Until 2026-10-01 that last case was `not probed`, because a test
that loads some *other* copy of the project looks the same from here; but
either way the run proved nothing about the file under review, and a paired
line that cannot be shown to depend on its subject is not met. The price is
said in docs/guide.md: a test that reaches its subject by a path the copy cannot
intercept reads hollow, and the way out is to unpair the line.

**A probe that errors or times out is not an outcome.** `not probed`, with the
reason, and the verdict stays where the verifier left it.

Nothing here spawns a process itself: `probe` is handed a `run` callable, which
`cli.py` builds from `verifier.run_command`, so the confinement rules of
"Command execution" hold for every run and a test can stage any combination.
No LLM anywhere in this module, and the verifier does not import it.
"""

import ast
import hashlib
import json
import os
import time
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from samt import languages, replace_file, replica, trust
from samt.models import (
    ClaimResult,
    Inputs,
    Probed,
    TestPassesEvidence,
    Verdict,
    bare_name,
    symbol_anchors,
)

MAX_PROBES = 6
"""Symbols probed per run. Each costs up to two more runs of the user's tests;
beyond this a symbol is `not probed` and says so. With more pairs than this,
the run probes the ones probed least recently (`in_turn`), so repeated
checks reach every one (since 2026-11-14, from the Rich trial: ten classes,
and every check probed the same first six)."""

OVER_THE_CAP = "over the cap of {cap} {noun} a run; a check probes the {cap} probed least recently, so a later one takes it"
"""Why a pair outside this run's turn was not probed."""

OUT_OF_TIME = "out of time"
"""How a budget's `not probed` detail begins after the colon: such a pair
was chosen and not reached, so it keeps its place at the front (`took_turns`)."""

TURNS = "probe-turns"
"""The directory beside trust.json where each project's turns are kept, one
small JSON file per project, written only for a goal with more pairs than
`MAX_PROBES`: each pair's stamp from the last run that probed it. Never in the repo,
never read by the verifier, never a verdict: it only orders which symbols
the next run looks at."""

BUDGET_TIMEOUTS = 3
"""The wall time every probe run of one `probe` may take together, in
timeouts of the user's command (`budget`). A run of the user's tests starts
only when, even if it took the whole timeout, it would end inside the budget;
what is left is `not probed: out of time`, each symbol named. Three: a
baseline and one symbol's two runs at the timeout, so a suite that takes the
whole limit still gets one answer, and never the worst case the audit of
2026-10-07 found -- `MAX_PROBES` symbols at a 600 s limit was thirteen runs
and two hours, with no total anywhere (piece 7 of
the plan). The budget is said before the first run
(`cost_line`) and the clock starts after the copy is made: it bounds the
runs, which is what the line promises."""


def budget(timeout: float) -> float:
    """Seconds every probe run of one round may take together."""
    return BUDGET_TIMEOUTS * timeout

STATEMENT = 'raise BaseException("samt probe: neutralized")'
"""What a neutralized Python body starts with. A `BaseException`: neither
`except Exception` nor `pytest.raises(Exception)` nor `assertRaises(Exception)`
catches it, and both pytest and unittest report it as a failed test."""

WITHHELD = 'raise BaseException("samt probe: file withheld")\n'
"""A whole Python file, withheld: anything that loads it fails."""


class NotProbed(Exception):
    """Why a symbol could not be probed. The message completes the sentence
    "`def login` in src/auth.py not probed: ..."."""


@dataclass(frozen=True)
class Pair:
    """A command the goal pairs with a symbol, on one criterion's line."""

    phase: int
    criterion: int
    argv: tuple[str, ...]
    path: str
    symbol: str


@dataclass(frozen=True)
class Probing:
    """What one round of probes found, and every run it made."""

    outcomes: tuple[Probed, ...] = ()
    """One per pair, in the order the pairs were given."""

    runs: tuple[tuple[str, Any], ...] = ()
    """(what the run was probing, the `verifier.Run`) for the ledger: every
    run of the user's tests is recorded, whoever asked for it."""

    notes: tuple[str, ...] = ()
    """A copy that could not be removed, said so the user can delete it."""


RunFn = Callable[[tuple[str, ...], Path, Mapping[str, str]], Any]
"""Run `argv` with the given directory as `cwd` and the given extra
environment; return a `verifier.Run`. `cli.py` passes `verifier.run_command`."""


# --- pairing ----------------------------------------------------------------------


def pairs(results: Sequence[ClaimResult], inputs: Inputs) -> list[Pair]:
    """Every (command, symbol) the goal pairs, for the commands that passed.

    A pair exists only where a VERIFIED claim carries a `test_passes` check
    that passed *and* the criterion that claim is about quotes a symbol on
    its own line. Each pair once, in claim order.
    """
    found: list[Pair] = []
    for result in results:
        if result.verdict is not Verdict.VERIFIED:
            continue
        claim = result.claim
        criterion = inputs.phases[claim.phase - 1].criteria[claim.criterion - 1]
        anchors = symbol_anchors(criterion)
        for check in result.checks:
            if not check.ok or not isinstance(check.evidence, TestPassesEvidence):
                continue
            for path, symbol in anchors:
                pair = Pair(claim.phase, claim.criterion, check.evidence.argv, path.as_posix(), symbol)
                if pair not in found:
                    found.append(pair)
    return found


def cost_line(pairs: Sequence[Pair], timeout: float, chosen: Collection[int] | None = None) -> str:
    """What to say before the first probe run: how many more runs of the
    user's tests may follow, at worst -- a baseline per command, then a
    neutralized run and a withheld one per symbol. Only the symbols that
    will be probed are promised: a pair whose subject's language has no
    neutralizer (`languages.probeable`) runs nothing and is said apart, by
    kind, so the line never promises runs that will not happen (until
    2026-10-12 it counted every pair). The total is the budget (`budget`,
    since 2026-10-13): no run starts that could end past it.

    `chosen` is this run's turn (`in_turn`), the first `MAX_PROBES` when
    None; with more pairs than the cap the line names the ones this run
    probes, in the goal's order (`in turn, 6 of 10: 1.1 def a in x.py, ...`)."""
    turn = in_turn(pairs, {}) if chosen is None else frozenset(chosen)
    considered = [pair for index, pair in enumerate(pairs) if index in turn]
    probed = [pair for pair in considered if languages.probeable(pair.path)]
    skipped = [pair for pair in considered if not languages.probeable(pair.path)]
    commands = len({pair.argv for pair in probed})
    runs = commands + 2 * len(probed)
    noun = "symbol" if len(probed) == 1 else "symbols"
    if probed:
        line = (
            f"probing {len(probed)} {noun} on a copy of the project: "
            f"up to {runs} more runs of your tests, each up to {timeout:g}s, {budget(timeout):g}s in all"
        )
    else:
        line = "probing no symbol this run"
    if skipped:
        kinds = sorted({_suffix(pair.path) for pair in skipped})
        plural = "symbol" if len(skipped) == 1 else "symbols"
        line += f"; {len(skipped)} {plural} not probeable ({', '.join(kinds)}): no neutralizer yet"
    if len(pairs) > len(considered):
        named = ", ".join(f"{pair.phase}.{pair.criterion} {pair.symbol} in {pair.path}" for pair in considered)
        line += f"; in turn, {len(considered)} of {len(pairs)} this run: {named}"
    return line


# --- turns ------------------------------------------------------------------------


def turn_key(pair: Pair) -> str:
    """The pair as the turns file names it: path, symbol and command, so a
    renumbered criterion keeps its place."""
    return "\x1f".join((pair.path, pair.symbol, *pair.argv))


def in_turn(pairs: Sequence[Pair], turns: Mapping[str, int]) -> frozenset[int]:
    """The indexes of the pairs this run probes: the `MAX_PROBES` probed
    least recently (`turns`: each pair's stamp from the last run that
    probed it, `took_turns`; never probed comes first), ties in the goal's
    order. Every pair when there
    are no more than the cap."""
    order = sorted(range(len(pairs)), key=lambda index: (turns.get(turn_key(pairs[index]), -1), index))
    return frozenset(order[:MAX_PROBES])


def took_turns(pairs: Sequence[Pair], outcomes: Sequence[Probed], chosen: Collection[int], turns: Mapping[str, int]) -> dict[str, int]:
    """The turns after this run: every chosen pair stamped with a number
    above every stamp so far, in the order `in_turn` ranked them (least
    recent first), so the turns go round the goal rather than back to its
    top; except one the budget did not reach (`OUT_OF_TIME`), which keeps
    its place at the front. A pair no longer in the goal is dropped."""
    stamp = max(turns.values(), default=-1) + 1
    present = {turn_key(pair) for pair in pairs}
    kept = {key: value for key, value in turns.items() if key in present}
    for index in sorted(chosen, key=lambda index: (turns.get(turn_key(pairs[index]), -1), index)):
        each = outcomes[index]
        if each.outcome == "not probed" and f"not probed: {OUT_OF_TIME}" in each.detail:
            continue
        kept[turn_key(pairs[index])] = stamp
        stamp += 1
    return kept


def turns_file(root: Path) -> Path:
    """Where `root`'s turns are kept: beside trust.json, keyed by the
    project's path as the trust file keys it."""
    digest = hashlib.sha256(trust.key(root).encode("utf-8")).hexdigest()[:16]
    return trust.config_dir() / TURNS / f"{digest}.json"


def read_turns(root: Path) -> dict[str, int]:
    """The turns kept for `root`; empty when there are none or the file
    does not read as turns (the next run then starts from the goal's order)."""
    try:
        data = json.loads(turns_file(root).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict) or not isinstance(data.get("turns"), dict):
        return {}
    return {key: value for key, value in data["turns"].items() if isinstance(key, str) and type(value) is int}


def write_turns(root: Path, turns: Mapping[str, int]) -> None:
    """Keep `root`'s turns, whole or not at all. Raises OSError."""
    path = turns_file(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_name(path.name + ".partial")
    partial.write_text(json.dumps({"project": trust.key(root), "turns": dict(turns)}, sort_keys=True), encoding="utf-8")
    replace_file(partial, path)


def _suffix(path: str) -> str:
    name = path.rsplit("/", 1)[-1]
    return "." + name.rsplit(".", 1)[-1] if "." in name else name


# --- neutralizing -----------------------------------------------------------------


def neutralize(source: bytes, path: str, symbol: str) -> bytes:
    """`source` with `symbol` made to fail whenever it runs. Raises `NotProbed`
    when the file's language has no neutralizer or the symbol cannot be
    neutralized without breaking the file."""
    return _neutralizer(path)[0](source, path, symbol)


def withhold(path: str) -> bytes:
    """A stand-in for the whole file that fails whoever loads it. Raises
    `NotProbed` when the file's language has no neutralizer."""
    return _neutralizer(path)[1]


def _neutralizer(path: str) -> tuple[Callable[[bytes, str, str], bytes], bytes]:
    language = languages.for_path(path)
    name = language.name if language is not None else None
    if name not in NEUTRALIZERS:
        suffix = path.rsplit("/", 1)[-1].rsplit(".", 1)[-1] if "." in path.rsplit("/", 1)[-1] else path
        raise NotProbed(f"no neutralizer for .{suffix} yet")
    return NEUTRALIZERS[name]


_BOM = b"\xef\xbb\xbf"
_FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)


def _python(source: bytes, path: str, symbol: str) -> bytes:
    """Insert `STATEMENT` as the first statement of every definition `symbol`
    names, at the outline's two levels: a module-level function, a method of
    a module-level class, or -- for a class -- every method it defines.

    The original text is left where it was. A body on its own lines gets one
    new line above it at the body's indentation; a body on the header's line
    (`def f(): return 1`) gets the statement and `; ` in front of it. Offsets
    are `ast`'s, which counts columns in UTF-8 bytes, so the edit is made on
    bytes; line endings and a byte order mark are kept as they were.
    """
    marked = source.startswith(_BOM)
    body = source[len(_BOM) :] if marked else source
    try:
        tree = ast.parse(body)
    except (SyntaxError, ValueError, RecursionError):
        raise NotProbed(f"{path} is not valid Python") from None

    lines = body.splitlines(keepends=True)
    statement = STATEMENT.encode("utf-8")
    edits: list[tuple[int, int | None, bytes]] = []  # (line index, column or None for a new line, text)
    for function in _targets(tree, path, symbol):
        first = function.body[0]
        # A decorated inner definition starts at its decorator's line, which
        # `lineno` does not say.
        line_number = min([first.lineno, *(each.lineno for each in getattr(first, "decorator_list", []))])
        line = lines[line_number - 1]
        stripped = line.lstrip(b" \t")
        indent = line[: len(line) - len(stripped)]
        before = line[: first.col_offset] if line_number == first.lineno else indent
        if before.strip():
            # The body shares the header's line: only simple statements can
            # stand there, so `; ` joins one more in front of them.
            edits.append((line_number - 1, first.col_offset, statement + b"; "))
        else:
            edits.append((line_number - 1, None, indent + statement + _eol(line)))

    # Bottom up, so an edit never moves a line another edit names.
    for index, column, text in sorted(edits, key=lambda edit: (edit[0], edit[1] or 0), reverse=True):
        if column is None:
            lines.insert(index, text)
        else:
            lines[index] = lines[index][:column] + text + lines[index][column:]
    rewritten = b"".join(lines)
    try:
        ast.parse(rewritten)
    except (SyntaxError, ValueError, RecursionError):
        raise NotProbed(f"`{symbol}` in {path} could not be made to fail and still parse") from None
    return (_BOM if marked else b"") + rewritten


def _targets(tree: ast.Module, path: str, symbol: str) -> list[ast.FunctionDef | ast.AsyncFunctionDef]:
    """The function definitions to neutralize for `symbol`: `def login` and
    `async def login` name functions and methods called `login`; `class Store`
    names every method `Store` defines; a bare `login` names whichever is
    there."""
    words = symbol.split()
    name = bare_name(symbol)
    wants_class = words[0] == "class"
    wants_function = "def" in words[:-1]
    found: list[ast.FunctionDef | ast.AsyncFunctionDef] = []
    for node in tree.body:
        if isinstance(node, _FUNCTIONS):
            if node.name == name and not wants_class:
                found.append(node)
        elif isinstance(node, ast.ClassDef):
            methods = [child for child in node.body if isinstance(child, _FUNCTIONS)]
            if node.name == name and not wants_function:
                if not methods:
                    raise NotProbed(f"`class {name}` defines no method to make fail")
                found.extend(methods)
            elif not wants_class:
                found.extend(method for method in methods if method.name == name)
    if not found:
        raise NotProbed(f"`{symbol}` is not declared in {path} at the outline's two levels")
    return found


def _eol(line: bytes) -> bytes:
    if line.endswith(b"\r\n"):
        return b"\r\n"
    if line.endswith(b"\r"):
        return b"\r"
    return b"\n"


NEUTRALIZERS: dict[str, tuple[Callable[[bytes, str, str], bytes], bytes]] = {
    "Python": (_python, WITHHELD.encode("utf-8")),
}
"""By `languages.Language.name`: how to make a symbol fail, and what a withheld
file holds. A closed table, like `models.RUNNERS`: a language enters with a test
that ran against its real toolchain, never by pattern. The shapes for
JavaScript, TypeScript, Go and Rust are in the ideas list with their traps."""


# --- the three runs ---------------------------------------------------------------


def probe(
    root: Path,
    pairs: Sequence[Pair],
    *,
    run: RunFn,
    make: Callable[[Path], Path] = replica.make,
    remove: Callable[[Path], str | None] = replica.remove,
    timeout: float | None = None,
    clock: Callable[[], float] = time.monotonic,
    went: Callable[[int, int], None] | None = None,
    chosen: Collection[int] | None = None,
) -> Probing:
    """Probe every pair on one copy of the project and say what each found.

    The project is read, never written: the neutralized and withheld files
    are written into the copy, the original bytes are put back after each
    symbol, and the copy is removed in a `finally`. What cannot be probed
    costs nothing -- a pair is neutralized in memory first, and when none
    can be, no copy is made and nothing runs.

    `timeout` is the limit each run of the user's command gets, and sets
    the budget for all of them (`budget`): a run starts only if, taking the
    whole timeout, it would still end inside it, measured on `clock` from
    the moment the copy is ready. None is no budget. The caller runs the
    command with the same limit; this module only counts.

    `went(number, total)` is told before each symbol is probed, for a screen
    that says where the probes are (the plan, item 5);
    display only, and the outcomes are the same with it or without.

    `chosen` is this run's turn (`in_turn`): a pair outside it is `not
    probed` (`OVER_THE_CAP`). None is the first `MAX_PROBES`, in order.
    """
    base = Path(root)
    turn = in_turn(pairs, {}) if chosen is None else frozenset(chosen)
    outcomes: dict[int, Probed] = {}
    ready: list[tuple[int, Pair, bytes, bytes, bytes]] = []
    for index, pair in enumerate(pairs):
        try:
            if index not in turn:
                noun = "symbol" if MAX_PROBES == 1 else "symbols"
                raise NotProbed(OVER_THE_CAP.format(cap=MAX_PROBES, noun=noun))
            original = _read(base, pair.path)
            ready.append(
                (index, pair, original, neutralize(original, pair.path, pair.symbol), withhold(pair.path))
            )
        except NotProbed as exc:
            outcomes[index] = _not_probed(pair, str(exc))

    runs: list[tuple[str, Any]] = []
    notes: list[str] = []
    if ready:
        try:
            copy = make(base)
        except replica.ReplicaError as exc:
            for index, pair, *_ in ready:
                outcomes[index] = _not_probed(pair, f"no copy of the project could be made ({exc})")
        else:
            try:
                _probe_copy(base, copy, ready, run, outcomes, runs, _Budget(timeout, clock), went)
            finally:
                note = remove(copy)
                if note:
                    notes.append(note)
    return Probing(
        outcomes=tuple(outcomes[index] for index in range(len(pairs))),
        runs=tuple(runs),
        notes=tuple(notes),
    )


class _Budget:
    """The clock the runs of one round are held against: started when the
    copy is ready, asked before every run whether one more could end inside
    the budget. With no timeout there is no budget and every run fits."""

    def __init__(self, timeout: float | None, clock: Callable[[], float]) -> None:
        self.timeout = timeout
        self.clock = clock
        self.started = clock()

    @property
    def spent(self) -> float:
        return self.clock() - self.started

    def room(self) -> bool:
        """Could one more run, taking the whole timeout, end inside the budget?"""
        return self.timeout is None or self.spent + self.timeout <= budget(self.timeout)

    def out_of_time(self) -> str:
        """Why a run was not started, completing "not probed: ..."."""
        assert self.timeout is not None
        return (
            f"{OUT_OF_TIME} -- {self.spent:g}s of the probes' {budget(self.timeout):g}s "
            f"({BUDGET_TIMEOUTS} timeouts of {self.timeout:g}s) already spent, "
            f"and one more run could take {self.timeout:g}s"
        )


def _probe_copy(
    root: Path,
    copy: Path,
    ready: list[tuple[int, Pair, bytes, bytes, bytes]],
    run: RunFn,
    outcomes: dict[int, Probed],
    runs: list[tuple[str, Any]],
    held: _Budget,
    went: Callable[[int, int], None] | None = None,
) -> None:
    commands: list[tuple[str, ...]] = []
    number = 0
    for _, pair, *_ in ready:
        if pair.argv not in commands:
            commands.append(pair.argv)
    for argv in commands:
        group = [each for each in ready if each[1].argv == argv]
        if not held.room():
            for index, pair, *_ in group:
                outcomes[index] = _not_probed(pair, held.out_of_time())
            continue
        env = replica.environment(root, copy, [pair.path for _, pair, *_ in group])

        baseline = run(argv, copy, env)
        runs.append(("baseline", baseline))
        if baseline.problem is not None or baseline.exit_code != 0:
            why = (
                f"the command does not pass on a copy of the project ({_said(baseline)}); "
                "nothing concluded"
            )
            for index, pair, *_ in group:
                outcomes[index] = _not_probed(pair, why)
            continue

        for index, pair, original, neutralized, withheld in group:
            if not held.room():
                outcomes[index] = _not_probed(pair, held.out_of_time())
                continue
            number += 1
            if went is not None:
                went(number, len(ready))
            target = copy / pair.path
            try:
                outcomes[index] = _probe_one(
                    pair, target, neutralized, withheld, lambda: run(argv, copy, env), runs, held
                )
            except OSError as exc:
                outcomes[index] = _not_probed(pair, f"the copy could not be written ({exc.strerror or exc})")
            finally:
                try:
                    target.write_bytes(original)
                except OSError:
                    pass  # the copy is about to be removed; the project was never touched


def _probe_one(
    pair: Pair,
    target: Path,
    neutralized: bytes,
    withheld: bytes,
    run: Callable[[], Any],
    runs: list[tuple[str, Any]],
    held: _Budget,
) -> Probed:
    command = " ".join(pair.argv)
    subject = f"`{pair.symbol}` in {pair.path}"

    target.write_bytes(neutralized)
    changed = run()
    runs.append((f"{pair.symbol} in {pair.path}", changed))
    if changed.problem is not None:
        return _not_probed(pair, f"the run with it made to fail {changed.problem}")
    if changed.exit_code != 0:
        return _outcome(
            pair, "load-bearing", f"`{command}` fails on a copy with {subject} made to fail: the test depends on it"
        )

    if not held.room():
        # The neutralized run passed, so the test does not execute the
        # symbol: hollow, by the rule above. The withheld run only says which
        # kind, and there is no time left to ask; the finding is kept, the
        # unasked question said.
        return _outcome(
            pair,
            "hollow",
            f"`{command}` still exits 0 on a copy with {subject} made to fail: the test does not depend on it; "
            f"the run with {pair.path} withheld was not made (out of time)",
        )
    target.write_bytes(withheld)
    gone = run()
    runs.append((f"{pair.path} withheld", gone))
    if gone.problem is not None:
        return _not_probed(pair, f"the run with {pair.path} withheld {gone.problem}")
    if gone.exit_code != 0:
        return _outcome(
            pair,
            "hollow",
            f"`{command}` still exits 0 on a copy with {subject} made to fail, "
            "and fails with the file withheld: the test does not depend on it",
        )
    # It never needed the file: whether it loads nothing or loads some other
    # copy of the project, this run proved nothing about the one under review.
    return _outcome(
        pair,
        "hollow",
        f"`{command}` still exits 0 on a copy with {subject} made to fail, "
        f"and with {pair.path} withheld: the test does not depend on that file",
        unloaded=True,
    )


def _read(root: Path, path: str) -> bytes:
    """The subject file's bytes, from the project, confined to it."""
    try:
        base = root.resolve()
        target = (base / path).resolve()
    except (OSError, ValueError):
        raise NotProbed(f"{path} could not be read") from None
    if target != base and base not in target.parents:
        raise NotProbed(f"{path} is outside the project")
    try:
        return target.read_bytes()
    except OSError:
        raise NotProbed(f"{path} could not be read") from None


def _said(run: Any) -> str:
    return run.problem if run.problem is not None else f"exited {run.exit_code}"


def _outcome(pair: Pair, outcome: str, detail: str, *, unloaded: bool = False) -> Probed:
    return Probed(
        phase=pair.phase,
        criterion=pair.criterion,
        argv=pair.argv,
        path=pair.path,
        symbol=pair.symbol,
        outcome=outcome,  # type: ignore[arg-type]
        unloaded=unloaded,
        detail=detail,
    )


def _not_probed(pair: Pair, why: str) -> Probed:
    return _outcome(pair, "not probed", f"`{pair.symbol}` in {pair.path} not probed: {why}")


COMMIT_QUICK = "a commit stays quick; the closed loop and shift+c probe it"
"""Why the pre-commit's run probes nothing (2026-11-21, the walkthrough of
the automation steps: every commit in Automatic mode said `up to 7 more
runs ... 360s`)."""


def skipped(pairs: Sequence[Pair], why: str) -> Probing:
    """A round that runs nothing: every pair `not probed` with `why`. Nothing
    is copied, run, or kept, the probes' turns included."""
    return Probing(outcomes=tuple(_not_probed(pair, why) for pair in pairs))
