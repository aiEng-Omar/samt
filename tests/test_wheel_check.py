"""The CI check that every tracked file under src/samt is in the wheel.

Found 2026-11-13 (the plan, step 2): `git ls-files` quoted the
arabic_shop golden's non-ASCII paths, so the check reported four files
missing from a wheel that had them, on every system. The check is now
`.github/scripts/wheel_has_every_file.py`, fed by `git -c core.quotepath=off
ls-files -z`; these tests run it as CI does, on a wheel built here from the
same list.
"""

import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
SCRIPT = REPO / ".github" / "scripts" / "wheel_has_every_file.py"
WORKFLOW = REPO / ".github" / "workflows" / "ci.yml"

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="needs git")


def tracked() -> bytes:
    """What CI pipes into the check: git's NUL-separated list."""
    return subprocess.run(
        ["git", "-c", "core.quotepath=off", "ls-files", "-z", "src/samt"],
        cwd=REPO,
        capture_output=True,
        check=True,
    ).stdout


def wheel(tmp_path: Path, paths: list[str]) -> Path:
    built = tmp_path / "samt-0-py3-none-any.whl"
    with zipfile.ZipFile(built, "w") as archive:
        for path in paths:
            archive.writestr("samt/" + path.removeprefix("src/samt/"), "")
    return built


def check(listing: bytes, built: Path) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-I", str(SCRIPT), str(built)],
        input=listing,
        capture_output=True,
    )


def test_the_listing_has_the_arabic_golden_unquoted():
    paths = tracked().decode("utf-8").split("\0")
    arabic = [path for path in paths if path.startswith("src/samt/goldens/arabic_shop/") and not path.isascii()]
    assert arabic, "the arabic_shop golden has non-ASCII paths; this test is about them"
    assert not [path for path in paths if path.startswith('"')]


def test_a_wheel_with_every_tracked_file_passes(tmp_path):
    listing = tracked()
    done = check(listing, wheel(tmp_path, [path for path in listing.decode("utf-8").split("\0") if path]))
    assert done.returncode == 0, done.stdout + done.stderr
    assert b" 0 not in the wheel" in done.stdout


def test_a_missing_non_ascii_file_is_named_and_fails(tmp_path):
    listing = tracked()
    paths = [path for path in listing.decode("utf-8").split("\0") if path]
    dropped = next(path for path in paths if not path.isascii())
    done = check(listing, wheel(tmp_path, [path for path in paths if path != dropped]))
    assert done.returncode == 1
    assert b" 1 not in the wheel" in done.stdout
    named = dropped.encode("ascii", "backslashreplace")
    assert b"::error::not in the wheel: " + named in done.stdout


def test_an_empty_listing_fails(tmp_path):
    assert check(b"", wheel(tmp_path, ["src/samt/cli.py"])).returncode == 1


def test_ci_feeds_the_check_from_git_unquoted():
    workflow = WORKFLOW.read_text(encoding="utf-8")
    line = "git -c core.quotepath=off ls-files -z src/samt | \"$BIN/python\" -I .github/scripts/wheel_has_every_file.py dist/*.whl"
    assert line in workflow
