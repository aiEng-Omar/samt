"""Schemas for the claim/evidence contract.

The LLM fills these in; it never fills in a `Verdict`. Only `verifier.py` decides
VERIFIED / UNVERIFIED / CONTRADICTED, by checking each `Evidence` against the disk.

These models are a gate, not documentation: a claim without machine-checkable
evidence cannot be constructed at all, so nothing downstream needs to defend
against one. The same schemas are handed to the Anthropic SDK as the tool-use
schema for the proposer, which is what makes the constraint binding on the model
rather than a request inside a prompt.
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
    """

    model_config = _STRICT

    statement: str = Field(min_length=1)
    evidence: list[Evidence] = Field(min_length=1)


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
