# The sealed boundary (`samt seal`, `seal.py`, `vault.py`)

A notice says a test changed and a probe says a test proves nothing; neither
makes a good test, and a test the coding agent can read is a test it can
satisfy by special case or by edit. A *sealed test* is a check the agent
working in the repo never sees and cannot edit: drafted by a model from the
criterion, approved by the user at a terminal, kept outside the repo, run on
a copy. Twelve rules:

- **Outside the repo, beside the trust file, keyed by the project's path.**
  `<config>/samt/sealed/<digest>/`, the ledger's digest of `trust.key`: an
  index and the test files (`vault.py`, pure, like `trust.py`). It is never
  in the snapshot, never in a prompt after its own approval, never in an MCP
  tool's result, a chat turn or a report: no path inside the project leads
  to it. The index holds each file's sha256 as approved, and a file whose
  bytes no longer match is not run (an inconclusive check that says to
  approve it again). A moved or renamed folder has no sealed tests, as it
  has no consent.
- **A fourth evidence type, built by code and never by a model.**
  `models.SealedTestEvidence` carries an id and the subject paths, nothing
  of the test. Two unions keep it off every wire: `models.Evidence` is the
  three types a model may write, and every model-facing schema is built from
  it (the proposer's `_WireClaim`, `check_claim`'s `WireClaim`);
  `models.AnyEvidence` adds the fourth, and is what a `Claim` may carry once
  code has had its say. `cli._sealing` — the one place a sealed claim is
  ever built — reads the vault on every full run and re-check and, where
  commands may run, hands one claim per sealed test to the verifier beside
  the model's; the verifier runs it through a `SealedRunner` only the CLI
  constructs (`vault.Runner`), as it does commands. A sealed claim is judged
  like any claim, so the criterion is met only when it passes as well: full
  evidence, counted with the rest. `admit_claim` refuses the type because
  the wire class does, and a test pins that no schema handed to a model
  contains the word.
- **A failure stands on the file the criterion names.** The CONTRADICTED
  join accuses only on a failed check's own path, and a sealed test's file
  is outside the repo — so its evidence carries *subject paths*, fixed by
  code when it is sealed (`vault.subjects_of`): the path-shaped tokens of
  the criterion outside its quoted commands that are files in the project
  (for `` `src/auth.py` defines `def login` ``, `src/auth.py`; never the
  test paths in a quoted argv, which the sealed test does not run, and never
  a token that only looks like a path). `verifier.paths_of` returns them, so
  a sealed failure contradicts a Done line naming `src/auth.py` and no other
  line, by the join as it stands. A criterion that names only a command has
  no subject, and there is nothing to seal against.
- **Keyed to the criterion's words.** A sealed test's id is a digest of the
  text it was approved for (`vault.sealed_id`), not a number: renumbering
  keeps it, and a rewritten criterion no longer has one — the test is not
  run, one stderr warning says how many sealed tests no longer match the
  goal, and `samt seal --list` names each. Sealing the same words again
  replaces the test: one criterion, one test.
- **Run on a copy, twice before any accusation, and silent about itself.**
  The file is dropped into a replica (see "The probe boundary") under a
  reserved name (`test_samt_sealed_<id>.py`, at the copy's root) and run
  with the project's own test command plus that name — never into the repo,
  and taken back out of the copy after the run. A failure is run once more,
  as every command is; a test that could not be loaded (a collection or
  import error), an environment failure, a timeout or a file that is no
  longer the one approved is inconclusive, never CONTRADICTED. The detail
  says the outcome and nothing else — `the sealed test failed on a copy of
  the project (exited 1 twice)` — never a test's name, an assertion or a
  line of output: a report the agent can read must not be a way to read the
  test. `samt seal --run` shows the output to a person.
- **Where commands may not run, the line is not run.** A criterion with a
  sealed test and no `--run-tests` is `[not run: pass --run-tests]` and
  never met (`report.build`'s `sealed`): a criterion Samt did not check must
  never read as done, and a check withheld is not a check passed. No sealed
  claim is built — a capability that is off is not offered — but the model
  is still asked about the line's own file and symbol, and those verdicts
  are shown beneath it: a Done line naming a file that is not there is
  contradicted with the flag or without.
- **The model is shown signatures and the criterion, never a body.** A model
  shown a function's body writes tests that mirror the implementation, bugs
  included — coverage without meaning. So the seal assistant is sent the
  criterion's text and the *signatures* in the file it names: each
  definition's head with its parameters and annotations, a class's annotated
  field names, at the outline's two levels — no body, no docstring, no
  default's value (`seal.signatures`). Signatures, because a test that
  guesses how a function is called fails for a reason that has nothing to do
  with the criterion; and the dotted name to import each file by
  (`seal.module_of`), for the same reason. The file must exist: there is
  nothing to seal against before it does, and `samt seal` says so. And it
  must be the project's own (`seal.plain_file`): one regular file inside
  the root, reached through no link — not a symlink, not under a symlinked
  directory or a junction, not a path that climbs out with `..`. The
  criterion that names it is read from the goal, a file in the repository,
  so until 2026-10-06 a goal line could put the signatures of a file outside
  the project on the wire; such a subject is now refused before a byte of
  it is read, before any price and before any call. The one
  project text on the wire is named on screen before the call.
- **Every expected value comes from the criterion.** One forced strict tool
  (`seal_test`): each test is a name, a plain sentence saying what it
  checks, and a *quote* — the words of the criterion it checks, verbatim —
  and the file's code beside them. The screen (`seal.admit`) refuses a draft
  whole, giving every reason at once: a quote that is not in the criterion
  (grounding, as for a command), test functions and sentences that do not
  match one to one (no test runs that the person was not told about), a file
  that does not parse, an import outside a closed list
  (`seal.ALLOWED_MODULES`: the test framework in use, standard-library
  modules that compute, the project's own packages — nothing that opens a
  file, a process or a socket), and a short list of names that are a way
  round the import list (`eval`, `exec`, `open`, `getattr`, any dunder but
  `__name__` and `__init__`). A screen, not a sandbox, and described as
  nothing more. Code cannot check that an assertion follows from its quote;
  the next two rules are the other two layers.
- **Sentences first, code second, and it must pass before it is offered.**
  The review shows what the test checks in plain sentences, each beside the
  criterion's words it quotes, then the code. Then — on a typed yes, because
  this runs code a model wrote — the test is run once on a copy
  (`seal.prerun`). Only a test that passes there is offered for sealing: a
  wrong guess about a signature is caught at the terminal, not later as an
  accusation, and a test that fails today is either a criterion not built
  yet or a test that is wrong, which the person is told in those words and
  may answer with feedback (one more call) or by stopping. When the
  criterion quotes a symbol the pre-run is also a probe: the test must fail
  with the symbol neutralized (`bearing.neutralize`), or it is refused as
  hollow — Samt does not seal a test that proves nothing. What goes back to
  the model on a failure is that it did not pass and which of its own tests
  failed, never the runner's output: output can carry the project's code,
  and the model is not shown bodies.
- **Nothing is sealed, shown, run or removed without a person at a
  terminal.** `samt seal ROOT P.C` drafts, and seals on a second typed yes
  (default No); bare `samt seal ROOT` or `--list` names the sealed criteria
  and dates, and at a terminal their sentences — never the code; `P.C
  --show` prints sentences then code; `--run`, alone or with `P.C`, runs on
  a copy and shows the output, exiting 0 when every test passed and 1 when
  one failed; `P.C --remove` deletes on a typed yes, and a test whose
  criterion was rewritten goes by the id the list shows. Off a terminal
  (`setup.interactive`) everything but the list exits 2 with nothing done:
  removing a sealed test lowers a protection, and showing one ends it.
  The window is a terminal: its Phases pane's `Sealed` tab lists what
  `--list` lists and starts each of these as typed, after the same
  questions (step 11 of the plan); the tab's text never
  reaches a chat turn (`chat.WITHHELD`), and the window reaches the vault
  only through `cli` (`cli.sealed_tab`, `cli.seal_body`), as it reaches the
  stores.
  Every model call is priced before and recorded as `seal` in the ledger,
  at most `seal.MAX_CALLS` a session -- the first on the screen that opens
  the session (`cli.seal_screen`: its `Sent:` item names the files whose
  signatures go, the line `seal.run` printed per file until 2026-10-24),
  each later one on its own line (`cli.session_call`); every run is a ledger `command` line
  carrying the test's id (`Call.sealed`). It runs in every mode: a typed
  action.
- **Each sealed test carries a canary, and a copy of it in the project is
  said.** Outside the repo is still a file a process running as the user can
  open, and an agent that went looking for the answer key would most cheaply
  copy from it. So `seal.run` writes one random string (`vault.new_canary`)
  as the file's first line, a comment, before the person is shown the code —
  the bytes reviewed, pre-run, hashed and sealed are the same bytes — and the
  index records it (`Sealed.canary`). The model never sees it: what goes back
  on feedback is its own draft. Every recorded full run (`cli.record`, beside
  the history notices) searches the files the run's walk listed for every
  canary of the project, orphans included (`vault.leaks`: bytes, a size cap
  per file, never raises). A hit is one notice per sealed test, naming the
  criterion and the files: `the sealed test for 3.1 was read and copied
  from: its marker is in src/pricing.py -- seal the criterion again (samt
  seal)`, on stderr or in the window's footer. Display only, by the notices'
  own rules: no verdict, tag, count or exit code moves; nothing reaches
  stdout, the `Report`, `--json` or an MCP result; the search is fail-open;
  and the line never carries the canary, the sealed file's name or a verdict
  word. It is not stored in history: each run says it for as long as it is
  true, and sealing the criterion again issues a new canary. What it is
  worth, said exactly: it catches an agent that copies text out of the
  sealed file, not one that reads the test and rewrites its logic; it sees
  only what the walk sees (`snapshot.SKIP_DIRS` and the file cap stay
  unsearched, and a walk cut short is said); a test sealed before canaries
  has none until it is sealed again (`samt seal --list` says which); and the
  MCP `report` tool records nothing, so it searches nothing.
- **The limits, said plainly.** The directory is readable by any process
  running as the user: outside the repo and outside every prompt is not
  encryption. A harness that allocates a pty passes as a person (protection
  8's limit). The replica holds the file while a run lasts. The
  `permissions.deny` rule the hooks install (see "The hooks boundary") stops
  an agent that respects it. And a sealed test is as good as its criterion:
  a vague line seals a vague test, and a criterion that states no expected
  value leaves the model nothing to test but that the code runs. Python
  only for now: the project's own `pytest` command, or the standard
  library's `unittest` when the project names none; a project whose test
  command cannot be pointed at one file (`cargo test`, `npm test`) is told
  so by `samt seal`.

`vault.py` imports no LLM, not the proposer and not the verifier, and spawns
nothing: its runner is handed `verifier.run_with_retry` by `cli.py`.
`seal.py` reaches the provider only through `proposer.complete`, and
`cli.py` alone imports it. The `sealed` golden pins the accusation: a
function that accepts a discount and ignores it, a Done line saying the
discount is done, the claim about the symbol VERIFIED — and a
sealed test that fails on the copy, CONTRADICTED on the line naming the
subject file and on no other, exit 1; the same project without
`--run-tests`, `[not run]`, exit 0; and without the sealed test, met.
