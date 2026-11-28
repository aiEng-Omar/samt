"""`samt history`: every completed report appended under `.samt/`, read back by code alone.

Samt is a monitor, and a monitor that forgets every run cannot answer "when did
this break?" or show where the project is heading. This module appends one entry
per *completed full run* to `.samt/history/` and reads them back for display.

**The verifier never reads history.** That is the rule this module exists under,
and it is structural rather than promised: `.samt` is in `snapshot.SKIP_DIRS`, so
the walk never enters it and the model is never shown it; `loader.py` reads the
two input files and nothing else; and the only modules that import this one are
`cli.py` and `watch.py` — the two that already see every stage. A past verdict
that influenced a present one would make Samt trust itself instead of the disk,
which is the failure the whole product is built against. Tests pin all three
directions.

So history is *display and diagnosis only*. Nothing here is evidence, nothing
here is a verdict, and `samt history` never issues one: it reports what earlier
runs of the verifier said, with the date and the commit that produced each. For
the same reason the command's exit code never encodes a verdict — a stale
CONTRADICTED from last week must not be able to block a commit through a hook.

What an entry holds, and why so little:

- `report` is exactly the `--json` payload (`Report.model_dump`), so anything
  that can read `samt --json` can read history, and the report's own
  `schema_version` says which contract it was written under.
- `at`, `commit`, `run_tests`, `model`, `samt_version`, `source` are the
  circumstances a verdict has to be read against: a CONTRADICTED from a run
  without `--run-tests` means something different from one with it.
- Nothing else. Not the credential (it never reaches a `Report`, and a test
  greps every written byte for a planted key), not the snapshot (an entry is
  verdicts, never the outline that produced them), not the proposal's dropped
  claims (warnings, not outcomes). `Entry` forbids extra fields, so the file
  format cannot quietly grow.

One file per run, not one append-only log: a crash mid-write damages one entry
instead of the tail of everything, pruning is `unlink` instead of a rewrite, and
the directory sorts itself. Each write goes to a temp file beside the target and
lands with `os.replace`, so a reader never sees half an entry. `KEEP` bounds the
directory; the oldest go first and the trend view says how many runs are left, so
a pruned window is visible rather than silent.

The directory ignores itself. The first write also drops `.samt/.gitignore`
holding `*` — the convention `pytest`, `ruff` and `mypy` use — so history never
shows up in `git status` and Samt never edits a file the user wrote. It works on
the first run, in any VCS or none, with no `.git` check anywhere: Git stays an
enhancer (rule 5), and `commit` is simply None when there is nothing to read.

No LLM in this module's import graph, and no verifier either: it takes a finished
`Report`, writes it down, and reads it back.

Notices
-------
The one thing read back outside `samt history` is the *notices*: four facts
code derives by comparing a finished run with the runs before it -- a test
file that changed since its criterion was last met, a criterion whose text
changed since then, a criterion met in the previous run and failing in this
one, and how far HEAD has moved since the last full run. They are display:
`notices` takes an `Entry` that already holds its finished `Report` and returns
lines, and the caller prints them on stderr beside the report, never in it.
Nothing here can reach a claim, a check, a verdict, a tag, a count or an exit
code -- the rule above did not move (docs/boundaries/history.md, "History
notices").

To compare a test file across runs an entry carries `files`: for every path a
command the goal quotes names, the sha256 of its bytes and its count of test
functions. Content, not mtime and not Git, so it works on a plain folder.
"""

import hashlib
import json
import os
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from importlib import metadata
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from samt import languages, replace_file, screen
from samt.models import (
    CriterionReport,
    Report,
    TestPassesEvidence,
    Verdict,
    argv_paths,
    command_shaped,
    guard,
    placeholder,
    quoted_commands,
)
from samt.snapshot import skipped

DIRECTORY = ".samt"
RUNS = "history"
IGNORE = ".gitignore"
IGNORE_BODY = b"*\n"
"""What the first write leaves in `.samt/.gitignore`: this directory is Samt's
output, never the project's work, and never the user's to maintain."""

SUFFIX = ".json"
KEEP = 500
"""How many entries the directory holds. Every entry is a paid model call, so
hundreds is a long history; beyond this the oldest are deleted, and the trend
view says what the window covers."""

HISTORY_VERSION = 1
UNKNOWN = "unknown"

_STAMP = "%Y%m%dT%H%M%SZ"
"""The filename's instant. No `:` — Windows forbids it in a name — and no
separators to normalise, so byte order and time order agree."""

_AT = "%Y-%m-%dT%H:%M:%SZ"
_AT_PATTERN = r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$"

_SHA = re.compile(r"(?:[0-9a-f]{40}|[0-9a-f]{64})")
"""A commit id as Git writes it, sha1 or sha256."""

_MAX_SEQ = 1000
_SHORT = 7

LOOKBACK = 50
"""How many runs back a live run looks for the one where a criterion was last
met. `samt history` reads the whole window; a run reads this many, so its cost
does not grow with the directory."""

STAMP_MAX_BYTES = 64 * 1024 * 1024
STAMP_MAX_FILES = 5000
"""Beyond either, a path is recorded as there and not compared: a stamp is a
courtesy on a run, never a reason for one to take minutes."""

_LATEST_TRIES = 5


class FileStamp(BaseModel):
    """What one test file -- or one directory of them -- looked like when a run
    ended. No content: a digest and a count."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    """Of a file's bytes; for a directory, of its files' paths and digests in
    order, caches left out. None when the path was there and too large to
    read: known to exist, never compared."""

    tests: int | None = Field(default=None, ge=0)
    """Test functions by name (`languages.count_tests`, the rule `samt sync`
    states). None when nothing under the path is a language Samt outlines."""


class Entry(BaseModel):
    """One completed run, as it sits on disk.

    Defined here rather than in `models.py` on purpose: `models.py` is in the
    verifier's import graph, and the cleanest way to keep "the verifier never
    reads history" mechanical is for the word not to appear there at all. This
    is a file format, like `sync.Plan`, not a stage of the pipeline.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    history_version: int = HISTORY_VERSION
    """The contract for anything reading these files. Bumped when a consumer
    would break; an entry from a future version fails validation and is skipped
    with a note rather than half-read."""

    at: str = Field(pattern=_AT_PATTERN)
    """UTC, to the second: `2026-09-06T14:03:22Z`."""

    source: Literal["cli", "watch"]
    """Which command produced it. The free check, chat, `samt sync` and every
    MCP tool write nothing, so there is no third value."""

    commit: str | None = Field(default=None, pattern=_SHA.pattern)
    """HEAD when the run happened, read from `.git` by code. None on a plain
    folder — Git is an enhancer, never a requirement."""

    run_tests: bool
    """Whether commands were allowed to run. A verdict from a run without it
    means something different, so it travels with the verdict."""

    model: str | None = None
    """The model that proposed, as resolved. None when none was asked."""

    tokens: dict[str, int] | None = None
    """What the provider counted for the call, `{"in": prompt, "out":
    completion}`. None when no model was asked or none was reported. The cost
    of a run as a fact on its entry, so "predictable" can be checked."""

    cost: float | None = None
    """What the provider said the call cost, in USD. None when no model was
    asked, none was reported, or the entry predates the field."""

    samt_version: str = UNKNOWN
    report: Report
    """Exactly what `--json` prints."""

    files: dict[str, FileStamp] | None = None
    """The test files the goal's commands name, as they were when the run
    ended (`stamps`), keyed by the path as the command spells it. None on an
    entry written before the field: a baseline for nothing."""


@dataclass(frozen=True)
class Written:
    """What one `write` did: the entry's path, whether this was the first (so
    the caller can say once that the directory now exists), and any note from
    pruning. Pruning never fails a run."""

    path: Path
    created: bool
    notes: tuple[str, ...] = ()


def created_note(root: Path) -> str:
    """The one-time line for a project's first entry. Said once, on stderr: a
    new directory in someone's project should announce itself, and then never
    again."""
    directory = Path(root) / DIRECTORY
    return (
        f"history: {directory / RUNS} created "
        f"(git-ignored by {directory / IGNORE}); `samt history` reads it"
    )


# --- writing ----------------------------------------------------------------------


def write(
    root: Path,
    report: Report,
    *,
    source: Literal["cli", "watch"],
    run_tests: bool,
    model: str | None,
    tokens: dict[str, int] | None = None,
    cost: float | None = None,
    files: dict[str, FileStamp] | None = None,
    now: datetime | None = None,
    keep: int = KEEP,
) -> Written:
    """Append one entry for a completed run. Raises `OSError` if it cannot.

    The caller warns and carries on: a run's verdicts are the disk's word and
    never depend on whether they could be written down. `now` and `keep` are
    for tests; the filename's instant and the entry's `at` are the same one.
    """
    at = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    base = Path(root) / DIRECTORY
    directory = base / RUNS
    _inside(root, base, directory)
    created = not directory.exists()
    directory.mkdir(parents=True, exist_ok=True)
    _inside(root, base, directory)
    _ignore_self(base)

    entry = entry_now(
        root,
        report,
        source=source,
        run_tests=run_tests,
        model=model,
        tokens=tokens,
        cost=cost,
        files=files,
        now=at,
    )
    payload = entry.model_dump_json().encode("utf-8")

    path = _free(directory, at.strftime(_STAMP))
    # Beside the target, so `os.replace` stays on one volume and is atomic; a
    # reader never sees a partial entry, and a crash leaves at most a `.tmp`.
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
    return Written(path=path, created=created, notes=_prune(directory, keep))


def entry_now(
    root: Path,
    report: Report,
    *,
    source: Literal["cli", "watch"],
    run_tests: bool,
    model: str | None = None,
    tokens: dict[str, int] | None = None,
    cost: float | None = None,
    files: dict[str, FileStamp] | None = None,
    now: datetime | None = None,
) -> Entry:
    """The entry for a run that just finished, in memory: what `write` puts on
    disk, and what `notices` compares with the runs before it -- built before
    it is written, so a run is never its own baseline."""
    at = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    return Entry(
        at=at.strftime(_AT),
        source=source,
        commit=head(root),
        run_tests=run_tests,
        model=model,
        tokens=tokens,
        cost=cost,
        samt_version=version(),
        report=report,
        files=files,
    )


def _inside(root: Path, *paths: Path) -> None:
    """Raise `OSError` unless each of `paths` is the project's own folder:
    not a link or a junction, and inside `root` once resolved. A cloned
    repository can ship `.samt` or `.samt/history` as a link (the security
    review of 2026-11-25, L1): followed, an entry would be written, and old
    `.json` files pruned, in a folder the repository chose. The caller warns
    and carries on, as for any history that cannot be written."""
    top = Path(root).resolve()
    for path in paths:
        if path.is_symlink() or path.is_junction():
            raise OSError(f"{path} is a link; samt writes its history only inside the project")
        if path.exists():
            resolved = path.resolve()
            if resolved != top and top not in resolved.parents:
                raise OSError(f"{path} resolves outside the project ({resolved}); no history written")


ENTRY = re.compile(r"^\d{8}T\d{6}Z(?:-\d+)?\.json$")
"""An entry's filename as `write` names it (`_STAMP`, then `-2`, `-3` within
one second): the only files the reader opens and the prune deletes, so no
other `.json` in the folder is ever touched."""


def _ignore_self(base: Path) -> None:
    """Drop `.samt/.gitignore` holding `*` once, and never rewrite it: an
    existing one is the user's, even if they emptied it."""
    path = base / IGNORE
    if path.exists():
        return
    try:
        path.write_bytes(IGNORE_BODY)
    except OSError:
        pass  # the entry matters; the courtesy does not


def _free(directory: Path, stamp: str) -> Path:
    """The first unused name for this instant: `<stamp>.json`, then `-2`, `-3`."""
    for seq in range(1, _MAX_SEQ + 1):
        name = f"{stamp}{SUFFIX}" if seq == 1 else f"{stamp}-{seq}{SUFFIX}"
        path = directory / name
        if not path.exists():
            return path
    raise OSError(f"{directory}: {_MAX_SEQ} entries already carry the stamp {stamp}")


def _prune(directory: Path, keep: int) -> tuple[str, ...]:
    """Delete the oldest entries beyond `keep`. Never raises: a file another
    process holds is left for the next run to collect."""
    try:
        names = _names(directory)
    except OSError as exc:
        return (f"{directory} could not be listed: {exc}",)
    doomed = names[: max(len(names) - keep, 0)]
    failed = 0
    for name in doomed:
        try:
            (directory / name).unlink()
        except FileNotFoundError:
            pass
        except OSError:
            failed += 1
    if failed:
        return (f"{directory}: {failed} old {_n(failed, 'entry', 'entries')} could not be deleted",)
    return ()


# --- reading ----------------------------------------------------------------------


def read(root: Path, last: int | None = None) -> tuple[list[Entry], list[str]]:
    """Every readable entry, oldest first, and one note per thing that was not.
    With `last`, only the newest that many files are opened.

    Fails open, like the hooks: a damaged file, or one written by a version
    whose format has moved on, is skipped and counted. Not being able to read
    the past is never a reason to fail the present.
    """
    directory = Path(root) / DIRECTORY / RUNS
    try:
        names = _names(directory)
    except FileNotFoundError:
        return [], []
    except OSError as exc:
        return [], [f"{directory} could not be read: {exc}"]
    if last is not None:
        names = names[-last:] if last > 0 else []

    entries: list[Entry] = []
    skipped = 0
    for name in names:
        try:
            entries.append(Entry.model_validate_json((directory / name).read_bytes()))
        except (OSError, ValidationError, ValueError):
            skipped += 1
    notes: list[str] = []
    if skipped:
        notes.append(
            f"{skipped} of {_n(len(names), 'history entry', 'history entries')} "
            "could not be read (damaged, or written by another version); skipped"
        )
    return entries, notes


def latest(root: Path) -> Entry | None:
    """The newest readable entry, opening one file when it can: what the
    window's staleness line needs, asked on every free check. A damaged newest
    file falls back a few runs; None when there is no history to read."""
    directory = Path(root) / DIRECTORY / RUNS
    try:
        names = _names(directory)
    except OSError:
        return None
    for name in reversed(names[-_LATEST_TRIES:]):
        try:
            return Entry.model_validate_json((directory / name).read_bytes())
        except (OSError, ValidationError, ValueError):
            continue
    return None


def _names(directory: Path) -> list[str]:
    """Entry filenames in time order. Raises `OSError` (`FileNotFoundError`
    when there is no history at all)."""
    return sorted(
        (item.name for item in directory.iterdir() if ENTRY.match(item.name)),
        key=_key,
    )


def _key(name: str) -> tuple[str, int]:
    """Sort key for an entry filename.

    Bytewise, `...Z-2.json` sorts *before* `...Z.json` (`-` precedes `.`), so
    plain name order would put a second run in the same second first and prune
    the wrong file. Both the reader and the prune use this.
    """
    stem = name[: -len(SUFFIX)] if name.endswith(SUFFIX) else name
    stamp, _, seq = stem.partition("-")
    try:
        return stamp, int(seq) if seq else 1
    except ValueError:
        return stamp, 1


# --- the circumstances ------------------------------------------------------------


def head(root: Path) -> str | None:
    """HEAD's commit id, read from `.git` without running Git. None when there
    is nothing to read: a plain folder, a worktree (`.git` is a file there, and
    the real directory is elsewhere), an unborn branch, an unreadable file.

    Never raises. A commit id is a nicety on an entry; failing a run over one
    would be absurd.
    """
    git = Path(root) / ".git"
    if not git.is_dir():
        return None
    text = _text(git / "HEAD")
    if text is None:
        return None
    text = text.strip()
    if _SHA.fullmatch(text):
        return text  # detached: HEAD holds the id itself
    if not text.startswith("ref:"):
        return None
    ref = text[len("ref:") :].strip()
    if not ref or ".." in ref.split("/"):
        return None

    loose = _text(git / Path(ref))
    if loose is not None and _SHA.fullmatch(loose.strip()):
        return loose.strip()

    packed = _text(git / "packed-refs")
    if packed is None:
        return None
    for line in packed.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or line.startswith("^"):
            continue  # a comment, or the tag a peeled line points at
        sha, _, name = line.partition(" ")
        if name.strip() == ref and _SHA.fullmatch(sha):
            return sha
    return None


def _text(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None


def version() -> str:
    """Samt's installed version, or `unknown` when it is not installed as a
    package (a checkout run in place, or the `samt-cli` name)."""
    for name in ("samt", "samt-cli"):
        try:
            return metadata.version(name)
        except metadata.PackageNotFoundError:
            continue
    return UNKNOWN


# --- what one entry says about one criterion --------------------------------------


@dataclass(frozen=True)
class State:
    """A criterion as one run found it: the report's own words, nothing derived."""

    met: bool
    verdicts: tuple[str, ...]
    text: str
    guard: bool = False
    """A `guard:` line: `met` is the evidence's word, never progress, so the
    timeline says holds / BROKEN for it."""


@dataclass(frozen=True)
class Appearance:
    """The first run in which a criterion came out CONTRADICTED."""

    phase: int
    criterion: int
    at: str
    commit: str | None
    item: str
    """The PROJECT_STATE.md Done line that run's verifier contradicted."""

    still: bool
    """Whether the newest run says so too."""


def state(entry: Entry, phase: int, criterion: int) -> State | None:
    """How `entry` found one criterion, or None when its goal had no such
    number. Criteria are matched by number, exactly as claims point at them."""
    for reported in entry.report.phases:
        if reported.number != phase:
            continue
        for item in reported.criteria:
            if item.number == criterion:
                return State(
                    met=item.met,
                    verdicts=tuple(sorted(result.verdict.value for result in item.results)),
                    text=item.text,
                    guard=guard(item.text),
                )
    return None


def first_contradicted(entries: list[Entry]) -> list[Appearance]:
    """Every criterion that has ever been CONTRADICTED, at the run where it
    first was, in phase and criterion order."""
    seen: dict[tuple[int, int], Appearance] = {}
    for entry in entries:
        for result in entry.report.contradictions:
            key = (result.claim.phase, result.claim.criterion)
            if key in seen:
                continue
            seen[key] = Appearance(
                phase=key[0],
                criterion=key[1],
                at=entry.at,
                commit=entry.commit,
                item=result.contradicted_item or "",
                still=False,
            )
    if not seen:
        return []
    latest = {
        (result.claim.phase, result.claim.criterion) for result in entries[-1].report.contradictions
    }
    return [
        Appearance(**{**vars(appearance), "still": key in latest})
        for key, appearance in sorted(seen.items())
    ]


# --- the test files a run's commands name -----------------------------------------


def stamps(root: Path, report: Report) -> dict[str, FileStamp]:
    """A stamp for every path the goal's commands name that is on disk now.

    The paths are read from the criteria's own quoted commands and from the
    argv of any command claim in the report -- the goal's words, so a run that
    ran no command stamps the same files as one that did. A path that is not
    there has no entry; one too large to read has an entry with no digest.
    Never raises: a file that cannot be read is simply not stamped.
    """
    found: dict[str, FileStamp] = {}
    for phase in report.phases:
        for item in phase.criteria:
            for path in _command_paths(item):
                if path not in found:
                    stamp = _stamp(Path(root), path)
                    if stamp is not None:
                        found[path] = stamp
    return found


def _command_paths(item: CriterionReport) -> list[str]:
    """The arguments of a criterion's commands that could be a file: every
    token after the runner that is not an option, a pytest node id cut back to
    its file, a trailing slash dropped. Whether one *is* a file is the disk's
    to say (`_stamp`); `pytest -k expr` offers `expr`, and nothing is there."""
    argvs = list(quoted_commands(item.text))
    for result in item.results:
        for evidence in result.claim.evidence:
            if isinstance(evidence, TestPassesEvidence):
                argvs.append(evidence.argv)
    paths: list[str] = []
    for argv in argvs:
        for path in argv_paths(argv):
            if path not in paths:
                paths.append(path)
    return paths


def _stamp(root: Path, path: str) -> FileStamp | None:
    """The stamp of one path under `root`, or None when it is not there, is
    outside the project, or cannot be read."""
    try:
        base = root.resolve()
        target = (base / path).resolve()
        if target != base and base not in target.parents:
            return None
        if target.is_file():
            if target.stat().st_size > STAMP_MAX_BYTES:
                return FileStamp()
            raw = target.read_bytes()
            return FileStamp(sha256=hashlib.sha256(raw).hexdigest(), tests=_tests(path, raw))
        if target.is_dir():
            return _directory_stamp(target)
    except (OSError, ValueError):
        return None
    return None


def _directory_stamp(directory: Path) -> FileStamp:
    """One digest over a directory's files, in path order, with the caches and
    build output the snapshot skips left out: a `__pycache__` rewritten by
    every run is not the test changing."""
    digest = hashlib.sha256()
    tests: int | None = None
    files = size = 0
    for current, names, filenames in os.walk(directory):
        names[:] = sorted(name for name in names if not skipped(name))
        for name in sorted(filenames):
            file = Path(current) / name
            relative = file.relative_to(directory).as_posix()
            try:
                raw = file.read_bytes()
            except OSError:
                digest.update(f"{relative}\0unreadable\n".encode("utf-8"))
                continue
            files += 1
            size += len(raw)
            if files > STAMP_MAX_FILES or size > STAMP_MAX_BYTES:
                return FileStamp()
            digest.update(f"{relative}\0{hashlib.sha256(raw).hexdigest()}\n".encode("utf-8"))
            counted = _tests(relative, raw)
            if counted is not None:
                tests = (tests or 0) + counted
    return FileStamp(sha256=digest.hexdigest(), tests=tests)


def _tests(path: str, raw: bytes) -> int | None:
    """Test functions in one file by `samt sync`'s rule, or None when the file
    is not a language Samt outlines or is not text."""
    language = languages.for_path(path)
    if language is None:
        return None
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return None
    symbols, _ = languages.outline(text, language)
    return languages.count_tests(path, symbols)


# --- notices ----------------------------------------------------------------------
#
# Four facts about a run, each a comparison with an earlier one. None is a
# verdict and none carries a verdict's word: a notice attributes ("was met in
# the previous run") and points ("review: git diff ..."). The caller prints
# them beside the report; nothing here is handed anything it could change.


@dataclass(frozen=True)
class Notice:
    kind: Literal["tamper", "goal", "regression"]
    phase: int
    criterion: int
    at: str
    """The run that said it."""

    text: str
    """The full per-criterion sentence: what `samt history` lists."""

    path: str | None = None
    """For a tamper notice, the test file or directory it is about."""

    then_tests: int | None = None
    """Its test functions in the run where the criterion was last met."""

    now_tests: int | None = None
    """Its test functions now; None when gone or not countable."""

    gone: bool = False

    baseline: str = ""
    """The run where the criterion was last met, named for a reader."""

    commit: str | None = None
    """That run's commit, for the diff to review."""


Baseline = tuple[Entry, CriterionReport]
"""The run where a criterion was last met, and the criterion as that run had it."""


def notices(current: Entry, earlier: Sequence[Entry]) -> list[Notice]:
    """What `current` -- a run that just finished -- differs in from the runs
    before it (`earlier`, oldest first; at most `LOOKBACK` of them are read).

    Criteria are matched by number, as claims are. A criterion never met in
    the window has no baseline and gets no notice: there is nothing to have
    changed *since*.
    """
    window = list(earlier[-LOOKBACK:])

    def last_met(phase: int, criterion: int) -> Baseline | None:
        for entry in reversed(window):
            item = _criterion(entry, phase, criterion)
            if item is not None and item.met:
                return entry, item
        return None

    return _notices(current, window[-1] if window else None, last_met)


def all_notices(entries: Sequence[Entry]) -> list[Notice]:
    """Every notice any run in the window said, each once, at the run that
    first said it. One pass: the baseline of each criterion is carried forward
    as the runs are read."""
    met: dict[tuple[int, int], Baseline] = {}
    seen: set[tuple[str, int, int, str]] = set()
    found: list[Notice] = []
    for index, entry in enumerate(entries):
        if index:
            for notice in _notices(entry, entries[index - 1], lambda p, c: met.get((p, c))):
                key = (notice.kind, notice.phase, notice.criterion, notice.text)
                if key not in seen:
                    seen.add(key)
                    found.append(notice)
        for phase in entry.report.phases:
            for item in phase.criteria:
                if item.met:
                    met[(phase.number, item.number)] = (entry, item)
    return found


def _notices(
    current: Entry,
    previous: Entry | None,
    last_met: Callable[[int, int], Baseline | None],
) -> list[Notice]:
    goal_now = {item.text for phase in current.report.phases for item in phase.criteria}
    found: list[Notice] = []
    for phase in current.report.phases:
        for item in phase.criteria:
            if placeholder(item.text):
                continue
            baseline = last_met(phase.number, item.number)
            if baseline is None:
                continue
            then_entry, then = baseline
            label = f"{phase.number}.{item.number}"

            def notice(kind: Literal["tamper", "goal", "regression"], text: str) -> Notice:
                return Notice(kind, phase.number, item.number, current.at, text)

            if then.text != item.text:
                # Asking for less is the other way to make a check pass. Not
                # said when the old text still stands elsewhere: the line was
                # renumbered, and this number now holds a different one.
                if then.text not in goal_now:
                    found.append(
                        notice(
                            "goal",
                            f"{label}'s text changed since it was last met "
                            f"({_run(then_entry)}); it read: {_trim(then.text)}",
                        )
                    )
                continue
            for path, text, before, after in _tamper(label, then_entry, then, current):
                found.append(
                    Notice(
                        "tamper",
                        phase.number,
                        item.number,
                        current.at,
                        text,
                        path=path,
                        then_tests=before.tests,
                        now_tests=None if after is None else after.tests,
                        gone=after is None,
                        baseline=_run(then_entry),
                        commit=then_entry.commit,
                    )
                )
            if then_entry is previous and _failed(item):
                found.append(notice("regression", _regression(label, item, then_entry)))
    return found


def _tamper(
    label: str, then_entry: Entry, then: CriterionReport, current: Entry
) -> list[tuple[str, str, FileStamp, FileStamp | None]]:
    """(path, line, stamp then, stamp now or None when gone) per test file of
    this criterion's commands whose bytes differ from the run where the
    criterion was last met, or that is gone. It says *review*, never
    *weakened*: a test file also changes when tests are added."""
    if then_entry.files is None or current.files is None:
        return []
    lines: list[tuple[str, str, FileStamp, FileStamp | None]] = []
    for path in _command_paths(then):
        before = then_entry.files.get(path)
        if before is None or before.sha256 is None:
            continue
        after = current.files.get(path)
        if after is None:
            gone = f"{path} is no longer there; it was when {label} was last met ({_run(then_entry)})"
            lines.append((path, gone, before, None))
            continue
        if after.sha256 is None or after.sha256 == before.sha256:
            continue
        line = f"{path} changed since {label} was last met ({_run(then_entry)})"
        if before.tests is not None and after.tests is not None and before.tests != after.tests:
            line += f"; {_n(before.tests, 'test function')} then, {after.tests} now"
        if then_entry.commit:
            line += f" -- review: git diff {_short(then_entry.commit)} -- {path}"
        else:
            line += " -- review it"
        lines.append((path, line, before, after))
    return lines


GROWN_SHOWN = 3
"""How many grown test files the one quiet line names before a count."""

_GONE, _LOST, _CHANGED, _GREW = range(4)


def said(found: Sequence[Notice]) -> list[str]:
    """How a run says its notices: once per file, the loss first.

    `notices` says one per criterion, which `samt history` keeps. A run
    printing that verbatim said `tests/golden` nine times over, once per
    criterion naming it, and every time that it had *more* tests -- found
    live on 2026-10-04, and noise of the kind that teaches a reader to skip
    every notice. So here every tamper notice about one path is one line
    naming every criterion it touches, in the worst of its tiers:

    1. gone -- the file is not there;
    2. lost test functions -- the reward hack these notices exist for;
    then the regressions and goal changes, one line each, as before;
    3. changed with the count unmoved or not countable -- an assertion may
       have been weakened, so it is not folded;
    4. only grew -- one quiet line for all such files together.

    The same facts, sorted and joined; nothing here adds, drops or judges a
    notice, and no line carries a verdict word.
    """
    by_path: dict[str, list[Notice]] = {}
    others: list[Notice] = []
    for each in found:
        if each.kind == "tamper" and each.path is not None:
            by_path.setdefault(each.path, []).append(each)
        else:
            others.append(each)

    tiers: dict[int, list[str]] = {_GONE: [], _LOST: [], _CHANGED: [], _GREW: []}
    for path, group in by_path.items():
        tier = min(_tier(each) for each in group)
        if tier == _GREW:
            tiers[_GREW].append(path)
            continue
        labels = _labels(group)
        were = "was" if len(group) == 1 else "were"
        if tier == _GONE:
            first = next(each for each in group if each.gone)
            tiers[_GONE].append(f"{path} is GONE -- it was there when {labels} {were} last met ({first.baseline})")
        elif tier == _LOST:
            lost = [each for each in group if _tier(each) == _LOST]
            worst = max(lost, key=lambda each: (each.then_tests or 0) - (each.now_tests or 0))
            then, now = worst.then_tests or 0, worst.now_tests or 0
            head = f"{path} LOST {then - now} of {then} test functions since {labels} {were} last met"
            if len({each.baseline for each in group}) > 1:
                head += f" (the biggest loss: {worst.phase}.{worst.criterion}, {worst.baseline})"
            else:
                head += f" ({worst.baseline})"
            tiers[_LOST].append(head + _review(path, worst))
        else:
            oldest = group[0]
            tiers[_CHANGED].append(
                f"{path} changed since {labels} {were} last met ({oldest.baseline})" + _review(path, oldest)
            )

    lines = [*tiers[_GONE], *tiers[_LOST], *(each.text for each in others), *tiers[_CHANGED]]
    grown = tiers[_GREW]
    if grown:
        names = ", ".join(grown[:GROWN_SHOWN])
        if len(grown) > GROWN_SHOWN:
            names += f" and {len(grown) - GROWN_SHOWN} more"
        noun = "1 test file" if len(grown) == 1 else f"{len(grown)} test files"
        their = "its" if len(grown) == 1 else "their"
        lines.append(
            f"{noun} gained test functions since {their} criteria were last met ({names}) "
            "-- samt history has the detail"
        )
    return lines


def _tier(notice: Notice) -> int:
    if notice.gone:
        return _GONE
    if notice.then_tests is not None and notice.now_tests is not None:
        if notice.now_tests < notice.then_tests:
            return _LOST
        if notice.now_tests > notice.then_tests:
            return _GREW
    return _CHANGED


def _labels(group: Sequence[Notice]) -> str:
    labels = list(dict.fromkeys(f"{each.phase}.{each.criterion}" for each in group))
    if len(labels) == 1:
        return labels[0]
    return ", ".join(labels[:-1]) + " and " + labels[-1]


def _review(path: str, notice: Notice) -> str:
    return f" -- review: git diff {_short(notice.commit)} -- {path}" if notice.commit else " -- review it"


def _regression(label: str, item: CriterionReport, previous: Entry) -> str:
    if guard(item.text):
        line = f"{label} (guard) held in the previous run ({_run(previous)}) and is BROKEN in this one"
    else:
        line = f"{label} was met in the previous run ({_run(previous)}) and is not met in this one"
    if previous.commit:
        line += f"; last good commit {_short(previous.commit)}"
    return line


def _failed(item: CriterionReport) -> bool:
    """Looked at, and a check failed outright. A criterion that was not run,
    not proposed or dropped did not regress: the tool did not look. Nor did
    one whose every failing check is inconclusive -- a command that timed out
    or could not start, a file that could not be read or moved, a hollow
    test: a known failure is proof, the unknown is its absence."""
    return item.verifiable and any(
        not check.ok and not check.inconclusive for result in item.results for check in result.checks
    )


def _criterion(entry: Entry, phase: int, criterion: int) -> CriterionReport | None:
    for reported in entry.report.phases:
        if reported.number == phase:
            for item in reported.criteria:
                if item.number == criterion:
                    return item
    return None


def unstamped(entry: Entry) -> list[str]:
    """The command criteria no tamper notice can ever be about: nothing their
    command names is a file on disk (`pytest -q`). Said by `samt history`, so
    the limit is visible where the notices are."""
    if entry.files is None:
        return []
    return [
        f"{phase.number}.{item.number}"
        for phase in entry.report.phases
        for item in phase.criteria
        if command_shaped(item.text)
        and not placeholder(item.text)
        and not any(path in entry.files for path in _command_paths(item))
    ]


def notice_lines(entries: Sequence[Entry]) -> list[str]:
    """The Notices section of the trend, and what no notice can cover."""
    lines: list[str] = []
    found = all_notices(entries)
    if found:
        lines.extend(["", "Notices:"])
        lines.extend(f"  {screen.moment(each.at)}  {each.text}" for each in found)
    blind = unstamped(entries[-1])
    if blind:
        why = "its command names no file" if len(blind) == 1 else "their commands name no file"
        lines.extend(["", f"No tamper notice is possible for {', '.join(blind)}: {why}"])
    return lines


_TRIM = 100


def _trim(text: str) -> str:
    line = " ".join(text.split())
    return line if len(line) <= _TRIM else line[: _TRIM - 3] + "..."


def _run(entry: Entry) -> str:
    """A run, named for a reader: its minute, and its commit when it had one."""
    return f"{_when(entry.at)}, {_short(entry.commit)}" if entry.commit else _when(entry.at)


# --- staleness: how far HEAD moved since the last full run ------------------------

_COMMIT_MOVE = re.compile(r"^commit(?: \((?:initial|merge)\))?: ")
"""A reflog message that is one new commit on HEAD. An amend, a pull, a reset,
a rebase, a checkout move HEAD too, and by a number the log does not state."""


def staleness(root: Path) -> str | None:
    """How far HEAD has moved since the newest entry's commit, as one line for
    `samt watch`'s header, or None when there is nothing to say: no history, a
    run without a commit, a plain folder, or HEAD where the run left it.

    Read from `.git/logs/HEAD` as text. Samt runs no Git: the count is exact
    when every move since was a commit, and otherwise the line says HEAD moved
    and gives no number. Never raises.
    """
    entry = latest(root)
    if entry is None or entry.commit is None:
        return None
    now = head(root)
    if now is None or now == entry.commit:
        return None
    count = _commits_since(Path(root) / ".git" / "logs" / "HEAD", entry.commit, now)
    if count is None:
        return f"HEAD moved since the last full run ({_short(entry.commit)} -> {_short(now)})"
    return f"{_n(count, 'commit')} since the last full run ({_short(entry.commit)})"


def _commits_since(log: Path, commit: str, now: str) -> int | None:
    """How many commits the reflog holds from `commit` to `now`, or None when
    it cannot say: the commit is not in it, the chain is broken, or one of the
    moves was not a commit."""
    text = _text(log)
    if text is None:
        return None
    moves: list[tuple[str, str, str]] = []
    for line in text.splitlines():
        heads, tab, message = line.partition("\t")
        parts = heads.split()
        if not tab or len(parts) < 2:
            continue
        moves.append((parts[0], parts[1], message))
    arrived = [index for index, move in enumerate(moves) if move[1] == commit]
    if arrived:
        after = moves[arrived[-1] + 1 :]
    else:
        left = [index for index, move in enumerate(moves) if move[0] == commit]
        if not left:
            return None
        after = moves[left[0] :]
    at = commit
    for old, new, message in after:
        if old != at or not _COMMIT_MOVE.match(message):
            return None
        at = new
    return len(after) if after and at == now else None


# --- the trend --------------------------------------------------------------------


def trend(entries: list[Entry], *, keep: int = KEEP) -> list[str]:
    """One line per run, newest last, then where each CONTRADICTED began."""
    lines = [
        f"{DIRECTORY}/{RUNS}: {_n(len(entries), 'run')}, "
        f"{screen.moment(entries[0].at)} to {screen.moment(entries[-1].at)} "
        f"(keeps the last {keep})",
        "",
    ]
    rows = [
        (
            screen.moment(entry.at),
            _short(entry.commit),
            _phase(entry),
            _met(entry),
            _looked(entry),
            str(entry.report.verified),
            str(entry.report.unverified),
            str(entry.report.contradicted),
            _tokens(entry),
            _cost(entry),
            entry.model or "-",
            "--run-tests" if entry.run_tests else "",
        )
        for entry in entries
    ]
    lines.extend(
        _table(
            ("date", "commit", "phase", "met", "looked", "V", "U", "C", "tokens", "cost", "model", ""),
            rows,
        )
    )
    lines.extend(contradiction_lines(entries))
    lines.extend(notice_lines(entries))
    return lines


def contradiction_lines(entries: list[Entry]) -> list[str]:
    """The "first seen" section: what broke, when, and whether it still is."""
    appearances = first_contradicted(entries)
    if not appearances:
        return []
    lines = ["", "CONTRADICTED first seen:"]
    for each in appearances:
        still = (
            "still contradicted in the last run"
            if each.still
            else "not contradicted in the last run"
        )
        where = f" ({_short(each.commit)})" if each.commit else ""
        lines.append(
            f"  {each.phase}.{each.criterion}  {screen.moment(each.at)}{where}; {still}"
        )
        if each.item:
            lines.append(f"       > {each.item}")
    return lines


# --- one criterion over time ------------------------------------------------------

FIRST = "<- first CONTRADICTED"
CHANGED = "(criterion text changed)"
ABSENT = "(not in goal)"


def timeline(entries: list[Entry], phase: int, criterion: int) -> list[str]:
    """One criterion, transitions only: every run that said something different
    from the run before it, plus the newest run whatever it says.

    Hundreds of identical runs are the normal case, so printing them all would
    bury the two that matter. A run whose goal file had no such number is a
    state of its own, not a gap: a criterion can be deleted and come back.
    """
    states = [state(entry, phase, criterion) for entry in entries]
    last = next((each for each in reversed(states) if each is not None), None)
    heading = f"{phase}.{criterion} {last.text}" if last else f"{phase}.{criterion} {ABSENT}"

    marked = next(
        (index for index, each in enumerate(states) if each and "CONTRADICTED" in each.verdicts),
        None,
    )
    shown = [0]
    for index in range(1, len(states)):
        if states[index] != states[shown[-1]]:
            shown.append(index)
    if shown[-1] != len(states) - 1:
        shown.append(len(states) - 1)

    lines = [heading]
    previous = -1
    for index in shown:
        gap = index - previous - 1
        if gap > 0 and previous >= 0:
            lines.append(f"  ({_n(gap, 'run')} unchanged)")
        lines.append(_entry_line(entries[index], states[index], states[previous] if previous >= 0 else None, index == marked))
        previous = index
    return lines


def _entry_line(entry: Entry, current: State | None, before: State | None, first: bool) -> str:
    if current is None:
        body = ABSENT
    else:
        verdicts = ", ".join(current.verdicts) if current.verdicts else "no claim"
        if current.guard:
            word = "holds" if current.met else "BROKEN"
        else:
            word = "met" if current.met else "NOT met"
        body = f"{word:7}  {verdicts}"
    line = f"  {screen.moment(entry.at)} {_short(entry.commit):8} {body}"
    if first:
        line = f"{line}   {FIRST}"
    if current and before and current.text != before.text:
        line = f"{line}   {CHANGED}"
    return line


# --- the JSON summary -------------------------------------------------------------


def summary(entries: list[Entry]) -> dict:
    """What `--json` prints: the runs and where each contradiction began.

    A summary, not the entries themselves — those are already JSON files on
    disk, and a project's whole history on stdout would be tens of megabytes.
    """
    return {
        "history_version": HISTORY_VERSION,
        "runs": [_run_summary(entry) for entry in entries],
        "first_contradicted": [
            {
                "phase": each.phase,
                "criterion": each.criterion,
                "at": each.at,
                "commit": each.commit,
                "item": each.item,
                "still": each.still,
            }
            for each in first_contradicted(entries)
        ],
        "notices": [
            {
                "kind": each.kind,
                "phase": each.phase,
                "criterion": each.criterion,
                "at": each.at,
                "text": each.text,
                "path": each.path,
            }
            for each in all_notices(entries)
        ],
    }


def criterion_summary(entries: list[Entry], phase: int, criterion: int) -> dict:
    """What `--json --criterion P.C` prints: the transitions, in order."""
    states = [state(entry, phase, criterion) for entry in entries]
    shown = [0] if states else []
    for index in range(1, len(states)):
        if states[index] != states[shown[-1]]:
            shown.append(index)
    if shown and shown[-1] != len(states) - 1:
        shown.append(len(states) - 1)
    return {
        "history_version": HISTORY_VERSION,
        "phase": phase,
        "criterion": criterion,
        "transitions": [
            {
                "at": entries[index].at,
                "commit": entries[index].commit,
                "run_tests": entries[index].run_tests,
                "in_goal": states[index] is not None,
                "met": states[index].met if states[index] else None,
                "verdicts": list(states[index].verdicts) if states[index] else [],
                "text": states[index].text if states[index] else None,
            }
            for index in shown
        ],
    }


def _run_summary(entry: Entry) -> dict:
    report = entry.report
    return {
        "at": entry.at,
        "source": entry.source,
        "commit": entry.commit,
        "run_tests": entry.run_tests,
        "model": entry.model,
        "tokens": entry.tokens,
        "cost": entry.cost,
        "samt_version": entry.samt_version,
        "current_phase": report.current_phase,
        "next_criterion": list(report.next_criterion) if report.next_criterion else None,
        "verified": report.verified,
        "unverified": report.unverified,
        "contradicted": report.contradicted,
        "contradictions": [
            {
                "phase": result.claim.phase,
                "criterion": result.claim.criterion,
                "item": result.contradicted_item,
            }
            for result in report.contradictions
        ],
    }


# --- small shared shapes ----------------------------------------------------------


def _when(at: str) -> str:
    """`2026-09-06T14:03:22Z` as `2026-09-06 14:03Z`, UTC as stored: a notice
    is printed and also pasted into the judge's view (`cli._judge_view`), and
    what a model reads does not move with the machine's zone. The field is
    pattern-checked at validation, so this is a slice, not a parse."""
    return f"{at[:10]} {at[11:16]}Z"


def _short(commit: str | None) -> str:
    return commit[:_SHORT] if commit else "-"


def _phase(entry: Entry) -> str:
    total = len(entry.report.phases)
    current = entry.report.current_phase
    return "done" if current is None else f"{current}/{total}"


def _met(entry: Entry) -> str:
    # What there is to reach: a `guard:` line is watched, never counted.
    criteria = [
        item for phase in entry.report.phases for item in phase.criteria if not guard(item.text)
    ]
    return f"{sum(1 for item in criteria if item.met)}/{len(criteria)}"


def _tokens(entry: Entry) -> str:
    """`in/out` as the provider counted them, a separator at every thousand
    (`21,837/612`), or `-`."""
    if not entry.tokens:
        return "-"
    return f"{screen.count(entry.tokens.get('in', 0))}/{screen.count(entry.tokens.get('out', 0))}"


def _cost(entry: Entry) -> str:
    """What the provider said the run cost, in prose money (`$0.04`, `under a
    cent`: `screen.money`, decided 2026-10-25 so a priced run never reads as
    free), or `-`. The exact figure stays in the entry and the ledger."""
    if entry.cost is None:
        return "-"
    return screen.money(entry.cost)


def _looked(entry: Entry) -> str:
    """Criteria the run had at least one verdict on, over all of them. A run
    that looked at one criterion in ten reads `1/10` here, however its `met`
    column looks -- the number that tells a collapse of coverage from a
    collapse of the project. Read off `results`, so entries written before
    coverage was recorded show it too."""
    criteria = [item for phase in entry.report.phases for item in phase.criteria]
    return f"{sum(1 for item in criteria if item.results)}/{len(criteria)}"


def _table(headers: tuple[str, ...], rows: list[tuple[str, ...]]) -> list[str]:
    widths = [len(header) for header in headers]
    for row in rows:
        for index, cell in enumerate(row):
            widths[index] = max(widths[index], len(cell))
    return [
        "  ".join(cell.ljust(width) for cell, width in zip(row, widths)).rstrip()
        for row in (headers, *rows)
    ]


def _n(count: int, noun: str, plural: str | None = None) -> str:
    return f"{count} {noun if count == 1 else plural or noun + 's'}"
