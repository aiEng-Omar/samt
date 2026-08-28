# PROJECT_STATE — Samt

## Current phase
Phase 3, complete by the product's own standard (2026-08-28): `tests/golden/`
holds the 5 sample projects, each with its own recorded proposer response,
and `uv run pytest tests/golden` passes offline — 16 passed, 5 skipped (the
opt-in recorders). The planted project comes out CONTRADICTED, exit 1. Whole
suite: `uv run pytest` — 310 passed, 8 skipped (2 symlink tests this machine
cannot run, 6 opt-in recorders). What the five pinned reports say: `fresh` —
Verified 0, three guessed `contains` claims dropped, 1.2 `[unchecked]`;
`complete` — "Goal reached", no `Next:` line; `midway` — current phase 2 of 3,
the missing `export.py` UNVERIFIED not CONTRADICTED because no Done line
claims it; `unverifiable` — 2.2 `[unverifiable in v1]`, `Next: nothing
checkable in v1`, the README guess `'fetch'` pruned with a stderr warning
while 1.2 still comes out `[met]` on `file_exists README.md` alone (the known
v1 limit: present file, unchecked content — the other outcome, `[unchecked]`
when the model offers only the guess, is what `tests/test_cli.py`'s honest
fixture pins); `planted` — `CONTRADICTED 1`, the Done line quoted verbatim.
Four live `uv run samt .` runs on this repo earlier the same day shaped the
gates (verdict-leak quoting, pruning of guessed `contains`, `command_shaped`)
— see their Done bullets; this repo's own goal states pytest results, so its
report is honestly `Current phase: 1 of 3`, all `[unverifiable in v1]`. Known
limit that remains: a statement can say more than its evidence checked — the
verdict is about the evidence, the statement is the model's prose.

## Done
- `pyproject.toml`, `.python-version` — Python 3.12, deps declared (openai, pydantic, typer, pytest)
- `src/samt/__init__.py` — package with a `main()` stub that prints a greeting
- `CLAUDE.md`, `FINAL_RESULT.md` — rules and the 3 Core phases
- `src/samt/models.py` — `Verdict` (3 members), `FileExistsEvidence` / `ContainsEvidence`
  joined by a discriminated union on `type`, and `Claim` with `evidence` required
  (no default, `min_length=1`). Plus the parsed-document models `Phase`,
  `ProjectState`, `Inputs`. All models are `extra="forbid"` + `frozen`.
- `src/samt/loader.py` — `load(root)` reads both input files and returns `Inputs`;
  `parse_final_result` / `parse_project_state` are pure text functions. One bullet
  rule for both files (`- ` starts an item, an indented line continues it, a blank
  line ends it, anything else is section free text). `LoaderError` on a missing or
  empty file, zero phases, a phase with no criteria, or a missing state section.
  Imports no LLM SDK — a test asserts it.
- `src/samt/verifier.py` — `verify(claims, state, root)` and `verify_claim(...)`.
  Checks `file_exists` and `contains` against disk and issues all three verdicts.
  Conjunction: every piece of evidence must pass for VERIFIED. CONTRADICTED when a
  failed claim's evidence path is named by a `PROJECT_STATE.md` "Done" bullet — the
  join is component-wise on paths, made in pure Python, never from model output.
  Evidence paths are untrusted: absolute paths, `..` climbs and escaping symlinks
  are failed checks, not file reads. Imports only `re`, `pathlib` and `samt.models`;
  a test asserts neither the LLM SDK nor `samt.proposer` is reachable.
- `src/samt/models.py` — added `EvidenceCheck` and `ClaimResult`. A validator pins
  `contradicted_item` to the verdict in both directions.
- `src/samt/snapshot.py` — `take(root, limits)` walks the project breadth-first
  and returns a `Snapshot`: file paths plus, for Python files, module-level
  functions and classes and the methods on those classes. Never file contents.
  `render(snapshot)` formats it as flat relative paths with symbols written the
  way they appear in the source (`def load`, `class Verdict`), so a `contains`
  claim can quote one verbatim. Size is capped six ways (depth, files, entries
  per directory, outlined files, symbols per file, bytes worth parsing) and every
  cap that fires appends a note carried in the output. Dependency directories,
  caches and build output are pruned by name before descending — no `.gitignore`
  is read, so a plain folder works. Nothing inside the walk raises; only an
  unwalkable root does, as `SnapshotError`. Imports only `ast`, `collections`,
  `pathlib` and `samt.models`; a test asserts no SDK is reachable.
- `src/samt/models.py` — added `Symbol`, `FileEntry`, `Limits` and `Snapshot`.
  Caps are a model rather than constants so truncation is testable with
  `max_files=2` instead of two thousand real files.
- `src/samt/models.py` — `Claim` gained `phase` and `criterion` (1-based, `ge=1`),
  so a report can count criteria per phase. Range against the real goal is the
  proposer's check, not the schema's.
- `src/samt/proposer.py` — `propose(snapshot_text, inputs, client=None, model=None)`
  makes one chat-completions call to OpenRouter (`openai` SDK, `base_url`
  override) with a single strict function, `propose_claims`, forced by
  `tool_choice` and routed only to providers that support both
  (`provider.require_parameters`). The parameter schema is generated from
  `Claim` by `tool_schema()` and reduced to strict-mode keywords by `_strict`.
  `build_request` is provider-neutral, pure and byte-stable;
  `chat_completion_body` puts it in wire shape; `make_client` is the one place
  `OPENROUTER_API_KEY` is read and refuses before any client exists; `_send` is
  the only function that touches the SDK and turns every SDK error — plus
  OpenRouter's errors-inside-a-200 — into a `ProposerError` without chaining
  it (the SDK exception holds the `Authorization` header). `parse_proposal`
  re-validates with Pydantic, then rejects `phase`/`criterion` outside the goal
  and any statement containing a verdict name. Model: `SAMT_MODEL`, default
  `openai/gpt-4.1-mini`. The prompt never says "json" or names a verdict —
  tests assert both. Never reads the project disk; never imports
  `samt.verifier` — a test asserts it.
- `src/samt/models.py` — added `CriterionReport`, `PhaseReport` and `Report`:
  containers for what the report renders, no logic. `Report.schema_version`
  (1) is the contract with `--json` consumers; `Report.contradictions` repeats
  every CONTRADICTED result at the top level so a hook need not walk `phases`.
- `src/samt/report.py` — `build(results, inputs)` folds `ClaimResult`s into a
  `Report`; `render_text(report)` and `render_json(report)` print that one
  object, so text and JSON cannot disagree. The fold: a criterion is met when
  it has at least one claim and every claim on it is VERIFIED (no claims =
  "unchecked", not met); a phase is complete when all its criteria are met;
  the current phase is the first incomplete one in FINAL_RESULT.md order, and
  the next step is its first unmet criterion. `PROJECT_STATE.md`'s own
  "Current phase" text is quoted beside the derived answer, never used. Every
  CONTRADICTED result is printed before any phase, with the Done line quoted
  verbatim and the failing checks listed; the word appears nowhere in the
  output when there was none. A claim outside the goal raises `ValueError`.
  Imports only `json`, `re` and `samt.models`; a test asserts neither the SDK
  nor any other pipeline stage is reachable from it.
- `src/samt/cli.py` — `samt [ROOT] [--json]`, one Typer command, no
  subcommands, no completion options. Runs `load` → `snapshot.take`/`render`
  → `propose` → `verify` → `report.build` → `render_text`/`render_json`.
  Exit codes: 0 no contradiction, 1 at least one CONTRADICTED, 2 no report
  (`LoaderError` / `SnapshotError` / `ProposerError`, and any other exception —
  a crash exits 2 with its traceback on stderr, so a hook never mistakes a bug
  for a lie). Stdout carries the report only; every message goes to stderr
  prefixed `samt:`. `_utf8()` reconfigures stdout and stderr to UTF-8 where
  the stream allows it. `pretty_exceptions_show_locals=False`, because
  Typer's default would print the proposer's locals, SDK client included.
- `src/samt/__init__.py`, `pyproject.toml` — the greeting stub is gone; the
  console script is `samt = "samt.cli:main"`.
- `tests/test_proposer.py` — `test_recorded_claims_flow_through_the_verifier`
  now asserts the planted `src/app/report.py` claim is CONTRADICTED and names
  the Done line verbatim; the pre-recording `if planted:` escape hatch is gone.
- `tests/test_cli.py` — 17 tests through `typer.testing.CliRunner`. The real
  `propose` runs; only `proposer.make_client` is swapped for the fake client
  loaded with the recorded fixture, and `OPENROUTER_API_KEY` is removed for
  every test. Two projects share the fixture: the planted one exits 1, the
  same project with the lie made true exits 0.
- `src/samt/proposer.py` — the verdict-leak gate tolerates quoting: a verdict
  word in a statement is a leak unless the acceptance criterion the claim is
  attached to uses that same word (`_verdict_leak`, a set difference — per
  word, per criterion, no grammar heuristic). Under every criterion that
  never names a verdict the gate is unchanged. Known, pinned cost: under a
  criterion that says VERIFIED, "x is VERIFIED" passes; harmless to the
  verdict, which the verifier decides and the report prints beside it.
- `src/samt/proposer.py` — one bad claim no longer kills the run.
  `parse_proposal` checks the envelope (exactly `claims`, non-empty list)
  all-or-nothing, then each claim on its own — schema, range, leak — and
  returns `Proposed(claims, rejected)`; `propose` returns the same. Only a
  proposal with no usable claim is a `ProposerError`, naming every reason.
  `cli.py` prints `samt: warning: dropped claim N of M: <reason>` on stderr
  per rejection; the exit code comes from the report alone.
- `tests/test_cli.py` — `use_client()` patches `make_client` through the
  globals of the `propose` that `samt.cli` bound, because
  `test_importing_the_proposer_pulls_in_no_verifier` pops `samt.proposer`
  from `sys.modules` and re-imports it; patching the module attribute made
  the CLI tests fail whenever `test_proposer.py` ran first.
- `src/samt/snapshot.py` — `symbols_by_path(text)` reads a rendered snapshot
  back into `{path: {symbol lines}}`; a test round-trips it against `take` +
  `render`. It is the proposer's gate on `contains` evidence.
- `src/samt/proposer.py` — guessed evidence never reaches the verifier. A
  `contains` text must be a symbol the outline lists under that exact path,
  as the line (`def check`) or its bare name (`check`); anything else — a
  substring, a symbol from another file, prose from the goal or the state
  file — is a guess about content the model never saw. Guessed evidence is
  pruned from the claim (`Proposed.pruned`), a claim with nothing left is
  dropped with the guessed strings in its reason; `file_exists` is never
  pruned, since a missing path is how a false Done line gets caught. The
  prompt says so too. `parse_proposal` now takes the snapshot text.
- `src/samt/report.py`, `src/samt/models.py` — command-shaped criteria are
  `[unverifiable in v1]` and never met. Detection is `command_shaped()`: a
  closed list of runner phrases (`pytest`, `uv run`, `npm test`, `cargo
  test`, `exit code`, ...) matched as whole words; multi-word phrases so
  `make`/`go`/`run` alone never fire, lookarounds so `pytest-cov` and
  `tox.ini` do not. `CriterionReport.verifiable` (default True, JSON schema
  still 1). Such a criterion blocks its phase; `Next:` skips it and says
  "nothing checkable in v1" when the phase has only those; the header lists
  them. Its claims are still printed as facts.
- `src/samt/cli.py` — one stderr warning per pruned evidence
  (`claim N of M: dropped contains evidence 'x' in path`) and per dropped
  claim, in claim order.
- `tests/` — 297 tests across `test_models`, `test_loader`, `test_verifier`,
  `test_snapshot` (59), `test_proposer` (75), `test_report` (62), `test_cli`
  (19). Evidence: `uv run pytest` — 294 passed, 3 skipped, offline. The live
  defects are tests: the fabricated `import pathlib` claim against
  `render(take(<this repo>))`, and this repo's three criteria as
  `command_shaped` payloads.
- `tests/golden/` — the 5 sample projects (`fresh`, `complete`, `midway`,
  `unverifiable`, `planted`), each a complete Samt input run in place by the
  CLI; `tests/fixtures/golden/<name>.json` the recorded response per project
  (`SAMT_RECORD=1 uv run pytest tests/golden -k record -s`, 5 live calls);
  `tests/golden/expected/<name>.txt` and `.json` the exact stdout, compared
  line-wise (`SAMT_GOLDEN_UPDATE=1 uv run pytest tests/golden` rewrites them,
  review by `git diff`). `tests/golden/test_golden.py` — 21 tests: the 10
  exact-report comparisons, 5 intent tests that hold independently of the
  expected files (so a recording that missed the point fails even after an
  update), one guard that only `unverifiable` 2.2 is `command_shaped`, and the
  5 recorders. Criteria are written as file and symbol evidence on purpose;
  honest gaps are missing files, never missing symbols (a present file with
  the symbol absent is `[met]` on `file_exists` — see the ideas list).

## Structure notes
src-layout: package at `src/samt/`, built by `uv_build`, entry point
`samt = samt.cli:main`. Tests at `tests/`, no `conftest.py` and none
needed: the project is installed editable into `.venv`, so `import samt`
resolves, and pytest puts `tests/` on `sys.path`, so `test_cli.py` imports the
sample project and fake client from `test_proposer.py`. `tests/golden/` is the
one subdirectory, made a package by an empty `__init__.py` so pytest's prepend
import mode still puts `tests/` (the first parent without an `__init__.py`)
on `sys.path` for it — module `golden.test_golden` — and it imports the same
helpers. Inside the sample project roots: no `test_*.py` or `conftest.py`
(pytest would collect them), no directory named in `snapshot.SKIP_DIRS`, no
empty directory (git would not keep it and a clone would snapshot
differently), ASCII text only; fixtures and expected reports live outside the
roots so the snapshot the model saw is only the project. No
`[tool.pytest.ini_options]` section exists. Typer 0.27 vendors Click as
`typer._click`; `typer.testing.CliRunner` exposes `stdout` and `stderr`
separately, which the CLI tests rely on.
`test_loader.py` uses this repo's own FINAL_RESULT.md as its fixture, so editing
that file's phases will fail the suite — that is intended.
Input files are read as `utf-8-sig`. `report.py`'s own vocabulary is ASCII;
user text passes through untouched, and `cli.py` reconfigures stdout and
stderr to UTF-8 so the Windows console codepage cannot mangle it (`--json` is
ASCII-escaped regardless). `report.build` raises `ValueError` for a claim
outside the goal; `cli.py`'s catch-all turns that into exit 2 with a traceback.
`snapshot.py` emits forward-slash paths on every platform, matching how the
verifier normalises before comparing, so snapshot paths and evidence paths are
the same strings on Windows. `render`'s grammar is load-bearing twice: the
model quotes it, and `symbols_by_path` parses it back to gate `contains`
evidence — change one, change the other, and the round-trip test will say so. Its caps live in `Limits`, not in constants, so a
test can prove truncation without building a huge tree.
The CONTRADICTED join reads paths out of "Done" bullets, so a bullet must state
what *is* done: a bullet naming a file in order to say it is missing would produce
a false CONTRADICTED. Free text in the Done section is not parsed as an item, so
a note written there is invisible to the join.

## Next step
Core acceptance is the developer's call: read the five reports in
`tests/golden/expected/` against their projects and confirm each verdict is
the right one. After acceptance, Phase 2 in CLAUDE.md order: auto-update of
PROJECT_STATE.md from the snapshot (the original pain), then `test_passes`
evidence — which is also what would make command-shaped criteria like this
repo's own checkable — then Git-aware accuracy and prompt caching.

## Protected rules
Non-negotiables, evidence types table, verdict names, scope boundaries: see CLAUDE.md.
Never change without explicit approval.
