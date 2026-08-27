# FINAL_RESULT — Samt

## Phase 1 — Claim/evidence contracts and the two input files parse
- `pytest tests/test_models.py tests/test_loader.py` passes: a Claim with no evidence
  raises ValidationError, and load() returns this file's 3 phases with their criteria.

## Phase 2 — Verifier: three verdicts decided from disk, zero LLM imports
- `pytest tests/test_verifier.py` passes: file_exists/contains yield VERIFIED and
  UNVERIFIED, a failed "done" item yields CONTRADICTED, importing it pulls in no SDK.

## Phase 3 — Full pipeline behind one CLI command, with --json
- `pytest tests/golden/` passes offline on all 5 sample projects, including the
  planted false claim reported as CONTRADICTED.
