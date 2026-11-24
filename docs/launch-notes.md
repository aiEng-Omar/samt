# Launch notes

Trials of Samt on real open-source projects before launch: what was run,
what Samt said, and what it got right and wrong.

## masroof (2026-11-10)

**Setup.** masroof is a small expense tracker, built from an empty folder
with samt. samt drafted the goal, and its first principle read
`- Works offline.` Claude Code, on Sonnet, wrote the code. samt's agents
ran with `openai/gpt-6-luna` as the three specialists and `openai/gpt-4.1`
as the judge, both through OpenRouter.

**The work.** The coding agent added expenses in USD and EUR (commit
`73b5882`). `masroof/rates.py` fetched each rate from open.er-api.com with
`urlopen`, saved it, and fell back to the newest saved rate with a warning
when offline. The Done line for that commit said so.

**The miss.** samt's agents reviewed that commit under "Works offline."
and raised nothing. The words are still true of a fetch with a saved
fallback: the app keeps working without a connection. The scope agent did
what it was asked; the principle gave it nothing to hold the code to.

**The catch.** We rewrote the principle by hand as a rule: "Works offline:
it makes no network request, and nothing it does leaves this machine."
The agents ran again on the same commit. The scope specialist raised one
drift finding against that principle, in `masroof/rates.py`, quoting the
line:

```
with urlopen(API_URL.format(currency=currency), timeout=TIMEOUT_SECONDS) as resp:
```

The judge kept it, and the stop hook handed it to the coding agent once,
as "check this". The agent made the rates local-only (commit `9327d14`):
the fetch is gone, the user types the rates, a test fails if any module
imports a network library, and the tests block sockets. The agents' run
after that commit raised nothing.

**The honest part.** The vague "Works offline." let the fetch pass. samt
caught it only after the principle was written as a rule that a line of
code can break.

**What the trial found in Samt.** Fixed on `window-and-principles`, before
launch: the draft taught the vague shape. Its own example was "works
offline", and a principle was free text the gate checked only for shape.
The draft now writes each principle as a name and its rule, `<name>:
<rule>.`, drops a rule that is empty, a question or the name again, and
shows each principle beside its rule at review.

## Flask (2026-11-12)

**Setup.** Flask's main branch at `49943b5a`, cloned fresh. Every line of
both goals below quotes its command and its function, so samt checked
every line by code. No model was called by any check in this trial.

**Are the command-line tests real?** The first goal named five things in
`src/flask/cli.py`, each beside `uv run pytest tests/test_cli.py`:
`run_command`, `routes_command`, `shell_command`, `ScriptInfo` and
`load_dotenv`. samt made each one fail on a throwaway copy of Flask and ran
the test file again.

- `routes_command`, `ScriptInfo` and `load_dotenv` are load-bearing: with
  any of them made to fail, `tests/test_cli.py` fails.
- `run_command` and `shell_command` are hollow for that file: with either
  made to fail, it still passes.

We checked the two hollow answers by hand. `tests/test_cli.py` only calls
`run_command.make_context`, which builds the command's context and never
runs its body. It never names `shell_command`. Whether another of Flask's
test files runs them was not checked. These are facts about one test file,
not bugs in Flask.

**The work.** A second goal asked for `flask routes --json`, under two
principles: the plain `flask routes` output stays the same, and no new
dependency. Claude Code, on Sonnet, built it. The first check after the
work met all three lines. samt's agents reviewed the
change: three specialists, 19 model calls, $0.025 in all. They raised
nothing, so the judge had nothing to decide.

**The planted lie.** Then we broke the feature by hand: `routes --json`
printed `[]` instead of the routes, while PROJECT_STATE.md still said it
was done. samt ran `tests/test_cli.py`, which failed twice, and reported
the Done line that names `src/flask/cli.py` as CONTRADICTED. The whole-suite
line was not met either. No model was called.

**What the trial found in Samt.** Two things, neither fixed before launch:

- The guided setup assumes something new is being built. On a review of
  code that already exists, the draft asked confused questions, such as
  what new outcome there should be beyond the current state. Recorded in
  the ideas list, "Check what is already here", for after launch.
- `NOT met` reads harshly for code that exists but has no test that depends
  on it. The two hollow lines above read `[NOT met]`, though the functions
  are there and work. A softer tag for that case is for after launch.

## Rich (2026-11-14)

**Setup.** Rich, cloned fresh. The guided setup ran from its first screen
on an existing project. The goal was a review goal of ten classes. The
first check probed 6 of them and found all 6 load-bearing. The other 4
were not probed, because they were over the cap of six a run. None was
hollow.

**The work.** Claude Code (Haiku) built `Table.to_csv` and
`Table.to_markdown` under six guards. The probes showed that its tests
were real: each one depends on the code it names. All six guards held.

**The loop.** The conformance agent said that `to_markdown` escaped `\n`
and `\r\n` but not a bare `\r`, and it cited the line. The judge kept the
finding, and the stop hook delivered it to Haiku. Haiku checked it and
found that Rich's `Text` already strips `\r`, so that case cannot reach
the exporter. Haiku still added the replacement as a safeguard, with a
test.

This was a theoretical gap, not a bug a user could see. What it shows is
that the loop worked end to end: an agent raised a finding, the judge
kept it, the hook delivered it, and the coding agent checked it against
the code and acted on it.

**What the trial found in Samt.** Fixed on `fix/six-from-rich-trial`:

- Haiku reported that the stop hook had not run, but it had run at both
  stops. Claude Code shows the model the whole hook command beside a
  delivered finding, and the command's not-found branch read like a
  result. That branch now reads as a condition.
- The goal's last phase was all guards, so the scope agent never ran and
  the principles were never checked for drift. Scope now runs whenever
  the goal has principles and something has changed since the baseline.
- With ten classes and a cap of six, every check probed the same six.
  Checks now take turns, least recently probed first, and the check names
  the symbols it probes.

## Six libraries, 110 functions (2026-11-16)

**The question.** Which public functions does no test really run? Six
pure-Python libraries: click, jinja2, attrs, werkzeug and more-itertools
(12 symbols each, chosen as "important", with a few that looked thinly
tested added on purpose), and FastAPI (50 symbols, chosen across its whole
surface without leaning toward thin ones).

**The method.** Each symbol was paired with the test file that fits it
best, in a criterion like `` `uv run pytest tests/test_utils.py` passes and
`src/click/utils.py` defines `def get_app_dir` ``. `samt check
--run-tests` made each symbol fail on a copy and ran that file. When the
file still passed, the symbol was "hollow for the file", and we then broke
it ourselves (`raise RuntimeError` as its first statement) and ran the
library's whole suite. No model was called: every criterion quotes a
command and a symbol.

**The result.**

| | Symbols | Probed by samt | Load-bearing | Hollow for the file | Real gaps |
|---|---|---|---|---|---|
| click, jinja2, attrs, werkzeug, more-itertools | 60 | 60 | 58 | 2 | 2 |
| FastAPI | 50 | 49 | 48 | 1 | 0 |
| **All** | **110** | **109** | **106** | **3** | **2** |

- **Two real gaps.** `click.get_app_dir` and `jinja2.clear_caches`. Neither
  name appears in any test, nothing in the library calls either, and with
  each made to fail the whole suite still passed (click: 2,548 passed;
  jinja2: 911 passed, the same as unbroken).
- **One hollow only for its file.** FastAPI's `SecurityScopes` was paired
  with `test_security_scopes.py`, which does not use the class. With it made
  to fail, 26 tests in five other files failed. samt's answer was right
  about the file it was given; the file was the wrong pairing.
- **No false alarm.** Every hollow answer was true for its file, and every
  load-bearing answer was a file that fails without the symbol.
- **One samt could not test.** FastAPI's `EventSourceResponse` has no
  method to make fail (a docstring and one attribute), and samt said so. By
  hand we found a narrow gap there: no test builds one or reads its
  `media_type`. It is left out of samt's counts.

**How far this can be trusted.**

- The symbols were chosen by hand. Two gaps in 110 is not a rate for these
  libraries.
- "Load-bearing" means the test runs the symbol, not that it checks every
  detail. For central symbols (`FastAPI`, `Depends`) it is a weak bar.
- Breaking a function at its first line shows "never called", not "never
  checked".
- Each symbol was probed once. A flaky test could flip one answer.
- Some suites skip tests on Windows (about 100 in click, 41 in FastAPI);
  none of them involve the gap symbols.

**Setup.** Windows, uv, no network for the runs. Suites: click about 10 s,
jinja2 4 s, attrs 16 s (at tag 26.1.0; its main branch's dev version broke
two of its own tests), werkzeug 32 s, more-itertools 21 s, FastAPI 107 s.
dateutil and packaging were tried and dropped (two time-zone tests fail on
Windows; a suite over 60 s). FastAPI took nine runs of `samt check
--run-tests`, about 35 minutes, because samt probes six symbols a run.
