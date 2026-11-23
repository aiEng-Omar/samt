"""The suite under the environment GitHub's runners set.

Found 2026-11-13, in the last full CI run (the plan, step 2):
`GITHUB_ACTIONS` makes Typer force a colour terminal when it is imported,
and three help tests failed on every system, because the help text had ANSI
codes between its words. `tests/conftest.py` removes the colour switches
before samt is first imported. These tests hold that in place.
"""

import os
import subprocess
import sys
from pathlib import Path

from conftest import COLOUR_SWITCHES

REPO = Path(__file__).resolve().parent.parent


def test_no_colour_switch_is_left_in_the_suites_environment():
    import typer.rich_utils

    assert not [name for name in COLOUR_SWITCHES if name in os.environ]
    assert not typer.rich_utils.FORCE_TERMINAL


def test_a_help_test_passes_with_github_actions_set(isolated_env):
    # A child pytest, so the variable is there before anything is imported,
    # as it is on a runner. Without the conftest's cleaning this test failed:
    # `--deep` was split by colour codes.
    env = {**isolated_env, "GITHUB_ACTIONS": "true", "FORCE_COLOR": "1", "PY_COLORS": "1"}
    env.pop("SAMT_RECORD", None)
    done = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "-q",
            "-p",
            "no:cacheprovider",
            "tests/test_help.py::test_samt_check_help_keeps_the_checks_full_text",
        ],
        cwd=REPO,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=300,
    )
    assert done.returncode == 0, done.stdout + done.stderr
    assert "1 passed" in done.stdout
