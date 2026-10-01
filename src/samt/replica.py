"""A throwaway copy of the project: where a probe or a sealed test may change things.

Two things Samt does need a tree it can write to. A load-bearing probe makes a
symbol fail and runs the tests again; a sealed test drops a file the project
never had beside its code and runs it. Neither may touch the project -- Samt
reads the disk and writes almost nothing to it (CLAUDE.md, "The sync boundary")
-- so both work here: a copy under the system's temp directory, made for one
run and removed in a `finally`.

What is copied is what the snapshot walks: every file except what sits under a
directory `snapshot.skipped` names (`.git`, `.venv`, `node_modules`, caches,
build output, `.samt`). Environments stay behind on purpose -- they are large,
and a copy of one would still point at the real tree. Instead the run is told,
through its environment, to use the project's existing environment and to put
the copy's own source first on the import path (`environment`): an editable
install points at the real project, and without this a neutralized file in the
copy would never be the one the tests load.

The copy keeps the project directory's own name, inside a fresh directory of
Samt's: a test that reads its own location sees the name it expects.

No LLM anywhere in this module: it copies files and builds four environment
variables.
"""

import os
import shutil
import tempfile
from collections.abc import Iterable
from pathlib import Path

from samt.snapshot import skipped

PREFIX = "samt-replica-"
"""Every copy lives in a directory of this name under the temp directory, so a
leftover -- a run killed before its `finally` -- is recognisable as Samt's."""

MAX_BYTES = 256 * 1024 * 1024
MAX_FILES = 20_000
"""Beyond either the project is not copied and nothing is probed: a check that
takes minutes to set up is not a check anyone runs."""


class ReplicaError(Exception):
    """No copy could be made: too large, or the disk refused. The message is
    written for the report's detail; a probe that could not be made is `not
    probed`, never an outcome."""


def make(root: Path, *, max_bytes: int = MAX_BYTES, max_files: int = MAX_FILES) -> Path:
    """Copy the project under a fresh temp directory and return the copy's root.

    Raises `ReplicaError` and leaves nothing behind when the project is over a
    cap or a file cannot be copied. Symbolic links are not followed: a link is
    a way out of the project, and the copy must not have one.
    """
    source = Path(root).resolve()
    try:
        holder = Path(tempfile.mkdtemp(prefix=PREFIX))
    except OSError as exc:
        raise ReplicaError(f"the temp directory refused: {exc.strerror or exc}") from None
    copy = holder / (source.name or "project")
    try:
        files = size = 0
        for current, names, filenames in os.walk(source):
            here = Path(current)
            names[:] = sorted(
                name for name in names if not skipped(name) and not (here / name).is_symlink()
            )
            target = copy / here.relative_to(source)
            target.mkdir(parents=True, exist_ok=True)
            for name in sorted(filenames):
                file = here / name
                if file.is_symlink():
                    continue
                files += 1
                size += file.stat().st_size
                if files > max_files:
                    raise ReplicaError(f"the project has more than {max_files} files")
                if size > max_bytes:
                    raise ReplicaError(f"the project is larger than {max_bytes // (1024 * 1024)} MB")
                shutil.copy2(file, target / name)
    except ReplicaError:
        remove(copy)
        raise
    except OSError as exc:
        remove(copy)
        raise ReplicaError(f"a file could not be copied: {exc.strerror or exc}") from None
    return copy


def remove(copy: Path) -> str | None:
    """Delete a copy `make` returned, its holder included. Never raises: a
    copy that could not be deleted is a note naming it, so the user can."""
    holder = Path(copy).parent
    if not holder.name.startswith(PREFIX):
        return f"{copy} is not a copy samt made; left alone"
    shutil.rmtree(holder, ignore_errors=True)
    if holder.exists():
        return f"{holder} could not be removed; it is a copy samt made and can be deleted"
    return None


def environment(root: Path, copy: Path, paths: Iterable[str]) -> dict[str, str]:
    """What a run inside `copy` needs set so that it tests the copy, with the
    project's own environment and without rebuilding one.

    - `PYTHONPATH`: the import root of each of `paths` inside the copy (the
      directory above its topmost package), then the copy itself, then
      whatever was already there. Ahead of site-packages, so the copy's source
      wins over an editable install of the real project.
    - `PYTHONDONTWRITEBYTECODE`: a file rewritten twice in a second must never
      be answered from a cache of what it was.
    - `UV_PROJECT_ENVIRONMENT`, `UV_NO_SYNC`: a `uv run` in the copy uses the
      project's existing `.venv` and does not sync it -- no install, no
      network, and nothing written to the real environment.

    Names set by code, never read from the project; `verifier.run_command`
    lays them over the parent's environment and scrubs as it always does.
    """
    base = Path(copy)
    roots: list[str] = []
    for path in paths:
        for entry in (str(_import_root(base, path)), str(base)):
            if entry not in roots:
                roots.append(entry)
    if str(base) not in roots:
        roots.append(str(base))
    existing = os.environ.get("PYTHONPATH")
    env = {
        "PYTHONPATH": os.pathsep.join([*roots, *([existing] if existing else [])]),
        "PYTHONDONTWRITEBYTECODE": "1",
        "UV_NO_SYNC": "1",
    }
    venv = _project_environment(Path(root))
    if venv is not None:
        env["UV_PROJECT_ENVIRONMENT"] = str(venv)
    return env


def _import_root(copy: Path, path: str) -> Path:
    """The directory a file's topmost package sits in: `src` for
    `src/app/core.py` when `src/app/` is a package, the copy itself for
    `app/core.py`."""
    directory = (copy / path).parent
    while directory != copy and copy in directory.parents and (directory / "__init__.py").is_file():
        directory = directory.parent
    return directory


def _project_environment(root: Path) -> Path | None:
    """The environment `uv run` uses in the real project: what the user's own
    `UV_PROJECT_ENVIRONMENT` names (relative to the project, as uv reads it),
    else the project's `.venv` when there is one."""
    named = os.environ.get("UV_PROJECT_ENVIRONMENT")
    try:
        if named:
            return (root / named).resolve()
        venv = (root / ".venv").resolve()
        return venv if venv.is_dir() else None
    except OSError:
        return None
