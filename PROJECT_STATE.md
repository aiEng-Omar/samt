# PROJECT_STATE — Samt

## Current phase
Phase 1 — Claim/evidence contracts and input parsing. In progress (contracts done,
parsing not started). Phase 1 stays UNVERIFIED: its acceptance criterion also names
`tests/test_loader.py`, which does not exist yet.

## Done
- `pyproject.toml`, `.python-version` — Python 3.12, deps declared (anthropic, pydantic, typer, pytest)
- `src/samt/__init__.py` — package with a `main()` stub that prints a greeting
- `CLAUDE.md`, `FINAL_RESULT.md` — rules and the 3 Core phases
- `src/samt/models.py` — `Verdict` (3 members), `FileExistsEvidence` / `ContainsEvidence`
  joined by a discriminated union on `type`, and `Claim` with `evidence` required
  (no default, `min_length=1`). All models are `extra="forbid"` + `frozen`.
  Evidence: `uv run pytest tests/test_models.py` — 17 passed.
- `tests/test_models.py` — asserts a Claim with no evidence raises ValidationError
  (`missing`), an empty evidence list is rejected (`too_short`), and an unknown
  evidence type is rejected (`union_tag_invalid`).
Still missing from Core: loader.py, snapshot.py, proposer.py, verifier.py, report.py, cli.py.

## Structure notes
src-layout: package at `src/samt/` (`__init__.py`, `models.py`), built by `uv_build`,
entry point `samt = samt:main` — still points at the `__init__.py` stub, will need to
move to `samt.cli:main` in Phase 3. Tests at `tests/`, flat, no `conftest.py` and none
needed: the project is installed editable into `.venv`, so `import samt` resolves.
No `[tool.pytest.ini_options]` section exists.

## Next step
Write `src/samt/loader.py` — read + validate FINAL_RESULT.md and PROJECT_STATE.md —
plus `tests/test_loader.py` asserting `load()` returns this repo's own
FINAL_RESULT.md as 3 phases with their criteria. That completes Phase 1.

## Protected rules
Non-negotiables, evidence types table, verdict names, scope boundaries: see CLAUDE.md.
Never change without explicit approval.
