"""Install the two places Samt gets asked automatically — and never let either write.

`samt hooks --install` puts a check where drift actually appears: a git
pre-commit hook (the commit is refused while PROJECT_STATE.md is behind the
disk) and a Claude Code Stop hook (the agent is told to fix the state file
before it stops). `--uninstall` removes exactly what `--install` wrote. Bare
`samt hooks` prints what is installed and writes nothing.

Three rules, in code rather than in a prompt:

1. **Warn or block, never write.** No installed artifact runs
   `samt sync --write`. The write contract is a human typing `--write`; a
   pre-commit that wrote would mutate the tree mid-commit with the staged copy
   still stale, and the Stop hook blocking with a reason makes the *agent* run
   the fix visibly — and update Done, which no hook could do truthfully.
2. **No model without `--verify` typed at install.** The default pre-commit
   runs bare `samt sync`: free, keyless. Only `--install --verify` adds a
   `samt .` stanza, and the script says its price in a comment. The Stop hook
   never calls a model — Stop fires at the end of every agent turn, and a
   per-turn bill is a flag nobody typed.
3. **Fail open.** samt missing from PATH, exit 2, unparseable stdin, a bug in
   Samt itself: warn and pass. Not knowing is not proof of a lie, and a broken
   check must never hold a commit or an agent hostage. Only exit 1 — the state
   is behind, or a Done line is CONTRADICTED — blocks.

And one rule about other people's files: the marker line is what "ours" means.
A pre-commit without it is refused on install and left alone on uninstall; the
settings file is JSON-round-tripped with every foreign entry preserved (its
formatting is normalised to two-space indents — the same honesty trade sync
makes with "edits inside this block are overwritten"); anything unrecognisable
refuses with nothing written at all. Both halves are planned before either is
written, so a refusal anywhere means no file anywhere changed.

No LLM anywhere in this module: it writes two small files and reads one answer
(`sync.stale`) that code computed.
"""

import json
import re
from dataclasses import dataclass
from pathlib import Path

from samt.loader import PROJECT_STATE
from samt.sync import stale

PRE_COMMIT = Path(".git") / "hooks" / "pre-commit"
SETTINGS = Path(".claude") / "settings.local.json"

MARKER = "# samt:hooks v1"
"""Line 2 of every pre-commit Samt writes. Its presence is what "ours" means:
a file without it is someone else's and is never touched."""

STOP_COMMAND = "samt hooks --stop-hook"
"""Both the exact command installed and the substring that recognises an
installed entry, so a user-edited variant (`uv run samt hooks --stop-hook`)
is still recognised at uninstall."""

_HOOKS_PATH = re.compile(r"(?m)^\s*hooksPath\s*=")


class HooksError(Exception):
    """A hook artifact could not be written or removed."""


@dataclass(frozen=True)
class Artifact:
    """One installed thing: what is on disk, what would be."""

    path: Path
    before: bytes | None
    """As on disk; None when absent."""

    after: bytes | None
    """After the action; None means the file is deleted."""

    note: str
    """The one stderr line describing what happened to this artifact."""

    executable: bool = False
    """chmod 0o755 after writing — the pre-commit script only."""

    @property
    def changed(self) -> bool:
        return self.before != self.after


@dataclass(frozen=True)
class Plan:
    """What `samt hooks --install/--uninstall` would do, computed without doing it.

    A refusal anywhere refuses the whole plan: nothing is written. Both halves
    are planned before either is applied, on purpose.
    """

    artifacts: tuple[Artifact, ...]
    skips: tuple[str, ...]
    """Halves not applicable here (no git, hooksPath, ...): stderr notes, exit 0."""

    refusals: tuple[str, ...]
    """Files Samt does not own and will not touch: stderr, exit 2, nothing written."""


# --- the pre-commit script ------------------------------------------------------


def script(verify: bool) -> str:
    """The pre-commit hook, POSIX sh, LF only.

    git runs it with the working-tree top as cwd, so no path is baked in and
    the repository can be moved. stdout of the samt calls is silenced — the
    diff and the report can be long — while samt's own one-line stderr
    messages still come through.
    """
    lines = [
        "#!/bin/sh",
        f"{MARKER} -- written by `samt hooks --install`; `samt hooks --uninstall` removes it.",
        f"# Blocks a commit while {PROJECT_STATE}'s derived block is behind the disk.",
        "# Fail-open: a missing samt or a samt failure warns and never blocks.",
        "",
        "command -v samt >/dev/null 2>&1 || {",
        '    echo "samt: pre-commit: samt is not on PATH; state check skipped" >&2',
        "    exit 0",
        "}",
        "",
        "samt sync >/dev/null",
        "status=$?",
        'if [ "$status" -eq 1 ]; then',
        f'    echo "samt: pre-commit: {PROJECT_STATE} is behind the disk" >&2',
        f'    echo "samt:   fix:    samt sync --write && git add {PROJECT_STATE}" >&2',
        '    echo "samt:   bypass: git commit --no-verify" >&2',
        "    exit 1",
        'elif [ "$status" -ne 0 ]; then',
        '    echo "samt: pre-commit: samt sync failed (exit $status); state check skipped" >&2',
        "fi",
    ]
    if verify:
        lines += [
            "",
            "# --verify: `samt .` is one model call per commit. Installed because",
            "# `samt hooks --install --verify` was typed; reinstall without --verify to drop it.",
            "samt . >/dev/null",
            "status=$?",
            'if [ "$status" -eq 1 ]; then',
            f'    echo "samt: pre-commit: a Done line in {PROJECT_STATE} is CONTRADICTED by the disk" >&2',
            '    echo "samt:   see:    samt ." >&2',
            '    echo "samt:   bypass: git commit --no-verify" >&2',
            "    exit 1",
            'elif [ "$status" -ne 0 ]; then',
            '    echo "samt: pre-commit: samt . produced no report (exit $status); check skipped" >&2',
            "fi",
        ]
    lines += ["", "exit 0", ""]
    return "\n".join(lines)


# --- planning -------------------------------------------------------------------


def plan_install(root: Path = Path("."), *, verify: bool = False) -> Plan:
    root = Path(root)
    artifacts: list[Artifact] = []
    skips: list[str] = []
    refusals: list[str] = []

    _plan_git_install(root, verify, artifacts, skips, refusals)
    _plan_settings_install(root, artifacts, refusals)
    return Plan(tuple(artifacts), tuple(skips), tuple(refusals))


def plan_uninstall(root: Path = Path(".")) -> Plan:
    root = Path(root)
    artifacts: list[Artifact] = []
    skips: list[str] = []
    refusals: list[str] = []

    path = root / PRE_COMMIT
    before = _read(path)
    if before is None:
        skips.append("no pre-commit hook installed; nothing to remove")
    elif _ours(before):
        artifacts.append(Artifact(path, before, None, f"{PRE_COMMIT}: removed"))
    else:
        # Refusing to delete someone else's file is success, unlike refusing
        # to overwrite it: uninstall's promise is "ours is gone", and it is.
        skips.append(f"{PRE_COMMIT} was not written by samt; left alone")

    _plan_settings_uninstall(root, artifacts, skips, refusals)
    return Plan(tuple(artifacts), tuple(skips), tuple(refusals))


def _plan_git_install(
    root: Path, verify: bool, artifacts: list[Artifact], skips: list[str], refusals: list[str]
) -> None:
    git = root / ".git"
    if git.is_file():
        skips.append(
            ".git is a file (worktree or submodule); the pre-commit lives in the "
            "main repository -- git hook skipped"
        )
        return
    if not git.is_dir():
        skips.append("no .git directory here; pre-commit hook skipped -- Samt never assumes git")
        return
    config = _read(git / "config")
    if config is not None and _HOOKS_PATH.search(config.decode("utf-8", errors="replace")):
        skips.append(
            "core.hooksPath is set in .git/config, so git would never run "
            f"{PRE_COMMIT} -- git hook skipped; chain `samt sync` into your "
            "hook manager instead"
        )
        return

    path = root / PRE_COMMIT
    before = _read(path)
    after = script(verify).encode("utf-8")
    what = (
        "pre-commit hook installed (runs `samt sync`, then `samt .` -- one model call per commit)"
        if verify
        else "pre-commit hook installed (runs `samt sync`; free, no model)"
    )
    if before is None:
        artifacts.append(Artifact(path, before, after, f"{PRE_COMMIT}: {what}", executable=True))
    elif not _ours(before):
        refusals.append(
            f"{PRE_COMMIT} exists and was not written by samt. Move it aside, or "
            "add `samt sync` to it yourself; nothing was installed."
        )
    elif before == after:
        artifacts.append(Artifact(path, before, before, f"{PRE_COMMIT}: already installed, unchanged"))
    else:
        toggled = "--verify added" if verify else "--verify removed"
        artifacts.append(
            Artifact(path, before, after, f"{PRE_COMMIT}: rewritten ({toggled})", executable=True)
        )


def _ours(raw: bytes) -> bool:
    try:
        return MARKER in raw.decode("utf-8")
    except UnicodeDecodeError:
        return False


# --- the settings file ----------------------------------------------------------


def _stop_entry() -> dict:
    return {"hooks": [{"type": "command", "command": STOP_COMMAND}]}


def _recognised(group: object) -> bool:
    """Is this Stop group one of ours? Judged by the command carrying
    `STOP_COMMAND`, so a hand-edited wrapper still counts."""
    if not isinstance(group, dict) or not isinstance(group.get("hooks"), list):
        return False
    return any(
        isinstance(hook, dict) and STOP_COMMAND in str(hook.get("command", ""))
        for hook in group["hooks"]
    )


def _load_settings(raw: bytes | None, verb: str) -> tuple[dict | None, str | None]:
    """The parsed settings object, or a refusal line. Absent file -> `{}`."""
    if raw is None:
        return {}, None
    try:
        data = json.loads(raw.decode("utf-8-sig"))
    except (UnicodeDecodeError, ValueError):
        data = None
    if not isinstance(data, dict):
        return None, (
            f"{SETTINGS} could not be parsed as JSON. Fix it by hand; Samt does "
            f"not guess which lines are yours, so nothing was {verb}."
        )
    return data, None


def _dump_settings(data: dict) -> bytes:
    return (json.dumps(data, indent=2) + "\n").encode("utf-8")


def _plan_settings_install(root: Path, artifacts: list[Artifact], refusals: list[str]) -> None:
    path = root / SETTINGS
    before = _read(path)
    data, refusal = _load_settings(before, "installed")
    if data is None:
        refusals.append(refusal or "")
        return
    hooks = data.get("hooks", {})
    if not isinstance(hooks, dict) or not isinstance(hooks.get("Stop", []), list):
        refusals.append(
            f"{SETTINGS} has a 'hooks' section Samt does not understand. Fix it "
            "by hand; nothing was installed."
        )
        return
    data["hooks"] = hooks
    stop = hooks.setdefault("Stop", [])
    if any(_recognised(group) for group in stop):
        artifacts.append(
            Artifact(path, before, before, f"{SETTINGS}: Stop hook already installed, unchanged")
        )
        return
    stop.append(_stop_entry())
    artifacts.append(
        Artifact(
            path,
            before,
            _dump_settings(data),
            f"{SETTINGS}: Stop hook installed (runs the free sync check; never a model)",
        )
    )


def _plan_settings_uninstall(
    root: Path, artifacts: list[Artifact], skips: list[str], refusals: list[str]
) -> None:
    path = root / SETTINGS
    before = _read(path)
    if before is None:
        skips.append(f"no samt Stop hook in {SETTINGS}; nothing to remove")
        return
    data, refusal = _load_settings(before, "removed")
    if data is None:
        refusals.append(refusal or "")
        return
    hooks = data.get("hooks")
    stop = hooks.get("Stop") if isinstance(hooks, dict) else None
    if not isinstance(stop, list) or not any(_recognised(group) for group in stop):
        skips.append(f"no samt Stop hook in {SETTINGS}; nothing to remove")
        return

    kept_groups = []
    for group in stop:
        if not _recognised(group):
            kept_groups.append(group)
            continue
        inner = [
            hook
            for hook in group["hooks"]
            if not (isinstance(hook, dict) and STOP_COMMAND in str(hook.get("command", "")))
        ]
        if inner:
            kept_groups.append({**group, "hooks": inner})
    if kept_groups:
        hooks["Stop"] = kept_groups
    else:
        del hooks["Stop"]
    if not hooks:
        del data["hooks"]
    if not data:
        # Nothing but our entry: deleting the file reverses install exactly.
        artifacts.append(
            Artifact(path, before, None, f"{SETTINGS}: removed (held nothing but Samt's entry)")
        )
    else:
        artifacts.append(
            Artifact(path, before, _dump_settings(data), f"{SETTINGS}: Stop hook removed")
        )


# --- applying -------------------------------------------------------------------


def apply(planned: Plan) -> None:
    """Write, delete and chmod what the plan says. Never called on a plan with
    refusals — the CLI exits first."""
    for artifact in planned.artifacts:
        if not artifact.changed:
            continue
        try:
            if artifact.after is None:
                artifact.path.unlink()
                continue
            artifact.path.parent.mkdir(parents=True, exist_ok=True)
            artifact.path.write_bytes(artifact.after)
            if artifact.executable:
                artifact.path.chmod(0o755)
        except OSError as exc:
            raise HooksError(f"{artifact.path} could not be written: {exc}") from None


# --- status ---------------------------------------------------------------------


def status(root: Path = Path(".")) -> str:
    """The bare command's stdout: one line per half, plus how to change it."""
    root = Path(root)
    raw = _read(root / PRE_COMMIT)
    if raw is None:
        git = "not installed"
    elif not _ours(raw):
        git = "foreign: a pre-commit samt did not write"
    elif b"samt . " in raw:
        git = "installed (--verify: one model call per commit)"
    else:
        git = "installed (sync only; free)"

    data, refusal = _load_settings(_read(root / SETTINGS), "read")
    if refusal is not None:
        claude = "unreadable: not valid JSON"
    else:
        stop = data.get("hooks", {}).get("Stop", []) if isinstance(data.get("hooks", {}), dict) else []
        claude = (
            "installed (runs the free sync check)"
            if isinstance(stop, list) and any(_recognised(group) for group in stop)
            else "not installed"
        )
    return (
        f"git pre-commit    {git} at {PRE_COMMIT}\n"
        f"claude stop hook  {claude} at {SETTINGS}\n"
        "\n"
        "`samt hooks --install` writes both; `samt hooks --uninstall` removes only ours.\n"
    )


# --- the Stop hook itself -------------------------------------------------------


def stop_hook_check(root: Path, stdin_text: str) -> tuple[int, str | None]:
    """The installed Claude Code Stop hook: (exit code, stderr line or None).

    This speaks Claude Code's protocol, not samt's: exit 2 means "block the
    stop and hand the line to the agent as its next instruction"; everything
    else is exit 0, allow. `stop_hook_active` is Claude Code saying this hook
    already blocked once this stop — answering 0 is the loop guard.

    `stale()` rather than `samt sync`'s exit code, on purpose: sync exits 1
    for a project with no derived block yet, which at commit time is a decent
    onboarding nudge but at every agent turn would be a nag on projects that
    never opted in. `stale()` is False without a block. And every failure —
    garbage stdin, unreadable files, a bug in Samt — allows the stop: a broken
    check must never hold the agent hostage.
    """
    try:
        payload = json.loads(stdin_text)
    except ValueError:
        return 0, None
    if isinstance(payload, dict) and payload.get("stop_hook_active"):
        return 0, None
    try:
        behind = stale(Path(root))
    except Exception:
        return 0, None
    if behind:
        return 2, (
            f"{PROJECT_STATE} is behind the disk; run `samt sync --write`, "
            "review the change, and update the Done section before stopping"
        )
    return 0, None


# --- shared ---------------------------------------------------------------------


def _read(path: Path) -> bytes | None:
    try:
        return path.read_bytes()
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise HooksError(f"{path} could not be read: {exc}") from None
