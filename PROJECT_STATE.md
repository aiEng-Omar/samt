# PROJECT_STATE — Samt

## Current phase
Phase 3 — the rest of the pipeline. Two of its pieces, `snapshot.py` and
`proposer.py`, are in: `uv run pytest` — 185 passed, 7 skipped. The skips: 2
symlink tests (this machine cannot create symlinks), 4 replay tests and the
recorder in `tests/test_proposer.py`, all waiting on
`tests/fixtures/proposer_response.json`, which has not been recorded yet —
`SAMT_RECORD=1 uv run pytest tests/test_proposer.py -k record -s` writes it with
one live call through OpenRouter (`OPENROUTER_API_KEY` set; `SAMT_MODEL`
overrides the default `openai/gpt-4.1-mini`). Phase 3's own acceptance
criterion is `pytest tests/golden/`,
which does not exist yet, so Phase 3 is UNVERIFIED by the product's own
standard until the remaining pieces land.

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
- `tests/test_models.py`, `tests/test_loader.py`, `tests/test_verifier.py`,
  `tests/test_snapshot.py`, `tests/test_proposer.py` — 20 + 29 + 32 + 55 + 56
  tests. Evidence: `uv run pytest` — 185 passed, 7 skipped, offline.
Still missing from Core: the recorded fixture, report.py, cli.py, tests/golden/.

## Structure notes
src-layout: package at `src/samt/` (`__init__.py`, `models.py`, `loader.py`), built
by `uv_build`, entry point `samt = samt:main` — still points at the `__init__.py`
stub, will need to move to `samt.cli:main` in Phase 3. Tests at `tests/`, flat, no
`conftest.py` and none needed: the project is installed editable into `.venv`, so
`import samt` resolves. No `[tool.pytest.ini_options]` section exists.
`test_loader.py` uses this repo's own FINAL_RESULT.md as its fixture, so editing
that file's phases will fail the suite — that is intended.
Input files are read as `utf-8-sig`; note for `report.py` that the Windows console
codepage mangles em dashes on stdout even though the parsed data is correct.
`snapshot.py` emits forward-slash paths on every platform, matching how the
verifier normalises before comparing, so snapshot paths and evidence paths are
the same strings on Windows. Its caps live in `Limits`, not in constants, so a
test can prove truncation without building a huge tree.
The CONTRADICTED join reads paths out of "Done" bullets, so a bullet must state
what *is* done: a bullet naming a file in order to say it is missing would produce
a false CONTRADICTED. Free text in the Done section is not parsed as an item, so
the "Still missing from Core:" line above is safely invisible to the join.

## Next step
Record the proposer fixture (one live call, command above), then pin the
CONTRADICTED assertion in `test_recorded_claims_flow_through_the_verifier` to
whatever the model actually claimed about the planted `src/app/report.py`.
Then `report.py` (human output + `--json`; group `ClaimResult`s by
`claim.phase`/`claim.criterion`), `cli.py` (one command, and the entry point
moves off the `__init__.py` stub), and `tests/golden/` with 5 sample projects
including the planted false claim — `tests/test_proposer.py::sample_project`
is the first of them in miniature.

## Protected rules
Non-negotiables, evidence types table, verdict names, scope boundaries: see CLAUDE.md.
Never change without explicit approval.
