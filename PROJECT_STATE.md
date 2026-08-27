# PROJECT_STATE — Samt

## Current phase
Phase 3 — the rest of the pipeline. Its first piece, `snapshot.py`, is in:
`uv run pytest` — 133 passed, 2 skipped (both symlink tests, which need symlink
creation privileges this machine does not grant). Phase 3's own acceptance
criterion is `pytest tests/golden/`, which does not exist yet, so Phase 3 is
UNVERIFIED by the product's own standard until the remaining pieces land.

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
- `tests/test_models.py`, `tests/test_loader.py`, `tests/test_verifier.py`,
  `tests/test_snapshot.py` — 17 + 29 + 32 + 55 tests. Evidence: `uv run pytest`
  — 133 passed, 2 skipped, offline.
Still missing from Core: proposer.py, report.py, cli.py.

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
Phase 3, second piece: `proposer.py` — the Anthropic SDK call that turns a
rendered snapshot plus the parsed goal into `Claim` objects, with the schema
enforced by tool use rather than asked for in a prompt, and no judging anywhere
in it. Then `report.py` (human output + `--json`), `cli.py` (one command, and
the entry point moves off the `__init__.py` stub), and `tests/golden/` with 5
sample projects including the planted false claim.

## Protected rules
Non-negotiables, evidence types table, verdict names, scope boundaries: see CLAUDE.md.
Never change without explicit approval.
