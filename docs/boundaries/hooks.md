# The hooks boundary (`samt hooks`, `hooks.py`)

Two kinds of gate, installed only when `--install` is typed — or when `samt
setup` is answered "yes" to hooks, which calls the same plan — and removed only
by `--uninstall` or a later "no": a git pre-commit script (skipped on a plain
folder — rule 5) and a stop hook per coding agent, in that agent's own project
file (`hooks.AGENTS`: Claude Code's `.claude/settings.local.json`, Codex CLI's
`.codex/hooks.json`, Gemini CLI's `.gemini/settings.json`, GitHub Copilot
CLI's `.github/copilot/settings.local.json`). Claude Code's file gets one more
entry of Samt's with its Stop hook, and loses it with it: a `permissions.deny`
read rule naming the sealed directory (the last rule below). Where the agent
documents no personal project file (Codex, Gemini), one marked block in
`.git/info/exclude` keeps the file Samt wrote out of git. These are the only
files Samt writes inside a project besides PROJECT_STATE.md, the
FINAL_RESULT.md that `samt init --write` creates when there is none (see "The
init boundary"), and its own `.samt/` (see "The history boundary"); outside
it, only the trust file with its fingerprints, the ledger and the sealed
directory (see "The consent boundary" and "The sealed boundary"). Ten rules:

- **Warn or block, never write.** No installed artifact runs
  `samt sync --write`. A pre-commit that wrote would mutate the tree
  mid-commit with the staged copy still stale; the stop hook blocking with a
  reason makes the agent run the fix visibly and update Done itself.
- **No model unless the project is in Automatic mode.** The pre-commit is
  one script in every mode: it runs `samt hooks --pre-commit`, which always
  does the free check (bare `samt sync`'s answer, keyless) and runs the full
  pipeline only when the project's `samt setup` answer is Automatic, the
  ledger allows it and nothing is paused (see "The consent boundary"). The
  script itself never names `samt .`; the mode decides, so a cloned repo's
  hook cannot spend. (`--install --verify`, which used to add a `samt .`
  stanza, was retired with the report block.) The stop hook never calls a
  model: it fires every agent turn. The full run's test commands get the
  limit `samt setup` recorded for the project (`setup.timeout_for`; the
  default where none is), said on stderr before the run as `samt:
  pre-commit: timeout 600s per test command, set at samt setup` -- a hook
  has no flag to type, and until 2026-10-13 it ran at a fixed 120 s, so a
  slow suite timed out on every commit and, since inconclusive never
  blocks, silently lost the command half of every check (piece 7 of
  the plan).
- **Fail open.** samt not found, exit 2, unparseable stdin, a bug in Samt:
  warn and pass. Not knowing is not proof of a lie, and a broken check must
  never hold a commit or an agent hostage. Only exit 1 — behind, or
  CONTRADICTED — refuses a commit, only a `block` answer holds an agent, and
  `git commit --no-verify` is always the escape.
- **Never clobber foreign files.** The marker line is what "ours" means: a
  pre-commit without it refuses on install and is left alone on uninstall;
  in `.git/info/exclude`, ours is the pair of marker lines. In every agent's
  JSON file ours is the entry whose command carries `samt hooks
  --stop-hook` (`hooks.STOP_COMMAND`), so a wrapper the user typed around it
  is recognised at uninstall and never rewritten; an entry Samt itself wrote
  — the first Samt's bare `samt`, the second's baked interpreter, a current
  line for another launcher — is brought up to date on the keys Samt writes,
  a key the user added beside them kept. The file is JSON-round-tripped
  with every foreign entry preserved (`version`, `disableAllHooks`, other
  events included); anything unrecognisable refuses with nothing written.
  `.codex/config.toml` is never written: Samt writes JSON it can round-trip,
  and a `[hooks]` table there is named by the status and left alone. All
  files are planned before any is written, so a refusal anywhere means no
  file anywhere changed.
- **The stop hook nags no one who has not opted in.** It answers from
  `sync.stale()`, which is False for a project with no derived block, and it
  honors `stop_hook_active` — spelled so by all four agents — so it blocks at
  most once per turn.
- **A hook finds samt at run time, in one order, out loud**
  (`hooks.RESOLVE_ORDER`). It bakes at most one launcher path — `samt` on
  PATH at install, else the one beside the installing interpreter — and
  never a path under uv's or pipx's cache (`hooks.ephemeral`): a `uvx`
  environment is gone on the next release, and a hook that remembered one
  skipped silently on every commit after. When it runs it tries that
  launcher, then `samt` on the PATH of whatever ran git or the agent, then
  `uvx --from <dist> samt` only when the install itself was a uvx run
  (`SAMT_UVX`, the distribution name). Nothing found is one line naming what
  was tried — stderr for the pre-commit, the agent's own warning channel for
  a stop hook — and pass: never a block, never silence. The pre-commit
  script, every stop-hook line (`hooks.launch_line`, in sh and in
  PowerShell) and the status are generated from that one tuple, and the
  tests run the generated lines under `sh` and PowerShell against a scratch
  PATH on every OS. Bare `samt hooks` resolves the same order
  (`hooks.resolve`) and names the samt each hook would run and whether it
  is the one printing — a hook from an old clone's `.venv` is not broken, it
  is old, and the status says so.
- **One answer shape for every agent.** `samt hooks --stop-hook` blocks with
  exit 0 and `{"decision":"block","reason":"..."}` on stdout, which Claude
  Code, Codex CLI and Copilot CLI document under those names and Gemini CLI
  takes as the alias of its `deny`; nothing else ever goes to stdout (Codex
  and Gemini both refuse plain text there) and the exit code is always 0 — a
  non-zero exit is a hook failure to some agents and a block to others, and
  the one thing the check must never do is block by accident. The root is
  `hooks.project_root` of the payload's `cwd`: the nearest directory upward
  holding PROJECT_STATE.md, else that cwd itself, where `stale()` is False.
  Each agent's stdin is a recorded fixture under `tests/fixtures/hooks/`,
  its fields as the tool's documentation listed them on the day in the
  fixture, and `hooks.STOP_ANSWER_KEYS` pins every answer to the documented
  set.
- **Detected, never assumed.** An agent is present when its home directory
  is on this machine (`~/.claude`, `~/.codex`, `~/.gemini`, `~/.copilot` or
  `$COPILOT_HOME`) or its directory is in the project (`.claude/`,
  `.codex/`, `.gemini/`, `.github/copilot/`); `hooks.detect` is pure over
  those three inputs. `--install` writes a stop hook for every agent
  present and the pre-commit always; a directory is created only for an
  agent found by its home or named with `--agent`; an agent absent on both
  counts gets a skip line, never a file. `--agent NAME` (repeatable) writes
  that one regardless, `--agent none` the pre-commit alone. Setup's one
  hooks question is worded from the same detection (`hooks.question_words`).
- **Personal where the agent has a personal file, excluded from git where
  it has not.** Claude Code documents `settings.local.json` as gitignored
  and Copilot CLI documents `.github/copilot/settings.local.json` as "user
  specific"; those two are written as they are. Codex and Gemini document
  no personal project file, so Samt writes the project file and lists it in
  one marked block in `.git/info/exclude` (`hooks.EXCLUDE`) — git's own
  place for a local ignore, never `.gitignore`; removed with the hook. A
  plain folder has nothing to exclude and the file is just a file. A
  collaborator who receives one anyway is asked by the agent before it
  runs — Codex marks a new hook for review until `/hooks` trusts it, Gemini
  warns on a fingerprint it has not seen — and Samt neither can nor does
  pre-trust its own hook; the status line beside each says so.
- **The deny rule stops the ordinary agent, not a determined one, and it is
  Claude Code's alone.** Wherever Claude Code's Stop entry is installed —
  `--install`, or setup's "yes" — the plan also adds one `permissions.deny`
  read rule for Samt's sealed directory to `.claude/settings.local.json`,
  and `--uninstall` (or a later "no") removes exactly that rule and no
  other (`hooks.sealed_rules`). It is the same file, the same JSON
  round-trip, the same refusal on anything unrecognisable; a foreign deny
  entry is never touched and keeps its place, and "ours" is the current rule
  or one of its shape — a Read rule for a directory ending `samt/sealed` —
  so a rule written for a config directory that has since moved is replaced,
  never duplicated. The rule is written the way Claude Code reads an
  absolute path: a double leading slash, forward slashes, and on Windows the
  drive as a lower-case first component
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
  used, and described as nothing more. The other agents' ignore files are
  an idea in the ideas list, not a rule here.

## The four dialects

Read on 2026-10-13 from each tool's own documentation; a cell that says
"not stated" is a page that did not say. Nothing here is inferred from a
third-party guide, and a live run with each agent is the user's to type on a
machine that has it — never CI's, which has none of them.

| | Claude Code | Codex CLI | Gemini CLI | GitHub Copilot CLI |
|---|---|---|---|---|
| source | code.claude.com/docs/en/hooks | developers.openai.com/codex/hooks | geminicli.com/docs/hooks/ and /hooks/reference/ | docs.github.com, Copilot CLI hooks reference |
| event | `Stop` | `Stop` | `AfterAgent` | `agentStop` |
| project file | `.claude/settings.local.json` (documented as gitignored) | `.codex/hooks.json` (excluded by Samt) | `.gemini/settings.json` (excluded by Samt) | `.github/copilot/settings.local.json` (documented as user specific), `version: 1` |
| the entry | `{"hooks":[{"type":"command","command":<sh>}]}` | the same, plus `commandWindows`: `powershell -NoProfile -Command "<PowerShell line>"` | the same, plus `"name":"samt"` | one hook dict: `type`, `bash`, `powershell`, `timeoutSec` |
| stdin | JSON: `session_id`, `cwd`, `hook_event_name`, `stop_hook_active`, ... | JSON: `session_id`, `cwd`, `hook_event_name`, `model`, `turn_id`, `stop_hook_active`, ... | JSON: `session_id`, `cwd`, `hook_event_name`, `timestamp`, `prompt`, `prompt_response`, `stop_hook_active` | JSON: `sessionId`, `cwd`, `timestamp`, `transcriptPath`, `stopReason`, `stop_hook_active` |
| to block | exit 0 + `{"decision":"block","reason"}` (or exit 2 + stderr) | exit 0 + the same JSON; "plain text output is invalid for this event" | exit 0 + `{"decision":"deny"}`, `block` an alias; no plain text on stdout | exit 0 + the same JSON; exit 2 is a warning, other non-zero fail-open |
| the not-found line | `systemMessage` in the JSON | `systemMessage` | `systemMessage` | stderr with exit 2 ("surfaced to the user", "the run continues") |
| loop guard | `stop_hook_active`; eight continuations cap | `stop_hook_active` | `stop_hook_active` | `stop_hook_active`; eight continuations cap |
| before a new project hook runs | nothing stated | review and trust through `/hooks`; project hooks load only when the `.codex/` layer is trusted | fingerprinted; a changed name or command is a new, untrusted hook | not stated |
| the shell | `sh -c`; Git Bash on Windows | not stated; `commandWindows` is the Windows override | not stated; on Windows the sh line needs Git Bash | the `bash` field and the `powershell` field |

Two caveats. Gemini CLI's pages carry a banner that it "was replaced by
Antigravity CLI on June 18th, 2026" for some tiers; the dialect is built
against the documentation that exists for the tool named Gemini CLI. Copilot
CLI also reads `.claude/settings.local.json`, so a project with both files
runs Samt's check twice per turn — both answers are the same line and
`stop_hook_active` is true for both on the continued turn, so the cost is one
duplicate line, and the status says so beside Copilot's.

`hooks.py` imports no LLM and not the proposer.
