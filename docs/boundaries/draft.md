# The draft boundary (`samt init --draft`, `draft.py`)

The first agent: the goal assistant. A new user gets a goal file that says
`TODO` and a blank page, and writing checkable criteria is the hardest part of
using Samt; a vague goal ("easy to set up") makes Samt check something weaker
than what was meant. Once the files exist, `samt init --write` at a terminal
with a key offers to draft the goal from the user's own words (default No — it
is paid; setup's offer stays Enter-is-yes because it is free). The offer names
the model, the provider and endpoint it goes to and why that row was chosen —
the provider's label, its base URL and `Selection.source`, the doctor's
words, in the four-item shape of every paid question since 2026-10-24
(`draft.offer_screen`, docs/boundaries/screens.md rule 3) — because a key
exported for one provider decides where the project's text goes, and until a
trial of 2026-10-08 the line said only the model. `--draft` asks
for that without the offer. The model may ask a few questions shaped by the
outline, then proposes phases and criteria; the user approves, gives feedback,
or discards. It draws the agent layer's rules into code:

- **The goal describes what the user wants, not what exists — and what
  already exists is kept as a guard, not dropped.** A goal derived from the
  code on disk comes out met on day one and Samt checks nothing — the
  paradox `samt sync` solved for the state file. But a line dropped for that
  reason never enters the goal, so working code that later breaks goes
  unseen. Structural, not prompted: `draft.admit` keeps a `file_exists`
  anchor whose path is already on disk and a `contains` anchor whose symbol
  the outline already lists (the proposer's own `quotable` rule) as a
  *guard* — the same line, written with the `guard:` prefix, in its phase —
  automatically, with no question per item: many users do not read the code
  and cannot judge a file or symbol name. After the draft, one plain summary
  in the outcome sentences, never a path or a symbol: "N things in your goal
  already work today — samt will watch that they stay working:", the list,
  "remove any of them by editing FINAL_RESULT.md". A draft with no criterion
  left to reach is refused as a goal with nothing to do (the revise flow, one
  more call or Enter to stop). The listing shapes the questions; it never
  becomes the answer. A test feeds a draft made of existing files and
  symbols and pins that every line comes back as a guard and the draft is
  refused as a goal. **A line to reach is false today, a test line too**
  (moved 2026-11-21, from a trial: on a folder with code the draft wrote
  "`uv run pytest` passes" lines that already held, and the check had the
  goal reached at once). A command line, paired or not, is a guard when it
  names nothing the work adds on a folder whose outline lists any symbol
  (`draft._names_new`: a test file not on disk, a `path::name` test
  function the outline does not list in that file, or, for a paired line,
  a subject the outline does not declare); on a folder with no code it
  stays a line to reach. Whether it passes is still not something the
  listing can say, so it is never said to work: its summary is "N test
  lines name nothing the work adds, so they may already pass"
  (`draft.may_pass_head`), and a draft of such guards alone is refused as
  `draft.NOTHING_NEW` ("Nothing in this draft is new work"), not as one
  that already works. The prompt says it: a bug fix is reached by a new
  test file, a test function the work adds, or a symbol the work adds.
- **A guard is watched, never counted.** `models.guard` — the line starts
  with `guard:`, the `TODO` placeholder's mechanism, so the loader does not
  change; delete the word and it is a criterion to reach, delete the line
  and the guard is gone. The report computes `met` for a guard as for any
  line (the proposer asks about it, the verifier judges its claims), but
  `complete`, `current_phase` and `next_criterion` ignore it: a phase whose
  only unmet line is a broken guard is complete, and the header still
  shouts. Its tags are `[guard holds]` and `[guard BROKEN]`; the coverage
  tags apply as to any line when nobody looked, and `[not run: ...]` still
  wins for a command-shaped one a human wrote. The header carries `Guards: N
  hold   M BROKEN` when the goal has any. The distance view and the overview
  bar count goal criteria only and say the guards on a line of their own;
  `samt history`'s `met` column and criterion timeline exclude and label
  them. No schema field, no verdict, no exit-code change: a broken guard is
  one more UNVERIFIED — or CONTRADICTED, if a Done line claims it; the join
  is unchanged. A golden project (`guarded`) pins a holding guard, a broken
  one and a `[complete]` phase beside them.
- **A criterion on the wire is an outcome plus one anchor, never prose.**
  Rule 2's mechanism applied to the goal: the strict tool schema
  (`draft.tool_schema`, one forced tool, `draft_goal`) has no free-text
  criterion — `covers` names the behaviour it checks (below), `outcome` is
  the sentence in the user's words, `anchor` a
  path, a path and a symbol, or a command's argv, a discriminated union like
  `Evidence`. Code renders the line in `samt init`'s three shapes
  (`` `path` exists: outcome ``, `` `path` defines `symbol`: outcome ``,
  `` `argv` passes: outcome ``), so every drafted line is
  `models.anchored` by construction, the loader reads it back, and the
  proposer's gate already grounds a claim against it. A vague criterion is
  unrepresentable; `samt doctor` warns on one a human wrote.
- **A command may state its subject, and then the line is paired.** A test
  proves something about a symbol only if the line says which, so there is a
  fourth anchor, `test_checks` (`draft.PairedAnchor`): a command's argv plus
  a path and a symbol — a class of its own rather than an optional field,
  because strict mode has no optional — and code renders the fourth shape:
  `` `argv` passes and `path` defines `symbol`: outcome ``. That is the one
  line a load-bearing probe fires on (see "The probe boundary"), and without
  it a new user's goal would never be probed: many users do not read the
  code and would not think to write the pair. Its command is checked exactly
  as a command anchor's and is cut from the wire with it when there is no
  runner. Its subject passes the symbol anchor's checks and one more — the
  rendered line must read back through `models.symbol_anchors` as that
  symbol on that file, so a dotted name (a file, to that reader) or a
  runner's name (a command) cannot make a pair in name only. The prompt asks
  for it wherever a test is meant to show one function or class working;
  code never invents a subject, and one that fails its checks is dropped
  with the command kept and the reason said — a weaker line, never a lost
  one. Since 2026-10-12 a subject in a language with no neutralizer
  (`languages.probeable`, the doctor's and the draft's way of asking
  without importing the module that works on a copy) fails its checks
  too (`draft.NOT_PROBEABLE`): a pair the probe cannot ask about would
  read `not probed` on every run, and the command alone is the honest
  line. A paired line is a guard only as any command line is (above):
  when its subject is already declared and its command names nothing the
  work adds.
- **Commands are quoted from the manifest.** The `test_passes` anchor is on
  the wire only when `init.detect_runner` found a runner (the proposer's
  `askable` idea: a capability that is off is not offered) and its argv must
  start with that runner's tokens; the model may add a test path, never
  invent a runner. Anchors are validated by constructing the evidence they
  will become (`TestPassesEvidence`, `FileExistsEvidence`,
  `ContainsEvidence`), so the runner allowlist, token shape and confinement
  hold for free. One Pydantic class still accepts the cut branch, so `admit`
  drops a command anchor without a runner and `parse_reply` refuses a
  question where the wire offered none.
- **An outcome is one line in the user's words, a statement, never a
  question.** Not empty, not two lines, not `TODO`, no verdict word (it
  would exempt that word from `_verdict_leak` for every claim under it), and
  a file or symbol line whose outcome makes it `command_shaped` is dropped —
  it would be tagged `[command not claimed]` forever. Titles the same. A
  backtick is removed by code (`draft._unquoted`), from an outcome, a
  title, a behaviour and a principle, and the rules then run on what is
  left: until 2026-10-27 a backtick cost the whole line, and the prompt
  itself quoted code in backticks. Inside a path or a symbol it stays a
  problem. An outcome whose last character is a question mark (`?`, `؟`,
  `？`: the mark, never a language's words) is dropped and said: a model's
  own unanswered question once came back as one (the plan).
- **Every criterion covers one thing the person named; a named thing
  nothing covers is said.** The draft branch lists `behaviours` (every
  thing the person said the finished project must do, in their words, at
  least one) and each criterion names in `covers` the behaviour it checks,
  copied word for word -- a string, never an index: no number stands
  beside a claim on this wire. A line whose `covers` is none of them is
  kept, covers nothing, and is said at review under "Checks nothing you
  named" (`COVERS_NOTHING`) and told to the model on a revision -- a
  weaker line, never a lost one: dropped, until 2026-10-28, it cost a
  recorded draft every conversion line when its `covers` drifted from the
  listed words. A behaviour no kept line covers, a guard counting as
  cover, is said at review under "Nothing checks this yet" and told to the
  model on a revision. Structural, as coverage is for claims (docs/boundaries/coverage.md):
  in the walkthrough of 2026-10-27 three behaviours had become one line that
  checked a file existed. A principle is never a behaviour (2026-11-21,
  from a trial where "Works offline" showed under "Nothing checks this
  yet"): a listed behaviour that says one of the draft's principles again
  -- its name, its rule, or the name's words with only `FILLER` beside them
  (`draft._a_principle`) -- is not said as one nothing checks, and the
  prompt says a principle is listed in principles alone.
- **Principles go to the preamble, each a name and its rule.** The draft
  branch lists `principles` (what must stay true throughout, never checked;
  empty when none was stated), each in two parts on the wire
  (`draft.Principle`, the plan, item 2): `name`,
  the person's words, and `rule`, what a line of code would have to do to
  break it, as an observable act ("Works offline" and "it makes no network
  request, and nothing it does leaves this machine"). On masroof the draft
  wrote `- Works offline.`, which a fetch with a cached fallback is still
  literally true of, so the scope specialist had nothing to hold the code
  to. Code renders each as `<name>: <rule>.`, the shape the user had
  sharpened by hand, and `render` writes them as the `- ` bullets between
  the header comment and the first `## `, exactly what
  `loader.parse_principles` reads for `samt agents`. The gate drops a
  principle whose rule is empty, is a question, or adds no word to its
  name (`FILLER` aside: "it works offline" under "Works offline"), and the
  drop is said at review like any other; each part passes the outcome's
  text rules; at most `MAX_PRINCIPLES` (5), in order, what fell off named.
  The prompt's examples are sharp ones, a rule is worded as what the
  project keeps to -- a fact about the code a change could make false,
  never the act that breaks it -- and a principle is never a question: a
  vague one gets a proposed rule the person sees at review. What the
  project is -- a command-line app, in Python -- is a description, not a
  principle (the walkthrough of 2026-11-10). Step 4's first prompt defined
  the rule as the breaking act and put offline among the vague words; its
  recordings (2026-11-11) wrote "No user data is logged: it writes user
  data to a log", spent every question on offline and wrote the principle,
  or the unanswered question, as a criterion. With a runner, a paired line
  replaces the declaration only in a probed language (`languages.PROBED`):
  a pair elsewhere is cut to its command and left no declaration. The
  review shows each principle beside its rule (`review_lines`), so the
  person approves the rule, not only the name. The loader is unchanged: a
  hand-written `- Works offline.` is still a principle.
- **A declaration, not an existence check, for a behaviour.** The prompt
  and the anchors' docstrings say it: `contains` (or, with a runner,
  `test_checks`) is the anchor for a behaviour, in the file the person
  named for it; `file_exists` only where a file's existence is the outcome
  (a README, a config file, a manifest); an answer naming files says where
  anchors go. A `file_exists` line on a file in an outlined language
  (`languages.for_path`) is kept -- a weaker line, never a lost one -- and
  said at review: an empty file meets it. Without a runner, one line says
  the ceiling (`NO_TEST_COMMAND`): the lines check that the code declares
  each thing, not that it works. Code never invents a runner. With a
  runner, the prompt makes `test_checks` the anchor for every behaviour a
  test can show, in place of `contains`, and a draft whose kept lines quote
  no test command is said at review (`NO_COMMAND`) and told on a revision
  (the walkthrough of 2026-11-10: `uv run pytest` was chosen at the guide
  and no line ran it). **One behaviour, one symbol** (2026-11-21, from a
  trial: add, list and search all on `def main`, though the person named
  notes/cli.py and notes/store.py): a kept line whose symbol -- a
  `contains` anchor's, or a paired line's subject -- an earlier kept line
  already checks is left out and said (`draft.SAME_SYMBOL`), so its
  behaviour shows under "Nothing checks this yet"; a paired line keeps its
  command, as a subject that fails its checks does. The prompt says it, with
  the example.
- **The fewest criteria, under a cap.** The prompt asks for the fewest that
  cover every behaviour named, scaled to its size, and states the caps; code
  caps at `MAX_PHASES` (6) and `MAX_CRITERIA` (12) in order, naming what
  fell off (strict mode has no `maxItems`). A phase that keeps more than
  `MAX_PER_PHASE` (4) lines is split into phases in order, `<title>, part
  2` after it, never cut short, and the split is said at review
  (`split_lines`) and told on a revision: on the walkthrough of 2026-11-10
  a fifth behaviour was dropped for the cap. Lines a split would put past
  the last phase a draft keeps are dropped and named, line by line.
- **Every call is typed, priced before, recorded after.** At most
  `MAX_QUESTIONS` (3) questions, then a draft; on the last allowed call the
  schema carries only the draft branch, so a session always ends in one.
  Feedback at review is one more call each, `MAX_CALLS` (8) in all. The CLI
  prices the first call on the screen that opens the session -- the offer,
  or, typed with `--draft`, the same four items before the description is
  asked -- and every later call on one line before it is sent
  (`cli.session_call`: which call, the most it can cost at its own
  request's size, today's spend), and appends the ledger line (`kind="draft"`) the moment it returns, so a
  session that dies still has every line. Exchanges re-enter as plain text
  (the question or the shown draft with its drops, then the answer or the
  feedback), so `proposer.chat_completion_body` is reused unchanged. It runs
  in every mode: a typed action.
- **Nothing is written without a typed yes, and never over the user's
  words.** The review is a choice of three (decided 2026-11-12,
  the plan, item 2): `y  Write it`, `c  Change
  something`, `n  Don't write it`, the mark on `n`, and on the last call
  no `c` row. `y` -- or, in the window, the mark moved to *Write it* and
  Enter -- is the typed yes; Enter at the default writes nothing. `c`
  opens the change's own screen (`CHANGE_QUESTION`, its example the
  field's placeholder); nothing typed there is the review again. A draft
  refused (nothing survived, or guards alone) offers `c  Say what is still
  to build` or `n  Back to the description`, under its own title
  (`REFUSED_TITLES`); what the model is told then is the checker's notes
  as before (`NOTHING_SURVIVED`, `ALL_GUARDS`), unchanged. The model's
  question is its screen's title, as it wrote it, without `samt asks:`.
  The approved draft replaces the goal file only while it is still
  `init.is_scaffold` (the header mark and every criterion a `TODO` or a
  `COMMANDS` runner line) and only if the bytes on disk are still the bytes
  the session started from (`draft.write`, temp then `os.replace`). A goal
  with a human's criteria refuses before anything is written: refining an
  existing goal is a later step. Done is never written.
- **Never a prompt off a terminal.** The offer appears only when
  `setup.interactive()` is true and a key is present (a `.env` may supply
  it, as for `samt check`); `--draft` off a tty, without `--write`, without a
  key or over a human's goal exits 2 before anything is written. A provider
  or model failure after the files exist is exit 2 with the scaffold kept.
  The window is a terminal: Home's row runs the command's body as a
  conversation, with the same screen and the same questions (step 6 of
  the plan).
- **One reader, and the description gets a second chance.** Every question
  at a terminal -- setup's, init's, the draft's, the note's, seal's -- reads
  through `setup.read_line`, `input` with the line ending gone; a test
  counts the package's uses of `input` and allows that one. Two readers
  with their own buffers or their own idea of a line ending is how one
  Enter answers two questions, so the one reader is a rule. On 2026-10-12
  three Windows trials of `samt init --write` ended the draft in silence
  at the description prompt, and the first reading was that the y/N
  answer's Enter had leaked into it. It had not: the owner pressed Enter
  at `>` without typing, three times, because the prompt did not say what
  to write there, and an empty first line ended the draft without a word.
  Typed text was read and drafted. So the protection is in the description
  itself: an empty first line is said (`draft.AGAIN`) and asked once more
  (`draft.describe`), and only the second empty line, or end of input,
  ends the draft -- and the prompt says what to type, with one example
  (`draft.EXAMPLE`), as every free-text prompt of the first minute does
  (the init boundary's rule on how a screen reads). A question's answer is
  not asked again: there an empty line means draft now. The prompts say
  it as mail and editors do (2026-10-25): `an empty line ends it`, never
  "press Enter twice". `tests/test_console.py` types the keys at a real
  console -- a pseudo-terminal on POSIX, a ConPTY on Windows through
  pywinpty, a dev dependency there alone -- and pins that each prompt gets
  its own line, typed after the prompt or ahead of it.
- **Project text is data.** The model sees the outline (paths and symbol
  heads), never file contents; the prompt names the listing and the
  description as data to reason about; the assistant has no tool that reads,
  writes or runs anything, and its only output is a schema every field of
  which code validates and renders.

`draft.py` reaches the provider only through `proposer.complete`, imports no
verifier, no report and no history, and is imported by `cli.py` alone;
`init.py` and `setup.py` still import no model.
