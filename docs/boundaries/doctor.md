# The doctor boundary (`samt doctor`, `doctor.py`)

The question before the first run: can Samt work here at all? A bad key, a
model OpenRouter will not route with tools, an empty balance — each was a
failed `samt .`, exit 2, after a snapshot and a prompt were built and paid
for. `samt doctor [ROOT] [--offline] [--json]` answers once, one line per
check (`.env`, key, model, provider, goal, state, outline), each `ok`, `warn`,
`FAIL` or `skip`. It diagnoses Samt's ability to run, never the project's
progress, and four rules keep that structural:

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
  carries exactly the `strict`, forced `tool_choice` and
  `provider.require_parameters` a real run carries. Its tool is not
  `propose_claims`; the answer is checked for shape and dropped. Its result is
  worded honestly: a call that fits says the wire *accepted* a forced strict
  call — a one-field schema cannot prove enforcement, and arguments outside
  it are the one case that says strict is *not* enforced. `doctor.py` reaches
  the provider only through `proposer.probe`, so `proposer.py` stays the one
  SDK module.
- **The price is on screen before the call.** The call is doctor's purpose,
  so a present key at a terminal means it happens; `--offline` skips it, no
  key skips it, no terminal skips it unless the project is Automatic under
  its limit (protection 8, a `skip` line with the reason), and nothing in
  the project can make it happen without a key. `--help`, the
  README and the line printed and flushed before the call (stdout; stderr
  under `--json`, so stdout stays one document) all state it, and the line
  after says what the provider counted. The key is never printed: names come
  from `env.apply` and `env.names`, presence from `proposer.has_key`, values
  from nowhere.
- **Nothing written in the project, nothing recorded in history.** No file,
  no `.samt/`, no history entry: doctor goes through neither `full_run` nor
  `record`. Its one model call does land in the ledger outside the project,
  like every model call (the consent boundary, protection 6). Its exit code
  speaks about Samt's environment, never the project — `0` all clear, `1` a
  check FAILed, `2` it could not run — which is why doctor may exit 1 where
  `samt history` never does, and why a missing goal file is `1` here and `2`
  in `samt .`.
