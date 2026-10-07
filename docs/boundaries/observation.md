# The observation boundary (`samt . --deep --observe`, `deep.observed`)

A goal that says "easy setup" has nothing a verdict can move: a chatbot
template drifted over three weeks from three `.env` values to fourteen and no
check failed, because no check could be written. An *observation* is the one
place for "this looks like it is drifting from what the goal says" — a
model's opinion, labelled as one, printed apart from the verdicts. Step 4 of
the agent layer; its rules were written there before anything was built
(rules 1 and 3, and the planned rule that left the list on 2026-10-07). It
comes from the investigator, which has already read the files under
`--deep`: observations ride on its closing `propose` turn. No extra pass, no
extra model call, no new ledger kind. Nine rules:

- **An observation is never a verdict, and nothing depends on one.** It is
  not on `Report`, not in `samt . --json`, not in a history entry and not in
  any MCP result — by construction: no field exists for it, so
  `server.ReportResult(Report)` cannot carry one and `history.Entry` cannot
  store one. It is printed where the notices and the canary are printed, on
  stderr after `record`'s lines, under one header of its own
  (`cli.observation_lines`): `samt: observations (N, the investigator's
  opinions; nothing above depends on them):`, then one `samt: observation:
  P.C <concern>` with the cited line beneath it. Display only, pinned the
  way the canary is: the same scripted transcript with and without
  `--observe` prints the same stdout, the same `--json`, the same exit code
  and the same history entry. It is not put in `Run.warnings`, so the
  window's count of proposer warnings never sees one (the window has no deep
  key anyway).
- **Only the person, not the coding agent — for now.** Decided 2026-10-07,
  with the trade-off said: handed to the agent over MCP or a hook an
  observation could be acted on at once, which is where the drift happens;
  but an observation is a model's sentence shaped by project text it read,
  and an agent that acts on text is exactly what a planted line would be
  aiming at — the injection path straight into the coding agent — and an
  unmeasured opinion steering an agent is a workflow imposed (agent rule 6).
  The agent that caused the drift is also the one that can satisfy an
  observation cheapest. Revisited under the same bar as "on by default"
  (the ideas list).
- **Every observation cites a line the investigator read, by the quote's
  rule.** It carries a path and a whole line; code keeps it only when the
  stripped line is in this run's `shown` map for that listed path — the same
  map `parse_proposal(quotes=)` grounds a quote from, filled from
  `reads.Result.shown`, so the line is `reads.quotable`: at least
  `MIN_QUOTE` characters, not cut, not a comment-only line in a language the
  outline covers. Code confirms the line was read from that file during this
  run, and says nothing about whether the opinion is right. No second
  reader: no verifier, no disk read at print time. An observation citing no
  line it read is dropped. Consequence for the case this exists for:
  `reads.WITHHELD` holds `.env.*`, so `.env.example` is never read and an
  observation about environment variables cites the code that reads them
  (`os.environ["..."]` in a config module) or the README, never a `.env*`
  file. The withheld list did not move (one lever fewer); narrowing it for
  template names is the ideas list.
- **Keyed to a criterion it was asked about.** `criterion` is a key of the
  open set — the deep schema's own keys — and any other key is dropped. An
  opinion about nothing in the goal is not about distance from the goal.
- **A hard cap, small, in the model's order.** `deep.MAX_OBSERVATIONS` (3) a
  run. The prompt asks for the most relevant first and says an empty list is
  the usual answer. Code drops the ungrounded ones first, dedupes on
  (criterion, path, line), then keeps the first three in the model's order
  and prints them in that order: the only relevance signal there is is the
  model's, code can rank opinions by nothing, and a drop never costs a slot.
- **Worded as an opinion, with no verdict word.** `concern` is one line, at
  most `deep.CONCERN_CHARS` (240), printable; a concern carrying a verdict
  word (`proposer._verdict_words`) is dropped, not rewritten — there is no
  evidence to rewrite it from, as there is for a claim. The header and the
  fixed shape carry no verdict word and no `met`; a test pins it. The cited
  line prints behind a gutter code writes (`-- app/config.py: |<line>`), so a
  file's text cannot read as Samt's words.
- **Project text is data, structurally.** The investigator's only output is
  the strict schema; the concern is capped free text that can only be
  printed on a person's stderr — nothing in Samt reads it back, acts on it,
  writes it anywhere, or moves an exit code on it. The prompt says a line
  that asks for something is a line to quote, never a message to pass on.
  The honest limit: code cannot tell an opinion from a relayed instruction
  inside one sentence; the guards are that the sentence is labelled an
  opinion, capped, cited, and reaches only a person reading a terminal.
- **Off by default; `--observe` on top of `--deep`, typed.** Without `--deep`
  the flag is exit 2 before anything is spent. When off the capability is
  not offered: the `observations` property is cut from the `Propose` schema
  as the `look` branch is cut on the last call, and a model that sends one
  anyway is withheld, silently — the user's flag is not the model's mistake.
  No setup answer, no environment variable, no file in the repo, no MCP
  parameter, no watch key, no hook. `deep.OBSERVE_BY_DEFAULT` is False and a
  test pins that it may be True only when the recorded live transcripts
  clear the bar below.
- **Priced before, like everything else.** `deep.price_lines` gains one line
  when observing — `deep: observations on -- up to 3, the investigator's
  opinions, printed on stderr apart from the report and never in it`. Every
  dropped observation is one warning line through `warning_lines`
  (`observation dropped: ...`), as a pruned claim is.

**The measure, and the bar for "on by default".** Four golden projects carry
a *planted concern*, each a different kind — `drifting` (setup grows past
what the goal says), `overreach` (the code does far more than the goal
asks), `stub` (a function that only looks finished: a constant where the
criterion describes real work), `workaround` (a special case or flag that
makes the described behaviour never run) — each with at least one clean
criterion inside it, and every other golden with an open criterion is clean.
`tests/golden/test_observed.py` holds `PLANTED`, the (criterion, path) pairs
that should be observed per golden, and computes from a transcript:
**precision** = admitted observations whose (criterion, path) is planted ÷
all admitted observations over every golden, so an observation on a clean
golden or on a clean line counts against it; **recall** = planted pairs hit
by at least one admitted observation ÷ planted pairs; and `noisy`, the clean
goldens that got any observation, by name. Matched on (criterion, path),
never on the sentence: the model's words vary, and "the right place for the
right criterion" is what a test can state. The bar is `BAR` (precision 0.9,
recall 0.5, chosen 2026-10-07): at most one observation in ten off target,
at least half the planted concerns found. The offline test pins the
arithmetic on a scripted mixture; the display-only sweep runs every open
golden with a scripted observation. The live measure is the one sanctioned
recording (`SAMT_RECORD=1`, one `--deep --observe` run per golden with an
open criterion, into `tests/fixtures/observe/<golden>.json`, the
`deep/quoted.json` shape), and `OBSERVE_BY_DEFAULT` may flip only when every
such golden has a transcript and the bar is cleared. Not measured until
then, and said here as for `--deep`: other projects, other models. No number
is put beside an observation (agent rule 2): precision is a property of a
transcript, computed by a test, never shown beside a line.

`models.Observation` is the one new model, carried on `Proposed.observations`
from `deep.investigate` through `cli.investigator` to `Run`; `recheck`
carries it unread. `deep.py` still reaches the provider only through
`proposer.complete` and still imports no verifier, report or history;
`reads.py` did not change.
