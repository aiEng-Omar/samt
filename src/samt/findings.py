"""The store of `samt agents`' results: one sealed file per run, outside the repo.

Each run of `samt agents` is written down here -- what the judge kept, which
role failed, how many findings went unchecked -- under
`<config>/samt/agents/<project>/`, sealed as the baseline and the record are
(`baseline.seal_document`), pruned to `KEEP`. Outside the repo because the
stop hook will deliver from it (step 4b of the plan): a findings
file inside the project could be committed and delivered to the next clone's
coding agent, which is an injection path; outside it, sealed, a file written
by anything but Samt reads as no result.

Each finding is stored as **(kind, criterion, path)** plus its line, its
concern, its role, its goal version and how many times it was delivered --
the triple is what the measure and the next-instruction step read. Never a
verdict, never file text beyond the cited line.

**Judged against the current goal; each finding stores its goal version.**
The version of a keyed finding is the sha256 of its criterion's text as the
loader read it; a drift, keyed to no criterion, carries the digest of every
criterion's and every principle's text together. A finding is current while
its version matches the goal on disk now, matched by number first and then
by text -- a criterion whose old text stands under a new number was
renumbered, not rewritten, so its findings follow the text (the goal-change
notice's rule). One on an older goal is shown with a note and is never
delivered. Nothing is re-judged after the fact: a new goal wants a new run.

Display and diagnosis only: nothing in the pipeline reads this directory,
`history.Entry` cannot hold a finding, and `samt history` shows a section of
its own from here. Pure: no LLM, no process, no verifier; this module imports
`baseline` for the seal and the slug, and nothing that touches a model.
"""

import hashlib
import os
from collections.abc import Sequence
from datetime import datetime, timezone
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from samt import baseline, trust
from samt.models import AgentRole, Finding, FindingKind, Inputs
from samt.trust import Destination

DIRECTORY = "agents"
SUFFIX = ".json"
SEAL_SUFFIX = ".seal"
RESULT_VERSION = 1
KEEP = 500
"""Runs kept, the oldest dropped first: `history.KEEP` (a test pins the two equal)."""

_AT = "%Y-%m-%dT%H:%M:%SZ"
_STAMP = "%Y%m%dT%H%M%SZ"
_MAX_SEQ = 1000
_STRICT = ConfigDict(extra="forbid", frozen=True)


class Stored(BaseModel):
    """One finding as the store holds it."""

    model_config = _STRICT

    kind: FindingKind
    role: AgentRole
    phase: int | None = Field(default=None, ge=1)
    criterion: int | None = Field(default=None, ge=1)
    path: str | None = None
    line: str | None = None
    concern: str = Field(min_length=1)
    principle: int | None = Field(default=None, ge=1)
    principle_text: str | None = None
    version: str = Field(pattern=r"^[0-9a-f]{64}$")
    """The goal version it was raised against (`version_of`)."""

    delivered: int = Field(default=0, ge=0)
    """How many times the stop hook has delivered it (step 4b); 0 until then."""

    @property
    def key(self) -> str | None:
        return None if self.phase is None else f"{self.phase}.{self.criterion}"

    @property
    def where(self) -> str:
        return self.key if self.key is not None else (self.path or "?")

    def finding(self) -> Finding:
        return Finding(
            kind=self.kind,
            role=self.role,
            phase=self.phase,
            criterion=self.criterion,
            path=self.path,
            line=self.line,
            concern=self.concern,
            principle=self.principle,
            principle_text=self.principle_text,
        )


class Result(BaseModel):
    """One run of `samt agents`, as stored. Never a verdict."""

    model_config = _STRICT

    findings_version: int = RESULT_VERSION
    project: str = Field(min_length=1)
    at: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
    commit: str | None = None
    specialists: Destination
    judge: Destination
    complete: bool
    """Every specialist reported and the judge ruled."""

    failed: dict[str, str] = {}
    """Role -> why, for each specialist that failed."""

    judge_failed: str | None = None
    unchecked: int = Field(default=0, ge=0)
    """Findings the judge never ruled on because it failed; never shown."""

    git_sent: bool = False
    """Whether commit subjects were sent: the measure's gate on delivery reads it."""

    dropped: int = Field(default=0, ge=0)
    """How many findings the gate, the judge and code dropped, in all."""

    findings: tuple[Stored, ...] = ()
    """What the judge kept and code's drops left, in the specialists' order."""


# --- versions ---------------------------------------------------------------------


def goal_version(text: str) -> str:
    """A criterion's goal version: the sha256 of its text as the loader read
    it (`baseline.version`'s rule). The same words, the same version,
    whatever the line's number."""
    return baseline.version(text)


def drift_version(inputs: Inputs) -> str:
    """A drift finding's goal version: every criterion's text and every
    principle's text together, so a reworded principle makes its drift
    findings older (corrected 2026-10-17)."""
    found = hashlib.sha256()
    for phase in inputs.phases:
        for text in phase.criteria:
            found.update(text.encode("utf-8") + b"\0")
    found.update(b"\0principles\0")
    for text in inputs.principles:
        found.update(text.encode("utf-8") + b"\0")
    return found.hexdigest()


def version_of(finding: Finding, inputs: Inputs) -> str:
    if finding.phase is None or finding.criterion is None:
        return drift_version(inputs)
    return goal_version(inputs.phases[finding.phase - 1].criteria[finding.criterion - 1])


def stored(finding: Finding, inputs: Inputs) -> Stored:
    return Stored(**finding.model_dump(), version=version_of(finding, inputs))


OLDER = "on an older goal"


def current(found: Stored, inputs: Inputs) -> tuple[str | None, str | None]:
    """Where the finding is on the goal now, and a note when it is on an
    older goal: `(key or path, None)` for a current one -- the criterion's
    own number when its text still has that version, else the number its
    text stands under now (renumbered, not rewritten); `(None, note)` for
    one whose criterion was reworded or dropped, or a drift raised against a
    goal or principles that changed."""
    if found.phase is None:
        if drift_version(inputs) == found.version:
            return found.path, None
        return None, f"{OLDER}: the goal or its principles changed since this was raised"
    key = found.key
    phases = inputs.phases
    if found.phase <= len(phases) and found.criterion is not None and found.criterion <= len(phases[found.phase - 1].criteria):
        if goal_version(phases[found.phase - 1].criteria[found.criterion - 1]) == found.version:
            return key, None
        for p, phase in enumerate(phases, start=1):
            for c, text in enumerate(phase.criteria, start=1):
                if goal_version(text) == found.version:
                    return f"{p}.{c}", None
        return None, f"{OLDER}: {key} was reworded since this was raised"
    for p, phase in enumerate(phases, start=1):
        for c, text in enumerate(phase.criteria, start=1):
            if goal_version(text) == found.version:
                return f"{p}.{c}", None
    return None, f"{OLDER}: {key} is no longer in the goal"


# --- the files --------------------------------------------------------------------


def directory(root: Path) -> Path:
    return trust.config_dir() / DIRECTORY / baseline.slug(root)


def now_at(now: datetime | None = None) -> str:
    return (now or datetime.now(timezone.utc)).astimezone(timezone.utc).strftime(_AT)


def write(root: Path, result: Result, *, keep: int = KEEP) -> Path:
    """Store one run, sealed, and drop the oldest past `keep`. Raises
    `OSError` when it cannot be written; the caller says so and nothing
    else changes."""
    where = directory(root)
    where.mkdir(parents=True, exist_ok=True)
    stamp = datetime.strptime(result.at, _AT).strftime(_STAMP)
    target = _free(where, stamp)
    payload = result.model_dump_json().encode("utf-8")
    baseline.write_bytes(target, payload)
    baseline.write_bytes(target.with_suffix(SEAL_SUFFIX), baseline.seal_document(trust.key(root), target.name, payload))
    _prune(where, keep)
    return target


def _free(where: Path, stamp: str) -> Path:
    candidate = where / f"{stamp}{SUFFIX}"
    for seq in range(1, _MAX_SEQ):
        if not candidate.exists():
            return candidate
        candidate = where / f"{stamp}-{seq:03d}{SUFFIX}"
    raise OSError(f"too many results stamped {stamp} in {where}")


def _prune(where: Path, keep: int) -> None:
    names = _names(where)
    for name in names[: max(0, len(names) - keep)]:
        for path in (where / name, (where / name).with_suffix(SEAL_SUFFIX)):
            try:
                os.unlink(path)
            except OSError:
                pass


def _names(where: Path) -> list[str]:
    """The result files, oldest first: by stamp, then by the sequence a second
    result in the same second got (`history._key`'s rule: `-001` sorts after
    the bare stamp, not before it as the bytes would)."""
    try:
        names = [name for name in os.listdir(where) if name.endswith(SUFFIX)]
    except OSError:
        return []

    def key(name: str) -> tuple[str, int]:
        stem = name[: -len(SUFFIX)]
        stamp, dash, seq = stem.partition("-")
        return stamp, int(seq) if dash and seq.isdigit() else 0

    return sorted(names, key=key)


def read(root: Path) -> tuple[list[Result], list[str]]:
    """Every stored run of `root`, oldest first, and one note per file
    skipped: unreadable, not one Samt wrote (its seal missing or different),
    not one this Samt reads, or another project's. Never raises."""
    where = directory(root)
    results: list[Result] = []
    notes: list[str] = []
    project = trust.key(root)
    for name in _names(where):
        path = where / name
        try:
            payload = path.read_bytes()
        except OSError as exc:
            notes.append(f"{path} could not be read ({exc.strerror or exc}); skipped")
            continue
        if not baseline.sealed(path.with_suffix(SEAL_SUFFIX), project, name, payload):
            notes.append(f"{path} is not a result samt can confirm it wrote; skipped")
            continue
        try:
            result = Result.model_validate_json(payload)
        except ValidationError:
            notes.append(f"{path} is not a result this samt reads; skipped")
            continue
        if result.project != project:
            notes.append(f"{path} is another project's; skipped")
            continue
        results.append(result)
    return results, notes


def latest(root: Path) -> Result | None:
    results, _ = read(root)
    return results[-1] if results else None


# --- what is said -----------------------------------------------------------------


def finding_lines(found: Stored, inputs: Inputs | None) -> list[str]:
    """One stored finding as the window and `samt history` show it: who
    raised what on what, the concern, the cited line behind a gutter, and
    the older-goal note when the goal moved since."""
    where, note = current(found, inputs) if inputs is not None else (found.where, None)
    against = f' against the goal\'s principle {found.principle} ("{found.principle_text}")' if found.principle else ""
    lines = [f"{found.role} raised {found.kind} on {where or found.where}{against} {found.concern}"]
    if found.kind == "unclear":
        lines.append(f"    -- the criterion: |{found.line}")
    elif found.path is not None and found.line is not None:
        lines.append(f"    -- {found.path}: |{found.line}")
    if note:
        lines.append(f"    ({note})")
    return lines


def _when(at: str) -> str:
    return f"{at[:10]} {at[11:16]}Z"


def judge_words(result: Result) -> str:
    return "the same" if result.judge == result.specialists else result.judge.where


def standing_words(result: Result) -> str:
    """`complete` or which role failed, and how many kept."""
    if result.judge_failed:
        state = f"the judge failed, {result.unchecked} unchecked"
    elif result.failed:
        state = "incomplete: " + ", ".join(f"the {role} agent failed" for role in result.failed)
    else:
        state = "complete"
    kept = len(result.findings)
    return f"{state}; {kept} kept"


def window_lines(result: Result, inputs: Inputs | None) -> list[str]:
    """The newest result for `samt watch`'s own section: a header, then each
    finding. Display only, apart from the verdict panes."""
    header = f"agents' findings, {_when(result.at)} ({standing_words(result)}; the agents' opinions, nothing above depends on them)"
    lines = [header]
    for found in result.findings:
        lines.extend(finding_lines(found, inputs))
    return lines


def history_lines(results: Sequence[Result]) -> list[str]:
    """The section `samt history` prints: one line per stored run."""
    if not results:
        return []
    lines = ["", f"agents' findings ({len(results)} run{'s' if len(results) != 1 else ''}; opinions, never a verdict):"]
    for result in results:
        commit = f", {result.commit[:7]}" if result.commit else ""
        judge = judge_words(result)
        lines.append(
            f"  {_when(result.at)}{commit}  {result.specialists.where}; judge {judge}  {standing_words(result)}"
        )
    return lines


def history_json(results: Sequence[Result]) -> list[dict]:
    """The `agents` key of `samt history --json`, beside the entries and
    never inside one."""
    return [
        {
            "at": result.at,
            "commit": result.commit,
            "specialists": result.specialists.model_dump(),
            "judge": result.judge.model_dump(),
            "complete": result.complete,
            "failed": dict(result.failed),
            "judge_failed": result.judge_failed,
            "unchecked": result.unchecked,
            "kept": [
                {"kind": f.kind, "role": f.role, "criterion": f.key, "path": f.path, "concern": f.concern, "version": f.version}
                for f in result.findings
            ],
        }
        for result in results
    ]
