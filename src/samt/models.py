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

from pydantic import BaseModel, ConfigDict, Field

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
