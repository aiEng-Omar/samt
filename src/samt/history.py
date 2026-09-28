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
"""

import json
import os
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from importlib import metadata
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from samt.models import Report, guard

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
    created = not directory.exists()
    directory.mkdir(parents=True, exist_ok=True)
    _ignore_self(base)

    entry = Entry(
        at=at.strftime(_AT),
        source=source,
        commit=head(root),
        run_tests=run_tests,
        model=model,
        tokens=tokens,
        cost=cost,
        samt_version=version(),
        report=report,
    )
    payload = entry.model_dump_json().encode("utf-8")

    path = _free(directory, at.strftime(_STAMP))
    # Beside the target, so `os.replace` stays on one volume and is atomic; a
    # reader never sees a partial entry, and a crash leaves at most a `.tmp`.
    temp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    try:
        temp.write_bytes(payload)
        os.replace(temp, path)
    except OSError:
        try:
            temp.unlink()
        except OSError:
            pass
        raise
    return Written(path=path, created=created, notes=_prune(directory, keep))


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


def read(root: Path) -> tuple[list[Entry], list[str]]:
    """Every readable entry, oldest first, and one note per thing that was not.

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


def _names(directory: Path) -> list[str]:
    """Entry filenames in time order. Raises `OSError` (`FileNotFoundError`
    when there is no history at all)."""
    return sorted(
        (item.name for item in directory.iterdir() if item.name.endswith(SUFFIX)),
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


# --- the trend --------------------------------------------------------------------


def trend(entries: list[Entry], *, keep: int = KEEP) -> list[str]:
    """One line per run, newest last, then where each CONTRADICTED began."""
    lines = [
        f"{DIRECTORY}/{RUNS}: {_n(len(entries), 'run')}, "
        f"{_when(entries[0].at)} to {_when(entries[-1].at)} "
        f"(keeps the last {keep})",
        "",
    ]
    rows = [
        (
            _when(entry.at),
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
            f"  {each.phase}.{each.criterion}  {_when(each.at)}{where}; {still}"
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
    line = f"  {_when(entry.at)} {_short(entry.commit):8} {body}"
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
    """`2026-09-06T14:03:22Z` as `2026-09-06 14:03Z`. The field is pattern-checked
    at validation, so this is a slice, not a parse."""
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
    """`in/out` as the provider counted them, or `-`."""
    if not entry.tokens:
        return "-"
    return f"{entry.tokens.get('in', 0)}/{entry.tokens.get('out', 0)}"


def _cost(entry: Entry) -> str:
    """`$0.0009` as the provider priced it, or `-`."""
    if entry.cost is None:
        return "-"
    text = f"{entry.cost:.6f}".rstrip("0")
    return "$" + (text + "00" if text.endswith(".") else text)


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
