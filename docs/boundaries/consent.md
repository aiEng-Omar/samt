# The consent boundary (`samt setup`, `samt pause`, `trust.py`, `ledger.py`)

Every "may Samt spend money, run code or act on its own" answer used to be a
typed flag on one command (`--run-tests`, `--report`, `--verify`, `--run`).
`samt setup` records the answer once per project, outside the repo, and every
command reads it. Three modes, chosen once and changed by re-running setup:

- **Manual** — only the always-on protections; every check is typed.
- **Balanced** — free checks run on their own (watch on save, at launch, the
  hooks); anything that runs code or costs money is typed.
- **Automatic** — everything runs on its own, within a daily spend limit.

Setup asks the mode, whether to run the project's tests, whether to install
the hooks (not asked in Manual — a hook is an automatic check), and a daily
spend limit (required for Automatic). `samt pause [ROOT|--all]` stops
everything automatic until `samt resume`. What each mode does:

| action | Manual | Balanced | Automatic |
|---|---|---|---|
| typed at a terminal: `samt .`, `shift+r`, `shift+c`, `samt doctor`'s probe | runs, price announced, recorded | same | same; a notice when the day's limit is reached, never a block |
| a model call from a process with no terminal: `samt .` in a script or an agent's shell, MCP `report`, doctor's probe off a tty | refused, exit 2, nothing spent, the reason and how to allow it on stderr | refused the same way | runs when the ledger allows; held with the reason otherwise |
| `test_passes` on a typed run | `--run-tests` typed or the setup answer | same | same |
| load-bearing probes | on a full run where commands may run, for each paired line whose command came out VERIFIED; the extra runs are said before they start | same | same |
| sealed tests | run on a copy wherever commands may run; where they may not, the criterion is `[not run: pass --run-tests]` | same | same |
| probes and sealed tests during a re-check | `shift+c`: sealed tests re-run when consented, the last full run's probe results carried | on save: both carried, and the header says so | on save: sealed tests re-run when consented, probe results carried |
| `samt seal`: draft, show, run, remove | typed at a terminal; refused off one | same | same |
| `samt . --deep`: an investigation, up to `deep.Budget` | typed at a terminal: runs, priced before the first call; off one: refused, exit 2, nothing spent | same | off a terminal: runs while the ledger allows, asked again before every call |
| free check on save | no (the header says `shift+c`); the one read at launch that draws the screen happens in every mode | yes | yes |
| commands during an on-save recheck | — | not re-run: the last look's command results are carried and the header says so | re-run when consented |
| pre-commit and Stop hook, if installed | free check only | free check only | free check, then a full run when allowed |
| a new proposal in watch without a keypress | never | never | once after the launch check, then after a check that followed a change, at most once per `watch.AUTO_INTERVAL`, when the ledger allows |
| paused | — | nothing automatic; the footer and stderr say `samt resume` | same |

The nine protections that hold in every mode are in CLAUDE.md, "The consent boundary's nine protections".

Spend is **the provider's reported cost** (OpenRouter's `usage.cost`,
requested with `usage.include`), never tokens times a price table: a table
drifts, and a wrong table under a hard limit is worse than no limit. A call
the provider did not price is recorded with `cost: null`, and one such call
stops automatic paid work for the rest of the local calendar day, with the
reason on screen. Only OpenRouter's row of the providers table sends a
price, and `ledger.allowed` knows it before the call: on any other row —
OpenAI, Anthropic, Gemini, xAI, DeepSeek, Mistral, Groq, a local server —
automatic paid work is refused *before* the day's first call, not after it,
since that call would be made under a limit it could never count toward.
The refusal says so and that a typed price is planned (the plan's piece 2);
a run typed at a terminal still goes, with a note. Every door asks the
same question with the same argument: `samt .`, the pre-commit, the MCP
`report` tool, the window's automatic proposal, the doctor's probe. `--run-tests` typed does exactly what it always did; the setup
answer can add a standing yes and never a no. Consent is read once at launch
beside the flag (the MCP server and the window capture both then), and
re-read only before an automatic action.

**Non-interactive use never prompts and never hangs.** Two tests, each for
its own question: a tty on both stdin and stdout (`setup.interactive`) says
whether Samt may ask; a tty on stdin (`setup.terminal`) says whether a
person typed the command (protection 8). Without the first, `samt setup`
may only *lower* consent — a lower mode, a lower limit, run-tests off,
hooks off — each as a flag, and a flag left out keeps the current answer;
raising anything (a higher mode, a higher limit, a limit where there was
none, run-tests on, hooks on, `samt resume`) needs a terminal, and the
refusal names every raise at once with nothing written (`setup.raises`).
So an agent cannot run `samt setup . --mode automatic --limit 100` and grant
itself a budget, and a first entry off a terminal can only be Manual.
`samt init` prints the next step instead of offering setup; no other command
ever asks anything. Without the second, a model call is an automatic action: refused
in Manual and Balanced with the reason, held by the ledger in Automatic. A
folder with no entry is Manual, so CI runs nothing and spends nothing.

`trust.py` and `ledger.py` import no LLM SDK, not the proposer and not the
verifier; `setup.py` imports them and `hooks.py`, and nothing that reaches a
model. The two features whose only purpose was a paid action behind a typed
flag were retired with this boundary: `samt sync --report` (its fences are
still stripped by the loader forever and removed by the next `samt sync
--write`) and `samt hooks --install --verify` (the pre-commit is one script
in every mode, `samt hooks --pre-commit`, and the mode decides).
