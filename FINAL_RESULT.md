# FINAL_RESULT — Samt

## Phase 1 — Claim/evidence contracts and the two input files parse
- `uv run pytest tests/test_models.py tests/test_loader.py` passes: a Claim with no
  evidence raises ValidationError, and load() returns this file's 4 phases with their
  criteria.

## Phase 2 — Verifier: three verdicts decided from disk, zero LLM imports
- `uv run pytest tests/test_verifier.py` passes: file_exists/contains yield VERIFIED and
  UNVERIFIED, a failed "done" item yields CONTRADICTED, importing it pulls in no SDK.

## Phase 3 — Full pipeline behind one CLI command, with --json
- `uv run pytest tests/golden/` passes offline on all 7 sample projects, including the
  planted false claim reported as CONTRADICTED.

## Phase 4 — test_passes evidence: commands quoted from the goal run only under --run-tests
- `uv run pytest tests/golden/ tests/test_cli.py` passes: the `tested` project's command
  criterion comes out met, the `planted_tests` lie comes out CONTRADICTED, and without
  --run-tests no process is spawned.
