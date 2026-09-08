"""The derived views inside `samt watch`: the report, re-arranged, never
re-judged. `distance` is the one behind `d`: how far the goal is. `state` is
the one behind `s`: PROJECT_STATE.md's Done lines beside what the report
found for each. `contradictions` is the one behind `!`: each CONTRADICTED as
the Done line on one side, the disk on the other, and the gap between them.

Nothing here decides anything. A view is built from the objects the session
already holds — `Session.report` and `Session.inputs` — and every number on it
is a count of words the report already printed. For the distance view:

- **A phase's label is the report's** (`report.phase_label`: complete,
  current, later), from `PhaseReport.complete` and `Report.current_phase`.
- **A criterion falls into one of three buckets by its tag**, and the tag is
  `report.tag`'s, the one word the report prints between a criterion's number
  and its text. *Met* is `[met]`. *Not met* is `[NOT met]`: a claim failed.
  *Unexamined* is every other tag — not run, not proposed, dropped, command
  not claimed, placeholder — the criteria no verdict decided, listed by tag
  beneath the counts so the bucket never hides why. Three buckets, never two:
  folding unexamined into either side would turn "we did not look" into a
  number about the project.
- **The bar is a picture of the counts and never their only home.** One bar,
  for the current phase, three segments, no percentage — a single number
  would hide how much is unknown. Every non-zero count gets at least one cell,
  and the counts are printed beside it in words, so a terminal too narrow for
  the bar loses the picture and keeps the numbers.

For the state and contradiction views, one more source and one rule about it:

- **A Done line is laid beside the claims the verifier's own join ties to
  it.** The report ties a Done line to a claim in one place — a CONTRADICTED
  result's `contradicted_item` — so to put anything else beside a line the
  view has to ask the verifier's rule (`verifier.joins`, `path_tokens`,
  `same_tail`: the path-shaped tokens of the line against the paths the
  claim's evidence names). It must be that rule and not a look-alike: a line
  showing VERIFIED beside it under a join that would never have contradicted
  it would be a lie about what the verifier can see. The words placed are the
  tree's — a claim's verdict, its criterion, its statement, the verifier's
  detail for a failed check — and a CONTRADICTED claim lands only on the line
  the report accused. The view never says "confirmed": a claim naming the
  same file as a Done line is not a claim about the line.
- **A line the join cannot reach is said so.** `[unexamined]` (the tree's
  tag) is a line whose files no claim named; `[names no file]` is a line with
  no path-shaped token in it — the verifier can never contradict it, whatever
  the disk says. That is the count-drift limit the ideas list records, put
  where the person writing the line will see it. Neither is a verdict.
- **The gap is the path both sides name.** A contradiction is one Done line,
  one claim, and the token the join matched between them; the view styles
  that token on both sides and invents nothing about why.

Like `tree.py`, this module imports `models`, `report` (for its tags and its
label — the words, so they cannot drift), `tree` (for `Part`, `Mark` and
`Tally`) and, for the join only, `verifier` — never the proposer, the CLI, or
a widget library. `text` and `rows_text` render a view as plain lines for
tests and for anyone without a screen; the window styles the same parts by
kind, and lays a row's two sides side by side when it is wide enough.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import PurePosixPath

from samt.models import (
    ClaimResult,
    ContainsEvidence,
    Evidence,
    Inputs,
    PhaseReport,
    Report,
    TestPassesEvidence,
    Verdict,
)
from samt.report import (
    COMMAND_NOT_CLAIMED,
    DROPPED,
    MET,
    NOT_MET,
    NOT_PROPOSED,
    NOT_RUN,
    PLACEHOLDER_TAG,
    phase_label,
    phase_title,
    tag,
    trim_title,
)
from samt.tree import UNEXAMINED, Mark, Part, Tally
from samt.verifier import joins, path_tokens, paths_of, same_tail

Line = tuple[Part, ...]
"""One line of a view as styled runs (`tree.Part`). Kinds used here, beyond
the tree's: `met`, `not_met`, `complete`, `current`, `later`, `phase`,
`done` (a Done line's own words), `gap` (the path both sides of a
contradiction name), `names_no_file`."""

Row = tuple[tuple[Line, ...], tuple[Line, ...]]
"""One entry of a two-sided view: the lines of its left side and of its right.
The window puts them side by side when it is wide enough, else left above
right; `rows_text` always stacks them."""

NAMES_NO_FILE = "[names no file]"
"""The tag on a Done line with no path-shaped token: the verifier's join
cannot reach it, so it can never be contradicted, whatever the disk says. A
fact about the join, not a verdict, and not approval."""

COLUMNS_MIN = 90
"""The window width from which a row's two sides sit side by side."""

UNEXAMINED_TAGS: tuple[str, ...] = (
    NOT_RUN,
    NOT_PROPOSED,
    DROPPED,
    COMMAND_NOT_CLAIMED,
    PLACEHOLDER_TAG,
)
"""Every tag the report gives a criterion that is neither met nor not met: no
verdict decided it. The order is the order the breakdown lists them in."""

MAX_CELLS = 40
"""The bar's width in a wide terminal; wider says nothing more."""

MIN_CELLS = 10
"""Below this the bar is dropped and the counts stand alone."""

CELL = {"met": "#", "not_met": "x", "unexamined": "?"}
"""One character per segment, distinct under NO_COLOR."""

NO_RUN = "no full run yet -- r runs one (one model call)"
NO_PROJECT = "the project has not been read yet"


# --- the counts -------------------------------------------------------------------


@dataclass(frozen=True)
class Counts:
    """One phase's criteria by the report's tag. Counts, not a verdict."""

    met: int = 0
    not_met: int = 0
    unexamined: int = 0
    tags: tuple[tuple[str, int], ...] = ()
    """The unexamined criteria by their report tag, non-zero entries only, in
    `UNEXAMINED_TAGS` order. Sums to `unexamined`."""

    @property
    def total(self) -> int:
        return self.met + self.not_met + self.unexamined

    def parts(self) -> Line:
        """`met 1  not met 2  unexamined 1` as styled runs; a zero is dim."""
        runs: list[Part] = []
        for kind, word, count in (
            ("met", "met", self.met),
            ("not_met", "not met", self.not_met),
            ("unexamined", "unexamined", self.unexamined),
        ):
            if runs:
                runs.append(("  ", "sep"))
            runs.append((f"{word} {count}", kind if count else "note"))
        return tuple(runs)

    def tag_parts(self) -> Line:
        """`unexamined: 1 [not run: pass --run-tests], 2 [not proposed]` —
        why no verdict decided them, in the report's own tags."""
        runs: list[Part] = [("unexamined: ", "note")]
        for index, (word, count) in enumerate(self.tags):
            if index:
                runs.append((", ", "sep"))
            runs.append((f"{count} {word}", "unexamined"))
        return tuple(runs)

    @staticmethod
    def of(phase: PhaseReport) -> "Counts":
        tags = Counter(tag(criterion) for criterion in phase.criteria)
        by_tag = tuple((word, tags[word]) for word in UNEXAMINED_TAGS if tags[word])
        return Counts(
            met=tags[MET],
            not_met=tags[NOT_MET],
            unexamined=sum(count for _, count in by_tag),
            tags=by_tag,
        )


def segments(counts: Counts, cells: int) -> tuple[int, int, int]:
    """How many cells each of the three segments gets out of `cells`.

    Every non-zero count gets one cell first, so nothing that exists can
    vanish; the rest is shared in proportion by largest remainder, so the
    cells always sum to `cells`. Needs `cells` >= the number of non-zero
    counts, which `MIN_CELLS` guarantees.
    """
    values = (counts.met, counts.not_met, counts.unexamined)
    if counts.total == 0 or cells <= 0:
        return (0, 0, 0)
    floor = [1 if value else 0 for value in values]
    spare = cells - sum(floor)
    exact = [value * spare / counts.total for value in values]
    shares = [int(x) for x in exact]
    left = spare - sum(shares)
    for index in sorted(range(3), key=lambda i: exact[i] - shares[i], reverse=True)[:left]:
        shares[index] += 1
    total = tuple(floor[i] + shares[i] for i in range(3))
    return total  # type: ignore[return-value]


def bar(counts: Counts, cells: int) -> Line:
    """`[####xx?]`, one run per segment, in the segment's kind."""
    runs: list[Part] = [("[", "sep")]
    for kind, width in zip(("met", "not_met", "unexamined"), segments(counts, cells)):
        if width:
            runs.append((CELL[kind] * width, kind))
    runs.append(("]", "sep"))
    return tuple(runs)


def cells_for(width: int) -> int:
    """The bar's width for a screen `width` columns wide: the indent and the
    brackets come off, `MAX_CELLS` caps it, and under `MIN_CELLS` there is
    no bar at all (0)."""
    cells = min(MAX_CELLS, width - 4)
    return cells if cells >= MIN_CELLS else 0


# --- the distance view --------------------------------------------------------------


def distance(report: Report | None, inputs: Inputs | None, width: int) -> list[Line]:
    """The phases as a timeline — label, counts, and the bar on the current
    one — or, before any run, the goal as written with no count at all."""
    if report is None:
        return _goal_only(inputs)
    cells = cells_for(width)
    lines: list[Line] = [
        (
            (
                "distance: each phase's criteria counted by the report's tag -- "
                f"met is {MET}, not met is {NOT_MET}, unexamined is any other tag "
                "(no verdict decided it)",
                "note",
            ),
        ),
    ]
    if report.current_phase is not None:
        legend = "the bar is the current phase, no percentage: " + "  ".join(
            f"{CELL[kind]} {word}"
            for kind, word in (("met", "met"), ("not_met", "not met"), ("unexamined", "unexamined"))
        )
        if not cells:
            legend = "the window is too narrow for the bar; the counts are the same numbers"
        lines.append(((legend, "note"),))
    for phase in report.phases:
        current = phase.number == report.current_phase
        label = phase_label(phase, current)
        counts = Counts.of(phase)
        lines.append(())
        lines.append(
            (
                (f"Phase {phase.number} -- {phase_title(phase)}", "phase"),
                ("  ", "sep"),
                (f"[{label}]", label),
            )
        )
        lines.append((("  ", "sep"), *counts.parts()))
        if current and cells:
            lines.append((("  ", "sep"), *bar(counts, cells)))
        if counts.tags:
            lines.append((("  ", "sep"), *counts.tag_parts()))
    return lines


def _goal_only(inputs: Inputs | None) -> list[Line]:
    if inputs is None:
        return [((NO_PROJECT, "note"),)]
    lines: list[Line] = [((NO_RUN, "note"),)]
    for number, phase in enumerate(inputs.phases, start=1):
        count = len(phase.criteria)
        noun = "criterion" if count == 1 else "criteria"
        lines.append(())
        lines.append(((f"Phase {number} -- {trim_title(number, phase.title)}", "phase"),))
        lines.append(((f"  {count} {noun} -- not checked yet", "note"),))
    return lines


# --- a text rendering ---------------------------------------------------------------


def text(lines: Iterable[Line]) -> list[str]:
    """Each line's runs joined: the plain text the window styles."""
    return ["".join(run for run, _ in line) for line in lines]


# --- the state view: Done lines beside what the report found ------------------------


@dataclass(frozen=True)
class DoneLine:
    """One Done line of PROJECT_STATE.md and what the report holds about it."""

    index: int
    text: str
    names: tuple[str, ...]
    """The path-shaped tokens the verifier's join finds in the line; empty
    means the join can never reach it."""

    marks: tuple[Mark, ...] = ()
    """The claims the join ties to it, worst first — the tree's own unit."""

    @property
    def tag(self) -> str | None:
        if not self.names:
            return NAMES_NO_FILE
        if not self.marks:
            return UNEXAMINED
        return None

    def left(self) -> tuple[Line, ...]:
        lines: list[Line] = [(("> ", "sep"), (self.text, "done"))]
        if self.names:
            lines.append((("names: ", "note"), (", ".join(self.names), "note")))
        return tuple(lines)

    def right(self) -> tuple[Line, ...]:
        if not self.names:
            return (
                ((NAMES_NO_FILE, "names_no_file"),),
                (("no path in the line, so the verifier can never contradict it", "note"),),
            )
        if not self.marks:
            return (
                ((UNEXAMINED, "unexamined"),),
                (("no claim's evidence names its files (not approval)", "note"),),
            )
        lines: list[Line] = [Tally.of(self.marks).parts("claims")]
        for mark in self.marks:
            lines.append(mark.parts())
            lines.extend((("  - ", "sep"), (detail, "detail")) for detail in mark.failed)
        return tuple(lines)

    def row(self) -> Row:
        return self.left(), self.right()


def results_of(report: Report) -> list[ClaimResult]:
    """Every claim's result, in the report's order."""
    return [
        result
        for phase in report.phases
        for criterion in phase.criteria
        for result in criterion.results
    ]


def _mark(result: ClaimResult) -> Mark:
    return Mark(
        verdict=result.verdict,
        criterion=(result.claim.phase, result.claim.criterion),
        statement=result.claim.statement,
        failed=tuple(check.detail for check in result.checks if not check.ok),
    )


def done_lines(done: list[str], report: Report | None) -> list[DoneLine]:
    """Every Done line with the claims the verifier's join ties to it.

    A CONTRADICTED claim lands on the line the report named — the first with
    that text, which is the one `_contradicted_item` returned — and nowhere
    else: the accusation is the report's, and it accused one line. Any other
    claim lands on every line `joins` ties it to. Marks are sorted worst
    first, the tree's order.
    """
    placed: dict[int, list[Mark]] = defaultdict(list)
    for result in results_of(report) if report is not None else ():
        mark = _mark(result)
        if result.verdict is Verdict.CONTRADICTED:
            accused = next(
                (i for i, item in enumerate(done) if item == result.contradicted_item), None
            )
            if accused is not None:
                placed[accused].append(mark)
            continue
        for i, item in enumerate(done):
            if joins(item, result.claim):
                placed[i].append(mark)
    lines: list[DoneLine] = []
    for i, item in enumerate(done):
        marks = tuple(sorted(placed.get(i, ()), key=lambda m: _rank(m.verdict)))
        lines.append(DoneLine(index=i, text=item, names=_names(item), marks=marks))
    return lines


def _names(item: str) -> tuple[str, ...]:
    return tuple(str(token) for token in path_tokens(item))


def _rank(verdict: Verdict) -> int:
    return (Verdict.CONTRADICTED, Verdict.UNVERIFIED, Verdict.VERIFIED).index(verdict)


def state(
    report: Report | None, judged: Inputs | None, now: Inputs | None = None
) -> tuple[list[Line], list[Row]]:
    """The Done section beside what the report found. `judged` is the inputs
    the verdicts were made against (`Run.inputs`); `now` is the file as last
    read, and a difference between their Done lists is said, not reconciled.
    Before any run the lines are laid out with no claim beside them."""
    inputs = judged if judged is not None else now
    if inputs is None:
        return [((NO_PROJECT, "note"),)], []
    done = inputs.state.done
    header: list[Line] = []
    if report is None:
        header.append(((NO_RUN, "note"),))
    count = len(done)
    noun = "line" if count == 1 else "lines"
    header.append(
        (
            (
                f"state: PROJECT_STATE.md's Done section, {count} {noun}, each beside the claims "
                "the verifier's join ties to it -- the same join a contradiction uses: a claim "
                "whose evidence names a file the line names",
                "note",
            ),
        )
    )
    header.append(
        (
            (
                f"{UNEXAMINED}: no claim named its files (not approval); {NAMES_NO_FILE}: no "
                "path in the line, so it can never be contradicted; a claim beside a line is "
                "not a claim about the line",
                "note",
            ),
        )
    )
    if now is not None and judged is not None and now.state.done != judged.state.done:
        header.append(
            (
                (
                    "PROJECT_STATE.md's Done section changed since these verdicts "
                    f"({len(now.state.done)} lines on disk now); c re-checks",
                    "note",
                ),
            )
        )
    if not done:
        header.append(())
        header.append(
            (("Done is empty -- nothing to lay out, and nothing can be contradicted yet", "note"),)
        )
        return header, []
    return header, [line.row() for line in done_lines(done, report)]


# --- the contradiction view: the Done line, the disk, and the gap ---------------------


@dataclass(frozen=True)
class Contradiction:
    """One CONTRADICTED result laid out: the line it accuses, the checks that
    failed, and the tokens the join matched between them."""

    result: ClaimResult
    gaps: tuple[str, ...]
    """The line's path tokens the claim's evidence paths join on: the gap."""

    @property
    def item(self) -> str:
        return self.result.contradicted_item or ""

    def left(self) -> tuple[Line, ...]:
        claim = self.result.claim
        lines: list[Line] = [
            ((f"[{claim.phase}.{claim.criterion}] PROJECT_STATE.md says done:", "criterion"),),
            (("> ", "sep"), *highlight(self.item, self.gaps)),
        ]
        names = _names(self.item)
        if names:
            runs: list[Part] = [("names: ", "note")]
            for index, name in enumerate(names):
                if index:
                    runs.append((", ", "sep"))
                runs.append((name, "gap" if name in self.gaps else "note"))
            lines.append(tuple(runs))
        return tuple(lines)

    def right(self) -> tuple[Line, ...]:
        lines: list[Line] = [(("disk says:", "criterion"),)]
        for check in self.result.checks:
            if check.ok:
                continue
            lines.append(evidence_parts(check.evidence, self.gaps))
            lines.append((("  - ", "sep"), (check.detail, "detail")))
        lines.append((("claim: ", "note"), (self.result.claim.statement, "statement")))
        return tuple(lines)

    def row(self) -> Row:
        return self.left(), self.right()


def gaps_of(item: str, result: ClaimResult) -> tuple[str, ...]:
    """The line's path tokens that the join matched against the claim's
    evidence paths — `same_tail`, the verifier's rule."""
    claim_paths = [path for evidence in result.claim.evidence for path in paths_of(evidence)]
    return tuple(
        str(token)
        for token in path_tokens(item)
        if any(same_tail(token, path) for path in claim_paths)
    )


def evidence_parts(evidence: Evidence, gaps: tuple[str, ...]) -> Line:
    """One piece of evidence in words, its path styled as the gap when the
    join matched it: `file src/x.py`, `src/x.py contains 'def f'`,
    `command pytest tests/x.py`."""
    matched = [PurePosixPath(gap) for gap in gaps]

    def path_part(path: str) -> Part:
        posix = PurePosixPath(path.replace("\\", "/"))
        return (path, "gap" if any(same_tail(posix, gap) for gap in matched) else "statement")

    if isinstance(evidence, TestPassesEvidence):
        runs: list[Part] = [("command ", "note")]
        for index, token in enumerate(evidence.argv):
            if index:
                runs.append((" ", "sep"))
            runs.append(path_part(token) if index and path_tokens(token) else (token, "statement"))
        return tuple(runs)
    if isinstance(evidence, ContainsEvidence):
        return (path_part(evidence.path), (" contains ", "note"), (repr(evidence.text), "statement"))
    return (("file ", "note"), path_part(evidence.path))


def highlight(text: str, gaps: tuple[str, ...]) -> Line:
    """The line's own words, with every occurrence of a gap token in kind
    `gap` and the rest in kind `done`. A token the tokenizer normalised
    (backslashes, a trailing dot) may not occur verbatim; then the line is
    plain and the `names:` line still carries the gap."""
    spans: list[tuple[int, int]] = []
    for gap in sorted(set(gaps), key=len, reverse=True):
        start = 0
        while gap and (found := text.find(gap, start)) != -1:
            end = found + len(gap)
            if not any(s < end and found < e for s, e in spans):
                spans.append((found, end))
            start = end
    runs: list[Part] = []
    cursor = 0
    for start, end in sorted(spans):
        if start > cursor:
            runs.append((text[cursor:start], "done"))
        runs.append((text[start:end], "gap"))
        cursor = end
    if cursor < len(text) or not runs:
        runs.append((text[cursor:], "done"))
    return tuple(runs)


def contradictions(
    report: Report | None, inputs: Inputs | None
) -> tuple[list[Line], list[Row]]:
    """Every CONTRADICTED result as a row, in the report's order; with none, a
    line saying so and how many Done lines the join could have reached."""
    if report is None:
        return [((NO_RUN, "note"),)], []
    found = [
        Contradiction(result, gaps_of(result.contradicted_item or "", result))
        for result in report.contradictions
    ]
    count = len(found)
    if not count:
        header: list[Line] = [
            (
                (
                    "no contradiction in this report: no Done line in PROJECT_STATE.md is "
                    "disproved by the disk",
                    "note",
                ),
            )
        ]
        if inputs is not None:
            done = inputs.state.done
            reachable = sum(1 for item in done if path_tokens(item))
            header.append(
                (
                    (
                        f"of {len(done)} Done lines, {reachable} name a file and could have "
                        f"been; {len(done) - reachable} name no file and never can be",
                        "note",
                    ),
                )
            )
        return header, []
    noun = "contradiction" if count == 1 else "contradictions"
    header = [
        (
            (
                f"{count} {noun}: each a Done line the disk disproves -- the line as written "
                "on the left, the checks that failed on the right, and the path both sides "
                "name is the gap",
                "note",
            ),
        )
    ]
    return header, [c.row() for c in found]


def rows_text(header: Iterable[Line], rows: Iterable[Row]) -> list[str]:
    """A two-sided view as plain lines: the header, then each row's left side
    above its right side, the right indented, a blank line between rows."""
    out = text(header)
    for left, right in rows:
        out.append("")
        out.extend(text(left))
        out.extend("    " + line for line in text(right))
    return out
