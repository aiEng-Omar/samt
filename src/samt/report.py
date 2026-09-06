"""Render verdicts. Nothing here decides one.

`build` folds the verifier's results into a `Report` — which criterion is met,
which phase is complete, where the first gap is — and `render_text` /
`render_json` print that one object, so the two outputs cannot disagree.

Three facts are derived, each a count over verdicts and nothing else:

- a criterion is **met** when it has at least one claim and every claim on it
  is VERIFIED. One failed claim sinks the criterion, the way one failed piece
  of evidence sinks a claim in the verifier. No claims at all is not met
  either — "unchecked" — because "we did not look" must never read as
  "nothing is missing";
- a phase is **complete** when every one of its criteria is met;
- the **current phase** is the first, in FINAL_RESULT.md order, that is not
  complete. VERIFIED claims further ahead do not move it: you are where the
  first gap is, not where the furthest success is. The next step is the first
  unmet criterion of that phase.

CONTRADICTED is a failed claim like any other in that arithmetic. What it
changes is how loudly the text says so: every contradiction is printed before
anything else, with the PROJECT_STATE.md line it contradicts quoted verbatim,
and the word never appears in the output unless there was one.

One class of criterion gets a stricter rule: a criterion that states a
command result (`pytest tests/ passes`). File evidence — a path exists, a file
contains a symbol — proves something weaker than the criterion, so such a
criterion is **met** only when, on top of every claim being VERIFIED, at least
one of them carries `test_passes` evidence: the command actually ran and
exited 0. And without `run_enabled` (the CLI's `--run-tests`) no command can
have run, so the criterion is reported as not run and is never met; a
criterion Samt did not check must never read as done. Detection is a closed
list of command phrases (`command_shaped`), deliberately broader than the
runner allowlist in `models.RUNNERS`: `npx jest` is command-shaped and may
never run, which is the right way round — a test asserts every runner on the
allowlist is command-shaped, so a runnable command can never be met on file
evidence alone.

No disk, no LLM: this module imports `json`, `re` and `samt.models`, and
nothing else. A test asserts that neither the SDK nor any other stage of the
pipeline is reachable from it.
"""

import json
import re

from samt.models import (
    ClaimResult,
    CriterionReport,
    Inputs,
    Phase,
    PhaseReport,
    Report,
    Verdict,
    placeholder,
)


def build(results: list[ClaimResult], inputs: Inputs, run_enabled: bool = False) -> Report:
    """Fold the verifier's results into a `Report` against the goal in `inputs`.

    `run_enabled` says whether commands could have run this time; it decides
    only how a command-shaped criterion is labelled, never a verdict.

    Raises `ValueError` for a result whose claim points outside the goal. The
    proposer already rejects those, so reaching this means an upstream bug —
    fail loudly rather than drop the claim.
    """
    placed = _place(results, inputs)

    phases: list[PhaseReport] = []
    for p, phase in enumerate(inputs.phases, start=1):
        criteria = []
        for c, text in enumerate(phase.criteria, start=1):
            here = placed.get((p, c), [])
            commands = command_shaped(text)
            verifiable = run_enabled or not commands
            # A TODO line is not a criterion yet: the proposer rejects claims
            # against it, and should one arrive anyway it still cannot be met.
            met = (
                not placeholder(text)
                and verifiable
                and bool(here)
                and all(r.verdict is Verdict.VERIFIED for r in here)
                and (not commands or any(_ran_a_command(r) for r in here))
            )
            criteria.append(
                CriterionReport(
                    number=c, text=text, met=met, verifiable=verifiable, results=here
                )
            )
        phases.append(
            PhaseReport(
                number=p,
                title=phase.title,
                complete=all(criterion.met for criterion in criteria),
                criteria=criteria,
            )
        )

    current = next((phase for phase in phases if not phase.complete), None)
    next_criterion = None
    if current is not None:
        # The next step is something Samt could check this run. None means
        # the phase is blocked only by commands that did not run; the header
        # says so.
        first_gap = next(
            (c for c in current.criteria if c.verifiable and not c.met), None
        )
        if first_gap is not None:
            next_criterion = (current.number, first_gap.number)

    return Report(
        current_phase=None if current is None else current.number,
        next_criterion=next_criterion,
        state_says_current_phase=inputs.state.current_phase,
        verified=_count(results, Verdict.VERIFIED),
        unverified=_count(results, Verdict.UNVERIFIED),
        contradicted=_count(results, Verdict.CONTRADICTED),
        contradictions=[r for r in results if r.verdict is Verdict.CONTRADICTED],
        phases=phases,
    )


def _place(
    results: list[ClaimResult], inputs: Inputs
) -> dict[tuple[int, int], list[ClaimResult]]:
    """Group results by (phase, criterion), keeping the verifier's order."""
    placed: dict[tuple[int, int], list[ClaimResult]] = {}
    for index, result in enumerate(results):
        p, c = result.claim.phase, result.claim.criterion
        if p > len(inputs.phases) or c > len(inputs.phases[p - 1].criteria):
            raise ValueError(
                f"results[{index}] names criterion {p}.{c}, which the goal does not have"
            )
        placed.setdefault((p, c), []).append(result)
    return placed


def _count(results: list[ClaimResult], verdict: Verdict) -> int:
    return sum(1 for result in results if result.verdict is verdict)


def _ran_a_command(result: ClaimResult) -> bool:
    return any(evidence.type == "test_passes" for evidence in result.claim.evidence)


# --- criteria that state a command result -------------------------------------
#
# A closed list, like the evidence types table: extended on purpose when a
# real criterion escapes it, never a grammar. Multi-word phrases avoid English
# collisions — `go`, `make`, `run`, `python` alone would flag "make sure the
# README ..." and "go to settings"; the single words here are not English.
# The lookarounds keep `pytest-cov` (a package) and `tox.ini` (a file) out.

_COMMAND_PHRASES = (
    "pytest",
    "uv run",
    "npm test",
    "npm run",
    "npx",
    "pnpm test",
    "yarn test",
    "cargo test",
    "cargo run",
    "go test",
    "make test",
    "make check",
    "tox",
    "python -m",
    "python3 -m",
    "dotnet test",
    "mvn test",
    "gradle test",
    "exit code",
    "exit status",
)
_COMMAND_SHAPED = re.compile(
    r"(?<![\w.\-])(?:" + "|".join(re.escape(p) for p in _COMMAND_PHRASES) + r")(?![\w.\-])",
    re.IGNORECASE,
)


def command_shaped(criterion: str) -> bool:
    """True when the criterion states a command result — met only by a
    command that ran, never by file evidence alone."""
    return _COMMAND_SHAPED.search(criterion) is not None


NOT_RUN = "[not run: pass --run-tests]"


# --- text ---------------------------------------------------------------------
#
# The report's own vocabulary is ASCII (`--`, `!!!`, `[met]`): the Windows
# console codepage mangles anything else. User text — titles, criteria, done
# lines — passes through untouched; what stdout does with it is the CLI's
# business, not this module's.

HEADLINE = "!!! CONTRADICTED: PROJECT_STATE.md says done, the disk says otherwise !!!"
BANNER = "!" * len(HEADLINE)

_VERDICT_WIDTH = max(len(verdict.value) for verdict in Verdict)
_DETAIL_INDENT = " " * (8 + _VERDICT_WIDTH + 2)


def render_text(report: Report) -> str:
    """The report for a person at a terminal.

    Three line lists, joined. They are public so that `samt watch` can put the
    same lines in its own regions (a pinned banner, a scrolling body) — the
    display composes them and never writes a line of report content itself.
    """
    lines = header_lines(report)
    if report.contradictions:
        lines.append("")
        lines.extend(contradiction_lines(report.contradictions))
    for phase in report.phases:
        lines.append("")
        lines.extend(phase_lines(phase, current=phase.number == report.current_phase))
    return "\n".join(lines) + "\n"


def header_lines(report: Report) -> list[str]:
    """Current phase, next step, the verdict counts, and what could not run."""
    total = len(report.phases)
    says = f'(PROJECT_STATE.md says: "{_first_line(report.state_says_current_phase)}")'
    if report.current_phase is None:
        plural = "s" if total != 1 else ""
        lines = [f"Goal reached: all {total} phase{plural} complete   {says}"]
    else:
        phase = report.phases[report.current_phase - 1]
        lines = [f"Current phase: {phase.number} of {total} -- {phase_title(phase)}   {says}"]
        if report.next_criterion is not None:
            p, c = report.next_criterion
            lines.append(f"Next: {p}.{c} {phase.criteria[c - 1].text}")
        else:
            blocked = [f"{phase.number}.{c.number}" for c in phase.criteria if not c.verifiable]
            verb = "names" if len(blocked) == 1 else "name"
            lines.append(
                f"Next: nothing to check in this phase without --run-tests -- "
                f"{', '.join(blocked)} {verb} a command result"
            )
    summary = f"Verified {report.verified}   Unverified {report.unverified}"
    if report.contradicted:
        summary += f"   CONTRADICTED {report.contradicted}"
    lines.append(summary)
    unverifiable = [
        f"{phase.number}.{criterion.number}"
        for phase in report.phases
        for criterion in phase.criteria
        if not criterion.verifiable
    ]
    if unverifiable:
        lines.append(f"Not run (pass --run-tests): {', '.join(unverifiable)}")
    return lines


def contradiction_lines(results: list[ClaimResult]) -> list[str]:
    """Every CONTRADICTED result, before anything else, naming its accuser."""
    lines = [BANNER, HEADLINE, BANNER]
    for index, result in enumerate(results):
        if index:
            lines.append("")
        lines.append(
            f"  [{result.claim.phase}.{result.claim.criterion}] PROJECT_STATE.md says done:"
        )
        lines.append(f"        > {result.contradicted_item}")
        lines.append("        disk says:")
        lines.extend(f"        - {check.detail}" for check in result.checks if not check.ok)
        lines.append(f"        claim: {result.claim.statement}")
    return lines


def phase_lines(phase: PhaseReport, current: bool) -> list[str]:
    """One phase: its label, every criterion with its tag, every claim under it."""
    label = "complete" if phase.complete else "current" if current else "later"
    lines = [f"Phase {phase.number} -- {phase_title(phase)}  [{label}]"]
    for criterion in phase.criteria:
        if not criterion.verifiable:
            tag = NOT_RUN
        elif criterion.met:
            tag = "[met]"
        elif any(r.verdict is not Verdict.VERIFIED for r in criterion.results):
            tag = "[NOT met]"
        else:
            # Nothing claimed — or, for a command criterion, nothing ran: every
            # claim passed but none of them was the command.
            tag = "[unchecked]"
        lines.append(f"  {phase.number}.{criterion.number} {tag} {criterion.text}")
        for result in criterion.results:
            lines.append(
                f"        {result.verdict.value:<{_VERDICT_WIDTH}}  {result.claim.statement}"
            )
            if result.verdict is not Verdict.VERIFIED:
                # Only the failures: they are the point, and a passing check
                # under a failed claim is noise.
                lines.extend(
                    f"{_DETAIL_INDENT}- {check.detail}"
                    for check in result.checks
                    if not check.ok
                )
    return lines


# A title that starts with its own number — "Phase 2 — Report" — would print as
# "Phase 2 -- Phase 2 — Report". The prefix is dropped only when the number in
# it is the phase's actual number, so an unrelated "Phase" is left alone.
_PHASE_PREFIX = re.compile(r"^phase\s+(\d+)\s*[-:.–—]*\s*", re.IGNORECASE)


def phase_title(phase: PhaseReport) -> str:
    return _trim_title(phase.number, phase.title)


def _trim_title(number: int, title: str) -> str:
    match = _PHASE_PREFIX.match(title)
    if match and int(match.group(1)) == number and match.end() < len(title):
        return title[match.end() :]
    return title


def goal_lines(phases: list[Phase]) -> list[str]:
    """The goal as written, before anyone has judged it: phases and criteria,
    numbered the way the report numbers them, with no tag and no label.

    For `samt watch` before its first run — the screen must show what will be
    checked without implying that anything was. The only vocabulary shared
    with `phase_lines` is the numbering, so a reader can match the two.
    """
    lines: list[str] = []
    for p, phase in enumerate(phases, start=1):
        if p > 1:
            lines.append("")
        lines.append(f"Phase {p} -- {_trim_title(p, phase.title)}")
        lines.extend(f"  {p}.{c} {text}" for c, text in enumerate(phase.criteria, start=1))
    return lines


def _first_line(text: str) -> str:
    """The first line of a possibly long section, marked when there is more."""
    lines = text.strip().splitlines()
    if not lines:
        return ""
    return lines[0] + (" ..." if len(lines) > 1 else "")


# --- json ---------------------------------------------------------------------


def render_json(report: Report) -> str:
    """The same report for scripts and hooks: `Report`, dumped as JSON.

    `model_dump(mode="json")` turns verdicts into their names and the
    `(phase, criterion)` tuple into a two-element list. `json.dumps` escapes
    anything non-ASCII, so the output survives any console.
    """
    return json.dumps(report.model_dump(mode="json"), indent=2) + "\n"
