"""Samt — where is this project relative to its goal, and what is the next step?

The command lives in `samt.cli`. The pipeline it runs is `loader` → `snapshot`
→ `proposer` → `verifier` → `report`: the model proposes, the code judges.

On Windows, importing this package stops every WMI query the process would
make (`refuse_wmi`). `platform.system()`, `uname()`, `machine()` and
`win32_ver()` ask WMI first, through CPython's `_wmi.exec_query`, and keyring
(through jaraco.context), openai and truststore call them. Up to 3.13.3, and
in every 3.12, that query keeps its handles on the calling thread's stack and
gives up waiting after 1000 ms (COM start) or 100 ms (the WMI connection); the
helper thread it started writes through them afterwards. When the caller was
the keystore's short-lived thread, its stack was already freed: an access
violation on a thread of `_wmi.pyd`'s own, at a random later moment
(CPython gh-130727, fixed by copying the handles in 3.13.4; never in 3.12).
Found on 2026-11-02 under `samt watch`'s tests on a loaded machine.

Every file Samt rewrites whole lands with `replace_file`: `os.replace`, and on
Windows a short wait while another handle has the target open. Windows
refuses to replace a file any process holds open without delete sharing --
Python's own `open` among them, so a window reading the trust file, a
virus scanner or a sync client opening one just written -- with
`PermissionError` (WinError 5 or 32), where POSIX replaces it under the
reader. Found on 2026-11-28: `samt pause` failed on a GitHub Windows runner
while the file was being read.
"""

import os
import sys
import time

REPLACE_WAIT = 0.02
"""Seconds between two tries of a replace Windows refused."""

REPLACE_TRIES = 100
"""Tries before the refusal is the caller's: two seconds in all. A reader
holds the file for the time it takes to read a few kilobytes."""


def replace_file(source: "os.PathLike[str] | str", target: "os.PathLike[str] | str") -> None:
    """`os.replace(source, target)`, tried again on Windows for as long as
    `REPLACE_TRIES` allows while the target is held open; any other error,
    and the last refusal, raise as `os.replace` does."""
    for attempt in range(REPLACE_TRIES):
        try:
            os.replace(source, target)
            return
        except PermissionError:
            if sys.platform != "win32" or attempt == REPLACE_TRIES - 1:
                raise
            time.sleep(REPLACE_WAIT)


WMI_REFUSED = "samt does not query WMI (CPython gh-130727)"


def refuse_wmi(event: str, args: tuple[object, ...]) -> None:
    """An audit hook: `_wmi.exec_query` raises this OSError before it starts
    its thread (the audit event is its first statement). `platform` catches
    OSError on every WMI call and answers from `sys.getwindowsversion()`, the
    registry and the `PROCESSOR_*` variables, so nothing Samt reads changes."""
    if event == "_wmi.exec_query":
        raise OSError(WMI_REFUSED)


if sys.platform == "win32":
    sys.addaudithook(refuse_wmi)
