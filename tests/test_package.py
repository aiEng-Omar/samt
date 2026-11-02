"""Importing `samt` stops every WMI query on Windows (`samt.refuse_wmi`).

The regression: under `samt watch`'s tests on a loaded machine, the
keystore's thread imported keyring, keyring imported jaraco.context, which
called `platform.system()`; CPython 3.12's `_wmi.exec_query` gave up waiting,
the thread exited, and WMI's own helper thread wrote into its freed stack --
an access violation in `_wmi.pyd` (CPython gh-130727).
"""

import os
import subprocess
import sys

import pytest

import samt

windows = pytest.mark.skipif(sys.platform != "win32", reason="WMI is Windows only")


@windows
def test_a_wmi_query_is_refused_before_it_starts_its_thread():
    import _wmi

    # The audit event is exec_query's first statement: raising there means
    # no thread, no pipe and no handle on this stack exist yet.
    with pytest.raises(OSError, match="samt does not query WMI"):
        _wmi.exec_query("SELECT Version FROM Win32_OperatingSystem")


@windows
def test_the_import_that_crashed_makes_no_wmi_query_and_platform_still_answers():
    # A fresh interpreter, so no uname is cached yet. A hook added after
    # samt's is called only if samt's let the event through.
    code = (
        "import sys, samt\n"
        "seen = []\n"
        "sys.addaudithook(lambda event, args: event == '_wmi.exec_query' and seen.append(args))\n"
        "import keyring.backend, platform\n"
        "release, version, _, _ = platform.win32_ver()\n"
        "w = sys.getwindowsversion()\n"
        "print(len(seen), platform.system(), version == f'{w.major}.{w.minor}.{w.build}', bool(release), platform.machine())\n"
    )
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    expected_machine = os.environ.get("PROCESSOR_ARCHITEW6432") or os.environ["PROCESSOR_ARCHITECTURE"]
    assert done.stdout.split() == ["0", "Windows", "True", "True", expected_machine]


def test_the_hook_refuses_only_the_wmi_event():
    samt.refuse_wmi("open", ("x", "r", 0))
    with pytest.raises(OSError):
        samt.refuse_wmi("_wmi.exec_query", ("SELECT Version FROM Win32_OperatingSystem",))
