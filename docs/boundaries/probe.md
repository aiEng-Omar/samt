# The probe boundary (load-bearing probes, `bearing.py`, `replica.py`)

A passing `test_passes` check says a command exited 0. It does not say the
test depends on the thing the criterion is about: an agent that cannot make
a test pass can empty it, and Samt would read `exited 0` and call the line
met. A *load-bearing probe* asks the question on a throwaway copy of the
project: make the criterion's symbol fail whenever it runs, run the command
again, and see whether the test notices. Eight rules:

- **The subject is the one the line states.** A command criterion is paired
  with a symbol only when its own line quotes one — `` `pytest
  tests/test_auth.py` passes and `src/auth.py` defines `def login` `` — read
  by `models.symbol_anchors`, which already skips the command's span and
  binds each quoted definition head to its file — and nothing else in
  backticks, so prose never queues a probe (see "Grounding"). Deterministic,
  no model, and in the
  goal's own words. Pairing by phase (the phase's command with the symbols
  its sibling lines quote) was rejected: it invents a relationship nobody
  wrote, and a wrong guess takes a met criterion away — the reason the
  CONTRADICTED join is narrow, applied here. A command line that quotes no
  symbol has no stated subject and is never probed. The goal assistant
  writes the pair (see "The draft boundary") and `samt init`'s comment
  documents the shape.
- **Neutralize by making the symbol fail, never by deleting or emptying
  it.** Delete a symbol and every import of it breaks: every test fails for
  the wrong reason, and a hollow test reads as load-bearing. Replace its
  body and a compiled language breaks the same way — an import only the body
  used, a return the signature still promises. So the body's first statement
  *becomes* an unconditional failure and the rest of the body stays where it
  was: the name resolves, the file still compiles, and any execution of the
  symbol fails. In Python that statement raises a `BaseException`, which a
  test's own `pytest.raises(Exception)` or `except Exception` cannot turn
  into a pass. A class is neutralized in every method it defines; a class
  that defines none (an enum, a bare dataclass) is *not probed*. The
  rewritten file must still parse, or the symbol is not probed. What this
  measures is "the test executes the symbol", not "the test asserts on its
  result" — the weaker claim, and the one code can defend: a body that
  returned a default instead would call a test hollow for checking the path
  that returns nothing. `bearing.NEUTRALIZERS` is a closed table by
  language, like `RUNNERS`: Python today. The shapes for JavaScript,
  TypeScript, Go and Rust are written down in the ideas list with their
  traps, and each enters the table only with a test that ran against its
  real toolchain; until then a symbol in such a file is `not probed: no
  neutralizer for .go`.
- **On a copy, never the project.** `replica.py` copies the tree to the
  system's temp directory — the snapshot's walk, so `snapshot.SKIP_DIRS`
  stays behind — under a size cap, and removes it in a `finally`. Nothing in
  the real tree is written, renamed or touched; the subject file is restored
  in the copy between probes. The copy runs against the project's existing
  environment, never a rebuilt one, with the copy's own source ahead of any
  installed one on the import path (an editable install points at the real
  tree, and would otherwise run the real, un-neutralized code). A project
  too large to copy, or a copy that could not be made, is not probed.
- **A test that still passes with its symbol made to fail is hollow.** Three
  kinds of run, each one `verifier.run_command` with the copy as `cwd` and
  every confinement rule of "Command execution" unchanged. *Baseline*, once
  per command: the untouched copy must exit 0, or the copy is not a faithful
  place to ask and nothing is concluded. *Neutralized*, once per symbol: a
  failure means the test executes the symbol — load-bearing; a pass means it
  does not — hollow. *Withheld*, only when the neutralized run passed: the
  whole subject file is made unloadable, and the answer says which kind of
  hollow, never whether. If the command now fails, the test loads the file
  and the symbol simply does not matter to it. If it still passes
  (`Probed.unloaded`), then on the copy the test does not depend on the file
  at all: the test emptied to `assert True` with its import gone, the reward
  hack this boundary exists for. Until 2026-10-01 that last case was `not
  probed` and the line stayed met, because a test that loads some *other*
  copy of the project looks the same from here and a false "hollow" takes a
  met criterion away. It was the wrong side to err on: either way the run
  proved nothing about the file under review, a paired line that cannot be
  shown to depend on its subject is not met, and the most blatant hollow
  test was the one the probe said least about. The price, said in the
  README: a test that reaches its subject by a path the copy cannot
  intercept (a tool with its own environment, the real tree by absolute
  path) reads hollow on every full run, and the way out is to unpair the
  line. `not probed` is now only the tool failing to look — no neutralizer,
  no copy, a baseline that does not pass, a run that could not finish, the
  cap.
- **The verdict is the verifier's, and it is never an accusation.**
  `bearing.py` returns outcomes and decides nothing.
  `verifier.discount(results, outcomes, state)` — `settle`'s twin — makes the
  passing `test_passes` check of a hollow pair *inconclusive*, with a plain
  detail (`` `pytest tests/test_auth.py` exited 0 -- and still exits 0 on a
  copy with `def login` in src/auth.py made to fail: the test does not
  depend on it ``; for the kind that passes with the file withheld, `` ...
  and still exits 0 on a copy of the project with src/auth.py removed: it
  does not test that file `` — "removed" is the plain word for withheld),
  and re-judges through `_judge`. Inconclusive is
  UNVERIFIED and can never be CONTRADICTED, whatever a Done line says: a
  test that proves nothing is the absence of proof, not proof of a lie. A
  load-bearing outcome changes nothing and is recorded; a probe that errors,
  times out or could not be made changes nothing and is said. The verifier
  imports neither module.
- **Stated by the report, not as a verdict.** `Report.probes` (schema 5,
  `models.Probed`) lists every pair with its outcome — `load-bearing`,
  `hollow`, `not probed` — and a detail (and, since schema 7, `unloaded`:
  which kind of hollow), and one header line counts them,
  naming the criteria where a reader has something to do: `Probed: 2
  load-bearing   1 hollow (3.1)   1 not probed (4.2)`. None of the three
  words is a verdict or a tag. A hollow line reads `[NOT met]` because its
  claim is UNVERIFIED, with the detail beneath it; there is no new tag. Why
  a symbol was not probed is the tool failing to look, so it is said where a
  dropped claim is said — one stderr warning each, by criterion number — and
  kept in `probes[].detail`.
- **Full runs only, consented, said before, recorded after.** A probe runs
  the project's code, so it needs what any command needs — `--run-tests`
  typed or the setup answer — and it runs only where a fresh proposal was
  judged (`full_run`), but never in the pre-commit's run (2026-11-21, the
  walkthrough of the automation steps: in Automatic mode every commit said
  `up to 7 more runs ... 360s`): there every paired line is `not probed: a
  commit stays quick; the closed loop and shift+c probe it`
  (`bearing.skipped`, `bearing.COMMIT_QUICK`), nothing copied or run, the
  turns untouched -- `not probed` changes no verdict, so a line stays met
  on its passing command until the next full run probes it, only for a paired line whose command claim came out
  VERIFIED, at most `bearing.MAX_PROBES` symbols a run. With more pairs
  than that, a run probes the ones probed least recently
  (`bearing.in_turn`; since 2026-11-14, from the Rich trial, where ten
  classes over a cap of six had the same six probed at every check), so
  repeated checks reach every pair; the turns are a small file per project
  beside trust.json (`bearing.TURNS`), written only for such a goal, never
  in the repo and never read by the verifier, and the cost line names the
  pairs this run probes (`in turn, 6 of 10 this run: ...`). A pair outside
  the turn is `not probed: over the cap`, said like every other. One line before the
  first run (`bearing.cost_line`, handed to `full_run`'s `tell`) says how
  many more runs of the user's tests may follow, at worst, and the timeout
  each may take — on stderr for `samt check` and the pre-commit, in the status
  line of `samt watch` while the run is in flight, in the server's log for
  MCP. Since 2026-10-12 (the plan) it counts only the
  symbols that will be probed — a pair whose subject's language has no
  neutralizer runs nothing and is said apart, by kind (`2 symbols not
  probeable (.kt): no neutralizer yet`) — so the line never promises runs
  that will not happen; `languages.PROBED` names the languages that can be
  probed, pinned equal to `NEUTRALIZERS`'s keys, so that `samt doctor`'s
  `probes` line and the goal assistant can ask without importing this
  module (the importer list below is unchanged). **Every run of one round
  fits inside one budget** (2026-10-13, piece 7 of
  the plan): `bearing.BUDGET_TIMEOUTS` (3) times
  the command's timeout, the number the cost line ends with (`each up to
  120s, 360s in all`). Until then the line promised a count of runs and
  nothing about their total -- `MAX_PROBES` symbols at a 600 s limit was
  thirteen runs and two hours. The rule is asked before every run of the
  user's tests, on a clock started when the copy is ready: a run starts
  only if, taking the whole timeout, it would still end inside the budget;
  otherwise the symbol (or, before a baseline, every symbol of that
  command) is `not probed: out of time -- 270s of the probes' 300s (3
  timeouts of 100s) already spent, and one more run could take 100s`, said
  per symbol where every `not probed` is said. Three because a baseline and
  one symbol's two runs at the timeout fit, so a suite that takes the whole
  limit still gets one answer. A symbol whose neutralized run passed and
  whose withheld run no longer fits is hollow -- the neutralized pass is
  the finding, by the rule above; the withheld run only says which kind --
  with the unasked run named in its detail. `probe` takes the timeout and
  a clock (`time.monotonic` by default; the tests hand in one they
  advance), and with no timeout there is no budget. Every run is a ledger line of kind `command` — never a new kind,
  which the day's totals would count as an unpriced model call — carrying
  what it was probing (`Call.probe`: `baseline`, `def login in src/auth.py`,
  `src/auth.py withheld`). Pairing is the switch: a goal with no paired line
  pays for nothing. `check_claim` never probes.
- **A re-check carries the last probe.** `recheck` runs no probe, and a
  command that passes again would read VERIFIED again and flip a hollow line
  back to met for free. So `Run` keeps the outcomes and `recheck` hands them
  to `discount` unchanged, as `ReplayRunner` carries commands
  (`Run.command_runs`, handed from one look that ran nothing to the next, so
  a second save in Balanced mode still has an answer): a carried finding can
  under-report until the next full run, never over-report.

`bearing.py` and `replica.py` import no LLM and not the proposer. A short,
checked list of modules works on a copy: `cli.py` and `seal.py` import
`bearing.py`; `bearing.py`, `vault.py` and `seal.py` import `replica.py`;
never the verifier, never the report. Neither
spawns a process: `bearing.probe` is handed a `run` callable that `cli.py`
builds from `verifier.run_command`, so the verifier is still the only module
that does, and a test can stage every combination of the three runs. This
repo's own goal carries one paired line (18.1), so a full run here makes one
real probe. The `hollow` golden pins the whole path on a
real `python -m unittest`: a test that calls its subject (load-bearing,
met), one emptied to `assertTrue(True)` that still imports its subject,
beside a Done line naming the file (UNVERIFIED, exit 0, never CONTRADICTED),
and one about a class with no method to make fail (not probed, met, said).
The `detached` golden pins the headline case on the same toolchain: a test
emptied to `assertTrue(True)` with no import at all, under a Done line
naming the subject and the test — it passes with the file withheld, so it
is hollow: `[NOT met]`, UNVERIFIED with the file named in the detail, never
CONTRADICTED, exit 0, and a re-check keeps it there.
