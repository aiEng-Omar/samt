"""The file tree behind `t` in `samt watch`: the project's files with the
report's verdicts placed beside the ones those verdicts' evidence names.

Nothing here is computed about the disk or the claims. The tree is a join of
two lists the session already holds — `Snapshot.files` (what the walk found)
and `Report.phases[].criteria[].results[]` (what the verifier said about each
claim, with the evidence it checked) — on the evidence path. Every verdict
word on a file line is `ClaimResult.verdict` of a claim whose evidence names
that file; every detail line is `EvidenceCheck.detail`, the verifier's
sentence. The words are the report's; only their placement is this module's.

Three rules decide what a line may say:

- **A file carries the verdicts of the claims naming it, counted, worst
  first.** A claim's verdict lands on every path its evidence names — a file
  whose own check passed inside a claim that failed elsewhere is still red,
  because the *claim* is what was judged; expanding the file shows each claim
  and the detail of every check on this file that did not pass, so the
  reader sees where in the claim the failure is. No per-file "this one was
  fine" is invented from `check.ok`: that would be a word the report never
  printed.
- **A file no claim named is `[unexamined]`.** Not blank, not green. A tag
  in the report's own grammar (`[not proposed]`, `[dropped]`) and by the same
  argument not a fourth verdict: a verdict is a property of a claim, and
  there is no claim here.
- **A directory carries counts of its files by mark, always including the
  unexamined ones, and never a verdict word standing alone.** Five
  unexamined files beside one verified one are not "verified"; a directory
  was never claimed.

A path a claim names that the walk did not find still appears (a
CONTRADICTED "does not exist" is the case that matters most), flagged as not
on disk, with the report's detail. The module makes no disk check of its own.
It imports `models` and nothing else of Samt: not the verifier, not the
proposer, not the report, not the snapshot walker, and no widget library.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from typing import Iterable, Iterator

from samt.models import ClaimResult, Report, Snapshot, Verdict

UNEXAMINED = "[unexamined]"
"""The tag on a file no claim named. A state of the display, not a verdict."""

PRECEDENCE: tuple[Verdict, ...] = (Verdict.CONTRADICTED, Verdict.UNVERIFIED, Verdict.VERIFIED)
"""Worst first, the order the report itself uses: CONTRADICTED gets the banner,
UNVERIFIED is the gap, VERIFIED is the only good news."""

Part = tuple[str, str]
"""One run of a label's text and its kind: `name`, `sep`, `note`, a verdict's
name (`CONTRADICTED`, `UNVERIFIED`, `VERIFIED`), `unexamined`, `criterion`,
`statement` or `detail`. The display styles by kind; the text is never changed,
so joining the parts gives the label."""


def normalise(path: str) -> str:
    """The join key: forward slashes, no leading `./` — the same shape the
    snapshot renders and the verifier's contradiction join uses."""
    path = path.replace("\\", "/")
    while path.startswith("./"):
        path = path[2:]
    return path


def _rank(verdict: Verdict | None) -> int:
    return len(PRECEDENCE) if verdict is None else PRECEDENCE.index(verdict)


def _worst(verdicts: Iterable[Verdict]) -> Verdict | None:
    found = set(verdicts)
    for verdict in PRECEDENCE:
        if verdict in found:
            return verdict
    return None


# --- what a file carries ------------------------------------------------------------


@dataclass(frozen=True)
class Mark:
    """One claim's verdict, as it lands on one path the claim's evidence names."""

    verdict: Verdict
    criterion: tuple[int, int]
    statement: str
    failed: tuple[str, ...] = ()
    """`EvidenceCheck.detail` of every check *on this path* that did not pass
    (an inconclusive check included — its detail says so). Empty when this
    path's checks passed: the claim failed, if it did, on another path."""

    subject: str = ""
    """What the claim's evidence points at, for a one-line rendering: a
    `contains` text, else a path, else a command (`views._mark` fills it).
    Empty on the tree's own marks, where the path is the line the mark is on."""

    def label(self) -> str:
        return "".join(text for text, _ in self.parts())

    def short_parts(self) -> tuple[Part, ...]:
        """`VERIFIED  1.2  class Claim`: the verdict, the criterion, the
        subject — never the claim's sentence."""
        phase, number = self.criterion
        return (
            (self.verdict.value, self.verdict.value),
            ("  ", "sep"),
            (f"{phase}.{number}", "criterion"),
            ("  ", "sep"),
            (self.subject, "statement"),
        )

    def parts(self) -> tuple[Part, ...]:
        phase, number = self.criterion
        return (
            (self.verdict.value, self.verdict.value),
            ("  ", "sep"),
            (f"{phase}.{number}", "criterion"),
            ("  ", "sep"),
            (self.statement, "statement"),
        )


@dataclass(frozen=True)
class Tally:
    """Files by their worst mark, plus the ones with none. Counts, not a verdict."""

    contradicted: int = 0
    unverified: int = 0
    verified: int = 0
    unexamined: int = 0

    @property
    def total(self) -> int:
        return self.contradicted + self.unverified + self.verified + self.unexamined

    def by_verdict(self) -> tuple[tuple[Verdict, int], ...]:
        counts = (self.contradicted, self.unverified, self.verified)
        return tuple(zip(PRECEDENCE, counts))

    @property
    def worst(self) -> Verdict | None:
        return _worst(verdict for verdict, count in self.by_verdict() if count)

    def parts(self, noun: str) -> tuple[Part, ...]:
        """`files: 1 CONTRADICTED, 2 VERIFIED, 5 unexamined` as styled runs.
        Zero counts are left out except `unexamined`, which is always said
        when the noun is `files`: a directory must never read as fully looked at."""
        runs: list[Part] = [(f"{noun}: ", "note")]
        first = True
        for verdict, count in self.by_verdict():
            if not count:
                continue
            if not first:
                runs.append((", ", "sep"))
            runs.append((f"{count} {verdict.value}", verdict.value))
            first = False
        if noun == "files" or self.unexamined:
            if not first:
                runs.append((", ", "sep"))
            runs.append((f"{self.unexamined} unexamined", "unexamined"))
        return tuple(runs)

    @staticmethod
    def of(marks: Iterable[Mark]) -> "Tally":
        """Claims counted by verdict — a *file's* line, where the noun is `claims`."""
        counts = {verdict: 0 for verdict in PRECEDENCE}
        for mark in marks:
            counts[mark.verdict] += 1
        return Tally(
            contradicted=counts[Verdict.CONTRADICTED],
            unverified=counts[Verdict.UNVERIFIED],
            verified=counts[Verdict.VERIFIED],
        )


@dataclass(frozen=True)
class File:
    path: str
    name: str
    on_disk: bool
    marks: tuple[Mark, ...] = ()

    @property
    def worst(self) -> Verdict | None:
        return _worst(mark.verdict for mark in self.marks)

    def label(self) -> str:
        return "".join(text for text, _ in self.parts())

    def parts(self) -> tuple[Part, ...]:
        runs: list[Part] = [(self.name, "name"), ("  ", "sep")]
        if self.marks:
            runs.extend(Tally.of(self.marks).parts("claims"))
        else:
            runs.append((UNEXAMINED, "unexamined"))
        if not self.on_disk:
            runs.append(("  (not on disk)", "note"))
        return tuple(runs)


@dataclass(frozen=True)
class Dir:
    path: str
    """Relative, forward slashes; `""` for the project root."""

    name: str
    dirs: tuple["Dir", ...] = ()
    files: tuple[File, ...] = ()
    marks: tuple[Mark, ...] = ()
    """A directory can be `file_exists` evidence; the verifier accepts one."""

    on_disk: bool = True
    tally: Tally = field(default_factory=Tally)
    """Every file below, at any depth, by its worst mark."""

    @property
    def worst(self) -> Verdict | None:
        verdicts = [mark.verdict for mark in self.marks]
        if self.tally.worst is not None:
            verdicts.append(self.tally.worst)
        return _worst(verdicts)

    def walk(self) -> Iterator["Dir"]:
        """This directory and every one below it, parents first."""
        yield self
        for sub in self.dirs:
            yield from sub.walk()

    @property
    def expanded_by_default(self) -> bool:
        """Open when a claim named something below: the screen opens on the
        paths the report touched and folds the rest to one line each."""
        return self.tally.total > self.tally.unexamined

    def label(self) -> str:
        return "".join(text for text, _ in self.parts())

    def parts(self) -> tuple[Part, ...]:
        runs: list[Part] = [(self.name + "/", "name"), ("  ", "sep")]
        runs.extend(self.tally.parts("files"))
        if self.marks:
            runs.append(("  ", "sep"))
            runs.extend(Tally.of(self.marks).parts("claims"))
        if not self.on_disk:
            runs.append(("  (not on disk)", "note"))
        return tuple(runs)


@dataclass(frozen=True)
class Built:
    root: Dir
    legend: tuple[str, ...]
    """What the screen says above the tree: what a mark is, what `[unexamined]`
    is, how many command claims sit on no file, whether the walk was capped."""

    command_claims: int = 0


# --- the join ---------------------------------------------------------------------


def marks_by_path(report: Report) -> tuple[dict[str, tuple[Mark, ...]], int]:
    """Every claim's verdict, placed on every path its evidence names, plus the
    number of claims that name no path at all (command claims: an argv token is
    a command's argument, not evidence about a file, so it is placed nowhere)."""
    placed: dict[str, list[Mark]] = defaultdict(list)
    unplaced = 0
    for phase in report.phases:
        for criterion in phase.criteria:
            for result in criterion.results:
                paths = _place(result, placed)
                if not paths:
                    unplaced += 1
    return {path: tuple(marks) for path, marks in placed.items()}, unplaced


def _place(result: ClaimResult, placed: dict[str, list[Mark]]) -> set[str]:
    failed: dict[str, list[str]] = defaultdict(list)
    order: list[str] = []
    for check in result.checks:
        # A file check names one path. A sealed test names the files its
        # criterion names -- its subjects, the paths a failure stands on. A
        # command names none.
        path = getattr(check.evidence, "path", None)
        paths = [path] if path is not None else list(getattr(check.evidence, "subjects", ()))
        for each in paths:
            key = normalise(each)
            if key not in failed:
                order.append(key)
                failed[key] = []
            if not check.ok and check.detail not in failed[key]:
                failed[key].append(check.detail)
    for key in order:
        placed[key].append(
            Mark(
                verdict=result.verdict,
                criterion=(result.claim.phase, result.claim.criterion),
                statement=result.claim.statement,
                failed=tuple(failed[key]),
            )
        )
    return set(order)


def _folded_onto(marks: dict[str, tuple[Mark, ...]], walked: set[str]) -> dict[str, tuple[Mark, ...]]:
    """The marks re-keyed by the walked spelling of each path, where one
    matches by `str.lower`; a path the walk did not list in any case keeps its
    own spelling (a ghost, as before)."""
    listed = {path.lower(): path for path in walked}
    placed: dict[str, list[Mark]] = defaultdict(list)
    for path, found in marks.items():
        placed[path if path in walked else listed.get(path.lower(), path)].extend(found)
    return {path: tuple(found) for path, found in placed.items()}


def build(
    snapshot: Snapshot | None, report: Report | None, price: str = "1 model call", *, casefold: bool = False
) -> Built:
    """The tree: the snapshot's files and directories, the report's marks on
    them, and every marked path the walk did not find. `price` is what
    `shift+c` costs, said on the legend before any check. `casefold` is the
    disk's answer (`loader.casefolds`): where it folds case, a mark whose
    path is spelled in another case than the walk's lands on the walked file,
    as the verifier's check did, and never on a ghost beside it."""
    marks, unplaced = marks_by_path(report) if report is not None else ({}, 0)
    on_disk_files = {normalise(entry.path) for entry in snapshot.files} if snapshot else set()
    on_disk_dirs = {normalise(d).rstrip("/") for d in snapshot.directories} if snapshot else set()
    on_disk_dirs.discard("")
    if casefold:
        marks = _folded_onto(marks, on_disk_files | on_disk_dirs)

    files: dict[str, File] = {}
    for path in on_disk_files:
        files[path] = File(path, _name(path), True, marks.get(path, ()))
    dir_marks: dict[str, tuple[Mark, ...]] = {}
    ghost_dirs: set[str] = set()
    for path, placed in marks.items():
        if path in files:
            continue
        if path in on_disk_dirs:
            dir_marks[path] = placed
        else:
            files[path] = File(path, _name(path), False, placed)
            ghost_dirs.update(_ancestors(path))

    ghost_dirs -= on_disk_dirs
    all_dirs = on_disk_dirs | ghost_dirs
    for path in files:
        all_dirs |= _ancestors(path)
    all_dirs.discard("")

    children_dirs: dict[str, list[str]] = defaultdict(list)
    children_files: dict[str, list[str]] = defaultdict(list)
    for path in all_dirs:
        children_dirs[_parent(path)].append(path)
    for path in files:
        children_files[_parent(path)].append(path)

    def make(path: str, name: str) -> Dir:
        subdirs = tuple(make(child, _name(child)) for child in children_dirs.get(path, ()))
        own = tuple(files[child] for child in children_files.get(path, ()))
        tally = _tally(own, subdirs)
        return Dir(
            path=path,
            name=name,
            dirs=_sorted(subdirs),
            files=_sorted(own),
            marks=dir_marks.get(path, ()),
            on_disk=path in on_disk_dirs or path == "",
            tally=tally,
        )

    root_name = snapshot.root if snapshot is not None else "."
    root = make("", root_name)
    return Built(root=root, legend=_legend(snapshot, report, unplaced, price), command_claims=unplaced)


def _tally(files: tuple[File, ...], dirs: tuple[Dir, ...]) -> Tally:
    counts = {verdict: 0 for verdict in PRECEDENCE}
    unexamined = 0
    for file in files:
        if file.worst is None:
            unexamined += 1
        else:
            counts[file.worst] += 1
    for sub in dirs:
        counts[Verdict.CONTRADICTED] += sub.tally.contradicted
        counts[Verdict.UNVERIFIED] += sub.tally.unverified
        counts[Verdict.VERIFIED] += sub.tally.verified
        unexamined += sub.tally.unexamined
    return Tally(
        contradicted=counts[Verdict.CONTRADICTED],
        unverified=counts[Verdict.UNVERIFIED],
        verified=counts[Verdict.VERIFIED],
        unexamined=unexamined,
    )


def _sorted(nodes):
    """Worst mark first, then by name: the screen exists to find problems, and
    alphabetical order would bury one red file under two hundred dim ones."""
    return tuple(sorted(nodes, key=lambda node: (_rank(node.worst), node.name.lower(), node.name)))


def _legend(snapshot: Snapshot | None, report: Report | None, unplaced: int, price: str) -> tuple[str, ...]:
    lines: list[str] = []
    if report is None:
        lines.append(f"not checked yet -- every file is {UNEXAMINED}; shift+c checks ({price})")
    else:
        lines.append(
            "a file's marks are the report's verdicts on the claims naming it; "
            f"{UNEXAMINED} means no claim named it (not approval); worst first"
        )
        if unplaced:
            plural = "" if unplaced == 1 else "s"
            lines.append(f"{unplaced} command claim{plural} placed on no file (a command names no file)")
    if snapshot is None:
        lines.append("the disk has not been read yet")
    elif snapshot.notes:
        # The walk's own notes (a listing cap, a depth limit, an unlisted
        # directory), in the walk's words: a short tree must not read as a
        # small project. A per-file outline note is about symbols, not files,
        # and says nothing here.
        lines.append("the walk left things out: " + "; ".join(snapshot.notes))
    return tuple(lines)


def _name(path: str) -> str:
    return path.rsplit("/", 1)[-1]


def _parent(path: str) -> str:
    return path.rsplit("/", 1)[0] if "/" in path else ""


def _ancestors(path: str) -> set[str]:
    found: set[str] = set()
    parent = _parent(path)
    while parent:
        found.add(parent)
        parent = _parent(parent)
    return found


# --- a text rendering, for tests and for anyone without a screen ---------------------


def lines(
    built: Built,
    expanded: Iterable[str] | None = None,
    *,
    open_files: Iterable[str] = (),
) -> list[str]:
    """The tree as indented lines. `expanded=None` means each directory's
    default; a file in `open_files` shows its marks beneath it."""
    chosen = None if expanded is None else set(expanded)
    opened = set(open_files)
    out: list[str] = []

    def walk(node: Dir, depth: int) -> None:
        out.append("  " * depth + node.label())
        shown = node.expanded_by_default if chosen is None else node.path in chosen
        if not shown and depth:
            return
        for sub in node.dirs:
            walk(sub, depth + 1)
        for file in node.files:
            out.append("  " * (depth + 1) + file.label())
            if file.path in opened:
                for mark in file.marks:
                    out.append("  " * (depth + 2) + mark.label())
                    for detail in mark.failed:
                        out.append("  " * (depth + 3) + f"- {detail}")

    walk(built.root, 0)
    return out
