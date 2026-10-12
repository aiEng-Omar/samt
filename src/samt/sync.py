"""Derive the disk half of PROJECT_STATE.md, and write it only when asked.

The state file holds two kinds of sentence. *Assertions* — "Phase 2 is done",
"src/app/report.py renders the report" — are what the human (or the human's
coding agent) says about the goal. *Observations* — "src/app/ holds three
files", "573 functions are named test_*" — are what a walk of the disk finds.
Hand-writing observations is where drift enters: a number typed once is a
number nobody updates, and a stale number names no path, so CONTRADICTED can
never reach it. This module writes the observations by code and leaves the
assertions alone.

That split is also what keeps the check honest. The worry writes itself: a
tool that writes the state from the disk and then verifies against the disk
will agree with itself forever. It does not, because a verdict needs a third
party the disk cannot supply. CONTRADICTED is a "Done" line the disk disproves,
and "done" is defined by FINAL_RESULT.md, which the disk has never read. So the
block below names no phase, no criterion, and no Done line — it cannot, it
does not know they exist — and the loader strips the whole block before it
parses anything (`loader.strip_derived`), so nothing between the fences can
ever join with a claim. The Done list the verifier sees is the same list it
saw before this module existed.

Three rules, in code rather than in a prompt:

1. Nothing here runs unless `samt sync` is typed; `--write` is what touches the
   disk, and it touches PROJECT_STATE.md and nothing else — no temp file, no
   backup, no second path. `samt .` only re-derives the block in memory and
   says on stderr when the file's copy is behind.
2. The bytes outside the fences are copied through untouched, line by line,
   with whatever line endings they had. A block is replaced where it stands or
   appended once at the end; a malformed fence stops the write with the file
   unchanged.
3. No LLM anywhere in this module, and no verdict ever written back: a past
   report's verdicts written into the state would be the model's proposals
   returning as this run's "human" claims. A second block once lived here —
   the *report block* of `samt sync --report --write`, a phase pointer with a
   date — and was retired with the consent boundary
   (docs/boundaries/consent.md): its only
   purpose was a paid action behind a typed flag. Its fences are still known
   to the loader, which strips them forever, and to this module, which
   removes a leftover block on the next `--write` and says so in the diff.
   This module imports no LLM, not the proposer and not the report.
"""

import difflib
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from samt.languages import count_tests
from samt.loader import DERIVED_BEGIN, DERIVED_END, PROJECT_STATE, REPORT_BEGIN, REPORT_END
from samt.models import FileEntry, Snapshot
from samt.snapshot import COUNT_LIMITS, take

LIMITS = COUNT_LIMITS
"""The counting caps (`snapshot.COUNT_LIMITS`): the outline caps lifted to the
walk cap, because this walk is made to count, not to prompt."""

HEADING = "## Derived from the disk"
PROSE = (
    "Written by `samt sync --write`; edits inside this block are overwritten.",
    "Observations, not claims: nothing here says an acceptance criterion is met.",
)
TEST_RULE = "test functions by name (`test_*`, Go `Test*`, `test*` in Java, C#, PHP, Kotlin, Swift)"
NO_EXTENSION = "(no extension)"

RETIRED = f"{PROJECT_STATE}: retired report block removed (samt sync --report no longer exists)"
"""Said once, when a `--write` drops a report block left by an older Samt."""

DEPTH = 2
"""Directories are listed to this depth; deeper ones count into their ancestors."""

NAMED = 12
"""Up to this many entries are listed by name; past it, a count."""

STALE = f"{PROJECT_STATE}: derived block is behind the disk; run `samt sync --write`"

SKELETON = (
    "# PROJECT_STATE",
    "",
    "## Current phase",
    "",
    "## Done",
    "",
    "## Structure notes",
    "",
    "## Next step",
    "",
    "## Protected rules",
    "",
)
"""A state file with nothing in it but the five headings, for a project that
has none yet. Every line the human is meant to write is left blank."""

_BOM = b"\xef\xbb\xbf"


class SyncError(Exception):
    """PROJECT_STATE.md cannot be read, or its fences do not pair up."""


@dataclass(frozen=True)
class Plan:
    """What `samt sync` would do, computed without doing it."""

    path: Path
    before: bytes | None
    """The file as it is; None when there is no file yet."""

    after: bytes
    """The file as it would be. Equal to `before` when nothing changes."""

    changed: bool
    had_block: bool
    diff: str
    """A unified diff of the change, empty when there is none."""

    retired: bool = False
    """True when the change includes dropping a report block an older Samt
    wrote (`RETIRED` is the line to say)."""


def plan(
    root: Path = Path("."),
    today: date | None = None,
    *,
    pending: tuple[str, ...] = (),
) -> Plan:
    """Derive the block for `root` and splice it into its PROJECT_STATE.md in memory.

    `pending` names files the caller is about to create in the same step
    (`samt init` writes FINAL_RESULT.md beside the state file): relative
    paths, listed in the block as if they were already on disk, for the same
    reason a created state file lists itself. A retired report block found
    between its old fences is removed. Raises `SnapshotError` for a root that
    cannot be walked and `SyncError` for a state file that cannot be read or
    whose fences do not pair.
    """
    root = Path(root)
    today = today or date.today()
    snapshot = take(root, LIMITS)
    path = root / PROJECT_STATE
    before = _read(path)

    # A file this plan (or its caller) creates is part of the disk it
    # describes. Derive as if it were already there — a real walk would list
    # a markdown file with no symbols and no note, exactly this entry — or the
    # block is one file behind the moment the write lands, and the first
    # `samt sync` after `--write` (or the pre-commit hook) says so.
    listed = [*pending, *(() if before is not None else (PROJECT_STATE,))]
    if listed:
        snapshot = snapshot.model_copy(
            update={"files": [*snapshot.files, *(FileEntry(path=name) for name in listed)]}
        )

    if before is None:
        bom, newline, lines = b"", "\n", [f"{line}\n" for line in SKELETON]
        derived_span = report_span = None
    else:
        bom = _BOM if before.startswith(_BOM) else b""
        try:
            text = before[len(bom) :].decode("utf-8")
        except UnicodeDecodeError as exc:
            raise SyncError(f"{path} could not be read as UTF-8: {exc}") from None
        lines = text.splitlines(keepends=True)
        newline = _dominant_newline(text)
        # Both pairs are validated: what the loader rejects, sync refuses to
        # rewrite, the retired pair included.
        derived_span = _fences(lines, DERIVED_BEGIN, DERIVED_END, "derived")
        report_span = _fences(lines, REPORT_BEGIN, REPORT_END, "report")
        _disjoint(derived_span, report_span)
    disk_body = derive(snapshot).splitlines()

    existing = None if derived_span is None else [_bare(line) for line in lines[derived_span[0] + 1 : derived_span[1]]]

    # An unchanged block keeps its lines — and so its date — verbatim.
    derived_new = None
    if existing != disk_body:
        derived_new = [f"{DERIVED_BEGIN} {today} -->", *disk_body, DERIVED_END]

    if derived_new is None and report_span is None:
        return Plan(path, before, before, False, True, "")

    new_lines = list(lines)
    if derived_span is not None and derived_new is not None:
        rendered = [f"{line}{newline}" for line in derived_new]
        new_lines = [*new_lines[: derived_span[0]], *rendered, *new_lines[derived_span[1] + 1 :]]
    if report_span is not None:
        # The retired block goes, with the blank line that separated it from
        # what came before, so the file does not end in an orphaned blank.
        first, last = report_span
        if derived_span is not None and derived_span[1] < first:
            shift = len(new_lines) - len(lines)  # the derived block before it was just re-rendered
            first, last = first + shift, last + shift
        if first > 0 and not new_lines[first - 1].strip() and (last + 1 >= len(new_lines) or not new_lines[last + 1].strip()):
            first -= 1
        new_lines = [*new_lines[:first], *new_lines[last + 1 :]]
    if derived_span is None and derived_new is not None:
        # Appended, once, after everything the human wrote. The file may end
        # without a newline; the block still starts on a line of its own.
        rendered = [f"{line}{newline}" for line in derived_new]
        tail = new_lines[-1] if new_lines else ""
        joint = [] if not tail or tail.endswith(("\n", "\r")) else [newline]
        new_lines = [*new_lines, *joint, newline, *rendered]
    after = bom + "".join(new_lines).encode("utf-8")

    old_text = "" if before is None else before[len(bom) :].decode("utf-8")
    diff = "\n".join(
        difflib.unified_diff(
            old_text.splitlines(),
            "".join(new_lines).splitlines(),
            fromfile=f"{PROJECT_STATE} (on disk)" if before is not None else "(no file)",
            tofile=f"{PROJECT_STATE} (after samt sync --write)",
            lineterm="",
        )
    )
    return Plan(path, before, after, True, derived_span is not None, diff, report_span is not None)


def write(planned: Plan) -> bool:
    """Apply a plan: write the file if and only if it would change. The only
    write in Samt."""
    if not planned.changed:
        return False
    try:
        planned.path.write_bytes(planned.after)
    except OSError as exc:
        raise SyncError(f"{planned.path} could not be written: {exc}") from None
    return True


def stale(root: Path = Path(".")) -> bool:
    """True when `root`'s state file carries a derived block that no longer
    matches the disk. A file with no block has not opted in and is never
    stale. A retired report block still in the file counts too: the fix is the
    same `samt sync --write`, and the block is misinformation until it goes."""
    root = Path(root)
    if not (root / PROJECT_STATE).is_file():
        return False
    try:
        planned = plan(root)
    except SyncError:
        return False  # the loader has already said what is wrong with the file
    return planned.had_block and planned.changed


# --- deriving -------------------------------------------------------------------


def derive(snapshot: Snapshot) -> str:
    """The block's body: heading, two lines of prose, then one bullet per fact.

    Deterministic for a given snapshot (the walk is name-sorted), so two runs
    on an unchanged project produce the same bytes and "changed" means the
    disk changed.
    """
    files = snapshot.files
    tests = sum(_test_functions(entry) for entry in files)
    lines = [
        HEADING,
        *PROSE,
        "",
        f"- {_n(len(files), 'file')} in {_n(len(snapshot.directories), 'directory', 'directories')}; "
        f"{tests} {TEST_RULE}",
    ]
    if files:
        lines.append(_language_line(files))
    here = [entry.path for entry in files if "/" not in entry.path]
    if here:
        lines.append(f"- `./` — {_n(len(here), 'file')} here{_named(here)}")
    for directory in sorted(snapshot.directories):
        if directory.count("/") < DEPTH:
            lines.append(_directory_line(directory, snapshot))
    unoutlined = sum(1 for entry in files if entry.note)
    if unoutlined:
        lines.append(
            f"- {_n(unoutlined, 'file')} listed but not outlined, so test functions "
            "there are not counted"
        )
    lines.extend(f"- note: {note}" for note in snapshot.notes)
    return "\n".join(lines)


def _directory_line(directory: str, snapshot: Snapshot) -> str:
    prefix = directory + "/"
    beneath = [entry for entry in snapshot.files if entry.path.startswith(prefix)]
    here = [entry.path.removeprefix(prefix) for entry in beneath if "/" not in entry.path.removeprefix(prefix)]
    subdirectories = [
        name.removeprefix(prefix)
        for name in snapshot.directories
        if name.startswith(prefix) and "/" not in name.removeprefix(prefix)
    ]
    tests = sum(_test_functions(entry) for entry in beneath)
    symbols = sum(1 for entry in beneath for symbol in entry.symbols if symbol.parent is None)

    if not beneath and not subdirectories:
        return f"- `{prefix}` — empty"
    parts = [_n(len(beneath), "file")]
    if tests:
        parts[0] += f", {_n(tests, 'test function')}"
    if subdirectories:
        parts.append(f"{_n(len(subdirectories), 'subdirectory', 'subdirectories')}{_named(subdirectories)}")
        if here:
            parts.append(f"{_n(len(here), 'file')} here{_named(here)}")
    else:
        parts[0] += _named(here)
    line = f"- `{prefix}` — " + "; ".join(parts)
    if symbols:
        line += f" ({_n(symbols, 'top-level symbol')})"
    return line


def _language_line(files: list[FileEntry]) -> str:
    """Extension counts, most common first, ties by name; suffix-less files
    (`Makefile`, dotfiles) share one bucket."""
    counts: dict[str, int] = {}
    for entry in files:
        suffix = Path(entry.path).suffix or NO_EXTENSION
        counts[suffix] = counts.get(suffix, 0) + 1
    ranked = sorted(counts.items(), key=lambda pair: (-pair[1], pair[0]))
    return "- languages by extension: " + ", ".join(f"{count} {name}" for name, count in ranked)


def _test_functions(entry: FileEntry) -> int:
    """Functions a test runner would collect by name: pytest's and unittest's
    `test_*`, Go's `Test*`, and a `test` prefix in either case in Java, C#,
    PHP, Kotlin and Swift. Other conventions (`it(...)`, `#[test]`, `@Test`)
    are calls or attributes, not declarations, and are not counted — the
    rule is stated in the block so a reader knows what the number is. The
    rule itself is `languages.count_tests`, which `samt history`'s stamps
    share."""
    return count_tests(entry.path, entry.symbols)


def _named(names: list[str]) -> str:
    return f": {', '.join(sorted(names))}" if 0 < len(names) <= NAMED else ""


def _n(count: int, noun: str, plural: str | None = None) -> str:
    return f"{count} {noun if count == 1 else plural or noun + 's'}"


# --- the file -------------------------------------------------------------------


def _read(path: Path) -> bytes | None:
    try:
        return path.read_bytes()
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise SyncError(f"{path} could not be read: {exc}") from None


def _fences(lines: list[str], begin: str, end: str, kind: str) -> tuple[int, int] | None:
    """Line indices of one pair's begin and end fences, or None when absent.

    The same pairing rule as `loader.strip_derived`, on the same file, so what
    the loader rejects this refuses to rewrite.
    """
    first = last = None
    for index, line in enumerate(lines):
        marker = line.strip()
        if marker.startswith(begin):
            if first is not None:
                raise SyncError(_fence_problem(f"two {kind} begin fences"))
            first = index
        elif marker == end:
            if first is None or last is not None:
                raise SyncError(_fence_problem(f"a {kind} end fence with no begin"))
            last = index
    if first is None:
        return None
    if last is None:
        raise SyncError(_fence_problem(f"a {kind} begin fence with no end"))
    return first, last


def _disjoint(derived: tuple[int, int] | None, report: tuple[int, int] | None) -> None:
    """The derived block and a retired report block never sit inside each
    other; the loader would refuse the file, so sync refuses to rewrite it."""
    if derived is None or report is None:
        return
    if not (derived[1] < report[0] or report[1] < derived[0]):
        raise SyncError(_fence_problem("interleaved derived and report fences"))


def _fence_problem(what: str) -> str:
    return (
        f"{PROJECT_STATE}: {what}. Fix the fences by hand; Samt does not guess "
        "which lines are yours, so nothing was written."
    )


def _bare(line: str) -> str:
    return line.rstrip("\r\n")


def _dominant_newline(text: str) -> str:
    crlf = text.count("\r\n")
    return "\r\n" if crlf and crlf >= text.count("\n") - crlf else "\n"
