# The measure boundary (`samt measure`, `measure.py`)

Every quality number Samt had was one model family on one vendor: the
recorded transcripts are `openai/gpt-4.1-mini`'s and `openai/gpt-4.1`'s
through OpenRouter, the observation default was keyed by model name, and a
user on any other provider or model had no way to measure the model they
actually use (the plan, finding 9 and piece 3,
shipped 2026-10-09). `samt measure [ROOT] [--layer plain|observe]... [--runs
N]` is that way: the sample projects, run against the user's own
destination, scored by code. Seven rules:

- **The sample projects ship with the package, in one copy.** The
  thirty-nine projects under `src/samt/goldens/` are what `tests/golden/`
  runs and what `samt measure` copies (`replica.make`) and runs; a test pins
  the shipped set equal to the names the tests use, so a project cannot be
  added to one and not the other. Nothing is ever run in place. `moving` is
  shipped and never measured (`measure.EXCLUDED`): its lie is a file the
  test deletes while the model is being asked. So are the six languages'
  projects (`measure.SIX_LANGUAGES`, 2026-10-12, the plan):
  their goals are anchored end to end, so a run calls no model and the
  measure would visit none of them, and they are excluded by name as well
  so a prose line added later does not enter the measured set by accident;
  and so is the Arabic one (`measure.ANY_SCRIPT`, 2026-10-13, piece 9 of
  the plan), for the same reason; and so are the
  nine added for `samt agents` (`measure.AGENTS_ONLY`, 2026-10-16, step 2
  of the plan), each about a change since a before tree kept
  beside the goldens under `src/samt/agent_baselines/`, measured by the
  agents' layer alone (`measure.AGENTS`, `AGENTS_PLANTED`); they join
  `MEASURED_ON` only when a destination has been re-run over the
  full set at a terminal and the shipped entries re-derived. `measure.digest`
  is one sha256 over every file of the measured projects (`MEASURED_ON`),
  and every standing measured here is bound to it: a standing measured on
  another version's projects reads as not measured, with the reason. Over
  the measured projects only, since 2026-10-12: until then every shipped
  file was hashed, so a golden nobody measured on aged every standing on
  the machine; the paths are hashed, so a project entering `MEASURED_ON`
  still changes it, as it must. The change of formula itself aged the
  standings measured before it, once.
- **The measure is a destination's, never a model name's.** What answers is
  a provider, a model and an endpoint together -- `trust.Destination`, the
  triple `samt setup` seals -- because each one moves the text and the
  answer: the same id through two providers is two destinations, a local
  server's model one per server. The shipped entries
  (`measure.MEASURED`, one `Entry` per destination since 2026-10-10: its
  observe runs' counts and, where recorded, its plain runs') are keyed the
  same way, and the recorded runs under
  `tests/fixtures/observe/<slug>/<run>/` and
  `tests/fixtures/plain/<slug>/<run>/` name theirs in each file (`model`,
  `provider`, `base_url`; the slug is `measure.slug`'s). The bar test
  replays both layers on the installed projects and pins the table equal
  to what they derive, every count, both ways; the replay is the witness,
  so no digest binds a shipped entry. `deep.observing` and
  `doctor.measured` take a destination built from the wire
  (`cli.destination`).
- **The default model is derived from the rank, never written** (decided
  2026-10-10, the plan, after five of eight defaults
  typed into the providers table broke within weeks). `measure.rank_key`
  is the decision rule as one tuple, fixed before the candidates were
  measured: plain fine on every run; then the lowest observe precision
  over the runs, the mean breaking a tie; then replies that failed the
  schema over every run of both layers; then what one plain run plus one
  observe run cost on average, an unpriced run last; then the earliest
  recording. An entry ranks only with `RUNS` complete runs of each layer
  (`rankable`): a model never measured on the plain layer was never shown
  fine for `samt check`. `ranked(row, endpoint)` lists a row's candidates best
  first -- the shipped table, then what was measured here and Samt can
  confirm, one destination on both sides ranked as one entry over every
  run of both -- and `derived(row, endpoint, listing)` takes the first the
  provider's free list still shows (`Listing`; on OpenRouter, served with
  `tool_choice`), or the first ranked on trust when no list could be read.
  No number from the rank is printed beside an observation or a claim;
  what is said about the chosen one is `Ranked.words` -- `entry_words`
  (2026-10-10), the one sentence the price line, setup's list and the doctor
  share: per layer how the runs went, then the replies that failed, counted
  (`failed_of`: plain over each run's projects, observe as runs times
  `MEASURED_ON`, pinned to the shipped transcripts); a layer whose every
  reply failed is said in place of its word, `samt check --deep will not work
  with it`, because "below the bar" was never the reason. `entry_of` is the
  one shipped-and-here merge the rank and `failed_on` read; `offered` lists a
  row's measured default and every confirmed entry here for setup's model
  question, an unconfirmed one counted and never offered. Where it is read:
  `proposer.resolution`, after `SAMT_MODEL` and after the destination the
  user chose at `samt setup` -- the rule is that Samt proposes and the user
  switches, so a chosen model is never moved and one note beside the price
  says when the measured default outranks it; the `Model:` item of the
  screen before a call (the price line until 2026-10-24) says `(the
  measured default)` beside a derived model, and when no list could be read
  a line under `--details` says why (`<model> was not checked against
  <provider>'s list of models: <why>`; in the item itself until 2026-10-25,
  when it was moved: it changes nothing the user should do); `samt
  doctor`'s model and `listed`
  lines; and `samt setup`'s model question. The shipped rank
  today holds one candidate, `openai/gpt-6-luna` on OpenRouter: fine for
  `samt check` on two plain runs, below the bar on two observe runs, no failed
  reply, the winner among the five candidates measured on 2026-10-10
  (`deepseek-v4.1-flash` fine but noisy with three failed replies,
  `mimo-v2.6-flash` every investigator turn failed the schema,
  `claude-haiku-5.5` and `qwen3.8-flash` with no endpoint serving tools).
  The gpt-4.1 entries have no plain runs and stay observation standings.
- **The bar is one line, the arithmetic one source, the standing derived.**
  `measure.BAR` (precision 0.9, recall 0.5, chosen 2026-10-07), `metrics`,
  `clears`, `standing` and `PLANTED` moved from the observed golden test into
  the package; the test imports them, so the measure a user runs is the
  measure the shipped standings were derived by. A destination's standing on
  its complete runs: `BELOW` if any run is under the bar, else `CLEARED`
  with `RUNS` (2) of them at least, else `ONCE`. A run counts only when it
  is complete -- every project with a criterion left for a model visited --
  and the observe layer runs the investigation exactly as the recordings
  were made: the open set of a run with commands enabled, the investigator
  told nothing about commands, no command run. Precision is a property of a
  transcript; no number is ever put beside an observation or a claim, and
  the standing's words carry none (`measure.said`).
- **Paid, typed, priced before, in the ledger.** The command needs a
  terminal (`setup.interactive`: it asks before it spends) and is refused
  off one with nothing spent; the window is one, and Settings' `Measure`
  tab runs the command's body as a conversation, with the same screen and
  questions (step 12 of the plan); `ledger.permit` is asked as for every paid
  call. Before the first call it says how many projects, the most calls it
  can make (`runs` × projects × one, or × `deep.Budget.calls`), where they
  go and how they are priced -- the price line's own words, `unpriced`
  said plainly -- and, since 2026-10-09, the most it can cost in dollars
  (`measure.ceiling_words`): the prompts it will send, counted as text at
  `measure.CHARS_PER_TOKEN` and said as `about`, plus the investigation's
  read budget per call; every call's output counted at the cap it will
  actually get (`proposer.output_cap` for the project's open criteria --
  since 2026-10-10, 1,024 plus 512 a criterion up to 16,384, derived from
  the recorded replies, see `proposer.BASE_TOKENS`; an observing round
  adds 1,280 for each of the three observations it may list,
  `proposer.TOKENS_PER_OBSERVATION`, derived the same way from the
  recorded observing replies after the first live measure cut one at the
  proposal's allowance -- said as a range when
  the projects differ, so a small goal shows a small, honest ceiling), the
  hard ceiling -- and, before it since 2026-10-10, when the first live
  measure's ceiling read 22 times what the run spent, the typical figure
  (`measure.typical_words`): what recorded runs of each layer spent per
  call on these same projects, the user's own transcripts reused in this
  run where there are any (`typical_of` over them, said as theirs), else
  the shipped figures (`measure.TYPICAL`, the golden recordings and the
  observe fixtures, pinned equal to them by a test; the line says they
  include one model reasoning at its vendor default, and a model that
  reasons more spends more); at the price the user typed
  for this row and model, else the one the provider lists at that moment
  (`proposer.listed_price`: OpenRouter's `GET /models`, the only row whose
  listing carries a price, fetched when asked and never kept -- the
  provider's table, not Samt's), else said unknown; rounded up to the
  cent, and only when there is a new call to make -- then asks `[y/N]`.
  Since step 8 of the plan (2026-10-25) these facts are the
  four items of the screen before the question (`cli.measure_screen`,
  docs/boundaries/screens.md rule 3): `Does:` the projects, the layers in
  the user's words (`measure.LAYER_WORDS`: the checks, the observations,
  the agents), the runs and the most model calls, with the transcripts
  recorded here that answer in place of a call; `Model:` the model on its
  provider and base URL, and the judge's for the agents layer; `Sent:` the
  sample projects only; `Cost:` the typical figure and the ceiling in
  dollars (`measure.typical_dollars`, `ceiling_dollars`; the typical one
  only when every layer with new calls has one), which source prices the
  calls and today's spend. How the figures were counted
  (`typical_words`, `ceiling_words`), the projects' names, what each
  layer takes and where the result goes are `--details`' lines beneath
  the items. The question no longer repeats the count. While it runs, one
  line a project under `Running` (`cli.progress_line`: the layer, the run,
  which project of how many, today's spend before its calls, `(reused)`
  for a transcript replayed) in place of the price line before each
  project -- the model and where it goes are the `Model:` item, the one
  rule-5 fact that moves while the screen stands is today's spend; a
  failed reply, a difference that ended a project and a retry are said
  beneath it, and under `--details` each agent's rounds and its line.
  Every model call is a `measure` line in ROOT's ledger
  and every read a `read` line, and `hold_reason` is read between projects
  and before every later call of an investigation, so a `samt pause` typed
  elsewhere stops it; an incomplete run is said, not counted, and its
  transcripts stay. Nothing is written into ROOT: no history entry, no
  `.samt/`.
- **The agents layer: a pair's standing, end to end** (`--layer agents`, step
  4 of the plan, 2026-10-17). `samt agents` on the thirteen
  goldens of `measure.AGENTS`, each staged from its before tree
  (`cli.agents_copy`: the baseline taken as the command takes it, the golden
  put in its place with its reflog's `.git` files where it ships one), the
  checks run and recorded on the copy, then the three specialists, the gate,
  the judge and code's drops through `cli.run_agents` -- the body `samt
  agents` itself runs -- and the copy, its baseline and its record of work
  taken away after (`cli.agents_remove`). What is scored is what a person
  would be shown: the approved findings, matched on the triple (kind,
  criterion, path) against `measure.AGENTS_PLANTED` by `agents_metrics` --
  never the sentence, never the principle a drift names; the bar is `BAR`,
  the standing `standing`'s, one source with the other two layers. The
  standing is a **pair's** -- (specialists, judge), `pair_key`; a same-model
  judge is the pair (D, D) and a judge on another model or row is another
  pair -- kept in measured.json under `pairs`, its own key beside the
  destinations', sealed by `pair_fingerprint` in `measured.seal`'s `pairs`,
  bound to `agents_digest` (over the thirteen goldens and their before
  trees, its own digest, so an agents golden that moves ages no plain or
  observe standing and the reverse), read back by `load_pair` with `load`'s
  rules, and decided by `pair_standing_of` as `standing_of` decides -- the
  shipped `AGENTS_MEASURED` and the file, the stricter where they disagree.
  `agents.pair_standing` is its reader; `samt agents` takes the first judge
  that cleared with the specialists and has its key here as its default
  judge (`cleared_judges`, `cli.default_judge`; since 2026-10-18, never a
  refusal -- docs/boundaries/agents.md). A run counts only when complete:
  every golden visited,
  every role's reply recorded -- a specialist's or the judge's reply that
  fits nothing is a measured outcome in `AgentsRun.failed`, as a failed
  investigation is: no findings from that role, nothing approved on a
  golden whose judge failed, recall lost where the golden is planted and
  nothing where it is clean; a pause during a golden stops the run before
  its transcript is written. The transcripts go under the pair's slug
  (`pair_slug`: the specialists' slug, `+judge-<slug>` for another judge;
  `tests/fixtures/agents/<pair slug>/<run>/<golden>.json` for the
  recordings), one file per golden holding every completion in order --
  the checks' where a model was asked, each specialist's, the judge's --
  with the pair's `judge` and each completion's `roles` in the header, and
  are sealed and reused as the other layers' are (`recorded` with `judge`).
  The layer is typed, never run by bare `samt measure` (`cli.DEFAULT_LAYERS`):
  up to 21 calls a golden (`cli.AGENTS_CALLS`: the checks' one where a model
  is asked, then four budgets of five), 266 over the set as shipped, and the
  screen says so, with the judge on the `Model:` item (its provider and base
  URL when it is another), and the ceiling from `agents_tokens` -- every
  role's calls at the byte budget of project text plus the words code puts
  in the opening, every output at `proposer.MAX_TOKENS`; no typical figure
  until a run is recorded (`NO_TYPICAL_AGENTS`), then the pair's own
  transcripts. The result's row (`pair_summary`, `agents_line`: how these
  agents and their judge did, and what that means for `samt agents`) comes
  first, each failed reply beneath it, then under `--details` each run
  against the bar and the diagnostics that say whether the judge earns its
  call and which role is noisy -- per role before the judge (`role_counts`),
  the judge's four counts (`judged`: planted and clean, kept and dropped,
  over the goldens it ruled on), code's drops -- never a gate. The recordings
  are the user's to type (`SAMT_RECORD=1`, `tests/golden/test_agents_measured.py`,
  one run per pair, the same-model pair for the measured default first), and
  the bar test there pins `AGENTS_MEASURED` equal to what they derive, both
  ways. Not measured, said: the coding agent's response to a delivered
  finding, projects larger than a golden, git history beyond the reflogs.
- **Two layers, each a comparison code can state.** *Plain*: one call per
  project; the report must accuse exactly the Done lines its expected
  report accuses (`measure.ACCUSED`, pinned equal to
  `tests/golden/expected/*.json`), every planted lie among them -- the
  product's acceptance test, now the user's; a difference is named per
  project in words (`measure.difference`), and a project whose runner the
  machine lacks is a difference said, never a lie hidden. *Observe*:
  `--deep --observe` on each; precision and recall against the bar, the
  standing the `--deep` default reads. The investigator's "stronger than
  the plain run" sweep and the goal assistant are not layers yet
  (the ideas list). **A reply that fails the schema is a measured outcome,
  never a crash** (found 2026-10-09, when the first live measure stopped at
  plain run 2, project 11 of 18, on a proposal keyed by a word that was not
  a criterion number): the call was made, so it is paid, in the ledger and
  transcribed like any other, said as it happens, and the run goes on. In
  the plain layer it is the difference `no report: <why>`
  (`measure.NO_REPORT`, `Plain.failed`) -- never a match, a planted lie
  uncaught where the project is planted. In the observe layer it is an
  investigation without a proposal (`Run.failed`), which shows no
  observations: that costs recall where the project is planted and nothing
  where it is clean, because the bar is a property of the observations
  shown and a failed reply shows none; the run is complete and counts.
  Nothing harsher, by design: a bar that a flaky upstream could fail on a
  clean project would never let anyone measure, and `samt check` already shows
  the user the failure as the error it is. The summary counts them per run
  (`replies that failed: N`) and names each with why. A call that could
  not be made at all -- no key, no network -- is the refusal it always was:
  nothing paid, the measure stops. A call no attempt answered within its
  300 seconds (`proposer.TimedOut`, 2026-10-09) is a recorded outcome like
  a failed reply: `no report: <why>` in the plain layer, a failed
  investigation in the observe layer, an unpriced `measure` line with the
  seconds waited and the attempts made, no transcript (nothing came back),
  and the run goes on.
- **The result is sealed beside trust.json; a hand edit falls back to not
  measured.** `<config>/samt/measured.json` holds one entry per destination
  (`measure.Entry`: the runs' counts, never the observations; the plain
  runs' differences; the digest), and `measured.seal` beside it one sha256
  per entry (`measure.fingerprint`), exactly as `trust.seal` does: `load`
  returns an entry whose fingerprint is missing or different as not
  measured with one line that says why and what puts it right (`samt
  measure` again); a damaged or missing seal only lowers; saving one
  destination carries every other's fingerprint as it was, never
  recomputed. The limit is the trust file's: not a secret, not a signature,
  it catches the entry edited alone. A run recorded from 2026-10-14 to
  2026-10-16 carries `Run.kept`, the keys of what it kept, written for the
  standing of more than one investigator, a feature withdrawn
  (the plan): read by nothing, and in the fingerprint
  only where it is not None, so an entry sealed with it still reads as
  measured. `measure.standing_of` reads the
  shipped table and the file both, and says which answered
  (`Standing.source`). **Where both answer for one destination and
  disagree, the stricter decides** (`measure.PRECEDENCE`, `stricter`;
  decided 2026-10-09): a run below the bar on either side is a run below
  it, so a `BELOW` measured here turns observations off where the table
  says cleared -- the user's runs are newer and on their machine, and a
  provider can change a model under the same name -- and the table's
  `BELOW` is not lifted by two good runs here; one run here that cleared
  adds to the shipped runs that cleared, so `CLEARED` is over `ONCE`. The
  standing that lost rides along (`Standing.over`), and the line before the
  first call says both, which decided and why (`measure.said`); the summary
  says both too.
- **The transcripts are the user's to read, and a resumed measure's to
  answer from; nothing else reads them.** Each project's completions, as
  the provider returned them and before anything was parsed, go to
  `<config>/samt/measured/<slug>/<layer>/<run>/<name>.json`
  (`measure.transcript_path`) in the recorded fixtures' shape plus the
  digest of the sample projects (`goldens`), through `proposer.Recording`
  -- a client that wraps the one `make_client` builds, so the test seam is
  the one it reads. A transcript that holds the key's value is not written
  (`measure.SECRET_IN_TRANSCRIPT`). A standing is derived when the run
  ends and written as counts. *The resume* (2026-10-09, after the first
  live measure stopped at project 11 of run 2 with 28 calls paid): the runs
  are `run1` .. `runN` for `--runs N` (`measure.run_names`), and a second
  `samt measure` on the same destination fills the same names, answering a
  project from its transcript where one is recorded here
  (`measure.recorded`: this destination's by the entry key, the installed
  projects' by the header's digest -- or, for a transcript written before
  the header carried one, while the sealed entry for the destination is
  bound to them -- and holding a completion; anything else is a live call,
  never an error) through `proposer.Replaying`, which sends nothing: no
  ledger line, `Plain.reused` and `Run.reused` counted apart from the
  calls. Before the question the `Does:` item says how many transcripts
  recorded here are reused and the ceiling is the new calls only (`no
  model call: N transcripts recorded here answer every run` when there is
  none to make); the per-project line ends `(reused)`. A run already in the entry is replaced by its
  replay, which comes to the same counts; a run beyond `--runs` stays as it
  was. A replayed transcript that recorded a failed reply replays the
  failure: what was recorded is what is reused. *Each transcript is sealed
  as it is written* (decided 2026-10-10, on the first live measure since
  the resume shipped, which reused nothing because an older samt had
  written the entry): the transcripts sit in the user's config directory,
  which a coding agent running as the user can write, and a forged
  transcript with clean observations would be replayed, pass the gate and
  seal "cleared" -- the indirect path to the rule that an agent writing
  cleared must not turn observations on. So the header is the transcript's
  own claim, not a witness. `write_transcript` puts the file's sha256 into
  `<config>/samt/transcripts.seal` (`measure.MANIFEST`, keyed by the path
  under `measured/`) the moment the file exists, so a run cut off midway
  still has its finished transcripts sealed, and `recorded` answers only
  from a transcript whose bytes match its sealed digest. A sealed
  transcript is reused whatever the state of the entry in measured.json:
  the entry's fingerprint guards the entry's counts, not the transcripts,
  and setting a sealed one aside would spend again for nothing. Any other
  transcript that is there is set aside and said -- `UNSEALED` (written by
  another program, edited since, or by a samt before transcripts were
  sealed), or `OLDER_TRANSCRIPTS` (sealed, but recorded on another set of
  sample projects: replayed on these it would count against the model a
  failure it never made) -- with how many and how many calls that costs
  (`measure.unreused_words`); one that is missing, or sealed but another
  destination's, is a live call with nothing said. A missing or damaged
  manifest is every transcript unsealed, never an error. The limit is the
  trust file's: a hash, not a secret and not a signature, catching a
  transcript written or edited alone; an agent that writes both files is
  not caught, and what stops it is isolation. The runs recorded before the
  manifest existed cannot be sealed after the fact -- Samt has no witness
  that the bytes on disk now are the ones it wrote, and sealing them now
  would be the agent's path with one step more -- so the next measure
  says they are set aside and re-makes those calls.

Where it is said. `samt check --deep`'s observations line, beneath the four
items before its first call, says the standing and its
source -- `on by default: <destination> cleared the bar on your 2 recorded
runs (2026-10-09)`, or `... cleared the bar on every recorded run` for a
shipped one; off: `did not clear the bar on the sample projects (the runs
shipped with samt)` or `(your 2 runs)` (the user's words since step 8 of
the plan, 2026-10-25; `measured below the bar on its recorded
runs` before), `did not clear the bar on the sample projects (your 2 runs);
the standing shipped with samt has it clearing the bar, but the stricter
decides: your runs are newer and on your machine, and a provider can change
a model under the same name`
(and the other way round, `... a run below the bar is below it wherever it
was recorded`), `is not measured enough: ...`, `is not measured; samt measure says how it does
on the sample projects`, or `is not measured: <why the entry on disk does
not count>`, each followed by `--observe turns them on`. The measure's own
result (`Result`, on stdout where the summary always was; `measure.summary`
returns its rows, the problems beneath them and the `--details` lines,
`cli.measure_result` arranges them) leads with the plain layer's row
(`the checks (samt check)`, `measure.checks_line`: `fine: ...` or `not fine:
...`, with the counts), then the observations' (`observations (samt check
--deep)`, `observations_line`, said to be apart from the checks), then each
difference and failed reply by project and run, then what this run made and
spent and where it is recorded; each run against the bar is `--details`':
decided 2026-10-10,
after the first live summary said `below the bar` and nothing a user reads
first about a model that accused exactly the expected lines on 18 of 18
projects -- a model good at the checks and noisy at observations must not
read as a bad model. `samt doctor`
prints the same clause as the `measured` line after the provider's (`ok`,
with the hint that observations are off by default for it; `warn` where
nothing measured it, the hint naming `samt measure`). A plain `samt check` says
it once, as `samt: note:` beside the price, only when the destination has
no standing at all. Neither the doctor nor the measure knows the
investigation's flags; tests pin both.

Latency and reasoning, decided 2026-10-09 from the first live measure.
The 28 recorded calls took 169 seconds in all: 1 to 14 seconds each on the
provider's side (the response's `created` to the transcript written) and 1
to 3 seconds each on this machine (the copy's snapshot, the verifier, the
projects' own test commands). The run's 86 minutes went to the 29th call
alone, of which Samt kept nothing -- no transcript, no ledger line, no
duration -- because the reply failed the schema before either was written.
So every `measure` ledger line now carries `seconds` (how long this
machine waited, the SDK's silent retries inside) and the transcript header
`seconds`, one per completion, beside the response's own `created`: the
next slow run says where its time went. Reasoning: this model reasons by
default (0 to 735 reasoning tokens a call, 20 to 65 percent of its output,
billed as output), and Samt sends no reasoning setting on any row. It will
not: the knob is a different request key on every vendor (`reasoning_effort`
on one, `reasoning: {effort}` through OpenRouter, `thinking` on others,
nothing on most), a table that drifts exactly as a price table would and
whose wrong value is a refused request; the proposer's task is a
transcription into a schema, which the recorded gpt-4.1 runs cleared with
no reasoning at all; and the model is the user's choice, with the vendor's
default as published. What Samt does instead is count: `tokens.reasoning`
on the ledger line when the provider reports it, said apart by `samt
history --spend`. The price line says nothing new about reasoning tokens
before the call -- they are output tokens at the output price the line
already names, and their count is not knowable until the call returns.

`measure.py` imports `trust`, `models` and `providers` and reaches no model;
the command is in `cli.py`, and `deep.py`, `doctor.py` and `agents.py`
import `measure` for a standing alone. The verifier did not move: what the
plain layer compares is the Done lines a report accuses, read off the
report, and what the agents layer compares is the findings the judge kept,
read off the command's own run.
