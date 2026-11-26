"""Where a program samt starts by name is: PATH's own folders, never the current one.

Found by the security review of 2026-11-25 (L2). On Windows, unless
`NoDefaultCurrentDirectoryInExePath` is set, both `shutil.which` and
`CreateProcess` look in the current folder before PATH -- and `samt .` is
typed from inside the project, which may be a folder someone else wrote. A
`git.exe`, `taskkill.exe` or `samt.exe` there would run, or be baked into a
hook, in place of the real one. `shutil.which` cannot be told not to (it
prepends the folder even when handed a `path`), so on Windows the search is
written out here: PATH's absolute folders, in order, each name tried with
PATHEXT, as `CreateProcess` would; elsewhere `shutil.which` over PATH with its
relative entries left out (an empty entry or `.` is the current folder too).

Every program samt starts by name is found here (`find`) and started by the
path this returns; `tests/test_programs.py` pins that no other module calls
`shutil.which` or starts a program by its bare name. A folder the user put on
PATH by its full name is the user's choice and is searched like any other.
Pure but for the disk lookups; spawns nothing.
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path

DEFAULT_PATHEXT = ".COM;.EXE;.BAT;.CMD"
"""What Windows tries after a bare name when `PATHEXT` is unset."""


def folders() -> list[str]:
    """PATH's absolute entries, in order: a relative one -- empty, `.`,
    `bin` -- would be the current folder or under it."""
    found = []
    for entry in os.environ.get("PATH", "").split(os.pathsep):
        entry = entry.strip().strip('"')
        if entry and Path(entry).is_absolute():
            found.append(entry)
    return found


def find(name: str) -> str | None:
    """The full path of the program `name` on PATH, never one in the
    current folder that PATH does not name; None when there is none. A
    `name` with a folder in it is the caller's path and is checked as it
    stands (`shutil.which`)."""
    if os.sep in name or (os.altsep and os.altsep in name):
        return shutil.which(name)
    if os.name != "nt":
        return shutil.which(name, path=os.pathsep.join(folders()))
    extensions = [""] if Path(name).suffix else [ext for ext in os.environ.get("PATHEXT", DEFAULT_PATHEXT).split(";") if ext]
    for folder in folders():
        for extension in extensions:
            candidate = Path(folder) / f"{name}{extension}"
            if candidate.is_file():
                return str(candidate)
    return None
