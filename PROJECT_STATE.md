# PROJECT_STATE — Samt

## Current phase
Phase 1 — Claim/evidence contracts and input parsing. Not started.

## Done
- `pyproject.toml`, `.python-version` — Python 3.12, deps declared (anthropic, pydantic, typer, pytest)
- `src/samt/__init__.py` — package with a `main()` stub that prints a greeting
- `CLAUDE.md`, `FINAL_RESULT.md` — rules and the 3 Core phases
Nothing in Core is implemented: no models.py, loader.py, snapshot.py, proposer.py, verifier.py, report.py, cli.py, no tests/.

## Structure notes
src-layout: package at `src/samt/` holding only `__init__.py`, built by `uv_build`, entry point `samt = samt:main`; no `tests/` yet.

## Next step
Write `src/samt/models.py` — Evidence (file_exists | contains) and Claim — plus
`tests/test_models.py` asserting a Claim with no evidence is rejected.

## Protected rules
Non-negotiables, evidence types table, verdict names, scope boundaries: see CLAUDE.md.
Never change without explicit approval.
