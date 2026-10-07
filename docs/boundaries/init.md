# The init boundary (`samt init`, `init.py`)

The first minute: a project that is half built and has neither input file.
`samt init --write` creates whichever is missing so the first real run says
something true. The Done rule that shaped `samt sync` decides everything here
— a Done line is the assertion the verifier judges, so init never writes one.
Six rules:

- **The state half is `samt sync --write` on a missing file**, byte for byte:
  `sync.SKELETON` with every human line blank plus the derived block, planned
  by `sync.plan` (with `pending=` so the block already lists the goal file)
  and written by `sync.write`. Done is empty; the CLI says so on stderr.
  Init has no state-writing path of its own.
- **The goal half refuses to guess intent.** One phase, title and first
  criterion marked `TODO`; the human writes the goal. A criterion that starts
  with `TODO` is a *placeholder* in code (`models.placeholder`): the
  proposer's gate rejects every claim against it and the report never marks
  it met, so a model's true facts about the disk cannot make a stub goal read
  "reached". A goal of placeholders alone is not checkable
  (`proposer.checkable`): `samt .` calls no model, needs no key, and reports
  the TODO as the next step. Example shapes go in an HTML comment the loader
  drops, never in a bullet.
- **One derived criterion, from manifests.** The project's test command
  (`init.detect_runner`: Cargo.toml, go.mod, package.json with a real
  `scripts.test`, pytest signals; `uv run` when uv.lock is there), written as
  `` `<argv>` passes ``. The table is closed and every row constructs a valid
  `TestPassesEvidence`; the header comment names the manifest and says to
  delete the line if it is wrong. Nothing else about the goal is derived.
- **No model, no key, no `.env` in `init.py`.** It imports no LLM SDK and not
  the proposer; a test pins it. The model-drafted goal exists, but as its own
  module reached from `cli.py` alone — see "The draft boundary" below.
- **Never overwrite, nothing without `--write`.** A file that exists is a
  skip (the other half is still created); both existing is "nothing to do";
  a file that appears between plan and write stops the write. No `--force`.
  Bare `samt init` prints each file as a diff from nothing and exits 1 when
  there is something to create, like `samt sync`.
- **The last question is setup's.** Once the files exist, `--write` at a
  terminal offers `samt setup` (`setup.offer`; Enter is yes, end of input is
  no) and runs the wizard in-process, so a new user types two commands:
  `samt init --write`, then `samt watch`. Off a terminal nothing is asked and
  the next line names the flags (the consent boundary's rule). A setup that
  refuses leaves the created files and exits 0; init writes no consent of
  its own.
