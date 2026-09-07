# FINAL_RESULT — Samt

## Phase 1 — Claim/evidence contracts and the two input files parse
- `uv run pytest tests/test_models.py tests/test_loader.py` passes: a Claim with no
  evidence raises ValidationError, and load() returns all of this file's phases with
  their criteria.

## Phase 2 — Verifier: three verdicts decided from disk, zero LLM imports
- `uv run pytest tests/test_verifier.py` passes: file_exists/contains yield VERIFIED and
  UNVERIFIED, a failed "done" item yields CONTRADICTED, importing it pulls in no SDK.

## Phase 3 — Full pipeline behind one CLI command, with --json
- `uv run pytest tests/golden/` passes offline on all 8 sample projects, including the
  planted false claim reported as CONTRADICTED.

## Phase 4 — test_passes evidence: commands quoted from the goal run only under --run-tests
- `uv run pytest tests/golden/ tests/test_cli.py` passes: the `tested` project's command
  criterion comes out met, the `planted_tests` lie comes out CONTRADICTED, and without
  --run-tests no process is spawned.

## Phase 5 — Samt as an MCP server: five read-only tools, verdicts from the verifier only
- `uv run pytest tests/test_server.py` passes: `samt mcp` lists exactly report, snapshot,
  goal, state and check_claim; the planted lie comes out CONTRADICTED through the server;
  no tool argument turns --run-tests on; the API key appears in no tool result.

## Phase 6 — samt sync: the disk half of PROJECT_STATE.md derived by code, written only on --write
- `uv run pytest tests/test_sync.py tests/test_loader.py tests/golden/` passes: the planted
  lies still come out CONTRADICTED after `samt sync --write` has run on the project, a
  line inside the derived block never becomes a Done item, and `--write` changes exactly
  one file.

## Phase 7 — samt hooks: commit and stop-turn gates that warn or block, and never write the state
- `uv run pytest tests/test_hooks.py tests/test_loader.py` passes: --install writes exactly
  the pre-commit script and the settings entry (only the entry on a plain folder), a
  pre-commit Samt did not write refuses with nothing installed, no installed artifact runs
  `samt sync --write` or calls a model unless --verify was typed at install, and the stop
  hook blocks only when the derived block is behind the disk.

## Phase 8 — samt watch: the report kept current on one screen, every verdict the verifier's
- `uv run pytest tests/test_watch.py tests/test_tree.py tests/test_cli.py tests/test_loader.py` passes: the window
  computes no verdict (every content line is report.py's), a file change never calls the
  model, `r` calls it once, the verifier's second look after a change is the real verifier's,
  nothing but the history entry a full run leaves behind is written to disk, `samt .`
  loads neither Textual nor watchdog, and the tree screen behind `t` shows on every file
  exactly the verdicts the report issued on claims naming it — a file no claim named reads
  `[unexamined]`, a directory reads counts and never a verdict of its own.

## Phase 9 — samt init: both input files scaffolded for an existing project, never a Done line
- `uv run pytest tests/test_init.py tests/test_sync.py tests/test_loader.py` passes: bare
  `samt init` writes nothing, `--write` creates exactly the missing files and leaves an
  existing one byte for byte, the created state file has an empty Done and a derived block
  already current, every criterion init writes passes the evidence schemas, and importing
  init pulls in no LLM SDK.

## Phase 10 — samt history: every full report appended under .samt/, read back by code alone
- `uv run pytest tests/test_history.py tests/golden/ tests/test_watch.py tests/test_cli.py`
  passes: `samt .` and `r` in `samt watch` append exactly one entry under .samt/history/ and
  nothing else, a free check, a chat turn, a run that produced no report, bare `samt sync`
  and everything served through `pipeline` append nothing, `samt history` names the run where
  a criterion first came out CONTRADICTED and exits 0 either way, the planted lie is still
  CONTRADICTED beside a history full of VERIFIED entries and the report is byte for byte the
  golden one, and no module but cli.py can reach the history module.

## Phase 11 — samt doctor: can Samt run here, answered once before a run; writes nothing, judges nothing
- `uv run pytest tests/test_doctor.py tests/test_proposer.py tests/test_loader.py` passes: the
  probe body carries every wire flag a real run sends and no project content, no key means
  zero calls and exit 1, `--offline` means zero calls, doctor writes nothing and appends no
  history entry, no verdict word and no key appears in its output, and importing it pulls in
  neither the verifier, the report nor the history module.
