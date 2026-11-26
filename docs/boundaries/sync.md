# The sync boundary (`samt sync`, `sync.py`)

The one command that writes the state file, and it writes that one file:
`samt sync` maintains one fenced block in PROJECT_STATE.md, replaced where it
stands or appended once; every byte outside the fences is copied through as
it was, and **Done is never written, in any mode**. Without
`--write` nothing is written: one screen says what would change, in the
block's own numbers with `(was N)` beside each that moved (`sync.Plan.summary`,
`sync.change_words`, read back from the block's bullets by `sync.facts` so the
words and the block cannot disagree), and the exit code says whether there is
a change; the diff is behind `--details`, on stdout as it always was (amended
2026-10-21, the plan step 3). On a screen the block is "the part
samt keeps" (`sync.KEPT`), never "derived block" (docs/boundaries/screens.md,
rule 8): `sync.STALE`, `hooks.BLOCK_REASON` and `samt sync --write`'s one
line (`PROJECT_STATE.md: samt's part written`) say so. (`samt hooks
--install/--uninstall` writes its two hook
artifacts, see "The hooks boundary"; of what it installs, only the
pre-commit writes the state file, and only this block: when it is behind,
the pre-commit does what `--write` does, plus the same block in the staged
copy (since 2026-11-16, item 1 of the plan; the hooks
boundary's first rule); and `samt setup`, after the hook files it wrote,
does what `--write` does when they put a file that has the block behind
the disk, and says so on its summary's `state` row (`setup.in_step`,
moved 2026-11-21: a stop hook's settings in `.codex/` or `.gemini/` is a
file the block counts, and right after setup Home said the state file was
behind); `.samt/` is Samt's own, see "The history boundary"; outside the repo,
the trust file with its fingerprints, the ledger and the sealed directory are
Samt's own too, see
"The consent boundary" and "The sealed boundary"; a probe or a sealed run
works in a throwaway copy under the system's temp directory and removes it,
see "The probe boundary"; and the guide's last screen, on its Enter alone
(decided 2026-11-10, the plan), creates `.gitignore`
when it is absent -- never edits one -- with the `snapshot.SKIP_DIRS` names
that exist here or that the goal's runner will create (`cli.gitignore_names`),
and creates `.git` through `git init` (docs/boundaries/commands.md).
Those are the only files Samt ever touches.) The rules that keep CONTRADICTED reachable on a file
Samt half-wrote:

- **The derived block: observations, never assertions.** Files, directories,
  counts — it names no phase, no criterion and no Done line; it has never
  read FINAL_RESULT.md. "Done" is still typed by a human, and only a human's
  Done line can be contradicted.
- **The loader strips the block before the grammar runs**
  (`loader.strip_derived`), so nothing between the fences can become a Done
  item wherever the block sits. The verifier joins against the same Done list
  it always did. A second block once existed — the *report block*, a phase
  pointer written by `samt sync --report --write`, retired in Step 0.5 of the
  agent layer because its only purpose was a paid action behind a typed flag.
  Its fences (`loader.REPORT_BEGIN`/`REPORT_END`) stay in the loader's list
  forever, so a state file written before the retirement never turns pointer
  bullets into Done items, and the next `samt sync --write` removes the block
  and says so.
- **No verdict is ever written back.** A past report's verdicts in the state
  file would be the model's proposals returning as the next run's claims.
  Verdicts are reported fresh by `samt check`, and never stored anywhere the
  pipeline can read them. (`.samt/history/` stores them where it cannot: the
  loader reads the two input files, the snapshot skips the directory, and
  nothing opens it but `samt history` and the notices — which read it only
  after the report is built and print beside it, never into it; see "History
  notices".)

- **Only the project's own file.** A PROJECT_STATE.md or FINAL_RESULT.md
  that is a link to a file outside the project is neither read nor
  written (`loader.outside`, asked by `read_input` and by `sync`'s reader;
  the security review of 2026-11-25, L3): a cloned repository could
  otherwise put a file elsewhere on the machine in front of the model, or
  under `samt sync --write`. A link to a file inside the project is fine.

`samt check` re-derives the derived block in memory and warns on stderr when the
file's copy is behind — a note, not a verdict. The MCP server has no sync
tool. `samt sync` calls no model, reads no key and takes no flag but
`--write`; `sync.py` imports no LLM, not the proposer and not the report.
