"""The heart: evidence is checked against disk, and verdicts are issued here.

No LLM in this module's import graph — not the SDK, not `proposer.py`. A test
asserts it. Everything below is a file read, a string comparison, or — only
when the caller hands in a `CommandRunner` — one allowlisted command run under
a timeout. The model's only contribution reached this module as data (a
`Claim`) and is never consulted about the outcome.

Three rules decide a verdict:

**Conjunction.** Every piece of evidence must pass for VERIFIED. A claim is only
as strong as its weakest evidence, so one failed check sinks the claim.

**Inconclusive is not false.** A check that could not be made at all — a
command with no runner, a binary not on PATH, a timeout, an environment failure
like `No module named pytest` — fails the claim to UNVERIFIED and stops there:
it never reaches the join below. So does a command that failed once and passed
when run again (`run_with_retry`): a flaky test is not knowing, and not
knowing is not proof of a lie.

**Contradiction.** A conclusively failed claim is CONTRADICTED — rather than
UNVERIFIED — when PROJECT_STATE.md already listed that work as done. The join
between a claim and a "Done" line is made here, in code, off the evidence path:
path-shaped tokens are pulled out of the done line and compared component-wise
against the paths the claim's evidence names. `models.py` written in prose
matches evidence about `src/samt/models.py`; it never matches
`tests/test_models.py`. For `test_passes` the paths are the path-shaped tokens
of its argv, so a Done line naming `tests/test_core.py` is contradicted by
`python -m unittest tests/test_core.py` failing — and "tests pass", naming no
file, is not.

That join is deliberately narrow. A done line naming no file at all ("tests pass
offline") cannot be contradicted, and its failing claim stays UNVERIFIED. The
alternatives were worse: prose similarity between a model-written statement and a
done line is a threshold nobody can defend, and letting the proposer tag its own
claims would hand the model a switch that silently disarms CONTRADICTED — the one
verdict the product exists for. Under-reporting is the safe direction; a false
CONTRADICTED accuses the user of lying about their own project.

Running a command
-----------------
`test_passes` is the only evidence that executes anything, and only through a
`CommandRunner` — which only `--run-tests` constructs. The command was already
shaped by `models.py` (argv tuple, ASCII tokens, allowlisted runner, no `..`, no
absolute path); this module re-checks every one of those before running, then
adds what needs a root: every path-shaped part of every token must resolve
inside the project, `cwd` is the project root, `argv[0]` is resolved with
`programs.find` -- PATH's own folders, never the current one (L2) -- the child's environment loses every provider key name in
`providers.KEY_NAMES` and every `SAMT_*` variable, stdin is closed, output is captured (never streamed — stdout
carries the report and nothing else), and on timeout the whole process tree is
killed before the pipes are drained. That last point is not optional: on
Windows `communicate()` blocks until every holder of the pipe exits, and every
allowlisted runner spawns a grandchild.

Running the tests is running the project's code. Nothing here pretends
otherwise — see docs/boundaries/commands.md.
"""

import os
import re
import signal
import subprocess
import time
from collections.abc import Collection, Mapping, Sequence
from datetime import datetime, timezone
from dataclasses import dataclass, replace
from pathlib import Path, PurePosixPath
from typing import Protocol

from samt import programs
from samt.loader import casefolds
from samt.providers import KEY_NAMES
from samt.models import (
    COMMAND_TIMEOUT,  # noqa: F401  re-exported: the default limit, read from here by the runner's callers
    AnyEvidence,
    Claim,
    ClaimResult,
    ContainsEvidence,
    EvidenceCheck,
    FileExistsEvidence,
    Probed,
    ProjectState,
    SealedTestEvidence,
    TestPassesEvidence,
    Verdict,
    path_tokens,
    runner_of,
    same_tail,  # noqa: F401  re-exported: the join's rule, read from here by views.py
    token_problem,
)


def verify(
    claims: list[Claim],
    state: ProjectState,
    root: Path = Path("."),
    runner: "CommandRunner | None" = None,
    sealed: "SealedRunner | None" = None,
) -> list[ClaimResult]:
    """Verify every claim against the files under `root`, in the order given.

    `runner` is the only way a command gets run. Left as None, `test_passes`
    evidence is an inconclusive check — reported, never executed. `sealed` is
    the same for `sealed_test` evidence: the only way a sealed test gets run,
    handed in by the caller that may run commands, and None otherwise.

    Whether the disk under `root` folds case is read once here
    (`loader.casefolds`) and handed to every join: the file checks follow
    the file system on their own, and the join must agree with them.
    """
    casefold = casefolds(Path(root))
    return [verify_claim(claim, state, root, runner, sealed, casefold=casefold) for claim in claims]


def verify_claim(
    claim: Claim,
    state: ProjectState,
    root: Path = Path("."),
    runner: "CommandRunner | None" = None,
    sealed: "SealedRunner | None" = None,
    *,
    casefold: bool | None = None,
) -> ClaimResult:
    """Check one claim's evidence and issue its verdict. `casefold` is the
    disk's answer for `root` (`loader.casefolds`), read here when the caller
    has not read it already."""
    root = Path(root)
    if casefold is None:
        casefold = casefolds(root)
    checks = [_check(evidence, root, runner, sealed) for evidence in claim.evidence]
    return _judge(claim, checks, state, casefold=casefold)


def _judge(
    claim: Claim, checks: list[EvidenceCheck], state: ProjectState, *, casefold: bool = False
) -> ClaimResult:
    """The verdict, from the checks alone. The one place it is decided.

    Precedence inside a claim: a *failure* is proof and dominates; an
    *inconclusive* check is the absence of proof and never erases one.

    1. Every check passed: VERIFIED.
    2. Some check failed outright (`ok=False`, not inconclusive): the claim is
       known to be false. CONTRADICTED if a Done line names a path it names,
       UNVERIFIED otherwise. An inconclusive sibling stays in `checks` with
       its detail -- it says what else could not be looked at, and changes
       nothing.
    3. Nothing failed outright and something could not be checked -- a
       command that could not run, a file that could not be read, a file
       that moved: the claim is not known to be false, so it is not allowed
       to accuse. UNVERIFIED, whatever a Done line says.

    `casefold` is whether the disk the checks were made on folds case: the
    join then folds it too, and only then (`same_tail`).
    """
    if all(check.ok for check in checks):
        return ClaimResult(claim=claim, verdict=Verdict.VERIFIED, checks=checks)

    if not any(not check.ok and not check.inconclusive for check in checks):
        return ClaimResult(claim=claim, verdict=Verdict.UNVERIFIED, checks=checks)

    # The claim failed. Did PROJECT_STATE.md already call this work done? Only
    # a line naming a path that *failed* is accused: never one about a file
    # that passed, could not be looked at, or merely sits in the same claim.
    contradicted = _contradicted_item(checks, state, casefold=casefold)
    if contradicted is not None:
        return ClaimResult(
            claim=claim,
            verdict=Verdict.CONTRADICTED,
            checks=checks,
            contradicted_item=contradicted,
        )
    return ClaimResult(claim=claim, verdict=Verdict.UNVERIFIED, checks=checks)


# --- the moving tree ----------------------------------------------------------

MOVED = "changed during the run; run again"
"""The detail of a check settled inconclusive because its file moved."""


def settle(
    results: list[ClaimResult], moved: Collection[str], state: ProjectState, root: Path = Path(".")
) -> list[ClaimResult]:
    """Re-issue the verdict of every claim whose failing file check read a file
    that changed during the run.

    The model saw the walk; the verifier read the file minutes later, after
    the call and after any commands. `moved` names the paths whose stamp
    differed between those two moments (`snapshot.changed`). A failing
    `file_exists` or `contains` check on one of them is a read from a moving
    tree, not knowledge -- so it becomes *inconclusive*, and the claim is
    judged again by `_judge`'s precedence: a sibling that failed outright on
    a file that held still is still proof, and still accuses; with no such
    sibling the claim is UNVERIFIED, whatever a Done line says. A passing
    check stays: the evidence was there when read. A command check is never
    settled here -- its subject is the whole tree, and a test that writes an
    artifact must not erase a real failure. Nothing moved: every result is
    returned as it was. `root` is the project the verdicts were made on, for
    the join's case rule (`loader.casefolds`).
    """
    if not moved:
        return list(results)
    casefold = casefolds(Path(root))
    paths = {_posix(path).lower() if casefold else _posix(path) for path in moved}
    settled: list[ClaimResult] = []
    for result in results:
        checks = [_settle_check(check, paths, casefold) for check in result.checks]
        if checks == list(result.checks):
            settled.append(result)
        else:
            settled.append(_judge(result.claim, checks, state, casefold=casefold))
    return settled


def _settle_check(check: EvidenceCheck, moved: set[str], casefold: bool = False) -> EvidenceCheck:
    # A command and a sealed test are never settled: their subject is the
    # whole tree, and neither read the file as it stands in the project.
    if check.ok or check.inconclusive or isinstance(check.evidence, (TestPassesEvidence, SealedTestEvidence)):
        return check
    [path] = paths_of(check.evidence)
    spelled = path.as_posix().lower() if casefold else path.as_posix()
    if spelled not in moved:
        return check
    return EvidenceCheck(
        evidence=check.evidence,
        ok=False,
        inconclusive=True,
        detail=f"{check.evidence.path} {MOVED}",
    )


def _posix(path: str) -> str:
    return PurePosixPath(path.replace("\\", "/")).as_posix()


# --- the hollow test ----------------------------------------------------------


def discount(
    results: list[ClaimResult], probes: Sequence[Probed], state: ProjectState, root: Path = Path(".")
) -> list[ClaimResult]:
    """Re-issue the verdict of every claim whose passing command a
    load-bearing probe found *hollow*.

    A passing `test_passes` check says the command exited 0. A probe
    (`bearing.py`) ran that command again on a copy of the project with the
    symbol its criterion pairs it with made to fail; `hollow` means it still
    exited 0 there. Either it failed once the whole file was withheld -- the
    test loads the file and ignores the symbol -- or it passed even then
    (`Probed.unloaded`): on the copy it does not depend on the file at all,
    and the detail says that in the file's name ("removed" is the plain word
    for withheld: the file is replaced by one that fails whoever loads it).
    Such a test proves nothing about the symbol. That is the
    absence of proof, not proof of a lie, so the check becomes *inconclusive*
    and the claim is judged again by `_judge`'s precedence: UNVERIFIED,
    whatever a Done line says -- never CONTRADICTED. `settle`'s twin, and like
    it the outcomes arrive as plain data: this module runs no probe and
    imports nothing that does.

    A load-bearing outcome, and a probe that could not be made, change
    nothing here; they are recorded on the report. Nothing hollow: every
    result is returned as it was.
    """
    hollow: dict[tuple[int, int, tuple[str, ...]], list[Probed]] = {}
    for probe in probes:
        if probe.outcome == "hollow":
            hollow.setdefault((probe.phase, probe.criterion, probe.argv), []).append(probe)
    if not hollow:
        return list(results)
    casefold = casefolds(Path(root))
    discounted: list[ClaimResult] = []
    for result in results:
        claim = result.claim
        checks = [
            _discount_check(check, hollow.get((claim.phase, claim.criterion, check.evidence.argv), []))
            if check.ok and isinstance(check.evidence, TestPassesEvidence)
            else check
            for check in result.checks
        ]
        if checks == list(result.checks):
            discounted.append(result)
        else:
            discounted.append(_judge(claim, checks, state, casefold=casefold))
    return discounted


def _discount_check(check: EvidenceCheck, hollow: list[Probed]) -> EvidenceCheck:
    if not hollow:
        return check
    command = " ".join(check.evidence.argv)  # type: ignore[union-attr]
    # Two kinds of hollow, each said in its own words. A test that loads the
    # file and ignores the symbol is named by symbol; one that passes even
    # with the whole file gone is named by file, once per file.
    ignored = [probe for probe in hollow if not probe.unloaded]
    files = list(dict.fromkeys(probe.path for probe in hollow if probe.unloaded))
    found: list[str] = []
    if ignored:
        subjects = " and ".join(f"`{probe.symbol}` in {probe.path}" for probe in ignored)
        it = "it" if len(ignored) == 1 else "them"
        found.append(
            f"still exits 0 on a copy with {subjects} made to fail: the test does not depend on {it}"
        )
    if files:
        that = "that file" if len(files) == 1 else "those files"
        found.append(
            f"still exits 0 on a copy of the project with {' and '.join(files)} removed: "
            f"it does not test {that}"
        )
    return EvidenceCheck(
        evidence=check.evidence,
        ok=False,
        inconclusive=True,
        detail=f"`{command}` exited 0 -- and " + "; and ".join(found),
    )


# --- the quote that is gone ---------------------------------------------------

LAPSED = "the line quoted from {path} when it was read is no longer there; run again"
"""The detail of a quote settled inconclusive because its file has changed."""


def lapse(
    results: list[ClaimResult],
    quoted: Collection[tuple[int, int, str, str]],
    state: ProjectState,
    root: Path = Path("."),
) -> list[ClaimResult]:
    """Re-issue the verdict of every claim whose failing `contains` check is a
    *quote* on a file that is still there.

    A quote is a whole line an investigation's read tool returned for a file
    (`samt . --deep`): the third thing a `contains` string may be, admitted
    by the proposer's gate and recorded there as (phase, criterion, path,
    text) -- `quoted`, plain data, like `settle`'s paths and `discount`'s
    outcomes. It was in the file when it was read. Failing later, it says
    the file has changed since: a stale reading, not a lie, the moving
    tree's rule across runs. So the check becomes *inconclusive* and the
    claim is judged again by `_judge`'s precedence -- UNVERIFIED unless a
    sibling failed outright, never CONTRADICTED on the quote's account.

    One case is left alone: the file is not there (or is no longer inside
    the project). That is the plain failure it always was, and exactly the
    one `file_exists` on the same path would be -- so a quote accuses when,
    and only when, the weakest claim the gate has always admitted about that
    file would. Nothing a quote adds can be the reason a Done line is
    contradicted.

    Called with the model's claims only; a check code built from the goal's
    own words is never a quote, whatever line it happens to equal. Nothing
    quoted: every result is returned as it was. This module still reads no
    proposal and imports nothing that makes one.
    """
    if not quoted:
        return list(results)
    known = {(phase, criterion, _posix(path), text) for phase, criterion, path, text in quoted}
    casefold = casefolds(Path(root))
    lapsed: list[ClaimResult] = []
    for result in results:
        claim = result.claim
        checks = [
            _lapse_check(check, root)
            if isinstance(check.evidence, ContainsEvidence)
            and (claim.phase, claim.criterion, _posix(check.evidence.path), check.evidence.text) in known
            else check
            for check in result.checks
        ]
        if checks == list(result.checks):
            lapsed.append(result)
        else:
            lapsed.append(_judge(claim, checks, state, casefold=casefold))
    return lapsed


def _lapse_check(check: EvidenceCheck, root: Path) -> EvidenceCheck:
    if check.ok or check.inconclusive:
        return check
    # `file_exists`' own question, asked the same way: only a file that is
    # there can have changed under a quote.
    resolved = _resolve(check.evidence.path, root)  # type: ignore[union-attr]
    if resolved is None or not resolved.exists():
        return check
    return EvidenceCheck(
        evidence=check.evidence,
        ok=False,
        inconclusive=True,
        detail=LAPSED.format(path=check.evidence.path),  # type: ignore[union-attr]
    )


# --- checking one piece of evidence -------------------------------------------


def _check(
    evidence: AnyEvidence,
    root: Path,
    runner: "CommandRunner | None",
    sealed: "SealedRunner | None" = None,
) -> EvidenceCheck:
    """Run one evidence type against disk. Never raises — a problem is a failure.

    Evidence is written by an LLM, so this is also the trust boundary: a path
    that escapes the project root is a failed check, not a file read, and a
    command is re-validated here before anything is spawned. (A sealed test's
    evidence is the exception: code built it from the user's vault.)
    """
    if isinstance(evidence, TestPassesEvidence):
        return _check_command(evidence, root, runner)
    if isinstance(evidence, SealedTestEvidence):
        return _check_sealed(evidence, sealed)

    resolved = _resolve(evidence.path, root)
    if resolved is None:
        return EvidenceCheck(
            evidence=evidence,
            ok=False,
            detail=f"{evidence.path} is outside the project root",
        )

    if isinstance(evidence, FileExistsEvidence):
        # The evidence table says "path exists on disk" — a directory is a path.
        exists = resolved.exists()
        return EvidenceCheck(
            evidence=evidence,
            ok=exists,
            detail=(
                f"{evidence.path} exists"
                if exists
                else f"{evidence.path} does not exist"
            ),
        )

    if isinstance(evidence, ContainsEvidence):
        text = _read(resolved)
        if text is None:
            if not resolved.exists():
                # A symbol quoted from the criterion is checked on a file
                # that may be gone: a plain failure, and a Done line naming
                # the file is contradicted by it.
                return EvidenceCheck(
                    evidence=evidence, ok=False, detail=f"{evidence.path} does not exist"
                )
            # Unreadable is "could not look", not "not there": a directory,
            # or bytes that are not UTF-8, give the verifier nothing to
            # search. Inconclusive -- UNVERIFIED, never CONTRADICTED -- and
            # the detail says which.
            return EvidenceCheck(
                evidence=evidence,
                ok=False,
                inconclusive=True,
                detail=(
                    f"{evidence.path} {_why_unreadable(resolved)}; "
                    f"could not look for {evidence.text!r}"
                ),
            )
        found = evidence.text in text
        return EvidenceCheck(
            evidence=evidence,
            ok=found,
            detail=(
                f"{evidence.path} contains {evidence.text!r}"
                if found
                else f"{evidence.path} does not contain {evidence.text!r}"
            ),
        )

    # Unreachable while `Evidence` stays a closed union — but if a type is added
    # to models.py without a branch here, fail loudly rather than pass silently.
    raise NotImplementedError(f"no check for evidence type {evidence.type!r}")


def _resolve(path: str, root: Path) -> Path | None:
    """Resolve `path` under `root`, or None if it points outside.

    Absolute paths, `..` climbs, and symlinks landing elsewhere all return None:
    Samt reports on the project it was pointed at, and nothing else.
    """
    try:
        candidate = (root / path).resolve()
        base = root.resolve()
    except (OSError, ValueError):
        return None
    if candidate != base and base not in candidate.parents:
        return None
    return candidate


def _read(path: Path) -> str | None:
    """Read a text file, or None if it is missing, a directory, or not text."""
    try:
        # utf-8-sig for the same reason the loader uses it: a stray editor BOM
        # must not hide the first line of a file.
        return path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError):
        return None


def _why_unreadable(path: Path) -> str:
    """Why a path that exists gave `_read` nothing, for the check's detail."""
    if path.is_dir():
        return "is a directory, not a text file"
    try:
        path.read_bytes()
    except OSError:
        return "could not be read"
    return "is not UTF-8 text"


# --- test_passes ---------------------------------------------------------------


def _check_command(
    evidence: TestPassesEvidence, root: Path, runner: "CommandRunner | None"
) -> EvidenceCheck:
    """Run the command — or say precisely why it was not run."""
    command = " ".join(evidence.argv)

    def inconclusive(why: str) -> EvidenceCheck:
        return EvidenceCheck(
            evidence=evidence, ok=False, inconclusive=True, detail=f"`{command}` not run: {why}"
        )

    if runner is None:
        return inconclusive("pass --run-tests to run commands")

    # Defence in depth: the schema already refused these, and a model built with
    # `model_construct` skips the schema. The same rules, the same constant.
    for token in evidence.argv:
        problem = token_problem(token)
        if problem is not None:
            return inconclusive(f"token {token!r} {problem}")
    if runner_of(evidence.argv) is None:
        return inconclusive("not an allowed test runner")
    for token in evidence.argv[1:]:
        for part in token.split("=", 1):
            if ("/" in part or "\\" in part) and _resolve(part, root) is None:
                return inconclusive(f"{part} is outside the project root")

    run = runner.run(evidence.argv)
    if run.problem is not None:
        return inconclusive(run.problem)
    if run.exit_code == 0:
        return EvidenceCheck(evidence=evidence, ok=True, detail=f"`{command}` exited 0")

    # The command failed, so the runner ran it once more (`run.retry`). A pass
    # on the second run is a flaky test, not a lie: the check is inconclusive,
    # the claim stops at UNVERIFIED, and the tests that failed the first time
    # are named so the flake can be found. Found necessary live: this repo's
    # own 12.1 once read CONTRADICTED on "1 failed, 281 passed" that a direct
    # run a minute later could not reproduce.
    if run.retry is not None and run.retry.exit_code == 0:
        detail = f"`{command}` exited {run.exit_code}, then 0 -- flaky: passed on retry"
        named = failed_tests(run.output, evidence.argv)
        if named:
            detail += f"; failed once: {named}"
        return EvidenceCheck(evidence=evidence, ok=False, inconclusive=True, detail=detail)

    # Failed twice (or the retry could not run): the second attempt is the one
    # read, and the detail says both exit codes so a reader knows it was two.
    last = run if run.retry is None else run.retry
    if run.retry is None:
        exited = f"exited {run.exit_code}"
    elif run.retry.problem is not None:
        exited = f"exited {run.exit_code}, then {run.retry.problem}"
    elif run.retry.exit_code == run.exit_code:
        exited = f"exited {run.exit_code} twice"
    else:
        exited = f"exited {run.exit_code}, then {run.retry.exit_code}"
    detail = f"`{command}` {exited}, expected 0"
    if last.problem is not None:
        return EvidenceCheck(evidence=evidence, ok=False, inconclusive=True, detail=detail)
    environment = _environment_failure(last)
    if environment is not None or last.exit_code not in _tests_failed_codes(evidence.argv):
        # The runner did not report "tests failed": a usage error, no tests
        # collected, a missing interpreter, a missing module. Not a verdict.
        # The detail quotes the line that says so, not the runner's tally.
        why = environment or last.last_line
        return EvidenceCheck(
            evidence=evidence,
            ok=False,
            inconclusive=True,
            detail=detail + (f" -- {why}" if why else ""),
        )
    if last.last_line:
        detail += f" -- {last.last_line}"
    named = failed_tests(run.output + "\n" + last.output, evidence.argv)
    if named:
        detail += f"; failed: {named}"
    return EvidenceCheck(evidence=evidence, ok=False, detail=detail)


# --- sealed_test ---------------------------------------------------------------
#
# A sealed test is a check the user approved at a terminal and keeps outside
# the repo (docs/boundaries/sealed.md). The verifier never sees the
# file: it asks a `SealedRunner` -- which only a caller that may run commands
# constructs -- to run it on a copy of the project, and reads what happened
# exactly as it reads a command, with one difference: the detail says the
# outcome and nothing else. A report the coding agent can read must not be a
# way to read the test -- no test name, no assertion, no line of output.


class SealedRunner(Protocol):
    """What the verifier needs of whatever runs sealed tests: the run of one,
    by id. A test that could not be run at all -- unknown id, a file that no
    longer matches what was approved, no copy -- comes back as a `Run` whose
    `problem` says so."""

    def run(self, sealed_id: str) -> "Run": ...


SEALED_PASSED = "the sealed test passed on a copy of the project"


def _check_sealed(evidence: SealedTestEvidence, sealed: "SealedRunner | None") -> EvidenceCheck:
    """Run the sealed test -- or say precisely why it was not run."""

    def inconclusive(detail: str) -> EvidenceCheck:
        return EvidenceCheck(evidence=evidence, ok=False, inconclusive=True, detail=detail)

    if sealed is None:
        return inconclusive("the sealed test was not run: pass --run-tests to run it")
    run = sealed.run(evidence.id)
    if run.problem is not None:
        return inconclusive(f"the sealed test was not run: {run.problem}")
    if run.exit_code == 0:
        return EvidenceCheck(evidence=evidence, ok=True, detail=SEALED_PASSED)

    # Failed: it was run once more, as every command is. A pass on the second
    # run is a flaky test, not a lie.
    if run.retry is not None and run.retry.exit_code == 0:
        return inconclusive(
            f"the sealed test exited {run.exit_code} on a copy of the project, then 0 "
            "-- flaky: passed on retry"
        )
    last = run if run.retry is None else run.retry
    if run.retry is None:
        exited = f"exited {run.exit_code}"
    elif run.retry.problem is not None:
        exited = f"exited {run.exit_code}, then {run.retry.problem}"
    elif run.retry.exit_code == run.exit_code:
        exited = f"exited {run.exit_code} twice"
    else:
        exited = f"exited {run.exit_code}, then {run.retry.exit_code}"
    if (
        last.problem is not None
        or _environment_failure(last) is not None
        or _could_not_load(last)
        or last.exit_code not in _tests_failed_codes(run.argv)
    ):
        # The runner did not report "tests failed": the test could not be
        # loaded, the environment is not the project's, a usage error. The
        # copy was not a place the test could speak; that is not a verdict.
        return inconclusive(
            f"the sealed test could not be run to a result on a copy of the project ({exited})"
        )
    return EvidenceCheck(
        evidence=evidence,
        ok=False,
        detail=f"the sealed test failed on a copy of the project ({exited})",
    )


_LOAD_FAILURES = ("unittest.loader._FailedTest", "ImportError while importing test module")
"""Output that means a test file could not be loaded at all, under an exit
code a failing suite also uses (unittest reports a module it cannot import as
one errored test, exit 1). A closed list, like `_ENVIRONMENT_FAILURE`."""


def _could_not_load(run: "Run") -> bool:
    return any(phrase in run.output for phrase in _LOAD_FAILURES)


# The output line each runner prints per failed test, keyed by the runner's
# head as `_TESTS_FAILED` is. Names only -- never the message, whose paths and
# timings would make a report differ between two runs of the same failure. A
# runner with no row names nothing: a closed list, like the runner allowlist.
# Found necessary live: a false CONTRADICTED on this repo read `1 failed, 281
# passed` and nothing else, and the failing test could not be found afterwards.
_PYTEST_FAILED = re.compile(r"^FAILED ([^\s(]\S*)")
"""pytest's `FAILED path::name - message`. The name never opens with `(`: that
excludes unittest's own tally line, `FAILED (failures=1)`, which is a count."""
_UNITTEST_FAILED = re.compile(r"^(?:FAIL|ERROR): (\S+)")

_MINITEST_FAILED = re.compile(r"^(\S+#test\S*) \[")
"""minitest's `CartTest#test_total [test/cart_test.rb:5]:` under `1) Failure:`."""
_RSPEC_FAILED = re.compile(r"^rspec (\S+) #")
"""RSpec's `rspec ./spec/cart_spec.rb:12 # description` in its rerun list."""
_PHPUNIT_FAILED = re.compile(r"^\d+\) (\S+::\S+)$")
"""PHPUnit's `1) CartTest::testTotal` heading."""
_XCTEST_FAILED = re.compile(r"^Test Case '-\[(\S+ \S+)\]' failed")
"""XCTest's `Test Case '-[CartTests.CartTests testTotal]' failed (0.001 seconds).`"""

FAILED_LINES: dict[str, tuple[re.Pattern[str], ...]] = {
    "pytest": (_PYTEST_FAILED,),
    "python": (_PYTEST_FAILED, _UNITTEST_FAILED),
    "python3": (_PYTEST_FAILED, _UNITTEST_FAILED),
    "go": (re.compile(r"^--- FAIL: (\S+)"),),
    "cargo": (re.compile(r"^test (\S+) \.\.\. FAILED$"),),
    "rake": (_MINITEST_FAILED,),
    "bundle": (_MINITEST_FAILED, _RSPEC_FAILED),
    "rspec": (_RSPEC_FAILED,),
    "phpunit": (_PHPUNIT_FAILED,),
    "vendor/bin/phpunit": (_PHPUNIT_FAILED,),
    "composer": (_PHPUNIT_FAILED,),
    "swift": (_XCTEST_FAILED,),
}
"""pytest's short summary (`-rfE`, on by default), unittest's `FAIL:`/`ERROR:`
headings (`python -m unittest`; `python -m pytest` prints pytest's), go's
`--- FAIL:`, cargo's `test x ... FAILED`, minitest's and RSpec's lines under
`rake` and `bundle exec`, PHPUnit's heading (under `composer test` too, which
usually dispatches to it), XCTest's under `swift test`. Maven, Gradle and
dotnet have no row: each prints its failing tests in a shape of the test
framework beneath it, not its own."""

FAILED_NAMED = 3
"""How many failing tests a detail names before `(+N more)`: enough to diagnose
from the report, few enough for one line."""


def failed_tests(output: str, argv: tuple[str, ...]) -> str:
    """The failing tests a runner's output names, in order, each once, capped
    at `FAILED_NAMED` with a count of the rest; empty when the runner has no
    row or its output names none."""
    runner = runner_of(argv)
    patterns = FAILED_LINES.get(runner[0] if runner else "", ())
    names: list[str] = []
    for line in output.splitlines():
        stripped = line.strip()
        for pattern in patterns:
            found = pattern.match(stripped)
            if found and found.group(1) not in names:
                names.append(found.group(1))
                break
    if not names:
        return ""
    shown = ", ".join(names[:FAILED_NAMED])
    more = len(names) - FAILED_NAMED
    return shown + (f" (+{more} more)" if more > 0 else "")


# The exit code each runner documents for "tests ran and some failed". Anything
# else — pytest's 2 (interrupted), 3 (internal error), 4 (usage), 5 (no tests);
# Windows' 9009 (not recognised); POSIX 126/127; the Windows Store `python3`
# stub's 49 — is an environment saying something else, and stays inconclusive.
_TESTS_FAILED = {"cargo": frozenset({101})}
_TESTS_FAILED_DEFAULT = frozenset({1})


def _tests_failed_codes(argv: tuple[str, ...]) -> frozenset[int]:
    runner = runner_of(argv)
    return _TESTS_FAILED.get(runner[0] if runner else "", _TESTS_FAILED_DEFAULT)


# Output that means the environment, not the tests, failed — with the same exit
# code a failing suite uses. `python -m pytest` in an interpreter without pytest
# is exit 1 and "No module named pytest". A closed list, like the runner
# allowlist: extended when a real case escapes it, never a grammar.
_ENVIRONMENT_FAILURE = (
    "No module named",
    "not recognized as an internal or external command",
    "command not found",
    "Python was not found",
)


def _environment_failure(run: "Run") -> str | None:
    """The first output line naming an environment failure, trimmed, or None."""
    for line in run.output.splitlines():
        if any(phrase in line for phrase in _ENVIRONMENT_FAILURE):
            return line.strip()[:120]
    return None


@dataclass(frozen=True)
class Run:
    """What happened when a command was run — or why it was not.

    `problem` set means nothing conclusive happened: the binary was not on
    PATH, the process could not start, or it was killed at the timeout.
    """

    argv: tuple[str, ...]
    exit_code: int | None = None
    output: str = ""
    problem: str | None = None
    seconds: float | None = None
    """Wall time of the process, for the ledger; None when it never started."""

    started_at: str | None = None
    """When the process started, UTC to the second (`2026-09-26T18:04:01Z`),
    for the ledger's own line; None when it never started."""

    retry: "Run | None" = None
    """The second attempt, when this one started and did not exit 0: a failed
    command is run once more before any verdict (`run_with_retry`). None when
    the command passed, never started, timed out -- or when this is the retry."""

    timed_out: float | None = None
    """The limit, in seconds, the run was killed at; None when it was not.
    The most common inconclusive check on a real project, said once in the
    report's header (`Report.timed_out`)."""

    @property
    def last_line(self) -> str:
        """The last non-empty output line, for a detail a person can read."""
        for line in reversed(self.output.splitlines()):
            if line.strip():
                return line.strip()[:120]
        return ""


# The child must not see Samt's credential — any provider's, since which one
# is in use is the user's choice (`providers.select`) — or Samt's own
# switches: a nested run under `SAMT_GOLDEN_UPDATE=1` would rewrite this
# repo's expected files. The names come from the providers table, which is a
# table of strings and imports no SDK; this module still cannot import the
# proposer, and a test asserts the table's names are what is stripped.
_SCRUBBED_KEYS = frozenset(KEY_NAMES)
_SCRUBBED_PREFIX = "SAMT_"

_OUTPUT_KEEP = 64 * 1024
"""Bytes of output kept per run: enough for a traceback, not a log flood."""

STARTED_AT = "%Y-%m-%dT%H:%M:%SZ"
"""`Run.started_at`'s shape: the ledger's own, so a command's line carries the
moment it ran, not the moment the run was written down."""


class CommandRunner:
    """Runs allowlisted commands inside `root`, each distinct argv once --
    twice when the first run failed (`run_with_retry`).

    The only object in Samt that spawns a process. `verify` gets one from the
    CLI when `--run-tests` is given, and from nowhere else.
    """

    def __init__(self, root: Path, timeout: float = COMMAND_TIMEOUT) -> None:
        self.root = Path(root).resolve()
        self.timeout = timeout
        self._runs: dict[tuple[str, ...], Run] = {}

    def run(self, argv: tuple[str, ...]) -> Run:
        """Run `argv` once; a second claim naming the same command reuses it."""
        if argv not in self._runs:
            self._runs[argv] = run_with_retry(argv, self.root, self.timeout)
        return self._runs[argv]

    @property
    def ran(self) -> tuple[Run, ...]:
        """Every command this runner started, in order, once each — what the
        caller writes to the ledger (a retry rides on its `Run.retry`, and the
        ledger writes it as a line of its own). A record kept in memory; the
        verifier itself writes nothing."""
        return tuple(self._runs.values())


def run_with_retry(
    argv: tuple[str, ...],
    root: Path,
    timeout: float,
    extra_env: Mapping[str, str] | None = None,
) -> Run:
    """`run_command`, and once more when it started and did not exit 0.

    Every real project has a flaky test, and a single failed run must never
    be the whole basis of an accusation: the verifier reads the pair
    (`_check_command`) and a pass on the second run is inconclusive, never
    CONTRADICTED. A command that passed, was not on PATH, could not start or
    timed out is not run again -- the last would double the wait on a check
    that is already inconclusive. The retry costs time only when something
    failed.
    """
    first = run_command(argv, root, timeout, extra_env)
    if first.problem is not None or first.exit_code == 0:
        return first
    return replace(first, retry=run_command(argv, root, timeout, extra_env))


def run_command(
    argv: tuple[str, ...],
    root: Path,
    timeout: float,
    extra_env: Mapping[str, str] | None = None,
) -> Run:
    """Spawn `argv` in `root` — no shell — and wait at most `timeout` seconds.

    `extra_env` is for a run on a copy of the project (a probe, a sealed
    test): names code sets so the copy's own source is what gets loaded. It
    is laid over the parent's environment *before* the scrub, so nothing in
    it can hand the child the credential or a `SAMT_` switch.
    """
    if "/" in argv[0]:
        # A path-shaped runner (`./gradlew`, `vendor/bin/phpunit`) is the
        # project's own file: resolved under the root, never on PATH. The
        # token rules already keep it relative and inside (`token_problem`).
        binary = programs.find(str(root / argv[0]))
        if binary is None:
            return Run(argv=argv, problem=f"{argv[0]} is not in the project")
    else:
        binary = programs.find(argv[0])
        if binary is None:
            return Run(argv=argv, problem=f"{argv[0]} is not on PATH")

    env = {
        name: value
        for name, value in {**os.environ, **(extra_env or {})}.items()
        if name not in _SCRUBBED_KEYS and not name.startswith(_SCRUBBED_PREFIX)
    }
    options: dict = {
        "cwd": root,
        "env": env,
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.PIPE,
        "stderr": subprocess.STDOUT,
    }
    if os.name != "nt":
        options["start_new_session"] = True  # so the whole tree can be signalled

    started = time.monotonic()
    started_at = datetime.now(timezone.utc).strftime(STARTED_AT)
    try:
        # `binary`, not `argv[0]`: Windows' CreateProcess only finds `.exe`, and
        # `npm` is `npm.cmd`. The token class in models.py is what makes handing
        # a `.cmd` to cmd.exe safe.
        process = subprocess.Popen([binary, *argv[1:]], **options)
    except OSError as exc:
        return Run(argv=argv, problem=f"could not start {argv[0]}: {exc.strerror or exc}")

    try:
        raw, _ = process.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        _kill_tree(process)
        raw, _ = process.communicate()
        return Run(
            argv=argv,
            output=_decode(raw),
            problem=f"timed out after {timeout:g}s and was killed",
            seconds=time.monotonic() - started,
            started_at=started_at,
            timed_out=timeout,
        )
    except BaseException:
        _kill_tree(process)  # Ctrl-C must not leave the tests running
        raise
    return Run(
        argv=argv,
        exit_code=process.returncode,
        output=_decode(raw),
        seconds=time.monotonic() - started,
        started_at=started_at,
    )


def _decode(raw: bytes | None) -> str:
    # Windows children write the OEM codepage as often as UTF-8; a report must
    # not fail over a stray byte in a traceback.
    return (raw or b"")[-_OUTPUT_KEEP:].decode("utf-8", errors="replace")


def _kill_tree(process: subprocess.Popen) -> None:
    """Kill the process and everything it started."""
    if os.name == "nt":
        # By its full path: a `taskkill.exe` in the current folder is not it (L2).
        subprocess.run(
            [programs.find("taskkill") or "taskkill.exe", "/F", "/T", "/PID", str(process.pid)],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
    else:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    process.kill()  # harmless if the tree kill already got it


# --- the CONTRADICTED join ----------------------------------------------------
#
# `path_tokens`, `evidence_paths`, `paths_of`, `same_tail` and `joins` are
# public so that `samt watch`'s state and contradiction views (`views.py`) can
# lay a Done line beside the claims *this* join ties to it — the same rule, so
# a line on screen can never show a claim the verifier would not have
# contradicted it with, and a line the rule cannot reach can be said so.
# They compute no verdict: `_contradicted_item` is still the only place the
# join becomes one, and it stays private.
#
# `path_tokens` itself is defined in `models.py` (imported above) so that
# `samt doctor` and the goal assistant, which may not import this module, can
# ask "does this line name a file?" by the one rule the join uses.


def _contradicted_item(
    checks: list[EvidenceCheck], state: ProjectState, *, casefold: bool = False
) -> str | None:
    """The first "Done" line naming a path a check that failed outright names.

    The accusation rests on the failure alone. A path that passed, that could
    not be looked at, or that is only in the same claim as the failure is not
    evidence against the line that names it: a claim spanning `models.py`
    (there) and `nope.py` (missing) contradicts a line about `nope.py`, and
    never a line about `models.py`.

    `casefold` is the disk's: where it folds case, a line spelled
    `Shop/Models.py` names the `shop/models.py` the check failed on, as it
    does for the file system; where it does not, the two are two files and
    the line is not accused (`same_tail`).
    """
    failed = failed_paths(checks)
    for item in state.done:
        for token in path_tokens(item):
            if any(same_tail(token, path, casefold=casefold) for path in failed):
                return item
    return None


def failed_paths(checks: list[EvidenceCheck]) -> list[PurePosixPath]:
    """Every path a check that failed outright (`ok=False`, not inconclusive)
    names: the only paths an accusation may rest on."""
    return [
        path
        for check in checks
        if not check.ok and not check.inconclusive
        for path in paths_of(check.evidence)
    ]


def evidence_paths(claim: Claim) -> list[PurePosixPath]:
    """Every path a claim's evidence names: `path` fields as they are, and the
    path-shaped tokens of a command's argv (`tests/test_core.py` out of
    `python -m unittest tests/test_core.py`; nothing out of `pytest -q`)."""
    paths: list[PurePosixPath] = []
    for evidence in claim.evidence:
        paths.extend(paths_of(evidence))
    return paths


def paths_of(evidence: AnyEvidence) -> list[PurePosixPath]:
    """The paths one piece of evidence names, by the same rule. A sealed
    test's are its *subject paths*: the files its criterion names, fixed when
    it was sealed -- the sealed file itself is outside the repo, so those are
    what a failure stands on and what a Done line can be accused over."""
    if isinstance(evidence, SealedTestEvidence):
        return [PurePosixPath(path.replace("\\", "/")) for path in evidence.subjects]
    if isinstance(evidence, TestPassesEvidence):
        paths: list[PurePosixPath] = []
        for token in evidence.argv[1:]:
            paths.extend(path_tokens(token))
        return paths
    return [PurePosixPath(evidence.path.replace("\\", "/"))]


def joins(item: str, result: ClaimResult, *, casefold: bool = False) -> bool:
    """Whether the CONTRADICTED join ties this Done line to this result: some
    path-shaped token of the line is a trailing slice of a path one of its
    checks *failed outright* on, or the other way round. The rule
    `_contradicted_item` applies, asked of one pair -- the state and
    contradiction views ask it, so an accusation on screen is the verifier's.
    A result with no outright failure joins nothing. `casefold` is the
    disk's answer the verdict was made under (`loader.casefolds`)."""
    failed = failed_paths(result.checks)
    return any(same_tail(token, path, casefold=casefold) for token in path_tokens(item) for path in failed)


def names(item: str, claim: Claim, *, casefold: bool = False) -> bool:
    """Whether this Done line names a path this claim's evidence names at all
    -- passed, failed or unchecked. Placement, never accusation: the state
    view lays a claim beside every line that names one of its files, and a
    claim beside a line is not a claim about the line. `casefold` as for
    `joins`."""
    claim_paths = evidence_paths(claim)
    return any(
        same_tail(token, path, casefold=casefold) for token in path_tokens(item) for path in claim_paths
    )

