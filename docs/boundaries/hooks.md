# The hooks boundary (`samt hooks`, `hooks.py`)

Two gates, installed only when `--install` is typed — or when `samt setup` is
answered "yes" to hooks, which calls the same plan — and removed only by
`--uninstall` or a later "no": a git pre-commit script (skipped on a plain
folder — rule 5) and a Claude Code Stop entry in `.claude/settings.local.json`
(personal by design: nobody receives a hook they did not install). The same
settings file gets one more entry of Samt's with the Stop hook, and loses it
with it: a `permissions.deny` read rule naming the sealed directory (the last
rule below). They are
the only files Samt writes inside a project besides PROJECT_STATE.md, the
FINAL_RESULT.md that `samt init --write` creates when there is none (see "The
init boundary"), and its own `.samt/` (see "The history boundary"); outside
it, only the trust file with its fingerprints, the ledger and the sealed
directory (see "The
consent boundary" and "The sealed boundary"). Six rules:

- **Warn or block, never write.** No installed artifact runs
  `samt sync --write`. A pre-commit that wrote would mutate the tree
  mid-commit with the staged copy still stale; the Stop hook blocking with a
  reason makes the agent run the fix visibly and update Done itself.
- **No model unless the project is in Automatic mode.** The pre-commit is
  one script in every mode: it runs `samt hooks --pre-commit`, which always
  does the free check (bare `samt sync`'s answer, keyless) and runs the full
  pipeline only when the project's `samt setup` answer is Automatic, the
  ledger allows it and nothing is paused (see "The consent boundary"). The
  script itself never names `samt .`; the mode decides, so a cloned repo's
  hook cannot spend. (`--install --verify`, which used to add a `samt .`
  stanza, was retired with the report block.) The Stop hook never calls a
  model: Stop fires every agent turn.
- **Fail open.** samt off PATH, exit 2, unparseable stdin, a bug in Samt:
  warn and pass. Not knowing is not proof of a lie, and a broken check must
  never hold a commit or an agent hostage. Only exit 1 — behind, or
  CONTRADICTED — blocks, and `git commit --no-verify` is always the escape.
- **Never clobber foreign files.** The marker line is what "ours" means: a
  pre-commit without it refuses on install and is left alone on uninstall.
  The settings file is JSON-round-tripped with every foreign entry preserved;
  anything unrecognisable refuses with nothing written. Both halves are
  planned before either is written, so a refusal means no file changed.
- **The Stop hook nags no one who has not opted in.** It answers from
  `sync.stale()`, which is False for a project with no derived block, and it
  honors `stop_hook_active` so it blocks at most once per stop.
- **The deny rule stops the ordinary agent, not a determined one.** Wherever
  the Stop entry is installed — `--install`, or setup's "yes" — the plan also
  adds one `permissions.deny` read rule for Samt's sealed directory to
  `.claude/settings.local.json`, and `--uninstall` (or a later "no") removes
  exactly that rule and no other (`hooks.sealed_rules`). It is the same file,
  the same JSON round-trip, the same refusal on anything unrecognisable; a
  foreign deny entry is never touched and keeps its place, and "ours" is the
  current rule or one of its shape — a Read rule for a directory ending
  `samt/sealed` — so a rule written for a config directory that has since
  moved is replaced, never duplicated. The rule is written the way Claude
  Code reads an absolute path: a double leading slash, forward slashes, and
  on Windows the drive as a lower-case first component
  (`Read(//c/Users/me/AppData/Local/samt/sealed/**)`). Two rules where the
  directory sits behind a symlink (macOS's `/home`, a linked `~/.config`):
  the path as the platform rule spells it and the one it resolves to.
  Claude Code's permissions page says a deny rule matches when either the
  requested path or the file it resolves to matches, and that a rule
  written through a symlinked directory reaches the real location only
  from v2.1.268 — both spellings, so the deny holds on every build
  whichever it compares (found 2026-10-11 by CI on macOS, where a rule
  resolved alone named `/System/Volumes/Data/home/...`). What it is worth,
  said exactly: while the rule stands Claude Code will not read a sealed
  test with its file tools (Read, Grep, Glob, an `@` mention) or with the
  file commands it recognises in a shell (`cat`, `head`). It does not bind
  another harness, a script that opens the file itself, or an agent that
  edits the settings file first — the sealed directory's real protections
  are that it is outside the repo and outside every prompt and tool (see
  "The sealed boundary"). A lock on the door a well-behaved agent would have
  used, and described as nothing more.

`hooks.py` imports no LLM and not the proposer.
