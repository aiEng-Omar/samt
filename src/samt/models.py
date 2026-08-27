"""Schemas for the claim/evidence contract.

The LLM fills these in; it never fills in a `Verdict`. Only `verifier.py` decides
VERIFIED / UNVERIFIED / CONTRADICTED, by checking each `Evidence` against the disk.

These models are a gate, not documentation: a claim without machine-checkable
evidence cannot be constructed at all, so nothing downstream needs to defend
against one. The same schemas are handed to the model provider as the
function-calling schema for the proposer, which is what makes the constraint
binding on the model rather than a request inside a prompt.

`snapshot.py`'s output lives here too. `Snapshot` and friends are the input side
of the same pipeline — what the disk actually contains, as opposed to what the
model claims about it. Both sides sit in one file so there is one place to look
for a schema.
"""

from enum import Enum
from typing import Annotated, Literal, Union

from pydantic import BaseModel, ConfigDict, Field, model_validator

# Reject unknown keys instead of dropping them silently, and refuse attribute
# reassignment so a proposed claim is not edited between proposal and verdict.
_STRICT = ConfigDict(extra="forbid", frozen=True)


class Verdict(str, Enum):
    """The three verdicts. Never two — CONTRADICTED is not a kind of UNVERIFIED."""

    VERIFIED = "VERIFIED"
    """Evidence exists on disk and matches."""

    UNVERIFIED = "UNVERIFIED"
    """Evidence is missing or does not match."""

    CONTRADICTED = "CONTRADICTED"
    """PROJECT_STATE.md says done, the verifier says otherwise."""


class FileExistsEvidence(BaseModel):
    """Verifier checks: `path` exists on disk."""

    model_config = _STRICT

    type: Literal["file_exists"]
    path: str = Field(min_length=1)


class ContainsEvidence(BaseModel):
    """Verifier checks: the file at `path` contains `text`."""

    model_config = _STRICT

    type: Literal["contains"]
    path: str = Field(min_length=1)
    text: str = Field(min_length=1)


# Closed list — one member per row of the evidence types table in CLAUDE.md.
# Discriminating on `type` means an unknown tag (e.g. "test_passes", which is
# phase 2) fails with one precise `union_tag_invalid` error rather than a pile of
# per-branch errors. Adding a type here without updating that table is a bug.
Evidence = Annotated[
    Union[FileExistsEvidence, ContainsEvidence],
    Field(discriminator="type"),
]


class Claim(BaseModel):
    """A statement the model proposes, plus the evidence the verifier will check.

    `evidence` has no default, so omitting it is a validation error, and
    `min_length=1` rejects an empty list. There is no way to make a claim that
    stands on its own word.

    `phase` and `criterion` say which acceptance criterion the claim is about,
    counted from 1 the way FINAL_RESULT.md numbers its phases. That they point
    inside the actual goal is checked by the proposer, which has the goal; a
    schema only knows they are positive.
    """

    model_config = _STRICT

    statement: str = Field(min_length=1)
    evidence: list[Evidence] = Field(min_length=1)
    phase: int = Field(ge=1)
    criterion: int = Field(ge=1)


# --- the two input files, once parsed -----------------------------------------
#
# These are not proposed by the model; the loader builds them from disk. They are
# frozen for the same reason the claim models are: the goal must not drift between
# being read and being reported against.


class Phase(BaseModel):
    """One phase of FINAL_RESULT.md: a title plus its acceptance criteria.

    A phase with no criteria has nothing observable to check, so `min_length=1`
    treats that as a broken goal file rather than an empty phase. The phase
    number is its position in the list — there is nothing to parse.
    """

    model_config = _STRICT

    title: str = Field(min_length=1)
    criteria: list[str] = Field(min_length=1)


class ProjectState(BaseModel):
    """The five sections of PROJECT_STATE.md.

    `done` is a list rather than free text because CONTRADICTED attaches to a
    single item: "this line says done, the verifier disagrees."
    """

    model_config = _STRICT

    current_phase: str
    done: list[str]
    structure_notes: str
    next_step: str
    protected_rules: str


class Inputs(BaseModel):
    """Both input files, parsed — everything downstream reads from here."""

    model_config = _STRICT

    phases: list[Phase] = Field(min_length=1)
    state: ProjectState


# --- what the verifier returns ------------------------------------------------
#
# The model proposes a `Claim`; only `verifier.py` builds a `ClaimResult`. Nothing
# in the proposer's schema can produce one, which is what keeps rule 1 mechanical
# rather than aspirational.


class EvidenceCheck(BaseModel):
    """One piece of evidence, checked against disk.

    `detail` is written for a human reading the report — "src/samt/verifier.py
    does not exist" — so a failure explains itself without re-running anything.
    """

    model_config = _STRICT

    evidence: Evidence
    ok: bool
    detail: str = Field(min_length=1)


class ClaimResult(BaseModel):
    """A claim, its evidence checks, and the verdict those checks produced.

    `contradicted_item` holds the PROJECT_STATE.md "Done" line the failure
    contradicts, verbatim. The validator below pins it to the verdict in both
    directions: a CONTRADICTED result must name the line it contradicts, and no
    other verdict may name one. CONTRADICTED is an accusation — it does not get
    to be vague about who it is accusing.
    """

    model_config = _STRICT

    claim: Claim
    verdict: Verdict
    checks: list[EvidenceCheck] = Field(min_length=1)
    contradicted_item: str | None = None

    @model_validator(mode="after")
    def _contradicted_item_matches_verdict(self) -> "ClaimResult":
        contradicted = self.verdict is Verdict.CONTRADICTED
        if contradicted and self.contradicted_item is None:
            raise ValueError(
                "a CONTRADICTED result must carry the 'Done' item it contradicts"
            )
        if not contradicted and self.contradicted_item is not None:
            raise ValueError(
                f"contradicted_item is only for CONTRADICTED, not {self.verdict.value}"
            )
        return self


# --- what the disk actually contains ------------------------------------------
#
# The other input side: not what the model claims, but what a walk of the project
# found. These are deliberately lossy. Names and symbols travel to the model,
# file contents never do — a snapshot that carried bodies would cost thousands of
# tokens to say what a hundred say better (CLAUDE.md: token cost + context rot).
#
# Every omission is recorded, because a silently short snapshot makes Samt
# under-report progress with no way for the user to see why.


class Symbol(BaseModel):
    """One name defined in a source file: a function, a class, or a method.

    Rendered as it literally appears in the source — `def load`, `class Verdict`
    — so a `contains` claim built from an outline can be copied verbatim and
    still match. An outline that emitted a bare `load` would invite evidence
    weak enough to pass against almost any file.
    """

    model_config = _STRICT

    kind: Literal["function", "class", "method"]
    name: str = Field(min_length=1)
    parent: str | None = None
    """The owning class, for a method. None for anything defined at module level."""


class FileEntry(BaseModel):
    """One file that exists, and whatever could be seen of its shape.

    `note` says why an outline is missing or short — "not valid Python", "not
    outlined: outline budget spent". Empty `symbols` with no note means the file
    was not a kind Samt outlines; with a note it means Samt looked and could not
    see. "We did not look" must never read as "nothing is there".
    """

    model_config = _STRICT

    path: str = Field(min_length=1)
    """Relative to the project root, forward slashes on every platform."""

    symbols: list[Symbol] = []
    note: str | None = None


class Limits(BaseModel):
    """The caps that keep a snapshot small enough to put in a prompt.

    Values, not constants, so a test can prove truncation with `max_files=2`
    instead of creating two thousand files. Listing and outlining have separate
    budgets: the first bounds prompt size, the second bounds how long the walk
    takes on a repository nobody warned us about.
    """

    model_config = _STRICT

    max_depth: int = Field(default=10, ge=1)
    """A backstop against pathological nesting, not a routine filter."""

    max_files: int = Field(default=2000, ge=1)
    max_entries_per_dir: int = Field(default=500, ge=1)
    """So one `assets/` with 20k images cannot starve its siblings."""

    max_outlined_files: int = Field(default=400, ge=1)
    max_symbols_per_file: int = Field(default=60, ge=1)
    max_outline_bytes: int = Field(default=512_000, ge=1)
    """Above this a file is listed but not parsed: generated or vendored."""


class Snapshot(BaseModel):
    """What a walk of the project found — the model's entire view of reality."""

    model_config = _STRICT

    root: str = Field(min_length=1)
    """The project directory's own name, for the model's orientation only."""

    directories: list[str] = []
    """Every directory found, including empty ones: the verifier accepts a
    directory as a `file_exists` target, so the model has to be able to see one."""

    files: list[FileEntry] = []
    truncated: bool = False
    """True when anything at all was left out — equivalently, when `notes` or any
    file's `note` is non-empty. `notes` says what; this says whether."""

    notes: list[str] = []
    """One line per omission, in the model's words as well as the user's. These
    are put in front of the model verbatim: a partial view must announce itself."""
