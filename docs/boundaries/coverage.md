# Coverage and the criteria count

Two rules of the Architecture section, kept here word for word since
2026-10-09 (CLAUDE.md had reached its cap): how the proposer's schema
enforces that every criterion is looked at and how the report states what
was looked at without ever judging it, and why the header counts criteria
rather than claims. Read before touching `proposer.tool_schema`,
`admit_claim`'s per-key cap, `Proposed.merged`, a coverage tag,
`report.criteria_line` or `criteria_counts`.

- **Coverage is enforced by the schema and stated by the report; it is never
  a verdict.** The proposer's tool schema is built per run
  (`proposer.tool_schema(inputs)`): one required entry per non-placeholder
  criterion, keyed `1.1`, each a non-empty list of claims without numbers —
  the key says which criterion, so a claim cannot be misattributed, and under
  strict function calling a proposal that skips a criterion cannot be built.
  Rule 2's mechanism, applied to coverage: asked for in prose, it degraded
  silently as the input grew (a ten-phase run once covered one criterion and
  read as a collapse). What comes back is judged per key by `admit_claim`,
  the same gate `check_claim` uses, at most `MAX_PER_CRITERION` per key. The
  report then *states* what the run looked at: `CriterionReport.proposed`
  (claims sent before the gate) and `Report.not_proposed` / `dropped`, and a
  criterion with no verdict is tagged by why — `[not proposed]` (the model
  never looked: the tool failed, not the project), `[dropped]` (it looked,
  the gate refused everything), `[placeholder]`, `[command not claimed]`
  (every claim passed, the line states a command result, and no claim ran a
  command — which, since code builds the check for every command a line
  quotes, means only that the line quotes none code can read: the command
  is outside backticks or off the runner list, see "Grounding"),
  `[symbol not claimed]` (every claim passed, and a head the
  criterion quotes was checked on no file — which, since code builds that
  check itself, means only that it could not tell which file: the warning
  says why, see "Grounding"; a paired line whose command a claim did run
  gets this tag, never the command's: saying "command not claimed" above a
  VERIFIED claim for that command is false).
  `[unchecked]` no longer exists. A `Not proposed:` header line counts them.
  A `guard:` line gets `[guard holds]` or `[guard BROKEN]` instead of
  `[met]` / `[NOT met]` and never moves the phase (see "The draft boundary").
  **One check per (criterion, evidence), whoever proposed it**: inside a
  key, a piece of evidence an earlier admitted claim already carries is
  merged away before the cap is counted (`Proposed.merged`, one stderr line
  per run), a claim made only of repeats is not a claim, and a sentence that
  named a check which left its claim is rewritten by `statement_of` — unless
  the piece was a `file_exists` on a file the claim's own `contains` still
  names. Found live on 2026-10-05: eight criteria of this repo checked one
  file twice, once per claim. Across writers the same holds by
  construction: code builds no check for a head a model claim carries
  (`anchors_of`) and one sealed claim per test. The counts stay counts of
  claims — a verdict is a property of a claim — so a claim made only of
  repeats is one fewer, and nothing else moves.
  None of the coverage tags touches `met`, a verdict, a count or an exit code — a
  property test pins that — and none of them is a fourth verdict: a verdict is
  a property of a claim, and there is no claim here. Cost stays one call;
  the provider's token count travels on `Proposed.usage` into the history.
  And since the report can say why a criterion has no verdict, **zero usable
  claims is a report, not an error**: exit 2 means no report could be
  produced (a missing input, no credentials, the provider, a proposal whose
  shape is not a proposal, running out of room), never "the model said
  nothing usable" — that is a report of `[dropped]` criteria with a warning
  per reason, exit 0. Hooks already fail open on 2, so nothing at that
  boundary moved.
- **The header counts criteria above claims.** Under `Current phase` and
  `Next`, one line — `Criteria: 36 of 41 met   1 not met   4 unexamined` —
  then the claim counts beneath it (`report.criteria_line`,
  `criteria_counts`). Found live on 2026-10-05: one tree read Verified 61,
  71 and 99 on three runs, because a claim count follows how many claims a
  model chose to send; a count of criteria is the goal's, and more claims on
  the same lines cannot move it. Counted by `tag`, three buckets and never
  two: met is `[met]`, not met is `[NOT met]`, unexamined is every other tag
  — folding "nobody looked" into either side would turn it into a number
  about the project (the distance view's rule; a test pins the header's
  counts equal to `views.overall` on every golden). Met is always said, an
  empty bucket is left out, and a `guard:` line is in none of them: it keeps
  the `Guards:` line. Display only: no field on `Report`, the schema did not
  move, and no verdict, tag, count or exit code is behind it. The window
  shows it because it shows `report.header_lines`.
