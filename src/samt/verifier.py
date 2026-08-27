"""The heart: evidence is checked against disk, and verdicts are issued here.

No LLM in this module's import graph — not the SDK, not `proposer.py`. A test
asserts it. Everything below is a file read and a string comparison; the model's
only contribution reached this module as data (a `Claim`) and is never consulted
about the outcome.

Two rules decide a verdict:

**Conjunction.** Every piece of evidence must pass for VERIFIED. A claim is only
as strong as its weakest evidence, so one failed check sinks the claim.

**Contradiction.** A failed claim is CONTRADICTED — rather than UNVERIFIED — when
PROJECT_STATE.md already listed that work as done. The join between a claim and a
"Done" line is made here, in code, off the evidence path: path-shaped tokens are
pulled out of the done line and compared component-wise against the paths the
claim's evidence names. `models.py` written in prose matches evidence about
`src/samt/models.py`; it never matches `tests/test_models.py`.

That join is deliberately narrow. A done line naming no file at all ("tests pass
offline") cannot be contradicted, and its failing claim stays UNVERIFIED. The
alternatives were worse: prose similarity between a model-written statement and a
done line is a threshold nobody can defend, and letting the proposer tag its own
claims would hand the model a switch that silently disarms CONTRADICTED — the one
verdict the product exists for. Under-reporting is the safe direction; a false
CONTRADICTED accuses the user of lying about their own project.
"""

import re
from pathlib import Path, PurePosixPath

from samt.models import (
    Claim,
    ClaimResult,
    ContainsEvidence,
    Evidence,
    EvidenceCheck,
    FileExistsEvidence,
    ProjectState,
    Verdict,
)


def verify(
    claims: list[Claim], state: ProjectState, root: Path = Path(".")
) -> list[ClaimResult]:
    """Verify every claim against the files under `root`, in the order given."""
    return [verify_claim(claim, state, root) for claim in claims]


def verify_claim(
    claim: Claim, state: ProjectState, root: Path = Path(".")
) -> ClaimResult:
    """Check one claim's evidence and issue its verdict."""
    root = Path(root)
    checks = [_check(evidence, root) for evidence in claim.evidence]

    if all(check.ok for check in checks):
        return ClaimResult(claim=claim, verdict=Verdict.VERIFIED, checks=checks)

    # The claim failed. Did PROJECT_STATE.md already call this work done?
    contradicted = _contradicted_item(claim, state)
    if contradicted is not None:
        return ClaimResult(
            claim=claim,
            verdict=Verdict.CONTRADICTED,
            checks=checks,
            contradicted_item=contradicted,
        )
    return ClaimResult(claim=claim, verdict=Verdict.UNVERIFIED, checks=checks)


# --- checking one piece of evidence -------------------------------------------


def _check(evidence: Evidence, root: Path) -> EvidenceCheck:
    """Run one evidence type against disk. Never raises — a problem is a failure.

    Evidence paths are written by an LLM, so this is also the trust boundary: a
    path that escapes the project root is a failed check, not a file read.
    """
    resolved = _resolve(evidence.path, root)
    if resolved is None:
        return EvidenceCheck(
            evidence=evidence,
            ok=False,
            detail=f"{evidence.path} is outside the project root",
        )

    if isinstance(evidence, FileExistsEvidence):
        # The evidence table says "path exists on disk" — a directory is a path.
        exists = resolved.exists()
        return EvidenceCheck(
            evidence=evidence,
            ok=exists,
            detail=(
                f"{evidence.path} exists"
                if exists
                else f"{evidence.path} does not exist"
            ),
        )

    if isinstance(evidence, ContainsEvidence):
        text = _read(resolved)
        if text is None:
            return EvidenceCheck(
                evidence=evidence,
                ok=False,
                detail=f"{evidence.path} could not be read as text",
            )
        found = evidence.text in text
        return EvidenceCheck(
            evidence=evidence,
            ok=found,
            detail=(
                f"{evidence.path} contains {evidence.text!r}"
                if found
                else f"{evidence.path} does not contain {evidence.text!r}"
            ),
        )

    # Unreachable while `Evidence` stays a closed union — but if a type is added
    # to models.py without a branch here, fail loudly rather than pass silently.
    raise NotImplementedError(f"no check for evidence type {evidence.type!r}")


def _resolve(path: str, root: Path) -> Path | None:
    """Resolve `path` under `root`, or None if it points outside.

    Absolute paths, `..` climbs, and symlinks landing elsewhere all return None:
    Samt reports on the project it was pointed at, and nothing else.
    """
    try:
        candidate = (root / path).resolve()
        base = root.resolve()
    except (OSError, ValueError):
        return None
    if candidate != base and base not in candidate.parents:
        return None
    return candidate


def _read(path: Path) -> str | None:
    """Read a text file, or None if it is missing, a directory, or not text."""
    try:
        # utf-8-sig for the same reason the loader uses it: a stray editor BOM
        # must not hide the first line of a file.
        return path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError):
        return None


# --- the CONTRADICTED join ----------------------------------------------------

# A path-shaped token: something with a directory separator, or a bare filename
# with an extension. Backticks, commas and trailing punctuation are stripped by
# the character class itself — only path characters are captured.
_PATH_TOKEN = re.compile(r"[\w][\w.\-/\\]*")


def _contradicted_item(claim: Claim, state: ProjectState) -> str | None:
    """The first "Done" line naming a path this claim's evidence names, if any."""
    claim_paths = [PurePosixPath(e.path.replace("\\", "/")) for e in claim.evidence]
    for item in state.done:
        for token in _path_tokens(item):
            if any(_same_tail(token, path) for path in claim_paths):
                return item
    return None


def _path_tokens(text: str) -> list[PurePosixPath]:
    """Pull the path-shaped tokens out of one line of prose."""
    tokens = []
    for match in _PATH_TOKEN.findall(text):
        token = match.replace("\\", "/").rstrip("/.")
        if "/" not in token and "." not in token:
            continue  # a plain word like "tests" — too weak to join on
        tokens.append(PurePosixPath(token))
    return tokens


def _same_tail(a: PurePosixPath, b: PurePosixPath) -> bool:
    """True when one path's components are a trailing slice of the other's.

    Component-wise, so `models.py` matches `src/samt/models.py` but never
    `tests/test_models.py` — a suffix match on the raw string would.
    """
    short, long = sorted((a.parts, b.parts), key=len)
    return bool(short) and long[-len(short) :] == short
