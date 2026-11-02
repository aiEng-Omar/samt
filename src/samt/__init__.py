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
"""

import sys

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
