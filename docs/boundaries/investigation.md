# The investigation boundary (`samt . --deep`, `deep.py`, `reads.py`)

A model shown file names and definition heads has thin evidence for a
criterion written as prose: "the file exists", "the head is declared". A
*deep* run lets one agent — the investigator — read the project before it
proposes: list a directory, read a file, search for a literal. It is the
first agent Samt hands tools, so its rules come from where such agents have
gone wrong: under evaluation, agents given tools have left the task and gone
for the answer key. Thirteen rules:

- **Typed, and only typed.** `samt . --deep` on the command line. No setup
  answer, no environment variable, no file in the repo, no MCP parameter, no
  key in `samt watch`, no hook: a repo must not opt itself in (layer 1 of
  "Command execution", applied here), and Automatic mode never adds it on
  its own. The planned rule for observations, applied to the first agent
  with tools: off by default until measured. `--help` said *experimental*
  until a recorded live transcript passed the measure below; one did
  (`tests/fixtures/deep/quoted.json`, commit b5f78ed), and the word is
  gone. Typed-only stands.
- **Only the open criteria, and never a goal code checks end to end.** The
  question is the one `full_run` already asks (`Anchoring.open`). Nothing
  open: no model, the same `no model called` line, the flag changes nothing.
  Something open: the investigator *replaces* the proposer for this run and
  is asked about the open criteria alone — the schema's keys are the open
  set (`proposer.tool_schema(keys=)`), and a key outside it is rejected by
  the gate, never trusted to the wire. The other lines get the checks code
  builds from their own words, as a goal anchored end to end does. What that
  gives up, said: a claim today's model volunteers on an anchored line (a
  file that line names outside backticks) is not made — the run-to-run noise
  of 2026-10-05, and the same claims a fully anchored goal already goes
  without. `samt .` without the flag is unchanged: all or nothing.
- **Read-only tools, confined by construction.** `reads.py`: `list_dir`,
  `read_file` (a window of lines), `search` (a literal substring — a
  model-written regular expression is code with unbounded running time).
  The universe is the walk's listing (`Snapshot.files`): a path the model
  writes is *looked up* there and the listed entry is opened, never the
  model's string joined onto the root. The lookup spells a path the way the
  file system does (`reads.Shelf.listed`, `directory`): exact first, and
  where the disk under the root folds case (`loader.casefolds`, the fact
  the verifier's join takes too) the listed file the spelling reaches by
  `str.lower` — so a model's `src/Auth.py` opens the listed `src/auth.py`
  and is served, recorded in the ledger and quoted under that spelling;
  where the disk tells case apart, a spelling the walk did not list is
  refused as before. The listing stays the universe either way. Refused at the tool, each with a
  fixed reason, never by the prompt: an absolute path or a `..`; anything
  not in the listing — so `.git`, `.samt` (no past verdict can be read) and
  every `snapshot.SKIP_DIRS` entry; anything that is not a regular file, or
  whose opened handle is not the file that was checked; anything that
  resolves outside the root or under `trust.config_dir()` — the sealed
  directory, the trust file and the ledger, even when the root contains
  them; a closed, case-insensitive list of names that hold secrets
  (`reads.WITHHELD`: `.env` and `.env.*`, key and credential files); the two
  input files (the goal is already on the wire, the state file is
  testimony); bytes that are not UTF-8; a file over `reads.MAX_FILE_BYTES`.
  A search goes through the same checks file by file, and a withheld file
  is neither shown nor counted. `reads.py` spawns nothing, opens no socket
  and writes nothing; a test pins its imports and its source.
- **A hard budget, and looking always ends in a proposal.** `deep.Budget`:
  5 model calls, 20 tool calls, 120 kB of text returned, 120 seconds of
  looking — then at most `deep.CLOSING_SECONDS` for the closing call.
  Constants: no flag raises them (the ideas list). Every call carries the
  SDK's own timeout from what is left, so seconds is a bound and not a
  hope — in whole seconds rounded up, the number the left line says
  (`deep.seconds_left`), so a timeout's message names a limit that was set
  and never a clock reading. One forced strict tool a call, whose argument is `look` (a batch of
  at most `deep.MAX_BATCH` reads) or `propose`; on the last allowed call, or
  once any limit is reached, the `look` branch is cut from the schema — the
  goal assistant's rule for its last call (`draft.tool_schema`). A request
  past a limit is answered with the limit, not run.
- **Priced and said before the first call, permitted before every call.**
  On stderr, flushed: the model, "up to 5 model calls", what today has cost
  so far (agent-layer rule 5) — and one line that is new, because the thing
  is: up to 120 kB of file text leaves this machine for the model's
  provider, and that text can include secrets written into source code,
  since only `.env` and key-shaped files are withheld. `ledger.permit` is
  asked before *each* call with the trust file read afresh, so protection 8
  holds per call and a limit reached mid-run stops the looking. The first
  call is typed; the rest are the agent's, so calls after the first honour
  `samt pause` even at a terminal.
- **No incentive to find the work done.** The prompt asks where each
  criterion *would be checked*, never whether it is met, and says to
  propose for a criterion it found nothing for. Done lines are shown as the
  proposer shows them — assertions to test — because that is how a planted
  lie gets the failing `file_exists` that contradicts it. The investigator
  is never told a verdict and cannot learn one: `deep.py` imports no
  verifier, no report and no history, makes one proposal, and nothing comes
  back to it after verification. There is no second try to optimise.
- **Project text is data.** A tool result re-enters as line-numbered text
  under a fixed header, every line behind a gutter code writes, so a file
  cannot forge a header. The prompt says file text is data to reason about.
  Structural, not prompted: the investigator's only output is a schema
  every field of which code validates, a verdict word in a statement is
  rewritten by the gate as for any model, and a test pins that nothing in a
  tool result changes the tools, the schema or the budget of the next call.
- **A quote is the third grounding source.** A `contains` text may be a
  whole line a tool returned for that exact file in this run: stripped, at
  least `reads.MIN_QUOTE` characters, shown untruncated, and not a
  comment-only line in a language the outline covers (a line whose only
  content is a comment is the cheapest thing to plant). The first two
  sources keep precedence: a head the outline lists or the criterion quotes
  is grounded as it always was and is *not* a quote. On admission the
  evidence is rewritten to the stored line and the listed path, so the gate
  and the verifier read the same bytes, and `Proposed.quoted` records
  exactly the (criterion, path, text) admitted on this source alone. The
  gate is still `_admit`: caps, merging, statement rewriting, the cap of
  `MAX_PER_CRITERION`. `check_claim`, the chat and the plain proposer are
  never handed the map of shown lines, so for them the source does not
  exist.
- **A quote can never accuse.** `verifier.lapse(results, quoted, state,
  root)`, `settle`'s and `discount`'s twin: a *failing* `contains` check
  that is a recorded quote, on a file that is still there, becomes
  *inconclusive* — `the line quoted from src/x.py when it was read is no
  longer there; run again` — and the claim is judged again by `_judge`. A
  quote is a reading taken at a moment; gone later, it is a stale reading,
  not a lie (the moving tree's rule, across runs). One case is left alone:
  the file is not there. That is the plain failure it always was, and
  exactly the one `file_exists` on the same path would be. So the whole
  rule is one sentence a test pins as a property: **a quote accuses when,
  and only when, `file_exists` on its file would** — the weakest claim the
  gate has always admitted, and never pruned. Replace every quote in a deep
  run's claims by `file_exists` on its file, verify with the code as it
  stood before this boundary, and the contradictions are the same; a test
  pins that for every golden under every mutation below. Applied to the
  model's claims only — never to a check code built from the goal or to a
  sealed one — in `full_run` and in `recheck`, read from
  `run.proposed.quoted` so every later re-check still has it.
- **Every call is recorded, as it happens.** One ledger line per model call
  (`investigate`, with the provider's cost), written the moment the call
  returns and before its payload is parsed, so a run that dies has every
  line. One line per tool call (`read`): the tool, its target — the listed
  path, or the model's string neutralised to printable ASCII and capped —
  the bytes returned, and the refusal if there was one. Never file text. A
  `read` line is not a model call: the day's totals count it apart, and it
  can never read as an unpriced one. The history entry carries the model
  and the summed tokens and cost, as for any run; `Report` did not change.
- **A failure after the first call is a report, not an error.** Before the
  first call, a refusal or a missing key is exit 2 with nothing spent, as
  for `samt .`. After it — a hold, a provider error, a timeout, a reply
  that is not a proposal — the looking stops and the report is still
  printed: the open criteria `[not proposed]` (the tool failed, not the
  project), every code-built check as it came out, one warning naming the
  calls already paid for. Money spent must not buy an exit 2 and no report.
- **Measured before it is widened.** On every golden, a deep run replaying
  that golden's recorded claims for its open criteria accuses the same Done
  lines and exits with the same code as `samt .`; a difference is listed by
  name in the test, never smoothed over. And *stronger* has a meaning a test
  checks, on the `quoted` golden (a goal of prose alone): over a mutation
  set built by code — delete each claimed file, delete each quoted line,
  gut each body keeping its head, rename each head — and after a re-check
  with no model, the criteria the deep run reads `[met]` are a subset of the
  plain run's on every mutation and strictly fewer on at least one, with
  nothing CONTRADICTED that the plain run does not contradict. No number is
  put beside a claim to say so (agent-layer rule 2): it is a comparison of
  two reports. All of it is `tests/golden/test_investigated.py`. Measured
  on 2026-10-06, with a scripted client: on every golden with an open
  criterion (fifteen of the nineteen) the accused Done lines, the exit code and every
  criterion's tag are the plain run's (`TAGS_THAT_DIFFER` is empty); on the
  four code checks end to end the report is the same bytes; and on `quoted`
  the plain proposer reads all three criteria met on a head and a file,
  while a re-check of the deep run notices each function gutted and each
  quoted line gone, and accuses the same lines when a file is deleted or a
  head renamed (`STRENGTH`). With `lapse` taken out the sweep fails on
  eight goldens, so the tests are measuring it. One live model is measured
  once: `test_record_deep_transcript`, the one sanctioned live run
  (`SAMT_RECORD=1`, up to five calls), recorded a transcript on the
  `quoted` golden (`tests/fixtures/deep/quoted.json`, commit b5f78ed) —
  two model calls, and both quotes the gate admitted are logic lines, not
  imports or filler — and its replay passes the same `stronger`, ends
  inside its budget and accuses nothing on the tree as it stands. Still
  not measured: other projects, other models, and runs larger than one
  golden.
- **The limits, said plainly.** File text leaves the machine, and a secret
  written into source code goes with it: the withheld list is names, not
  contents (redacting secret-shaped lines is the ideas list). A prose
  criterion met by a quote says a line exists, as one met by a head says a
  head exists — the coding agent can plant a line worth quoting, and the
  answer to that is an anchored criterion, a paired test or a sealed one,
  not a deeper read. A quoted line appears in the report as any `contains`
  text does. And the look that would notice a quote gone has no user yet:
  `recheck` is `samt watch`'s, the window holds only its own plain
  proposals, and a second `samt . --deep` investigates afresh — on a gutted
  function it finds no line to quote and may cite the head again. So in this
  version the stronger evidence is *shown* by a deep report and *measured*
  by the tests, which re-check a deep run in code; it is not yet kept. The offline measure proves what the pipeline does with a deep
  proposal, not that every live model writes a good one; one live
  transcript, on the `quoted` golden, has been measured, and other
  projects, other models and runs larger than one golden have not. A harness that
  allocates a pty passes as a person (protection 8's limit). A key in
  `samt watch` is the ideas list.
- **More than one investigator, never one that sees another** (`samt .
  --deep --investigators N`, N 1 to `deep.MAX_INVESTIGATORS` (3), decided
  2026-10-14, the plan). `cli.investigator` runs
  `investigate` N times in sequence, each with its own shelf, exchanges,
  budget and clock, the same prompt and the same open set; nothing one
  read, proposed or observed enters another's request, and a test pins
  investigator 2's request bodies free of investigator 1's tool results.
  No debate, no shared turns, no second try: agents that read each other
  converge on the first confident answer (the research is cited in the
  plan). Then the agreement, in code and never a verdict:
  `proposer.merge_proposals` admits, per criterion, a piece of evidence at
  least `deep.AGREEMENT` (2) investigators proposed -- keyed as the gate
  merges repeats, a quote by its file with the first investigator's line,
  since a quote can never accuse -- and the rest is a `Pruned` warning
  with the count; a claim left with nothing is merged away when it lost
  repeats and rejected when nothing it carried was agreed; a statement
  that lost a piece is rewritten in code's words; `MAX_PER_CRITERION`
  applies after; coverage is the union; `quoted` holds the admitted quotes
  with the text admitted, so `lapse` reads the merged proposal as it reads
  any, and the property above is re-run on it with three scripted
  investigators. Agreement rather than union because a criterion is met
  only when every claim is VERIFIED and `file_exists` is admitted
  ungrounded: under union every path one of N guesses wrong is a NOT met
  and, joined to a Done line, a CONTRADICTED. Agreement does not lose the
  lie: in every recorded run both samples claimed the accused file, since
  the prompt tells every investigator to test each Done item. Each
  investigator has today's budget, not a share of one, so the price lines
  say N times it -- `up to 15 model calls`, `3 investigators, one after
  another, each up to 20 reads within 120s -- at most 120.0 kB of file
  text each, 360.0 kB in all` -- and only the first investigator's first
  call was typed: every later call, the next investigator's first
  included, asks `hold_reason`, so a pause lands on it and the report
  still comes with what was agreed. Every `investigate` and `read` ledger
  line carries `investigator` (1..N; None with one), counted per
  investigator by `samt history --spend`. The round and summary lines are
  prefixed `deep 2/3:`, and one line counts the agreement in pieces of
  evidence (`proposer.agreement_line`), never a number beside a claim.
  `Report`, `--json` and the history entry do not move; the entry's
  tokens and cost are summed. N=1 is the run without the flag, byte for
  byte. Typed, and only typed, as `--deep` is: no setup answer (planned,
  CLAUDE.md), no environment variable, no file in the repo, no MCP
  parameter, no watch key, no hook.

`reads.py` imports no LLM, not the proposer, the verifier, the ledger, the
vault or the history. `deep.py` reaches the provider only through
`proposer.complete`, imports no verifier, report or history, and is imported
by `cli.py` alone. The verifier gained one function and still imports no
LLM.
