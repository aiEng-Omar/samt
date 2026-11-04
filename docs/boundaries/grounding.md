# Grounding (`contains`) and the statement

A `contains` string has two sources, and under `samt check --deep` a third that
can never accuse: a symbol head the outline
lists under that path (the only file content the model was shown), or a
symbol the criterion itself quotes **in backticks** for that file
(`models.symbol_anchors`: `` `src/auth.py` defines `def login` ``, the
shape `samt init` documents and `samt init --draft` writes) — quoted from
the goal, like a command from its criterion. Anything else is pruned as a
guess. The third is a *quote*: a whole line a read tool returned for that
file during this run's investigation — still "file content the model was
shown", and nothing it guessed. It grounds a string only where neither of
the first two does, and a quote that later fails on a file that is still
there is inconclusive (`verifier.lapse`), never the check behind a
CONTRADICTED. `check_claim` and the chat never get the third source (see
"The investigation boundary").

**What the gate matched is what the verifier searches for.** The gate's
comparisons are forgiving — an outline head is matched with the text
stripped, a quoted head with its whitespace collapsed and its path a
trailing slice of the one the criterion names, every path with backslashes
turned and a leading `./` dropped — and the verifier is not: it searches for
the string as written, under the path as written. So grounded evidence is
rewritten on admission (`proposer._prune`) to the text that matched and the
path as the listing spells it — the one listed file a slice names, when
there is exactly one. The slashes are not the gate's work: every evidence
path is spelled once, by the schema (`models.evidence_path`: forward
slashes, no leading `./`), so a claim built anywhere — the proposer's parse,
`check_claim`, the chat, a test — reaches the verifier, the tree and every
join as the listing spells it. Found on 2026-10-11 by CI's first run off
Windows: the verifier joined `src\app\models.py` onto the root as one file
name, "does not exist", CONTRADICTED, on a file that was there; Windows
reads both slashes, so the gate's rewrite had hidden it. Found on
2026-10-06, while making quotes safe from the same thing:
`` ` def login ` `` was admitted as the head `def login`, was not found in a
file that declares it, and contradicted a Done line naming a file that was
fine. The match is not widened — a string that is not a head stripped or
collapsed is the guess it was, and a slice that names no listed file, or
several, is left as written. The `padded` golden pins it: two heads copied
carelessly under a Done line on a sound file, VERIFIED, nothing accused. The second source is what makes a deleted symbol fail instead of
vanish: a criterion that quotes a symbol is `met` only when a VERIFIED
`contains` carried that symbol on that file (`report.unchecked_symbols`); a
claim on the file alone can never meet it. An unquoted symbol is prose, not
an anchor, and the README says so in the user's words.

**A quoted head is checked by code, whether or not the model claimed it**
(`cli._anchoring`, `_sealing`'s twin). The pair is the goal's — the head
quoted, the file bound, both read by code — so whether it is checked must
not depend on a model remembering: the coverage problem, solved the same
way, by construction. Found live on this repo's 18.1, where the claim
carried the command and forgot `def neutralize`, and the line could not be
met. For every criterion that is not a `TODO`, code builds one claim holding
a `contains` for each quoted head no admitted claim of the model's already
carries for that file (`models.anchors_of`, the gate's and the report's own
question): merged, never checked twice. The verifier judges it like any
claim, so a head that is gone fails and a Done line naming its file is
CONTRADICTED with no word from the model. The file is the path as written
when it is there; else the one walked file it is a trailing slice of; else,
when nothing matches, the path as written — the check fails on a file that
does not exist, the plain failure it always was. Two cases build nothing and
say why in a warning (stderr, `Run.warnings`): a path that matches several
files, and a path not found by a walk that was cut short — and that is all
`[symbol not claimed]` can still mean: code could not tell which file, so
nobody looked and nothing is accused. `Run.anchored` carries the claims to a
re-check, as it carries the model's. A head the criterion does not quote is
still the model's to propose and still goes through the guess gate;
`check_claim` judges one claim of a model's and builds nothing. `contains`
stays a type a model may write; this is a second writer, not a new type.

**A quoted command is checked by code too, where commands may run** — the
same function, the same reason. Found live on 2026-10-05, on this repo's own
goal: on 15.1 the model listed three file claims first, so the cap
(`MAX_PER_CRITERION`) dropped the fourth, the one carrying the criterion's
own command; on 18.2 it wrote `tests/golden/` where the line quotes
`tests/golden`, so grounding dropped the command. Both lines read `[command
not claimed]` on a command the goal itself states. So for every criterion
that is not a `TODO`, with `--run-tests` or the setup answer, code builds one
more claim holding a `test_passes` for each command the line quotes in
backticks (`models.quoted_commands`: a span that starts with an allowed
runner, every token in shape) that no admitted claim of the model's on that
criterion already carries, argv for argv: merged, never run twice — the
runner runs one argv once whoever asked. Its own claim, apart from the
heads': a failed command must not sit on a head that is there. Whether a
command line can be met no longer depends on a model's order, count or
spelling. Without the flag nothing is built: a capability that is off is not
offered, and the line is `[not run]`. A command the line states outside
backticks, or one off the runner list, is still the model's to claim and
still grounded by the gate — and that is all `[command not claimed]` can
still mean. The claims ride in `Run.anchored`, so a re-check carries them
and `ReplayRunner` answers them; a passing one on a paired line queues its
probe like any other. `test_passes` stays a type a model may write.

**A goal anchored end to end calls no model.** Once code builds the check
for every quoted head and command, a criterion made only of those has
nothing left for a model to propose — and what the model did add was the
run's only moving part: the same tree read Verified 61, 71 and 99 on three
runs, by how many claims were sent. So `full_run` first asks `_anchoring`
what code builds with no model's claims to merge into, and
`Anchoring.open` lists the criteria still left for a model
(`cli._left_for_a_model`). A criterion is *not* open when it quotes a head
or (where commands may run) a command, every head bound to a file, a line
that reads like a command result quotes its command in backticks
(`quoted_commands`), and every file it quotes in backticks
(`models.quoted_files`) is the file of a head. Anything else errs toward
asking: prose nothing anchors, a command outside backticks or off the runner
list, a head code could not bind, a bare `` `path` exists `` (only a model's
`file_exists` checks that line). A file named outside backticks is prose, as
an unquoted symbol is. A line the proposer would not be asked about anyway
— a `TODO`, a command line without the flag (`proposer.askable`) — is not
open. When no criterion is open there is no `propose` and no `announce`: no
key, no permit, no price, no ledger line but the commands', and one stderr
line before the run -- `samt check: checks N criteria of FINAL_RESULT.md by
code; no model call` (`cli.free_screen`, since 2026-10-24), with the
symbols it may probe and how many more are not run without `--run-tests`
beneath it; the pre-commit keeps `samt: no model called: code checks every
criterion in FINAL_RESULT.md from the commands and symbols it quotes (N)`
through `tell`. The history entry
has no model, as a placeholder goal's has. All or nothing for `samt check`: one
open criterion and the whole goal goes to the model as before, merged as
before. Under `--deep` the investigator is asked about the open lines alone
(see "The investigation boundary"); asking the plain proposer that way is
still the ideas list. It is not a model
call, so protection 8 has nothing to refuse and `samt check` reports off a
terminal; the MCP `report` tool and the pre-commit still ask
`ledger.permit` before they start, as they do for a placeholder goal
(the ideas list). Commands still need their own consent, unchanged.
`tests/test_self_run.py` pins that this repo's own goal leaves nothing open,
so a line added with unanchored prose names itself; the `lost`, `hollow`,
`detached` and `sealed` goldens are such goals, and their recorded proposals
are no longer read — the gate's rules on a quoted line are pinned with one
line of prose appended (`test_golden.asked`).

**Backticks alone do not make an anchor: the span must be a definition
head in the language of the file it is bound to** (`models.definition_head`)
— a keyword that declares something there, from a closed table by extension
(`models.HEAD_KEYWORDS`, like `RUNNERS`: an extension and a keyword enter
when a language does), and, as its last word, a name: `def` and `class` in a
`.py`; `function`, `class`, `const` in a `.js`, with `interface`, `type`,
`enum` and `namespace` in a `.ts`; `func` and `type` in a `.go`; `fn`,
`struct`, `enum`, `trait`, `impl`, `mod` in a `.rs`; and since 2026-10-12
(the plan) `class`, `interface`, `enum`, `record`,
`@interface` and `void` in a `.java`; those with `struct`, `delegate` and
`namespace` in a `.cs`; `function`, `class`, `interface`, `trait`, `enum`
in a `.php`; `def`, `class`, `module` in a `.rb`; `fun`, `class`,
`object`, `interface`, `typealias` in a `.kt`; `func`, `class`, `struct`,
`enum`, `protocol`, `extension`, `actor`, `typealias` in a `.swift` — the
shapes the outline itself writes (`void` is in the Java and C# rows on
purpose: a `void` method is the common test subject, and without it no
method at all could be paired there); and in a markdown file, a heading
(`## Usage`), the declaration of a file no outline covers. The name is one
in any script (`models._names`: its first character may start an
identifier -- Unicode's XID_Start, which `str.isidentifier` reads, or `_`
-- or is `$`): `def حساب_المجموع` and `class Корзина` are heads, `def 42`
and `def ٤٢` are not. Until 2026-10-13 (piece 9 of
the plan) the first character had to be an ASCII
letter, so a goal written in Arabic quoted heads the outline showed and
code built no check for them, and a Done line about a file that lost one was
never accused; every head that rule refused is now checked, so the change
adds accusations and removes none (`test_anchoring`'s Python and
TypeScript cases, and the `arabic_shop` golden). The keywords stay the
language's own, which are English. A key (`r`), a flag (`--run`), a
command (`samt watch`), a tag (`[unexamined]`) or a bare word (`pipeline`)
in backticks is prose; so is a span beside a file in a language Samt does
not outline; and so is a phrase that starts with *another* language's
keyword — `type checker`, `function calling`, `let me` beside a `.py`.
That last scoping is what code-built checks demand: an anchor is no longer
only something the gate may ground, it is a check that can fail and accuse,
and a misread phrase would contradict a Done line naming the file. And a
symbol binds only to a token that looks like a
file the snapshot could list (`models.file_shaped`: an extension that starts
with a letter) — never a directory or a version; `path_tokens`, the
CONTRADICTED join's rule, is wider on purpose and did not move. Found live
on 2026-10-04, on this repo's own goal: since the symbol rule shipped every
backticked span was an anchor, so 8.1 and 10.1 — command lines whose prose
backticks keys and commands — could never be met, the report stopped at
phase 8 of 19 with nothing unverified, and their thirteen "symbols" filled
the probe cap ahead of 18.1, the one real pair. Two limits, both on the side
of saying less: a JavaScript or TypeScript method has no keyword, so it
cannot be anchored by quoting (a claim still grounds on it from the
outline) — and the same for a Java or C# constructor (`public Auth`) and a
method whose return type is not `void` (`public Session login`), and for a
Swift `init(`, where `class Auth` beside it is the anchor to write; and a
backticked phrase that starts with a keyword of the file's
*own* language and ends in a word (`class action` beside a `.py`, `actor
model` beside a `.swift`, `extension cord` beside a `.swift`, `record
label` beside a `.java` or `.cs`) still
reads as a head — and, now that code builds the check, fails and can accuse.
A dotted last word (`fun Session.describe`, `def self.check`) is a head: the
span is consumed before the path regex sees it, so it binds to the file on
the line and never reads as a file itself.
A test pins the table against every head and every extension the outline
has, the exceptions listed by name; the `prose` golden pins a goal full of
backticked keys, commands, flags and tags — met by its command, its one real
head and its one real pair — with a last line that backticks `type checker`
beside a `.py` a Done line names: nothing built, nothing accused. And
`tests/test_self_run.py` replays that run's own claims: one check built by
code, 18.1 met on its command and its head, the goal reached. The goal assistant
drops a symbol line whose symbol does not read back as an anchor
(`draft.NOT_A_HEAD`), so it cannot write a line that is met on the file
alone.

A statement is display; the verdict is the verifier's. The gate prunes
first, then looks at the sentence: when it reads like a verdict, or when
evidence was pruned out from under it, the claim is *kept* on its grounded
evidence and the sentence is rewritten by code from that evidence
(`proposer.statement_of`, `Proposed.rewritten`, one stderr warning each).
Found live twice: a fully grounded claim dropped for the word "verified"
moved the report back a phase, and a VERIFIED beside "doctor.py contains
def probe_request" described evidence the gate had pruned. A claim whose
every piece of evidence was pruned is still dropped whole.

**The verdict line says what code checked** (amended 2026-10-25). Every
verdict line of the report -- VERIFIED, UNVERIFIED, CONTRADICTED alike --
prints the claim's evidence in code's words (`models.checked_words`, the
words `statement_of` writes, and the sealed test's sentence), never the
claim's `statement`. The model's sentence is shown only under `--details`,
beneath its verdict line as `the model wrote: ...`, and the contradiction
block's `claim:` line with it. Why: on a copy of the `stub` golden,
`openai/gpt-6-luna` proposed `contains def total` for 1.1 with the sentence
"The invoice total is computed from each line's price multiplied by its
quantity, with amounts represented in cents." The gate kept it -- no
verdict word, nothing pruned -- and the report printed `VERIFIED` beside
it, over a `total` that returns `1950`. The verdict was right by the rules
(the file holds the head); the line read as if the verifier had checked
the arithmetic. The rewrite above only caught a sentence that said a
verdict or lost evidence. A sentence that said *more than the evidence*
went through, and on the line where a verdict sits that is the false
success the product exists to expose, said by the report itself. The gate
and its rewrite are unchanged: `statement` is still kept, recorded, sent
to `--json` and to history, and rewritten as before.
And the result section of `samt check` says, in one line, which `[met]`
criteria rest on existence and `contains` evidence alone, and that
whether they work as the goal says is what `samt agents` reads
(`report.found_line`). A met tag there promises a file and a head, never
behaviour.

**The prompts read the screen's lines (2026-10-25).** The judge's view
(`cli._judge_view`) and the next writer's picture (`instructions.picture`)
paste `report.render_text` without `details`: each verdict line what code
checked, no `the model wrote:` line and no contradiction `claim:` line.
The judge and the writer must not read the model's sentence beside a
verdict either; for the judge it is one more model's testimony against
the specialists' findings. Until that day they pasted the old lines
(`report.prompt_text`, removed with the plan), and
their transcripts were recorded on those bytes ("The wire is frozen",
the plan): the agents transcripts, the measure and the six
`next` recordings are made again on the new ones. A test builds both
from a report whose statements are prose and finds none of it. The chat
and the MCP `report` tool show the screen's lines too.
