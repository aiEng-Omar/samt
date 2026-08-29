# Samt

**Where am I relative to my goal, and what is the next step?**

Samt compares a project's actual state against a phased goal file and reports the
current phase, what is done and what remains — backed by evidence from the code,
never by claims alone.

*The model proposes, the code judges.* An LLM proposes claims with machine-checkable
evidence; a pure-Python verifier checks each one against the disk and issues the
verdict. The model never issues one.

*Samt* (السَّمْت) is the Arabic root of "azimuth" — the exact angle between where you
are and where you are heading.

## Install and run

```sh
uvx samt              # in the project you want a report on
uvx samt ../other     # or point it somewhere
uvx samt --json       # the same report as data
```

Samt reads two files from the project root.

**`FINAL_RESULT.md`** — the goal, as phases with observable acceptance criteria:

```markdown
## Phase 1 — Storage
- src/todo/store.py defines class Store with an add method
- `pytest tests/` passes
```

**`PROJECT_STATE.md`** — the claimed state, in five sections: `Current phase`,
`Done`, `Structure notes`, `Next step`, `Protected rules`.

Both formats are deliberately tiny — a phase should take two lines to write.

## Configuration

| Variable | |
|---|---|
| `OPENROUTER_API_KEY` | **Required.** Your key from [openrouter.ai/keys](https://openrouter.ai/keys). |
| `SAMT_MODEL` | Optional. Default `openai/gpt-4.1-mini`; any OpenRouter model with strict function calling. |

Export them, or put them in a **`.env`** in the project root so a key is set once
instead of in every shell:

```sh
cp .env.example .env    # then paste your key into .env
```

- A variable already exported in your shell **always wins** over `.env`.
- Samt reads **only the two names above** from `.env`. Every other line is ignored,
  so a project's own `.env` can be left exactly as it is.
- A missing `.env` is the normal case, not an error.
- `.env` is gitignored — never commit it. `.env.example` is the committed template.
- No `.env` can make Samt run commands: that needs `--run-tests` on the command line.

## Verdicts

| | |
|---|---|
| `VERIFIED` | Evidence exists on disk and matches. |
| `UNVERIFIED` | Evidence is missing, does not match, or could not be checked. |
| `CONTRADICTED` | `PROJECT_STATE.md` says done, the disk says otherwise. |

`CONTRADICTED` is the point of the tool: it exposes false success. It is printed
first, quoting the "Done" line it contradicts.

## Evidence

Every claim must carry evidence of a declared type — a claim with free text or no
evidence is rejected by the schema before verification starts.

| type | the verifier checks |
|---|---|
| `file_exists` | the path exists on disk |
| `contains` | the file contains a given string or symbol |
| `test_passes` | the command runs to exit code 0 — **only under `--run-tests`** |

### `--run-tests`

Off by default. With it, Samt runs the test commands your `FINAL_RESULT.md` names,
so a criterion like ``` `pytest tests/` passes ``` can actually be met:

```sh
uvx samt --run-tests --timeout 300
```

The command must be quoted word for word from the criterion it belongs to, must
start with a known test runner, is run as argv with no shell, inside the project
root, with your credentials stripped from the child, and its whole process tree is
killed at the timeout.

Even so: **running a project's tests runs the project's code** — `conftest.py`,
`pretest` scripts, `build.rs`, dependency installs. Those layers bound what the
*model* can make Samt do, not what a hostile repository can. Pass `--run-tests`
only for a project you trust as much as if you typed the command yourself.

A command that could not be run — no runner, binary missing, timed out, `No module
named …` — is `UNVERIFIED`, never `CONTRADICTED`. Not knowing is not proof of a lie.

## Exit codes

| | |
|---|---|
| `0` | a report was produced, nothing contradicted |
| `1` | a report was produced, at least one claim `CONTRADICTED` |
| `2` | no report: a missing input file, no credentials, a provider failure |

## Development

```sh
uv sync
uv run pytest          # offline; no test ever calls a live model
uv run samt .          # Samt on itself
```

Tests replay recorded model responses from `tests/fixtures/`. `tests/golden/` holds
seven sample projects with pinned reports, two of which plant a false claim that
must come out `CONTRADICTED`.

See `CLAUDE.md` for the rules this project is built to.
