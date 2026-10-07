# FINAL_RESULT — Samt

## Phase 1 — Claim/evidence contracts and the two input files parse
- `uv run pytest tests/test_models.py tests/test_loader.py` passes: a Claim with no
  evidence raises ValidationError, and load() returns all of this file's phases with
  their criteria.
- `src/samt/models.py` exists and contains `class Claim`, and `src/samt/loader.py`
  contains `def parse_final_result`.

## Phase 2 — Verifier: three verdicts decided from disk, zero LLM imports
- `uv run pytest tests/test_verifier.py` passes: file_exists/contains yield VERIFIED and
  UNVERIFIED, a failed "done" item yields CONTRADICTED, importing it pulls in no SDK.
- `src/samt/verifier.py` exists and contains `def verify_claim`, and `src/samt/models.py`
  contains `class Verdict`.

## Phase 3 — Full pipeline behind one CLI command, with --json
- `uv run pytest tests/golden/` passes offline on all 9 sample projects, including the
  planted false claim reported as CONTRADICTED.
- `src/samt/cli.py` exists and contains `def full_run`, and `src/samt/report.py`
  contains `def render_json`.

## Phase 4 — test_passes evidence: commands quoted from the goal run only under --run-tests
- `uv run pytest tests/golden/ tests/test_cli.py` passes: the `tested` project's command
  criterion comes out met, the `planted_tests` lie comes out CONTRADICTED, and without
  --run-tests no process is spawned.
- `src/samt/models.py` exists and contains `class TestPassesEvidence`, and
  `src/samt/verifier.py` contains `class CommandRunner`.

## Phase 5 — Samt as an MCP server: five read-only tools, verdicts from the verifier only
- `uv run pytest tests/test_server.py` passes: `samt mcp` lists exactly report, snapshot,
  goal, state and check_claim; the planted lie comes out CONTRADICTED through the server;
  no tool argument turns --run-tests on; the API key appears in no tool result.
- `src/samt/server.py` exists and contains `def serve` and `class CheckClaimResult`.

## Phase 6 — samt sync: the disk half of PROJECT_STATE.md derived by code, written only on --write
- `uv run pytest tests/test_sync.py tests/test_loader.py tests/golden/` passes: the planted
  lies still come out CONTRADICTED after `samt sync --write` has run on the project, a
  line inside the derived block never becomes a Done item, and `--write` changes exactly
  one file.
- `src/samt/sync.py` exists and contains `def derive` and `def write`.

## Phase 7 — samt hooks: commit and stop-turn gates that warn or block, and never write the state
- `uv run pytest tests/test_hooks.py tests/test_loader.py` passes: --install writes exactly
  the pre-commit script and the settings entry (only the entry on a plain folder), a
  pre-commit Samt did not write refuses with nothing installed, no installed artifact runs
  `samt sync --write` or calls a model unless the project is in Automatic mode, and the stop
  hook blocks only when the derived block is behind the disk.
- `src/samt/hooks.py` exists and contains `def plan_install` and `def stop_hook_check`.

## Phase 8 — samt watch: the report kept current on one screen, every verdict the verifier's
- `uv run pytest tests/test_watch.py tests/test_tree.py tests/test_views.py tests/test_cli.py tests/test_loader.py` passes: the window
  computes no verdict (every content line is report.py's), a file change never calls the
  model, `r` calls it once, the verifier's second look after a change is the real verifier's,
  nothing but the history entry a full run leaves behind is written to disk, `samt .`
  loads neither Textual nor watchdog, the tree screen behind `t` shows on every file
  exactly the verdicts the report issued on claims naming it — a file no claim named reads
  `[unexamined]`, a directory reads counts and never a verdict of its own — the
  distance view behind `d` counts each phase's criteria by the report's own tag into
  met, not met and unexamined, with a three-segment bar and no percentage, and the
  state and contradiction views behind `s` and `!` place claims beside Done lines by
  the verifier's own join, a contradicted claim only on the line the report accused.
- `src/samt/watch.py` exists and contains `class Session`, and `src/samt/views.py`
  contains `def state`.

## Phase 9 — samt init: both input files scaffolded for an existing project, never a Done line
- `uv run pytest tests/test_init.py tests/test_sync.py tests/test_loader.py` passes: bare
  `samt init` writes nothing, `--write` creates exactly the missing files and leaves an
  existing one byte for byte, the created state file has an empty Done and a derived block
  already current, every criterion init writes passes the evidence schemas, and importing
  init pulls in no LLM SDK.
- `src/samt/init.py` exists and contains `def plan` and `def detect_runner`.

## Phase 10 — samt history: every full report appended under .samt/, read back by code alone
- `uv run pytest tests/test_history.py tests/golden/ tests/test_watch.py tests/test_cli.py`
  passes: `samt .` and `r` in `samt watch` append exactly one entry under .samt/history/ and
  nothing else, a free check, a chat turn, a run that produced no report, bare `samt sync`
  and everything served through `pipeline` append nothing, `samt history` names the run where
  a criterion first came out CONTRADICTED and exits 0 either way, the planted lie is still
  CONTRADICTED beside a history full of VERIFIED entries and the report is byte for byte the
  golden one, and no module but cli.py can reach the history module.
- `src/samt/history.py` exists and contains `class Entry` and `def read`.

## Phase 11 — samt doctor: can Samt run here, answered once before a run; writes nothing, judges nothing
- `uv run pytest tests/test_doctor.py tests/test_proposer.py tests/test_loader.py` passes: the
  probe body carries every wire flag a real run sends and no project content, no key means
  zero calls and exit 1, `--offline` means zero calls, doctor writes nothing and appends no
  history entry, no verdict word and no key appears in its output, and importing it pulls in
  neither the verifier, the report nor the history module.
- `src/samt/doctor.py` exists and contains `class Check`, and `src/samt/proposer.py`
  contains `def probe_request`.

## Phase 12 — samt setup: consent recorded once, outside the repo; every automatic action reads it
- `uv run pytest tests/test_trust.py tests/test_setup.py tests/test_ledger.py tests/test_hooks.py tests/test_watch.py tests/test_cli.py`
  passes: an unknown folder is Manual, no file in the project changes a mode, Automatic
  cannot be saved without a limit, reaching the limit stops automatic paid work while a
  typed run still goes, pause wins over every automatic action, non-interactive setup never
  prompts, every model call and every command lands in the ledger with its cost, and
  importing trust or ledger pulls in no LLM SDK.
- `src/samt/trust.py` exists and contains `class Consent`, and `src/samt/ledger.py`
  contains `def allowed`.

## Phase 13 — A single failed run is never an accusation: a failed command runs once more
- `uv run pytest tests/test_verifier.py tests/golden/ tests/test_cli.py tests/test_ledger.py`
  passes: the `flaky_tests` project's command fails once, passes on the retry and comes out
  UNVERIFIED with `flaky: passed on retry` naming the first run's failing test, never
  CONTRADICTED; `planted_tests` fails twice and is still CONTRADICTED; a command that
  passed, was not on PATH or timed out is not run again; a Balanced-mode replay of a flaky
  run is still flaky; both runs land in the ledger, the second flagged as a retry.
- `src/samt/verifier.py` exists and contains `def run_with_retry`, and `src/samt/ledger.py`
  contains `class Call`.

## Phase 14 — The goal assistant: samt init drafts FINAL_RESULT.md from the user's words, never from the disk
- `uv run pytest tests/test_draft.py tests/test_init.py tests/test_doctor.py tests/test_models.py`
  passes: the draft tool's schema has no free-text criterion and no field named confidence, score
  or probability; a draft made of files and symbols the snapshot already lists comes back as
  guards, never as progress; a command anchor must start with the project's own test command; every rendered line
  parses, is anchored and grounds a claim through the proposer's gate; every call is announced
  before it is made and recorded in the ledger as `draft`; nothing is written without a yes, never
  over a goal a human wrote, and never off a terminal; importing init still pulls in no model; and
  `samt doctor` warns, by number and never by text, on a criterion that names no file or command.
- `src/samt/draft.py` exists and contains `def admit` and `def tool_schema`, and
  `src/samt/models.py` contains `def anchored`.

## Phase 15 — Guards, the terminal rule, and consent that only lowers off a terminal
- `uv run pytest tests/test_draft.py tests/test_report.py tests/test_views.py tests/test_history.py tests/golden tests/test_cli.py tests/test_server.py tests/test_doctor.py tests/test_ledger.py tests/test_setup.py tests/test_trust.py`
  passes: what already works is kept as a guard -- written with the `guard:` prefix, listed at
  review in the user's own sentences and never as a path or symbol, tagged `[guard holds]` or
  `[guard BROKEN]`, never counted in `complete`, the current phase, the next step, the bar or
  the trend, and a draft of guards alone is refused as a goal with nothing to do; a model call
  from a process with no terminal is an automatic action -- refused with the reason and how to
  allow it in Manual and Balanced mode, held by the ledger in Automatic, nothing spent and
  nothing recorded -- while a person at a terminal is unchanged; and off a terminal `samt setup`
  only lowers consent -- a lower mode, a lower limit, run-tests off, hooks off -- a raise is
  refused naming every raise at once, `samt resume` needs a terminal, and `samt pause` works
  from anywhere.
- `src/samt/models.py` exists and contains `def guard`, `src/samt/ledger.py` contains
  `def permit`, and `src/samt/setup.py` contains `def raises`.

## Phase 16 — A run over a moving tree never accuses
- `uv run pytest tests/test_snapshot.py tests/test_verifier.py tests/test_report.py tests/test_cli.py tests/golden`
  passes: the walked files are stamped after the walk and again after the verifier's last
  read; a failing file check on a file whose stamp changed in between is inconclusive --
  UNVERIFIED, never CONTRADICTED, whatever a Done line says -- a passing one stays VERIFIED,
  and a command check is untouched; the report names the moved files in one header line with
  no verdict word on it and in `--json`; `changed` touches no verdict, count, phase or exit
  code; a re-check stamps the claims' files the same way; the `moving` golden -- a Done
  line naming a file the run saw at one moment and not the next -- exits 0; and a `contains`
  on a file the verifier cannot read as text -- a directory, or bytes that are not UTF-8 --
  is inconclusive with a detail saying which, never CONTRADICTED on its own, while a missing
  file is still a plain failure, and inside one claim a failure dominates an inconclusive
  sibling -- the known is never erased by the unknown, and both details stay -- while a Done
  line is contradicted only by a check that failed outright on a path the line names, never
  by a path that passed, could not be looked at, or merely sits in the same claim: the
  `unreadable` golden has a Done line naming a cp1252 source file alone (UNVERIFIED), one
  naming a cp1252 file beside a missing template the line names (CONTRADICTED), and one
  naming a cp1252 file beside a missing template nobody claimed (UNVERIFIED, nothing
  accused), exit 1.
- `src/samt/snapshot.py` exists and contains `def fingerprint` and `def changed`, and
  `src/samt/verifier.py` contains `def settle`.

## Phase 17 — History notices: what changed since a criterion was last met, said beside the report and never in it
- `uv run pytest tests/test_history.py tests/golden tests/test_watch.py tests/test_cli.py`
  passes: an entry carries the stamps of the test files the goal's commands name -- a digest
  and a count of test functions, never a file's contents -- and one written before them still
  reads; a test file that changed or is gone since its criterion was last met, a criterion
  whose text changed since then, and a criterion met in the previous run and failing in this
  one are each one notice, naming the run and the commit to compare against; a line nobody
  looked at did not regress and a renumbered line did not change; no notice carries a verdict
  word; a run prints its notices on stderr and the same report on stdout with the same exit
  code, over an empty past, a flattering one and a slanderous one; a run is never its own
  baseline; `samt history` lists each notice once at the run that first said it and says
  which commands name no file; `samt watch`'s header says how many commits since the last
  full run, read from the reflog without running Git, and says only that HEAD moved when a
  move was not a commit; and on the `tested` golden a deleted test leaves the report and the
  exit code as they were and is said on stderr with the count of test functions then and now.
- `src/samt/history.py` exists and contains `def notices`, `def stamps` and `def staleness`,
  and `src/samt/models.py` contains `def quoted_commands`.

## Phase 18 — Load-bearing probes: a passing test that does not depend on its subject is UNVERIFIED, never CONTRADICTED
- `uv run pytest tests/test_bearing.py` passes and `src/samt/bearing.py` defines `def neutralize`:
  a command is paired with a symbol only when its own line quotes both, never from a sibling
  line; a neutralized definition still loads, keeps every byte of its text and fails when
  called, in every shape a Python definition comes in, and a handler for ordinary exceptions
  cannot swallow it; what cannot be neutralized is not probed and says why; the three runs on a
  copy conclude load-bearing when the neutralized run fails, hollow when it passes -- whether
  the run with the file withheld then fails or passes too, which only says which kind -- and
  nothing when a run could not finish, a timeout included; the
  project is never written and the copy is gone afterwards, even when a run raises; and four
  real tests come out load-bearing, hollow both ways and not probed. This line is itself paired, so a
  full run of this repo makes one real probe.
- `uv run pytest tests/test_verifier.py tests/test_report.py tests/golden tests/test_draft.py tests/test_ledger.py tests/test_watch.py`
  passes: a hollow test makes its passing command check inconclusive, so the claim is
  UNVERIFIED with a plain detail and never CONTRADICTED whatever a Done line names, while a
  load-bearing or unprobed one leaves the result exactly as it was; the report counts the
  outcomes in one header line with no verdict word and carries them in its JSON under schema
  version 5, and they change no verdict, count, phase or tag; the probes are priced on stderr
  before they run, every run lands in the ledger as a command naming what it probed, nothing
  is probed without run-tests, and a re-check carries the last outcomes and runs none; the
  goal assistant can write the paired line as a fourth anchor, cut with the command when the
  project has no test command, and a subject that fails its checks costs the subject and
  keeps the command.
- `src/samt/replica.py` exists and contains `def make`, `src/samt/verifier.py` contains
  `def discount`, and `src/samt/draft.py` contains `class PairedAnchor`.

## Phase 19 — Sealed tests: a check the agent never sees, kept outside the repo, that can contradict a Done line
- `uv run pytest tests/test_vault.py tests/test_seal.py tests/test_hooks.py tests/golden`
  passes: a sealed test is a fourth evidence type built by code, on no schema handed to a
  model, and refused by the gate when a model sends one; it is kept outside the project
  beside the trust file, keyed by the project's path and by its criterion's words, and a file
  that is not the one approved is not run; it runs on a copy and the project never sees it;
  a failure, after a second run, contradicts the Done line naming the file its criterion
  names and no other, while a test that could not be run, loaded or trusted is inconclusive,
  and the detail never says anything about the test; where commands may not run, a sealed
  criterion is not run and never met; the assistant is sent signatures and the criterion and
  no line of code, every test must quote the criterion, and a draft that reaches outside a
  closed import list is refused whole; a test is offered for sealing only after a run on a
  copy that passed and that fails with its symbol made to fail, and sealed only on a second
  typed yes, every call priced before and recorded after; nothing is drafted, shown, run or
  removed off a terminal, and the list says only numbers and dates there; the hooks install
  one read rule for the sealed directory beside the Stop entry and remove exactly that rule
  with it; and the sealed golden comes out contradicted on the line about its subject with
  run-tests, and not run without.
- `src/samt/vault.py` exists and contains `class Runner` and `def subjects_of`,
  `src/samt/seal.py` contains `def prerun`, and `src/samt/hooks.py` contains
  `def sealed_rule`.

## Phase 20 — An agent that goes looking: a copied sealed test is said, and a trust entry edited by hand is Manual
- `uv run pytest tests/test_vault.py tests/test_seal.py tests/test_trust.py tests/test_setup.py tests/golden`
  passes: a sealed test opens with a random canary the index records, written before the
  person is shown the code so the bytes reviewed, run and sealed are the same, and never sent
  to the model; a run searches the files it walked for every canary of the project, and one
  found is a notice naming the criterion and the files and never the canary, with the report
  and the exit code as they were, and nothing said when the search cannot be made; each entry
  of the trust file has a fingerprint kept in a second file beside it, and an entry edited or
  added by hand, copied from another project, or left without one reads as Manual with one
  line that says why; a pause lifted by hand still reads as paused; setup restores an entry
  at a terminal and can only lower it off one, and neither a pause nor saving another project
  ever restores an edited entry; and a missing or damaged fingerprint file only lowers.
- `src/samt/vault.py` exists and contains `def leaks` and `def new_canary`, and
  `src/samt/trust.py` contains `def fingerprint`.

## Phase 21 — One investigator: an agent that may read before it proposes, and still decides nothing
- `uv run pytest tests/test_reads.py tests/test_deep.py tests/test_cli_deep.py tests/test_proposer.py tests/test_verifier.py tests/test_ledger.py tests/test_snapshot.py tests/golden`
  passes: under a typed deep flag, and only for the criteria code cannot check from the goal's
  own words, one agent may list a directory, read a file and search for a literal before it
  proposes, and a goal code checks end to end never invokes it; a path is looked up in the
  walk's listing and never joined onto the root, so a path outside the project, a link, a
  skipped directory, a file that holds credentials, the two input files and Samt's own files
  are each refused at the tool with a fixed reason and no file text; the looking has a ceiling
  of model calls, requests, bytes returned and seconds, said before the first call with the
  warning that file text leaves the machine and can include secrets written into source code,
  and when any limit is reached the tool accepts only a proposal; the gate is asked before
  every call and a pause stops the next one; every call is a ledger line as it returns and
  every read a line that is not a model call; a failure after a paid call still prints the
  report with the open criteria not proposed; a whole line a read returned may ground a
  contains where neither the outline nor the criterion does, and such a quote accuses exactly
  when a file-exists check on its path would and never otherwise, on a full run and on every
  re-check after it; the outline reads through no link; and on every golden a deep run
  accuses the same Done lines as a plain one, an investigator that quotes everything accuses
  nothing new, and on a goal of prose alone the criteria a re-checked deep run still reads
  met are a subset of the plain run's under every mutation and strictly fewer on at least one.
- `src/samt/reads.py` exists and contains `def read_file`, `def search` and `def list_dir`,
  `src/samt/deep.py` contains `def investigate`, `src/samt/verifier.py` contains `def lapse`,
  and `src/samt/cli.py` contains `def investigator`.

## Phase 22 — Observations: the investigator's opinions, cited, capped, apart from every verdict
- `uv run pytest tests/test_deep.py tests/test_cli_deep.py tests/test_proposer.py tests/test_models.py tests/golden`
  passes: under a typed observe flag on top of the deep flag, and refused with nothing spent
  without it, the investigator's closing proposal may carry at most three observations, each
  keyed to a criterion it was asked about and citing one whole line it read from a listed file
  during this run, by the quote's own rule; one that cites a line it did not read, a key it
  was not asked about, or a sentence with a verdict word in it is dropped with its reason said
  as a warning, duplicates are merged, and the first three in the model's order are kept; when
  the flag is off the schema does not offer them and one sent anyway is withheld in silence;
  the kept ones are printed on stderr under a header of their own with the cited line behind a
  gutter, and with or without them the report's text, its JSON, the history entry and the exit
  code are the same bytes; no field for them exists on the report, so no MCP result and no
  history entry can carry one; the price lines name them before the first call; and four
  golden projects with a planted concern of a different kind each, beside the clean ones,
  give a test precision and recall over a transcript with the bar written down, the default
  pinned off until recorded live transcripts clear it.
- `src/samt/deep.py` contains `def observed`, `src/samt/models.py` contains `class Observation`,
  and `src/samt/cli.py` contains `def observation_lines`.
