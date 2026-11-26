# The agents boundary (`samt agents`, `agents.py`, `findings.py`, `baseline.py`)

`samt check` checks what can be checked: a path, a line, a command, a sealed
test. `--deep` reads before it proposes and may raise up to three opinions.
Four things stay out of reach of both, and `samt agents ROOT` is for them
(the plan, approved 2026-10-16, corrected 2026-10-17, built as
step 3 on 2026-10-17): code that does not do what is claimed, tests that
cannot fail, drift from the goal or its principles, and parts of the goal no
work went to. Everything it produces is an *observation* -- a model's
opinion, shown apart -- that no verdict, tag, count or exit code depends on.
The command adds no evidence type, no claim and no verdict word. Its rules:

- **The verifier alone issues verdicts; the agents raise findings.** No
  specialist proposes a claim and the judge rules only on findings:
  `samt agents` has no path to `admit_claim` at all. Its schemas have no
  field for evidence, a claim or a verdict word, and a test pins that none
  carries `evidence`, `claims`, `confidence`, `score`, `probability` or a
  verdict name as a key. The checks it runs first are `full_run`, unchanged,
  and their report is recorded exactly as `samt check` would; on screen they are
  one line naming every problem the report holds (`report.summary_line`),
  said when they finish and again last in the result, and the report is
  printed under `--details` -- the same bytes on stdout, pinned (decided
  2026-10-21, question 1 of the plan; built 2026-10-24) -- while
  the command's own exit code is 0 once
  the question was answered, whatever the agents found or failed at: money
  spent must never buy an exit 2 and no output, and an observation never
  moves an exit code. A hook or a script that wants the checks' exit code
  runs `samt check`.
- **Three specialists, one conversation each, none seeing another's.**
  Conformance (`not-as-claimed`, `unclear`), Tests (`cannot-fail`,
  `unclear`) and Scope (`drift`, `untouched`, `unclear`), one after another
  -- no async in the core pipeline -- each with one forced strict tool a
  call, `look` (a batch of `reads.py`'s three tools, `deep.MAX_BATCH`) or
  `report`, under its own `deep.Budget` (5 calls, 20 reads, 120 kB, 120 s),
  the `look` branch cut on the last call so looking always ends in a report.
  Every specialist sees the goal (a TODO placeholder never; a guard said to
  be one), the Done lines as assertions to test, the listing, a reading list
  code built (the files changed since the baseline, then the files the goal
  names, then the files the record attributes to a criterion -- an order,
  not a fence), the diff since the baseline (at most `agents.DIFF_BYTES`,
  behind a gutter, counted against the byte budget) and, on a repository,
  the subjects of what moved HEAD (`.git/logs/HEAD` read as text,
  `agents.LOG_ENTRIES` at most, each neutralised and capped, `--no-git`
  leaves them out). **No specialist sees a check result**: not a verdict, a
  tag, a notice or a past finding, pinned by a test over every request body.
  Tests is told where the probe *could not look* -- unpaired commands,
  symbols `not probed` and why -- and never an outcome; Scope is told the
  principles (numbered `P1`..`Pn`), the changed files no criterion names and
  the `untouched` candidates code computed from the record.
- **Each kind has its own citation rule, confirmed by code** (`agents.gate`).
  `not-as-claimed` and `cannot-fail` cite a criterion, a listed path and a
  whole line a read returned for that file during this run (`deep.observed`'s
  rule: the `shown` map, `reads.quotable`), and a `cannot-fail` path counts
  tests (`languages.count_tests`); `drift` cites a path and such a line, no
  criterion, and the path changed since the baseline and is named by no
  criterion -- unless the finding names a principle, since a principle break
  usually lands inside a goal-named file (corrected 2026-10-17), and a
  principle it was not given is a drop; `untouched` cites one of code's
  candidates and no line; `unclear` cites a key of the goal, its line the
  criterion's own text filled by code. The criterion is read as a key at
  the start of the field, whatever follows after whitespace (`agents._KEY`,
  2026-10-17): the data screen lists the untouched candidates as `2.1 --
  <words>`, Scope copied such a line back whole in the first recorded runs,
  and a gate anchored at both ends refused the key it had itself printed.
  A kind outside the role's row, a
  concern that is empty, more than one line, over `deep.CONCERN_CHARS` or
  carrying a verdict word is dropped, never rewritten; the cap is said on
  the wire's description of `concern` and in the specialists' prompt with
  the gate's own number (approved 2026-10-17, after two findings were
  discarded at 242 and 250 characters by a rule never told). Deduped on (kind,
  criterion, path), kept in the specialist's order, `agents.MAX_FINDINGS` (3)
  a role; the judge filters after and there is no second cap. Every drop is
  counted in the result section and named under `--details` as one
  `dropped by code: ...` line -- never a warning: a drop is the gate doing
  its job (decided 2026-10-21, question 6 of the plan).
- **With no principles written, nothing moved.** The gate and code's drops
  are byte-identical to what they were before principles existed for a
  finding that names none; the schema has no `principle` key at all; the
  screen's `Does:` item says `drift is measured from the criteria alone
  (FINAL_RESULT.md writes no principles)`. Pinned by a test on the same findings
  under both facts.
- **The judge sees everything and may only take away.** Its input is the
  checks' report as `report.build` wrote it (handed in by `cli.py` as text,
  with each probe's outcome and the notices), the goal, the Done lines, and
  every gated finding numbered by code with its cited line and
  `agents.CONTEXT_LINES` either side read by code behind a gutter. Its tool
  is `rule`, a list of `{id, ruling: keep | drop, why}` whose ids are an
  enum of the numbers code gave, so an id it was not given cannot be
  written; an id not ruled on is dropped (`the judge did not rule on it`); a
  second ruling on an id is ignored. **It cannot add**: the schema has no
  field for a kind, a path, a line or a concern, and the concern it keeps is
  the specialist's sentence byte for byte. Its `read_file` is confined to
  the paths the findings cite -- its shelf is the listing cut to them, so
  any other path is `not in the listing` -- with no `search` and no
  `list_dir`: it checks the findings it was given, it does not look for new
  ones. `why` is printed only on a drop's `dropped by the judge: ...` line
  under `--details`, capped, and never with a verdict word (one that carries
  one is not shown). Its prompt says
  what `untouched` is (approved 2026-10-17, after the recorded judge dropped
  a planted one as a restatement of an unmet result): work since the
  baseline, which a report showing the criterion as not met neither settles
  nor restates, dropped only where the report shows the criterion met. And
  what a met result says (approved 2026-10-17, second round, after both
  recorded judges dropped a planted `not-as-claimed` "because the report
  verifies it"): a path exists, a quoted line or head is in a file, or a
  command exited 0, nothing about what a body does or a criterion's words
  mean, so it settles no `not-as-claimed`, `drift` or `unclear` the other
  way.
- **Code's drops are a closed list** (decided 2026-10-16; `agents.drops`),
  applied whatever the judge ruled, because read broadly the list would
  empty Conformance, whose whole job is a criterion that reads met: a
  `cannot-fail` on a test the probe found load-bearing for that criterion; a
  `drift` on a path the evidence of a met criterion names, unless it names a
  principle; an `untouched` on a met criterion; a `not-as-claimed` on a
  criterion met by a sealed test; and, approved 2026-10-17 from the first
  recorded runs, a `not-as-claimed` on a criterion the report has as not met
  (`agents.UNMET`, read from `Facts.unmet`, a set of its own so that with no
  report the drop never fires): six of twelve noise findings were
  Conformance on an empty file whose criterion the state file never claimed
  done, and a claim the checks already refuse is not a disagreement. A
  `not-as-claimed` on a line met by a file and a head is kept: that
  disagreement is the point.
- **The price before the question, the gate before every call.** The
  screen is said on stderr, flushed, before anything is spent: a title
  (`agents.title`) and the four items of docs/boundaries/screens.md, rule 3
  (step 6 of the plan, 2026-10-24; until then eight `agents:`
  lines, a 110-word cost line and the price line). `Does:` -- the checks
  first and how they will run, the roles that read the project, the judge,
  what drift is measured from (the principles read, or the criteria alone,
  or nothing yet on the run that takes the baseline) and the ceiling of
  model calls (`agents.does_words`); `Model:` -- the specialists' model with
  provider and base URL, and the judge's (`there` on the same row, its own
  provider and base URL on another), said chosen when code chose it;
  `Sent:` -- the bytes of file text, that it can include secrets written
  into source code and what is withheld (`reads.NEVER_SENT`: .env files,
  files named as keys or credentials, and files git ignores), the
  diff of the files changed since the baseline, and what of `.git` is sent
  (`agents.sent_words`); `Cost:` -- typically what the recorded agents runs
  shipped with Samt spent per project, `measure.TYPICAL_AGENTS`, and at most
  the ceiling `samt measure` counts for this project, `agents_tokens`, each
  side at the typed price or the provider's listed one, the judge's at its
  own when it is another model or row, no price said as no figure
  (`measure.agents_cost`), then which source prices the calls, the judge's
  on another row too, and today's spend (`cli.agents_cost_item`). Beneath
  the items: the selection's notes, the baseline taken, scope's exclusion;
  under `--details` the files listed with the walk's limits and the changes
  since the baseline, and how the cost was counted
  (`measure.agents_cost_details`). Then one question, `Send this to
  <provider>? [y/N]`, answered once for the whole run (`N` or Enter:
  `samt: not run; nothing spent`, exit 0) -- or, within today's budget, the
  line that it starts (`cli.budgeted`, since 2026-11-16, item 3 of
  the plan): Automatic, not paused, the specialists' call
  to the destination confirmed at a terminal, the judge the same model or
  the one code chose on the same row and key because its pair cleared (a
  judge typed elsewhere keeps the question), no unpriced call today, and
  today's spend plus the run's most at or under the budget. After it
  `hold_reason` is asked before every call with the trust file read afresh,
  so a limit reached or a `samt pause` typed elsewhere stops the run at the
  next call. Every model call is one ledger line of kind `investigate` with
  a `role` (`conformance`, `tests`, `scope`, `judge`); every read a `read`
  line. No new ledger kind. Needs a terminal (`setup.interactive`), refused
  off one with nothing spent -- with one door since 2026-11-17 (item 4 of
  the plan): the stop hook's round, in Automatic mode,
  within the budget, for a (specialists, judge) pair that stands CLEARED,
  the judge the specialists' model or the one code chose on the same row
  and key (`cli.loop_agents`, the same `run_agents` body and store, every
  ledger line with source `hook`; the hooks boundary's second rule); `samt pause`, a loader error, a missing key, a
  selection with a problem and a judge row with no key are refused the same
  way, before the baseline is read.
- **A failure after the question is a line, never an exit 2.** A specialist
  that fails -- a provider error, a timeout, a reply that is not a report, a
  hold -- is its role's line (`tests  failed: <why>; this result is
  incomplete`) and the result's first sentence, its findings are none, the
  others go on, the judge sees the
  rest, and the stored result is marked incomplete with the role and the
  reason. A judge that fails keeps nothing: the person sees *that* it failed,
  why, and how many findings went unchecked -- never their content, since an
  unreviewed finding shown is an unreviewed finding acted on. The checks
  failing after the question is the result's last line, the agents run
  without them, and the judge is told the checks could not run.
- **The goal precheck, no model** (`agents.scope_excluded`). A TODO
  placeholder in FINAL_RESULT.md, or a phase of nothing but guards, takes
  Scope out of the run with one line saying why and naming `samt init
  --draft`: drift and untouched work are distances from a written goal.
  Conformance and Tests still run. Never while the goal has principles and
  a file changed since the baseline (decided 2026-11-14, from the Rich
  trial, where a last phase of six guards kept the principles from ever
  being checked for drift): a principle is written whatever the phases
  hold, and guards are never `untouched` candidates.
- **Principles are the preamble's bullets** (`loader.parse_principles`,
  `Inputs.principles`; corrected 2026-10-17). The `- ` bullets between the
  `# ` title and the first `## ` heading, prose and comments dropped, a TODO
  bullet unwritten. Never a criterion: no anchor, no command, no claim, no
  verdict; the verifier, the proposer and the report never see one, and a
  goal file whose preamble is its title parses to exactly the phases it
  always did. Shown to Scope and the judge alone, keyed by code. Not
  PROJECT_STATE.md's `## Protected rules`, which stays the human's notes,
  read by no agent.
- **The baseline and the record are code's, outside the repo.** The baseline
  is taken at setup, the guide's last line, from the tree the coding agent
  starts on (decided 2026-11-10, the plan; called
  "snapshot" on that screen, in plain words), and on the first `samt agents`
  run only when setup did not take it (`baseline.take`, its size said)
  and kept sealed under `<config>/samt/baselines/`; the record of work is
  appended at `cli.record` once a baseline exists; both are `baseline.py`'s,
  pure, and said in docs/boundaries/history.md. The first run has no change
  to show and says so: its drift and untouched findings are none.
- **The result is stored sealed, outside the repo** (`findings.py`): one file
  per run under `<config>/samt/agents/<project>/`, sealed as the baseline
  is, pruned to `history.KEEP`. Outside the repo because a findings file
  inside the project could be committed and delivered to the next clone's
  coding agent -- an injection path; outside it, sealed, a file written by
  anything but Samt reads as no result. Each finding is stored as (kind,
  criterion, path) plus its line, concern, role, goal version and how many
  times it was delivered; never a verdict, never file text beyond the cited
  line. Since 2026-11-16 (item 2 of the plan) each result
  also keeps the stamp of each file the run walked (`findings.Result.looked`,
  by the record of work's rule, `baseline.stamp_of`), written by code and
  read only for Home's count of files changed since the agents last looked
  (`cli.changed_since_stamps`): display only, never an input to a finding,
  a delivery or a verdict; a result stored before it has none, and Home
  says when the agents last looked, without a count. The triple is what the measure reads and, since 2026-10-19, what
  `samt next` builds a raised error's or a drift's instruction from
  (`instructions.candidates`). **Each finding stores its goal version**: the sha256 of its
  criterion's text, or for a drift the digest of every criterion's and
  principle's text together. A finding is current while its version matches
  the goal now, matched by number first and then by text -- renumbered, not
  rewritten, follows the text; one on an older goal is shown with
  `on an older goal: ...` and is never delivered. Nothing is re-judged after
  the fact.
- **Shown apart, everywhere.** The command's stdout is the checks' report
  under `--details`, and nothing else. Stderr after the question is
  `The agents`, one line per role as it finishes
  (`agents.role_line`: what it read, what it raised and what the gate
  dropped, or why it failed; the judge what it kept and dropped; the rounds
  beneath their role under `--details`), then `Result`, the last thing on
  the screen (rule 2 of docs/boundaries/screens.md; `cli.agents_result`):
  each kept finding first, a drift before the rest (`agents.shown_order`,
  decided 2026-10-25; `agents.result_lines`: its kind and what it is
  on, the agent and its concern, a drift naming a principle `against the
  goal's principle 1: "..."`, attributed to the goal, and the cited line
  behind a gutter); that they are opinions, nothing the checks report
  depending on them; whether they will reach the coding agent; how many
  were dropped and by whom, and how many files no agent read (named under
  `--details`: each drop, and the unread block -- of the files listed, how
  many no agent opened, by top directory; how many changed since the
  baseline and never opened; the walk's own limits; the files withheld as
  credentials -- the goal and the state file, withheld for another reason,
  are not counted, finding B of the plan -- and the files refused, counted;
  never a file's text); the notices and the ledger's lines; where the
  checks were recorded; and the checks in one line, last -- the one place
  it is said (decided 2026-10-25). The window (`samt`, `samt watch`)
  shows the newest stored result in its Agents pane, read through
  `cli.agents_lines` as `staleness` is, and runs the agents from the
  pane's row through the same body (`cli.agents_body`, `cli.run_agents`)
  after the same four items and question, a person's yes and nothing
  else (step 8 of the plan; until then it "gains no
  key that runs them"); `watch.py` still imports neither the store nor
  the agents. `samt history` has
  a section `agents' findings`, one line per stored run, and with `--json` a
  key `agents` beside the entries. None is on `Report`, in `--json`, in
  `history.Entry` or in an MCP result: there is no field for one, pinned.
- **A different model may judge; the judge that cleared is the default.**
  `--judge-model ID`, and `--judge-provider ROW` when the judge is on
  another row (decided 2026-10-16): built as any destination is, the row's
  key by the keystore rule, the typed price when one covers it, else said
  unpriced (a typed run goes). The standing is keyed by the pair
  (specialists, judge) and recorded by `samt measure --layer agents` (step
  4, built 2026-10-17; docs/boundaries/measure.md, "the agents layer"):
  `agents.pair_standing` reads `measure.pair_standing_of` -- the shipped
  table `measure.AGENTS_MEASURED` and the pair's sealed entry in
  measured.json, the stricter deciding -- and is None for a pair nobody has
  measured. **A standing never refuses** (decided 2026-10-18, answer 12 of
  the plan changed; until then a same-model pair below the bar was refused
  without a `--judge-model`). With no judge typed, `cli.default_judge`
  takes the first judge whose pair with these specialists cleared
  (`measure.cleared_judges`) and whose row has a key here, and the
  `Model:` item names it and says it was chosen because it cleared, its
  price on the `Cost:` item; the one question covers both destinations
  when the judge is on another row. With none cleared, or the cleared
  judge's key missing, the same model judges; the `Model:` item says before
  the question that its findings are shown to the person only and never
  delivered to a coding agent (`cli.JUDGE_OWN_AHEAD`), and the result says
  it again with the pair's standing (below the bar, not measured, or
  cleared once), naming the key that would enable the cleared judge when a
  key is what is missing (`cli.JUDGE_OWN`; both places, decided 2026-10-24,
  where the plan had the result alone). A typed judge is never said to be
  chosen.
- **Delivery to the coding agent: once, as "check this", only from a cleared
  pair** (step 4b of the plan, built 2026-10-18). The stop hook
  every agent already has (`hooks.stop_hook_check`) reads the newest stored
  run and hands its findings over in the same block answer the sync reason
  uses, after that reason when there is one: only when the run is complete,
  only when the stored (specialists, judge) pair stands `CLEARED` on the
  measure read at the stop, only findings whose goal version is the goal now,
  and each finding `findings.ROUNDS` (1) times in all, the count written to
  the store before the answer goes out. The decision is `findings.deliverable`
  and the words `findings.delivery_reason` -- attributed (which agent raised
  it, that the judge kept it), "check each and decide", never an order,
  nothing Samt reports depending on it, every quoted line and every model
  sentence through `findings.sanitized` -- and the hook calls no model and
  spends nothing. After a cleared run the result says so below the findings
  it is about (`cli.DELIVERY_AHEAD`; above them until 2026-10-24); below the
  bar it says they are shown to the person only (`cli.JUDGE_OWN`) -- and never delivered to a
  coding agent unless the user approved an instruction built on it at a
  terminal (`samt next`, 2026-10-19, question 3 of the plan: a
  finding from a pair below the bar or not measured may become an
  instruction, with a plain warning above it and inside its attribution
  line; see "The next boundary"). The rule in full is the hooks boundary's
  eleventh.
- **The measure runs the same body the command runs.** `cli.run_agents` is
  the three specialists, the gate, the judge and code's drops, shared by
  `samt agents` and by `cli.measure_agents` -- one agents golden staged from
  its before tree (`cli.agents_copy`: the baseline taken as the command
  takes it, then the golden in its place), the checks run and recorded on
  the copy, then `run_agents`; the bar test replays the recorded transcripts
  through the same function. What is measured is what a person would be
  shown: the findings the judge kept and code's drops left, matched on the
  triple against `measure.AGENTS_PLANTED`. The per-role counts before the
  judge, the judge's four counts and code's drops are diagnostics in the
  summary, never a gate.

`agents.py` reaches the provider only through `proposer.complete`, imports
no verifier, report or history (the judge's view of the checks is text
`cli.py` wrote), spawns nothing, reads the disk only through `reads.py` and
one text read of `.git/logs/HEAD`, and writes nothing; it imports `measure`
for the pair's standing alone, as `deep.py` does for the investigator's;
`findings.py` imports nothing that calls a model; `cli.py` alone imports
either. The investigation boundary's `deep.py` is now imported by `cli.py`
and `agents.py`, which shares its budget, its tools' runner and its gate's
words and judges nothing, as `deep.py` does not. Recorded 2026-10-26, two
runs per pair under `tests/fixtures/agents/`, after the judge's view came
to read each verdict line in code's words (`measure.AGENTS_MEASURED`,
the plan; the recordings of 2026-10-17 and 2026-10-18
were discarded when the gate, the drops, the prompts or the judge's view
changed on what they showed, because a transcript measures the prompt it
was recorded on and a replay through a changed gate numbers the judge's
rulings for a list it never saw): `openai/gpt-6-luna` judging its own findings through
OpenRouter cleared once and fell below once, so it is BELOW;
`openai/gpt-4.1` judging the same specialists cleared on both runs, so it
is the judge `samt agents` computes for that model by default, and the pair
whose findings the stop hook delivers (since 2026-10-18).
A replay of a recorded run names the transcript's model on
every call, the checks' included (`full_run`'s `model`), and never reads
the shell's: found the same day, when the bar test refused `no model` on a
machine with another provider's key exported.
