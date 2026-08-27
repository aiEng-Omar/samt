# PROJECT_STATE — Samt

## Current phase
Phase 1 — Claim/evidence contracts and input parsing. Its acceptance criterion now
passes: `uv run pytest tests/test_models.py tests/test_loader.py` — 46 passed.
Phase 2 — the verifier — has not started.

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
- `tests/test_models.py`, `tests/test_loader.py` — 17 + 29 tests.
  Evidence: `uv run pytest` — 46 passed, offline.
Still missing from Core: snapshot.py, proposer.py, verifier.py, report.py, cli.py.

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

## Next step
Phase 2 — write `src/samt/verifier.py`: check `file_exists` and `contains` evidence
against disk and return VERIFIED / UNVERIFIED, with CONTRADICTED when a
`PROJECT_STATE.md` "Done" item fails its check. Plus `tests/test_verifier.py`,
including a test that importing the verifier pulls in no LLM SDK.

## Protected rules
Non-negotiables, evidence types table, verdict names, scope boundaries: see CLAUDE.md.
Never change without explicit approval.
