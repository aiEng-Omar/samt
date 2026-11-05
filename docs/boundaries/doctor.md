# The doctor boundary (`samt doctor`, `doctor.py`)

The question before the first run: can Samt work here at all? A bad key, a
model the provider will not serve with tools, an empty balance — each was a
failed `samt .`, exit 2, after a snapshot and a prompt were built and paid
for. `samt doctor [ROOT] [--offline] [--json]` answers once, one line per
check (`.env`, endpoint, key, model, listed, provider, measured, goal, state,
agent, outline), each `ok`, `warn`, `FAIL` or `skip`. The `endpoint` line is the providers table's
answer (`providers.select`): which row won and from what — `SAMT_PROVIDER`,
the row chosen at setup, the key stored for a provider (by the provider's
name, and where the key is kept, since the plan item
16), the one key exported, or the default naming the keys it saw — and its base
URL, the lever a `.env` holds, on screen before any call; a provider name
Samt does not know, or a local server with no `SAMT_BASE_URL`, is a `FAIL`
there and the probe is skipped as `endpoint failed`. The key line follows
the selected row's variable (a local server reads none); the model line
says the model and where it came from (`proposer.resolution`: `SAMT_MODEL`
from the shell or `.env`, chosen at `samt setup`, the measured default and
whether the provider's list confirmed it) and `FAIL`s with the refusal
every paid door prints when nothing names one (`proposer.no_model`). The
`listed` line (2026-10-10, the plan) reads the
provider's free list before the probe, through `proposer.listing_once`,
only where a probe would follow and once for the process: `ok` with the
list's size (and, on OpenRouter alone, that the list serves the model with
`tool_choice`; on the Gemini row the native `models` list, every page,
the models that take `generateContent` by bare name); `FAIL` when the
provider does not list the model, naming
the closest ids (`providers.closest`, never sent to), or lists it with no
`tool_choice`; `skip not checked: <why>` under `--offline`, with no key, or
when the list did not answer -- a list that cannot be read is no evidence
against the model, and the probe decides. A `FAIL` there skips the probe
as `listed failed`, and no model as `no model`: no paid call goes to a
model the provider says it does not have. The list is not a model call --
no prompt, no project text, no price, no ledger line -- and the gate is
asked on the model as the rank names it before any list is read, so a
process the gate refuses touches nothing. It diagnoses Samt's ability to
run, never the project's progress, and four rules keep that structural:

- **No verdict, no claim.** `doctor.py` imports neither `verifier.py`,
  `report.py` nor `history.py` (it takes its counting caps from
  `snapshot.COUNT_LIMITS`, not from `sync.py`, which imports the report) and
  quotes neither a criterion nor a Done line — the only text a verdict word
  could ride in on. A test runs it over every golden project and this repo
  and finds no verdict word in its output. `skip` is the report's `[not run]`
  idea: a check that did not run, neither a pass nor a nag; only `FAIL` moves
  the exit code.
- **The probe carries no project content and is the real run's wire shape.**
  `proposer.probe_request` takes no root — a fixed system line, a fixed user
  line, one tiny strict tool, `PROBE_MAX_TOKENS` of room so a reasoning model
  is not failed for thinking — and goes through `chat_completion_body`, so it
  carries exactly the `strict`, forced `tool_choice` and, on OpenRouter's
  row alone, the `provider.require_parameters` a real run carries. Its tool
  is not `propose_claims`; the answer is checked for shape and dropped. Its
  result is worded honestly, in two standings: `answered in the shape samt
  needs` says what the wire showed — a tool call came back, not prose — in
  the words setup's probe uses for the same reply (until 2026-11-04,
  `forced tool call honoured`), and what the provider does with `strict`
  is the table's for that row, said in the same words
  (`providers.strict_words`: holds each reply to that shape, does not
  (documented), passes the shape on to the model's own provider, not
  known), because a one-field schema cannot prove enforcement; arguments outside
  it are the one case that shows it absent, a `FAIL` from the probe. The
  line ends `unrecorded` until a probe on that provider has been recorded
  into Samt's tests (`providers.RECORDED`, pinned equal to
  `tests/fixtures/probe/`, written only by the user typing `SAMT_RECORD=1`;
  on the Gemini row the same typed recording also writes the response as
  Google sent it to `tests/fixtures/gemini/probe.json`, which the
  translator's tests read). `doctor.py` reaches the provider only through
  `proposer.probe`, so the wire stays `proposer.py`'s and, for the one row
  whose `wire` is `gemini`, `gemini.py`'s, handed back by `make_client`;
  the probe on that row is the same fixed request, translated, and its
  word for `strict` is the table's, `unknown`, since the wire has no such
  field (the plan).
- **The price is on screen before the call.** The call is doctor's purpose,
  so a present key at a terminal means it happens; `--offline` skips it, no
  key skips it, no terminal skips it unless the project is Automatic under
  its limit (protection 8, a `skip` line with the reason), and nothing in
  the project can make it happen without a key. `--help`, the
  README and the line printed and flushed before the call all state it,
  and the line after says what the provider counted. That line is on
  stderr in text mode and under `--json` alike (`doctor.calling_line`,
  naming the model, the provider and its base URL), and in text mode it
  is the only line before the call: the checks are printed once every one
  is in, the summary line first, since it is the verdict on whether samt
  can run here (step 8 of the plan, decided 2026-10-25; until
  then the checks streamed as they ran, the notice a continuation under
  `listed` and the summary last). The key is never printed: names come
  from `env.apply` and `env.names`, presence from `proposer.has_key`, values
  from nowhere.
- **Nothing written in the project, nothing recorded in history.** No file,
  no `.samt/`, no history entry: doctor goes through neither `full_run` nor
  `record`. A probe whose reply came back unfit -- prose, cut off, arguments
outside the schema -- keeps the response's count and cost on its FAIL
(`proposer.ProbeFailed`), so its ledger line is the provider's figure and
not an unpriced call that ends an Automatic day. Its one model call does land in the ledger outside the project,
  like every model call (the consent boundary, protection 6). Its exit code
  speaks about Samt's environment, never the project — `0` all clear, `1` a
  check FAILed, `2` it could not run — which is why doctor may exit 1 where
  `samt history` never does, and why a missing goal file is `1` here and `2`
  in `samt check`.

Two lines added 2026-10-08 say when Samt's core check cannot fire here, in
doctor's words. The `state` line `warn`s when the file has no Done item:
nothing in it can be checked against the disk until one is written, and the
note for the coding agent is what gets one written — so the hint names the
rules file that holds the note where one does, and sends the user to `samt
init --write` only where none does (a trial on 2026-10-08 read the two lines
contradicting each other). The `agent` line says
whether that note (`notes.py`, "The init boundary") is in CLAUDE.md,
AGENTS.md or GEMINI.md: `ok` where a file holds it, `warn` naming each file
without it or holding an older or hand-edited block (the hint names `samt
init --write` at a terminal where a run would add or update it; an AGENTS.md
without the note beside a CLAUDE.md that holds it is the first-match trap,
`notes.shadowed`, and the hint says that agents reading AGENTS.md first,
OpenCode among them, never see the note in CLAUDE.md), `skip` when
none of the three files is here — nothing to check, which is neither a pass
nor a nag, and the summary's "provider not tested" counts the provider's
skip alone. Both lines keep the first rule: the file's terms, never the
report's. A third line, 2026-10-09: `measured`, after the provider's -- the
standing of the destination a call would go to on the sample projects, in
the measure's words (`measure.said`, "The measure boundary"): `ok` where
Samt ships one or `samt measure` recorded one here, with the hint that
observations are off by default for it when they are (`did not clear the
bar on the sample projects (your 2 runs)`, the user's words since step 8 of
the plan); `warn` where nothing measured it, the hint naming
`samt measure`; `skip`, `not checked: no model`, where no model resolves --
the `model` line already says the folder is not set up, and until
2026-10-25 this line named `(no model: set SAMT_MODEL)` as if it were a
model. Doctor imports `measure`,
which reaches no model, and still does not know the investigation's flags:
a test pins that neither `--deep` nor `--observe` is in its source (the
`--deep` half since 2026-10-10, when the pin was found to hold `--observe`
alone). Since 2026-10-10 the `measured` line also `warn`s where a layer's
every reply failed on the sample projects and counts failed replies
otherwise, in the measure's words (`measure.failed_words`), so the flag
that will not work is named by `measure`, not here; and the `model` line
carries the resolution's note -- the measured default outranking the model
chosen at setup -- as its hint, status `ok`. The `key` line (2026-10-11)
says the key's source in `proposer.credential`'s order -- the shell, the
project's `.env` as a path, the key `samt setup` stored and where -- which
won when two hold one, a store that did not answer as a `FAIL` with what to
do, and the key bound to the destination: the same key said, another a hint
(a `warn` in Automatic), an Automatic entry bound to none a `warn`. Never a
value. The report's own line for the same fact (`report.NO_DONE`) names
the verdict that cannot fire; doctor's does not, and the no-verdict-word test
runs over the fresh golden, whose Done is empty, to hold it there. Doctor
reads the rules files and quotes nothing from them.

Two more lines, 2026-10-12 (the plan), both in the
project's own terms. A `probes` line in the project group, after `agent`:
probes and sealed tests are Python only (`languages.PROBED`), and a paired
line -- a command and a symbol on one criterion -- whose subject is in
another language reads `not probed` on every run; `ok` when no paired line
here names another language, `warn` naming each such line by criterion
number and file kind (`2 paired lines in this goal name .kt and .rb files
and will read "not probed" (1.1, 1.4)`), never by the line's text, with
the hint that the command on each is still run and judged. A goal that
cannot be read is the `goal` line's to say; the `probes` line then states
the rule alone. And the outline group's `other` line, which counts the
kinds Samt does not outline, ends with the consequence for a source kind
among them (`; .scala: no symbol can be checked there, only that a file
exists and a quoted command`), while the snapshot's own notes for such a
kind are not lines of their own here: the kind is already counted.

One more line in the project group, 2026-10-13 (piece 7 of
the plan), after `probes`: `timeout`, the limit each
test command gets here and where it comes from, in the words every door
uses (`models.timeout_words`) -- `600s per test command, set at samt setup`,
or `120s per test command, the default` with the hint that `samt setup
--timeout SECONDS` remembers another for this project and `--timeout` sets
one for a run. `ok` either way: a number and its source, never a verdict,
for the user of a slow suite to read before the first run rather than from
the timed-out header on every run after. The default is read from
`models.COMMAND_TIMEOUT`, moved there from the verifier for this line, so
the import rule above holds: doctor still imports neither the verifier nor
`setup.py`, whose hooks import reaches the report.
