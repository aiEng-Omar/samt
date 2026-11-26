# Command execution (`test_passes`)

Running a command whose text came out of a file, shaped by a model, is the most
dangerous thing Samt does. Five layers, each for its own threat; never weaken one
because another seems to cover it:

1. **Opt-in by the user, never by the repo.** Nothing runs without
   `--run-tests` typed on the command line or a standing yes recorded by
   `samt setup` in the user's config directory, outside the repo (see "The
   consent boundary"). No environment variable and no file inside the repo can
   turn it on: a repo must not be able to opt itself in. The typed flag does
   exactly what it always did; the recorded answer can add a yes and never a
   no. Without either the model is not
   told the type exists, the schema does not ask about command criteria
   (`proposer.askable`), a command the model volunteers anyway is *withheld*
   — not a rejection, not a warning; the user's flag is not the model's
   mistake — and the verifier has no runner. A goal of command criteria alone
   is answered without a model: every criterion `[not run: pass
   --run-tests]`, one stderr line saying what to type, exit 0. The plain
   command must never be an error on a goal written as test commands.
2. **argv, never a shell.** `argv` is a tuple of tokens matching an ASCII
   character class with no spaces, quotes or shell metacharacters; `shell=False`
   always. Enforced by a Pydantic validator: an out-of-shape command cannot be
   constructed. ASCII stays the rule for a goal written in any other script
   (decided 2026-10-13, piece 9 of the plan): seven
   characters Python's `\w` counts as letters — U+01C0 `ǀ`, U+01C3 `ǃ`,
   U+02B9, U+02BA, U+02BC, U+02C8, U+02CB — become `|`, `!`, `'`, `"` or a
   backtick under Windows' best-fit conversion to code page 1252 (checked
   with `WideCharToMultiByte` that day), so a Unicode class would hand any
   runner that reads its arguments as ANSI a metacharacter the class exists
   to keep out; `tests/test_models.py` pins all seven as refused. What
   changed is that a refusal is said: a backticked span that starts with an
   allowed runner and carries a token the rules refuse
   (`models.refused_commands`) builds no check and is a stderr note on its
   criterion — `` `pytest tests/اختبار.py` not run: `tests/اختبار.py` holds
   a character no command token may carry; rename the file or quote a
   command without it `` — where until then it was dropped in silence. An
   absolute path or a `..` gets the same note with its own reason. Only
   where commands may run: without `--run-tests` the line is `[not run]`
   and nothing would have run anyway.
3. **Closed runner allowlist** (`models.RUNNERS`): test runners only, optionally
   behind a literal `uv run`. No `npx`, no `npm run <x>`, no `composer run
   <x>`, no `bundle exec <anything else>`, no `python -c`, no `uv`
   subcommand but `run`. Extend the list on purpose, never by pattern. Since
   2026-10-12 (the plan) the rows for Ruby, PHP and Swift
   are there -- `rake test`, `bundle exec rake test`, `rspec`, `bundle exec
   rspec`, `composer test`, `phpunit`, `swift test` -- and two *path-shaped*
   rows, `./gradlew test` and `vendor/bin/phpunit`: a runner the ecosystem
   installs inside the project, which is what a Gradle or a Composer user
   actually types. A path-shaped runner is the project's own file: the
   verifier resolves it under the project root, never on PATH and never
   against its own working directory (the token rules already keep it
   relative, inside, and free of `..`), and a missing one is inconclusive
   (`not in the project`). It widens nothing the honest-limit paragraph
   below does not already say -- `--run-tests` runs the repository's code --
   and it changes the allowlist's *shape*, which until then was a runner by
   name; `gradlew.bat` is not a row, and on Windows `./gradlew` resolves to
   the `gradlew.bat` beside it through `PATHEXT`, as any other name would.
4. **Grounding.** The joined argv must appear verbatim in the acceptance
   criterion the claim is attached to. The model transcribes commands from
   FINAL_RESULT.md; it never invents one. The check code builds for a quoted
   command (see "Grounding") is grounded by construction: its argv is a
   backticked span of that criterion, read by code.
5. **Confinement.** `cwd` is the project root; no `..` component, no absolute
   path in any token; `argv[0]` is resolved with `programs.find` -- PATH's
   absolute folders, never the current one, which Windows' own lookup
   tries first (the security review of 2026-11-25, L2; every program samt
   starts by name is found there, `taskkill` and git included); the child's
   environment has every provider key name in the providers table
   (`providers.KEY_NAMES`, not only the default row's) and every `SAMT_*`
   variable removed;
   stdin is closed; output is captured, never streamed; on timeout the whole
   process tree is killed.

Honest limit: running a project's tests *is* running the project's code
(`conftest.py`, `pretest` scripts, `build.rs`, `uv run` installing deps).
Layers 2–5 bound what the *model* can make Samt do; only layer 1 protects
against a malicious repo. `--run-tests` means "I trust this repo as much as if
I typed `pytest` myself."

A command that could not be run — no runner, binary not found, timed out, or
an environment failure such as `No module named` — is an *inconclusive* check:
UNVERIFIED, never CONTRADICTED. Not knowing is not proof of a lie. The same
rule for a `contains` on a file the verifier cannot read as text — a
directory, or bytes that are not UTF-8 (`verifier._why_unreadable`):
unreadable is "could not look", not "not there", so the check is inconclusive
and its detail says which (`is not UTF-8 text; could not look for 'def
render'`). A *missing* file is the plain failure it always was: `does not
exist`, and a Done line naming it is contradicted.

**What timed out is said once, in the header.** A timeout is the most
common inconclusive check on a real project — a suite slower than the limit
— and its cause sat under each criterion while the header read like a stalled
project (found live on 2026-10-05: "Current phase: 10 of 20" at the default
120s, every phase complete at 300s). So `verifier.Run.timed_out` marks the
run the verifier killed, `cli` lists the criteria with an inconclusive
command or sealed check whose run (or its retry) timed out, and the report
carries them with the limit (`Report.timed_out`, `Report.timeout`, schema 8)
for one header line beside `Not run`: `Timed out at 120s: 10.1, 15.1 --
their commands did not finish; pass --timeout SECONDS to give them longer,
or samt setup --timeout SECONDS to remember it`.
No verdict word, display only: no verdict, tag, count or exit code moves. A
re-check that replays the runs carries the flag; a probe that times out is
`not probed` and is not listed. The window shows the line because it shows
`report.header_lines`.

**The limit comes from one of three places, in one order** (2026-10-13,
piece 7 of the plan): the `--timeout` typed on the
command, for that run; else the answer `samt setup` recorded for the project
(`trust.Consent.timeout`, asked after a yes to the tests question and typed
as `samt setup --timeout SECONDS`); else `models.COMMAND_TIMEOUT`, 120.
`setup.timeout_for` is that rule, and every door that runs a command asks it
once at launch -- `samt check`, `samt watch`, `samt mcp`, `samt seal`, the
pre-commit (which has no flag to type, and says the limit before its run) --
so a limit said once holds on each; `samt measure` runs the sample projects'
commands, not the project's, and takes the flag or the default. The
recorded answer lives on the consent entry, under the fingerprint, because
a longer limit lets a repository's code run longer unattended: raising it
off a terminal is refused like any raise, lowering it is not, and the field
is left out of the fingerprint while unset so no entry written before it
reads as Manual (see "The consent boundary"). The constant moved from the
verifier to `models.py` so that the doctor, which must not import the
verifier, can say the default beside its source.

**Inside one claim, a failure dominates an inconclusive sibling**
(`verifier._judge`, the one place a verdict is decided): every check passed
is VERIFIED; any check that failed outright is proof, so the claim is
CONTRADICTED on a joining Done line or UNVERIFIED without one, and the
inconclusive sibling keeps its detail beside the failure; only when nothing
failed outright and something could not be looked at is the claim
UNVERIFIED whatever a Done line says. A known failure is proof; an unreadable,
unrunnable or moved check is the absence of proof, and the unknown never
erases the known. (Until 2026-10-01 any inconclusive check made the whole
claim UNVERIFIED — the rule written for commands on 2026-08-28 — so a
missing file beside a command that could not run escaped CONTRADICTED.)
`settle` re-judges through the same function.

**The accusation rests on the failure alone.** A Done line is contradicted
only by a check that failed outright on a path the line names
(`_contradicted_item` over `failed_paths`) — never by a path that passed,
could not be looked at, or merely sits in the same claim. A claim spanning
`models.py` (there) and `nope.py` (missing) contradicts a line about
`nope.py` and never one about `models.py`; with the failure on a file no
line names, nothing is accused. Until 2026-10-01 the join took every path the
claim named, and failure-dominates would have turned that into a new false
accusation (an unreadable check on the file a line names, the failure on a
file nobody claimed). `verifier.joins` is this rule asked of one pair, so the
state and contradiction views stay in step (see "The watch boundary"). The
`unreadable` golden pins all three: a cp1252 source file alone under its Done
line — UNVERIFIED; a cp1252 file beside a missing template the Done line
names — CONTRADICTED, both details in the banner; a cp1252 file under its
Done line beside a missing template nobody claimed — UNVERIFIED, nothing
accused; exit 1 for the second alone.

**The join spells a path the way the file system does.** Where the disk
under the root folds case — Windows, macOS as shipped, a Windows drive under
WSL — `Shop/Models.py` and `shop/models.py` are one file, and the join says
so: a Done line spelled in either case is accused by a check that failed on
the other (`same_tail(..., casefold=True)`, by `str.lower`, the rule
`os.path.normcase` folds by on Windows). Where it does not — Linux — they
are two files, the line about one says nothing about the other, and the join
keeps them apart, as the verifier's own `file_exists` does there. The fact is
read from the disk once per run (`loader.casefolds`: the root's name or its
first lettered entry against its case-swapped twin, `samefile`), never from
the OS's name, and handed to every place the join is asked — `verify`,
`settle`, `discount`, `lapse`, `joins`, `names` — so the views place lines
by the rule the verdict used. The verifier's file checks never needed it:
they go to the file system. Found by the audit of 2026-10-08 (piece 10,
shipped 2026-10-12): until then the join compared exact strings on every OS,
so a case-different Done line on Windows was a missed accusation — never a
false one. `tests/test_casefold.py` keys every expectation on the disk's
answer, so one file says what each runner of the matrix does.

A command that ran and failed names the failing tests in its detail
(`verifier.failed_tests`: the runner's own line per test from a closed table,
`FAILED_LINES`; names only, never the message; at most `FAILED_NAMED`, then a
count), so an accusation can be diagnosed from the report. Found necessary
live: a false CONTRADICTED on this repo read "1 failed, 281 passed" and the
failing test could not be found afterwards.

**A single failed run is never an accusation.** A command that started and
did not exit 0 is run once more before any verdict (`verifier.run_with_retry`;
the second attempt rides on `Run.retry`, so the runner still holds one entry
per argv and a Balanced-mode replay carries the pair unchanged). Passed on the
second run: a flaky test, an *inconclusive* check — UNVERIFIED, never
CONTRADICTED — whose detail says `flaky: passed on retry` and names the tests
that failed the first time. Failed twice: a real failure, verdicts as before,
the detail says `exited 1 twice`. A command that passed, was not on PATH,
could not start or timed out is not run again — the retry costs time only
when something failed. Both runs land in the ledger, the second flagged
`retry`. Every real project has a flaky test, and Samt cannot fix theirs; the
same live incident above was one — the same command passed a minute later.

**A run over a moving tree never accuses.** The model sees the walk; the
verifier reads the files minutes later, after the call and after any
commands, and an agent editing beside the run is the normal case. So the run
stamps the walked files (`snapshot.fingerprint`: size and mtime, stat only,
never a read) right after the walk and again after the verifier's last read,
plus every file the claims name (`cli._moved`; a path the walk did not list
may have appeared since, unless the walk was truncated — then it is unknown,
not new). A file whose stamp differs *moved* (`snapshot.changed`). A stamp is
keyed by spelling, so where the disk folds case the comparison folds it too
(`casefold`, from `loader.casefolds`, in `changed` and in `settle`'s match):
found on 2026-10-12 by the case tests, a goal that quoted `Shop/Models.py`
over a walked `shop/models.py` read on Windows as a file that appeared
during every run, and could never be checked there. A failing
`file_exists` or `contains` check on a moved file is a read from a moving
tree, not knowledge: `verifier.settle` makes it *inconclusive* — UNVERIFIED,
never CONTRADICTED, detail `changed during the run; run again` — by the same
rule any inconclusive check already follows, in the verifier and nowhere
else. A passing check stays VERIFIED: the evidence was there when read. A
command check is never settled — its subject is the whole tree, and a test
that writes an artifact must not erase a real failure (the ideas list). The
report carries the list (`Report.changed`, schema 4) and one header line
under the counts, `Changed during the run: N files -- ...; a failing check on
one is inconclusive -- run again`, with no verdict word on it; `recheck`
stamps the claims' files the same way. No new verdict, no new tag, no
count or exit-code rule moved: a property test pins that `changed` is
display, and the `moving` golden pins a Done line naming a file the run
saw at one moment and not the next — UNVERIFIED, exit 0.

The verifier may import `subprocess` for this. It still imports no LLM.

**A second process samt spawns: `git init`** (decided 2026-11-10,
the plan, item 1). One fixed argv, `cli.GIT_INIT`
(`["git", "init"]`), run in ROOT by `cli.git_init` only on the guide's last
screen's Enter (or its `c` line's yes), with no project text in it; its
line is shown only where there is no `.git` and `git` is on PATH, so a
folder without git still sets up (rule 5). It decides nothing and is no
evidence: what it says is its line on that screen, ticked or failed.

**A third: the pre-commit's git calls** (2026-11-16, item 1 of
the plan). When the derived block is behind, the installed
pre-commit runs five fixed argvs in ROOT through `hooks._git`, never a
shell, each bounded by `hooks.GIT_TIMEOUT`, with no project text on the
command line but the state file's own name: `git ls-files --stage -z --
PROJECT_STATE.md`, `git rev-parse --git-path index`, `git cat-file blob
<sha>`, `git hash-object -w --path=PROJECT_STATE.md --stdin` (the new
staged copy on stdin) and `git update-index --cacheinfo
<mode>,<sha>,PROJECT_STATE.md`. Only inside a commit a person typed, only
where git already is (rule 5: off git the repair fails and the commit is
refused as it always was). They decide nothing and are no evidence: what
they do is said on the pre-commit's one line (docs/boundaries/hooks.md,
the first rule).
