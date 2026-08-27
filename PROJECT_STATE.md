# PROJECT_STATE — Samt

## Current phase
Phase 2 — the verifier. Its acceptance criterion now passes:
`uv run pytest tests/test_verifier.py` — 32 passed, 1 skipped (the symlink-escape
test, which needs symlink creation privileges this machine does not grant).
Phase 3 — snapshot, proposer, report, cli — has not started.

## Done
- `pyproject.toml`, `.python-version` — Python 3.12, deps declared (anthropic, pydantic, typer, pytest)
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
  Imports nothing from the Anthropic SDK — a test asserts it.
- `src/samt/verifier.py` — `verify(claims, state, root)` and `verify_claim(...)`.
  Checks `file_exists` and `contains` against disk and issues all three verdicts.
  Conjunction: every piece of evidence must pass for VERIFIED. CONTRADICTED when a
  failed claim's evidence path is named by a `PROJECT_STATE.md` "Done" bullet — the
  join is component-wise on paths, made in pure Python, never from model output.
  Evidence paths are untrusted: absolute paths, `..` climbs and escaping symlinks
  are failed checks, not file reads. Imports only `re`, `pathlib` and `samt.models`;
  a test asserts neither the Anthropic SDK nor `samt.proposer` is reachable.
- `src/samt/models.py` — added `EvidenceCheck` and `ClaimResult`. A validator pins
  `contradicted_item` to the verdict in both directions.
- `tests/test_models.py`, `tests/test_loader.py`, `tests/test_verifier.py` —
  17 + 29 + 32 tests. Evidence: `uv run pytest` — 78 passed, 1 skipped, offline.
Still missing from Core: snapshot.py, proposer.py, report.py, cli.py.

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
The CONTRADICTED join reads paths out of "Done" bullets, so a bullet must state
what *is* done: a bullet naming a file in order to say it is missing would produce
a false CONTRADICTED. Free text in the Done section is not parsed as an item, so
the "Still missing from Core:" line above is safely invisible to the join.

## Next step
Phase 3 — the rest of the pipeline: `snapshot.py` (file tree + symbol outline),
`proposer.py` (Anthropic SDK, claims proposed via tool-use schema, no judging),
`report.py` (human output + `--json`), `cli.py` (one command), and
`tests/golden/` with 5 sample projects including the planted false claim.

## Protected rules
Non-negotiables, evidence types table, verdict names, scope boundaries: see CLAUDE.md.
Never change without explicit approval.
