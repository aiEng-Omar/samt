"""The vault: sealed tests, kept outside the repo, beside the trust file.

A sealed test is a check the coding agent working in the repo never sees and
cannot edit: drafted by a model from the criterion, approved by the user at a
terminal (`seal.py`), stored here, and run on a throwaway copy of the project.
This module is the storage and the runner. docs/boundaries/sealed.md is the
contract; five of its rules live here.

**Outside the repo, keyed by the project's path.** `<config>/samt/sealed/<digest>/`,
the ledger's digest of `trust.key`: an index and one file per test. No path
inside the project leads here, so the snapshot never walks it and no prompt,
tool or report can carry it. A moved or renamed folder has no sealed tests, as
it has no consent.

**Keyed to the criterion's words.** A test's id is a digest of the text it was
approved for (`sealed_id`), so renumbering a line keeps its test and rewriting
one leaves the test without a criterion -- said by `for_goal`, never run.

**A failure stands on the files the criterion names.** `subjects_of` reads them
from the criterion when the test is sealed: the path-shaped tokens outside its
quoted commands that are files in the project. They travel on the evidence
(`models.SealedTestEvidence.subjects`), which is what lets the verifier's join
accuse a Done line about the subject and no other.

**Nothing runs that the user did not approve.** The index holds each file's
sha256 as approved, and `code` refuses a file whose bytes no longer match --
the runner reports it as a test that was not run, never as a failure.

**A copy of a sealed test in the project is found.** Each sealed file opens
with a random canary, recorded in the index; `leaks` searches the files a run
walked for every canary of the project. It finds copied text -- not a test
that was read and rewritten -- and decides nothing: `cli.py` says a hit as a
notice.

`Runner` runs sealed tests for the verifier: it makes one copy of the project
on first use (`replica.py`), drops each sealed file into it under a reserved
name, and runs the project's own test command on that one file. It spawns
nothing itself -- `cli.py` hands it `verifier.run_with_retry` -- and it never
writes into the project.

No LLM anywhere in this module, not the proposer and not the verifier.
"""

import hashlib
import json
import os
import secrets
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from samt import replace_file, replica, trust
from samt.models import SEALED_ID, Phase, TestPassesEvidence, path_tokens, quoted_commands

DIRECTORY = "sealed"
INDEX = "index.json"
VAULT_VERSION = 1
PREFIX = "test_samt_sealed_"
"""What a sealed file is called inside a copy: a name a test runner collects,
and one no project has."""

_AT = "%Y-%m-%dT%H:%M:%SZ"

_STRICT = ConfigDict(extra="forbid", frozen=True)


class VaultError(Exception):
    """The vault could not be read or written, or a sealed file is not what
    was approved. The message is written for the user."""


class Check(BaseModel):
    """One test in a sealed file, in plain words: what the person was shown
    when they approved it."""

    model_config = _STRICT

    name: str = Field(min_length=1)
    sentence: str = Field(min_length=1)
    quote: str = Field(min_length=1)
    """The words of the criterion this test checks, verbatim."""


class Sealed(BaseModel):
    """One sealed test, as the index holds it. Never the code: that is the
    file beside the index, and `sha256` is what it must still be."""

    model_config = _STRICT

    id: str = Field(pattern=SEALED_ID)
    criterion: str = Field(min_length=1)
    """The criterion's text when the test was approved. The test belongs to
    these words, not to a number."""

    checks: tuple[Check, ...] = Field(min_length=1)
    subjects: tuple[str, ...] = ()
    """The files the criterion names: the paths a failure stands on."""

    argv: tuple[str, ...] = Field(min_length=1)
    """The project's test command and the sealed file's name in a copy."""

    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    sealed_at: str
    model: str | None = None
    canary: str | None = None
    """The random mark written on the file's first line when it was sealed:
    what `leaks` looks for in the project. None for a test sealed before
    canaries, which has nothing to be found by."""


class Index(BaseModel):
    """The whole index of one project's vault."""

    model_config = _STRICT

    vault_version: int = VAULT_VERSION
    project: str = ""
    tests: tuple[Sealed, ...] = ()


# --- where ------------------------------------------------------------------------


def home() -> Path:
    """Every project's vault: `<config>/samt/sealed/`. The directory the
    hooks' deny rule names."""
    return trust.config_dir() / DIRECTORY


def directory(root: Path) -> Path:
    digest = hashlib.sha256(trust.key(root).encode("utf-8")).hexdigest()[:16]
    return home() / digest


def sealed_id(criterion: str) -> str:
    """A criterion's id in the vault: sixteen hex digits of its text, spaces
    collapsed. The same words, the same id, whatever the line's number."""
    return hashlib.sha256(" ".join(criterion.split()).encode("utf-8")).hexdigest()[:16]


def filename(identifier: str) -> str:
    return f"{PREFIX}{identifier}.py"


# --- what a criterion says about its own subject -----------------------------------


def subjects_of(criterion: str, root: Path) -> tuple[str, ...]:
    """The files a criterion names outside its quoted commands, as they are
    in the project: what a sealed test for it is about, and the paths its
    failure stands on. Read by code from the criterion's own words -- for
    `` `src/auth.py` defines `def login` ``, `src/auth.py`; never the test
    paths in a quoted argv, which a sealed test does not run; never a token
    that only looks like a path (`10.8`), because it must be a file here."""
    rest = criterion
    for argv in quoted_commands(criterion):
        rest = rest.replace(" ".join(argv), " ")
    base = Path(root)
    found: list[str] = []
    for token in path_tokens(rest):
        path = token.as_posix()
        try:
            there = (base / path).is_file()
        except OSError:
            there = False
        if there and path not in found:
            found.append(path)
    return tuple(found)


# --- reading ----------------------------------------------------------------------


def read(root: Path) -> tuple[Index, str | None]:
    """The project's index, or an empty one -- with a note when a file is
    there and cannot be read, so the user learns why no sealed test ran.
    Never raises."""
    where = directory(root) / INDEX
    try:
        raw = where.read_bytes()
    except FileNotFoundError:
        return Index(), None
    except OSError as exc:
        return Index(), f"the sealed index could not be read ({exc.strerror or exc}); no sealed test ran"
    try:
        return Index.model_validate_json(raw), None
    except ValidationError:
        return Index(), "the sealed index is not one samt wrote; no sealed test ran (samt seal --list)"


def find(index: Index, criterion: str) -> Sealed | None:
    wanted = sealed_id(criterion)
    return next((each for each in index.tests if each.id == wanted), None)


def for_goal(
    index: Index, phases: Sequence[Phase]
) -> tuple[list[tuple[int, int, Sealed]], list[Sealed]]:
    """The sealed tests that belong to the goal as it stands -- (phase,
    criterion, test), in goal order -- and the ones whose words are no longer
    in it. A rewritten criterion leaves its test an orphan: listed, never run."""
    by_id = {each.id: each for each in index.tests}
    matched: list[tuple[int, int, Sealed]] = []
    used: set[str] = set()
    for p, phase in enumerate(phases, start=1):
        for c, text in enumerate(phase.criteria, start=1):
            found = by_id.get(sealed_id(text))
            if found is not None and found.id not in used:
                matched.append((p, c, found))
                used.add(found.id)
    return matched, [each for each in index.tests if each.id not in used]


def code(root: Path, sealed: Sealed) -> bytes:
    """The sealed file's bytes, exactly as approved. Raises `VaultError` when
    the file is gone or is no longer what the index says was approved."""
    where = directory(root) / filename(sealed.id)
    try:
        raw = where.read_bytes()
    except OSError:
        raise VaultError("the sealed file is missing; seal the criterion again (samt seal)") from None
    if hashlib.sha256(raw).hexdigest() != sealed.sha256:
        raise VaultError(
            "the sealed file is not the one you approved; seal the criterion again (samt seal)"
        )
    return raw


# --- canaries: a sealed test that was read and copied from -----------------------

CANARY_PREFIX = "samt-canary-"
LEAK_MAX_BYTES = 8 * 1024 * 1024
"""A file larger than this is not searched: a copied test is a page, and a
run must not read a project's every large asset to look for one."""


def new_canary() -> str:
    """A fresh mark for one sealed test: random, one word, safe on a comment
    line. `seal.py` writes it as the file's first line; the index records it."""
    return CANARY_PREFIX + secrets.token_hex(16)


def leaks(
    root: Path, index: Index, paths: Sequence[str], *, max_bytes: int = LEAK_MAX_BYTES
) -> list[tuple[Sealed, str]]:
    """Every (sealed test, path) where a file of the project holds that
    test's canary: the sealed file was read and its text copied. Never raises.

    `paths` are the files to search, relative to `root` -- the caller's walk
    decides what the project is. Bytes, not text, so a file in any encoding
    is searched; a file that is gone, unreadable, outside the root or larger
    than `max_bytes` is skipped. It finds copied text and nothing else: a
    test that was read and rewritten carries no mark.
    """
    marked = [(each, each.canary.encode("utf-8")) for each in index.tests if each.canary]
    if not marked:
        return []
    base = Path(root)
    found: dict[str, list[str]] = {}
    for path in dict.fromkeys(paths):
        try:
            if ".." in Path(path).parts or Path(path).is_absolute():
                continue
            file = base / path
            if not file.is_file() or file.stat().st_size > max_bytes:
                continue
            raw = file.read_bytes()
        except (OSError, ValueError):
            continue
        if CANARY_PREFIX.encode("utf-8") not in raw:
            continue
        for each, canary in marked:
            if canary in raw:
                found.setdefault(each.id, []).append(Path(path).as_posix())
    return [(each, path) for each, _ in marked for path in found.get(each.id, ())]


# --- writing ----------------------------------------------------------------------


def seal(
    root: Path,
    criterion: str,
    checks: Sequence[Check],
    source: bytes,
    *,
    runner: Sequence[str],
    model: str | None = None,
    now: datetime | None = None,
    canary: str | None = None,
) -> Sealed:
    """Store an approved test for `criterion` and return its entry. A test
    already sealed for the same words is replaced: one criterion, one test.
    `canary` is the mark the caller wrote into `source`, recorded so a run
    can look for it in the project (`leaks`). Raises `VaultError` when the
    vault cannot be written."""
    identifier = sealed_id(criterion)
    at = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    entry = Sealed(
        id=identifier,
        criterion=criterion,
        checks=tuple(checks),
        subjects=subjects_of(criterion, root),
        argv=(*runner, filename(identifier)),
        sha256=hashlib.sha256(source).hexdigest(),
        sealed_at=at.strftime(_AT),
        model=model,
        canary=canary,
    )
    index, note = read(root)
    if note is not None:
        raise VaultError(note.split(";")[0] + "; fix or delete it before sealing")
    tests = tuple(each for each in index.tests if each.id != identifier) + (entry,)
    where = directory(root)
    try:
        where.mkdir(parents=True, exist_ok=True)
        _write(where / filename(identifier), source)
        _write(
            where / INDEX,
            json.dumps(
                index.model_copy(update={"project": trust.key(root), "tests": tests}).model_dump(mode="json"),
                indent=2,
            ).encode("utf-8")
            + b"\n",
        )
    except OSError as exc:
        raise VaultError(f"the vault could not be written: {exc.strerror or exc}") from None
    return entry


def remove(root: Path, identifier: str) -> bool:
    """Delete one sealed test, its file included. False when there was none.
    Raises `VaultError` when the vault cannot be written."""
    index, note = read(root)
    if note is not None:
        raise VaultError(note.split(";")[0] + "; fix or delete it by hand")
    kept = tuple(each for each in index.tests if each.id != identifier)
    if len(kept) == len(index.tests):
        return False
    where = directory(root)
    try:
        _write(
            where / INDEX,
            json.dumps(index.model_copy(update={"tests": kept}).model_dump(mode="json"), indent=2).encode("utf-8")
            + b"\n",
        )
        (where / filename(identifier)).unlink(missing_ok=True)
    except OSError as exc:
        raise VaultError(f"the vault could not be written: {exc.strerror or exc}") from None
    return True


def _write(path: Path, payload: bytes) -> None:
    temp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    try:
        temp.write_bytes(payload)
        replace_file(temp, path)
    except OSError:
        try:
            temp.unlink()
        except OSError:
            pass
        raise


# --- running ----------------------------------------------------------------------


@dataclass(frozen=True)
class NotRun:
    """A sealed test that was not run, in the shape of `verifier.Run`: the
    verifier reads `problem` and calls the check inconclusive."""

    argv: tuple[str, ...]
    problem: str
    exit_code: int | None = None
    output: str = ""
    seconds: float | None = None
    started_at: str | None = None
    retry: Any = None


RunFn = Callable[[tuple[str, ...], Path, Mapping[str, str]], Any]
"""Run `argv` with the given directory as `cwd` and the given extra
environment, once more if it fails; return a `verifier.Run`. `cli.py` passes
`verifier.run_with_retry`."""

NOT_RERUN = "not re-run on save (balanced mode); shift+l or shift+c re-runs it"


class Runner:
    """Runs sealed tests on one copy of the project, each test once.

    What the verifier is handed as its `sealed` runner, by a caller that may
    run commands. The copy is made on the first run and removed by `close`,
    which the caller reaches in a `finally`.
    """

    def __init__(
        self,
        root: Path,
        index: Index,
        *,
        run: RunFn,
        make: Callable[[Path], Path] = replica.make,
        remove_copy: Callable[[Path], str | None] = replica.remove,
    ) -> None:
        self.root = Path(root)
        self._tests = {each.id: each for each in index.tests}
        self._run = run
        self._make = make
        self._remove = remove_copy
        self._copy: Path | None = None
        self._runs: dict[str, Any] = {}

    def run(self, identifier: str) -> Any:
        if identifier not in self._runs:
            self._runs[identifier] = self._run_one(identifier)
        return self._runs[identifier]

    def _run_one(self, identifier: str) -> Any:
        sealed = self._tests.get(identifier)
        if sealed is None:
            return NotRun(argv=(PREFIX + identifier,), problem="no sealed test is kept for this criterion")
        try:
            source = code(self.root, sealed)
        except VaultError as exc:
            return NotRun(argv=sealed.argv, problem=str(exc))
        try:
            # The command was built by code when the test was sealed; it is
            # still held to every rule a command from the goal is held to.
            TestPassesEvidence(type="test_passes", argv=sealed.argv)
        except ValidationError:
            return NotRun(argv=sealed.argv, problem="its command is not one samt may run; seal the criterion again")
        if self._copy is None:
            try:
                self._copy = self._make(self.root)
            except replica.ReplicaError as exc:
                return NotRun(argv=sealed.argv, problem=f"no copy of the project could be made ({exc})")
        target = self._copy / filename(sealed.id)
        try:
            target.write_bytes(source)
        except OSError as exc:
            return NotRun(argv=sealed.argv, problem=f"the copy could not be written ({exc.strerror or exc})")
        try:
            return self._run(
                sealed.argv, self._copy, replica.environment(self.root, self._copy, sealed.subjects)
            )
        finally:
            try:
                target.unlink()
            except OSError:
                pass

    @property
    def ran(self) -> tuple[tuple[str, Any], ...]:
        """(id, run) for every sealed test that reached the copy, for the
        ledger and for a replay."""
        return tuple((identifier, run) for identifier, run in self._runs.items() if not isinstance(run, NotRun))

    def close(self) -> tuple[str, ...]:
        """Remove the copy, if one was made; a note when it could not be."""
        if self._copy is None:
            return ()
        note = self._remove(self._copy)
        self._copy = None
        return (note,) if note else ()


class Replay:
    """A sealed runner that runs nothing: it answers each test with what the
    last look found (Balanced mode's look after a save must not run code),
    and anything else as not re-run."""

    def __init__(self, previous: Sequence[tuple[str, Any]]) -> None:
        self._previous = dict(previous)

    def run(self, identifier: str) -> Any:
        if identifier in self._previous:
            return self._previous[identifier]
        return NotRun(argv=(PREFIX + identifier,), problem=NOT_RERUN)

    @property
    def ran(self) -> tuple[tuple[str, Any], ...]:
        return ()

    def close(self) -> tuple[str, ...]:
        return ()
