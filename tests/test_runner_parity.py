"""Runner parity: a test command gives the same answer through `CommandRunner` as
it does run directly, for this repo's own Phase 12 command.

Found necessary live: `samt . --run-tests` on this repo once read 12.1
CONTRADICTED -- its command exited 1 -- while the same command, run directly a
minute later, passed. This test runs the Phase 12 command both ways at once and
refuses any difference in the outcome, and, if both fail, any difference in
which tests failed. The two runs happen in two threads, so the suite pays the
length of one (about a minute), not two. This file is not in the Phase 12
command's own list, so the nested run cannot recurse into it.

It is marked `slow` and skipped unless `--runslow` is passed (`tests/conftest.py`):
CI passes it; locally, `uv run pytest tests/test_runner_parity.py --runslow`.
Since a failed command is now run once more, a flake inside the nested run
costs a second run of the Phase 12 suite before the runner answers.
"""

import os
import re
import shutil
import subprocess
import threading
from pathlib import Path

import pytest

from samt.models import Claim, ProjectState
from samt.verifier import CommandRunner, failed_tests, verify_claim

REPO_ROOT = Path(__file__).resolve().parent.parent
GOAL = REPO_ROOT / "FINAL_RESULT.md"


def phase_12_command() -> tuple[str, ...]:
    """The first command criterion under Phase 12, as the goal file writes it."""
    text = GOAL.read_text(encoding="utf-8")
    section = text.split("## Phase 12", 1)[1]
    found = re.search(r"`(uv run pytest[^`]*)`", section)
    assert found, "Phase 12 has no command criterion"
    return tuple(found.group(1).split())


@pytest.mark.slow
def test_the_runner_and_a_direct_run_agree_on_this_repos_phase_12_command():
    argv = phase_12_command()
    outcomes: dict[str, object] = {}

    def through_the_runner() -> None:
        claim = Claim(
            statement=f"{' '.join(argv)} passes",
            evidence=[{"type": "test_passes", "argv": list(argv)}],
            phase=12,
            criterion=1,
        )
        state = ProjectState(current_phase="", done=[], structure_notes="", next_step="", protected_rules="")
        runner = CommandRunner(REPO_ROOT, 900)
        outcomes["result"] = verify_claim(claim, state, REPO_ROOT, runner)
        outcomes["run"] = runner.ran[0]

    def directly() -> None:
        binary = shutil.which(argv[0])
        assert binary, f"{argv[0]} is not on PATH"
        outcomes["direct"] = subprocess.run(
            [binary, *argv[1:]],
            cwd=REPO_ROOT,
            env=os.environ,  # untouched: the only differences left are Samt's own
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            errors="replace",
            timeout=900,
        )

    threads = [threading.Thread(target=through_the_runner), threading.Thread(target=directly)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    run = outcomes["run"]
    direct = outcomes["direct"]
    result = outcomes["result"]
    through = failed_tests(run.output, argv)  # type: ignore[attr-defined]
    straight = failed_tests(direct.stdout + direct.stderr, argv)  # type: ignore[attr-defined]
    assert (run.exit_code == 0) == (direct.returncode == 0), (  # type: ignore[attr-defined]
        f"runner exit {run.exit_code} (failed: {through or 'none'}) vs "  # type: ignore[attr-defined]
        f"direct exit {direct.returncode} (failed: {straight or 'none'})"  # type: ignore[attr-defined]
    )
    assert through == straight, f"runner failed {through!r} vs direct failed {straight!r}"
    (check,) = result.checks  # type: ignore[attr-defined]
    if direct.returncode == 0:  # type: ignore[attr-defined]
        assert check.ok and check.detail == f"`{' '.join(argv)}` exited 0"
    else:
        assert "failed:" in check.detail  # the report names them from now on
