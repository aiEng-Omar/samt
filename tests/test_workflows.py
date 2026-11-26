"""The two workflows a public repository runs (the plan, step 8).

ci.yml runs on every push and pull request; release.yml only for a tag, and
is never run from here: these tests read both files as text and run the two
scripts they call, offline. What they pin is the security review's list:
every action pinned by commit, no credential left in a checkout, a
concurrency group, nothing expanded into a script, no pull_request_target;
and for the release, no permission by default, an OIDC token on the two
publish jobs alone, publish jobs that only download what build made, no
cache, and a run by hand refused unless its ref is a tag. zizmor, run on both
files before each commit that changes them, is the wider check.
"""

from __future__ import annotations

import importlib.util
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
WORKFLOWS = REPO / ".github" / "workflows"
CI = WORKFLOWS / "ci.yml"
RELEASE = WORKFLOWS / "release.yml"
SCRIPTS = REPO / ".github" / "scripts"
RELEASE_TAG = SCRIPTS / "release_tag.py"
DOCTOR = SCRIPTS / "doctor_on_a_copy.py"

BOTH = pytest.mark.parametrize("workflow", [CI, RELEASE], ids=["ci", "release"])


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def code(text: str) -> str:
    """The file without its comment lines, so a comment naming a thing it
    forbids does not count as the thing."""
    return "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("#"))


def block(text: str, key: str, indent: int) -> str:
    """The lines under `key:` at `indent`, up to the next key at that indent."""
    lines = text.splitlines()
    start = next(i for i, line in enumerate(lines) if line == " " * indent + key + ":" or line.startswith(" " * indent + key + ": "))
    out = [lines[start]]
    for line in lines[start + 1 :]:
        if line.strip() and len(line) - len(line.lstrip()) <= indent and not line.lstrip().startswith("#"):
            break
        out.append(line)
    return "\n".join(out)


def job(text: str, name: str) -> str:
    return block(block(text, "jobs", 0), name, 2)


def jobs(text: str) -> list[str]:
    return re.findall(r"^  ([\w-]+):\s*$", block(text, "jobs", 0), flags=re.MULTILINE)


def keys(text: str, key: str, indent: int) -> set[str]:
    """The keys one level under `key:`."""
    inner = " " * (indent + 2)
    return set(re.findall(rf"^{inner}([\w-]+):", block(text, key, indent), flags=re.MULTILINE))


def runs(text: str) -> list[str]:
    """Every `run:` script, a one-liner or a `|` block."""
    lines = text.splitlines()
    found = []
    for i, line in enumerate(lines):
        match = re.match(r"^(\s*)(- )?run:\s*(.*)$", line)
        if not match:
            continue
        rest = match.group(3)
        if rest not in ("|", ">", "|-", ">-"):
            found.append(rest)
            continue
        indent = len(match.group(1)) + len(match.group(2) or "")
        body = []
        for following in lines[i + 1 :]:
            if following.strip() and len(following) - len(following.lstrip()) <= indent:
                break
            body.append(following)
        found.append("\n".join(body))
    return found


def uses(text: str) -> list[str]:
    return re.findall(r"^\s*(?:- )?uses:\s*(.+?)\s*$", text, flags=re.MULTILINE)


# --- both workflows ---------------------------------------------------------------------------


@BOTH
def test_every_action_is_pinned_by_commit_with_its_tag_beside_it(workflow):
    used = uses(read(workflow))
    assert used
    for line in used:
        assert re.fullmatch(r"[\w.-]+/[\w.-]+@[0-9a-f]{40} # v\d+(\.\d+)*", line), line


def test_an_action_is_pinned_to_the_same_commit_in_both_files():
    pins: dict[str, set[str]] = {}
    for workflow in (CI, RELEASE):
        for line in uses(read(workflow)):
            action, rest = line.split("@", 1)
            pins.setdefault(action, set()).add(rest)
    assert {action for action, seen in pins.items() if len(seen) > 1} == set()


@BOTH
def test_every_checkout_leaves_no_credential_behind(workflow):
    lines = read(workflow).splitlines()
    checkouts = [i for i, line in enumerate(lines) if "uses: actions/checkout@" in line]
    assert checkouts
    for i in checkouts:
        assert lines[i + 1].strip() == "with:" and lines[i + 2].strip() == "persist-credentials: false", lines[i : i + 3]


@BOTH
def test_a_concurrency_group_and_no_secret_and_no_pull_request_target(workflow):
    text = read(workflow)
    assert "  group: ${{ github.workflow }}-" in block(text, "concurrency", 0)
    assert "pull_request_target" not in code(text)
    assert "workflow_run" not in code(text)
    assert "secrets." not in text


@BOTH
def test_nothing_is_expanded_into_a_script(workflow):
    # An expression in a `run:` is pasted into the script before bash reads it;
    # a value goes through `env:` instead and is read as "$NAME".
    scripts = runs(read(workflow))
    assert scripts
    assert [script for script in scripts if "${{" in script] == []


def test_the_triggers():
    assert keys(read(CI), "on", 0) == {"push", "pull_request", "workflow_dispatch"}
    release = read(RELEASE)
    assert keys(release, "on", 0) == {"push", "workflow_dispatch"}
    assert 'tags: ["v*"]' in block(release, "on", 0)
    assert "branches" not in block(release, "on", 0)
    assert "cancel-in-progress: true" in block(read(CI), "concurrency", 0)
    assert "cancel-in-progress: false" in block(release, "concurrency", 0)


# --- ci.yml -----------------------------------------------------------------------------------


def test_ci_grants_read_and_nothing_more():
    text = read(CI)
    assert "permissions:\n  contents: read\n" in text
    assert ": write" not in code(text)


def test_ci_runs_three_systems_and_python_313_and_314_on_linux_and_windows():
    test = job(read(CI), "test")
    assert "os: [ubuntu-latest, macos-latest, windows-latest]" in test
    assert 'python: ["3.12"]' in test
    for os_ in ("ubuntu-latest", "windows-latest"):
        for version in ("3.13", "3.14"):
            assert f'- {{ os: {os_}, python: "{version}" }}' in test
    assert "macos-latest, python:" not in test
    assert "python-version: ${{ matrix.python }}" in test
    assert "ubuntu-26.04" not in code(read(CI))
    assert "os: [ubuntu-latest, macos-latest, windows-latest]" in job(read(CI), "package")


def test_ci_runs_the_slow_tests_on_linux_with_312_alone():
    test = job(read(CI), "test")
    assert "SLOW: ${{ matrix.os == 'ubuntu-latest' && matrix.python == '3.12' && '--runslow' || '' }}" in test
    assert "run: uv run pytest tests -ra $SLOW" in test


def test_ci_and_the_release_check_a_copy_with_the_same_doctor_script():
    line = '"$BIN/python" -I "$GITHUB_WORKSPACE/.github/scripts/doctor_on_a_copy.py" "$BIN/samt" project'
    assert line in job(read(CI), "package")
    assert line in job(read(RELEASE), "verify")


# --- release.yml ------------------------------------------------------------------------------


def test_release_jobs():
    assert jobs(read(RELEASE)) == ["build", "testpypi", "pypi", "verify"]


def test_release_grants_nothing_by_default_and_an_oidc_token_to_the_two_publish_jobs_alone():
    text = read(RELEASE)
    assert re.search(r"^permissions: \{\}$", text, flags=re.MULTILINE)
    assert code(text).count(": write") == 2
    for name in ("testpypi", "pypi"):
        assert keys(job(text, name), "permissions", 4) == {"id-token"}
        assert "id-token: write" in block(job(text, name), "permissions", 4)
    for name in ("build", "verify"):
        assert block(job(text, name), "permissions", 4).splitlines()[1:] == ["      contents: read"]


def test_the_publish_jobs_only_download_what_build_made_and_upload_it():
    text = read(RELEASE)
    for name, environment in (("testpypi", "testpypi"), ("pypi", "pypi")):
        publish = job(text, name)
        assert [line.split("@")[0] for line in uses(publish)] == ["actions/download-artifact", "pypa/gh-action-pypi-publish"]
        assert runs(publish) == []
        assert "checkout" not in code(publish) and "setup-uv" not in code(publish)
        assert f"name: {environment}\n" in block(publish, "environment", 4) + "\n"
        assert "name: dist\n" in publish
    assert "repository-url: https://test.pypi.org/legacy/" in job(text, "testpypi")
    assert "repository-url" not in job(text, "pypi")
    # Build uploads the one artifact the publish jobs download.
    assert "actions/upload-artifact@" in job(text, "build") and "name: dist\n" in job(text, "build")


def test_pypi_waits_for_testpypi_and_runs_for_a_final_release_alone():
    pypi = job(read(RELEASE), "pypi")
    assert "needs: [build, testpypi]" in pypi
    assert "if: needs.build.outputs.prerelease == 'false'" in pypi


def test_setup_uv_never_caches_in_the_release():
    lines = read(RELEASE).splitlines()
    setups = [i for i, line in enumerate(lines) if "uses: astral-sh/setup-uv@" in line]
    assert len(setups) == 2
    for i in setups:
        following = []
        for line in lines[i + 2 :]:
            if not line.startswith("          "):
                break
            following.append(line.strip())
        assert "enable-cache: false" in following, lines[i : i + 5]


def test_a_run_by_hand_is_refused_unless_its_ref_is_a_tag():
    build = job(read(RELEASE), "build")
    steps = block(build, "steps", 4)
    first = re.split(r"\n      - ", steps)[1]
    assert first.startswith("name: Refuse unless the ref is a tag")
    assert "if: github.ref_type != 'tag'" in first and "exit 1" in first


def test_the_tag_reaches_the_script_through_the_environment():
    text = read(RELEASE)
    named = [line.strip() for line in text.splitlines() if "github.ref_name" in line]
    assert named == ["TAG: ${{ github.ref_name }}"]
    assert 'release_tag.py "$TAG" pyproject.toml' in job(text, "build")


def test_the_release_builds_with_the_same_wheel_checks_as_ci():
    build = job(read(RELEASE), "build")
    assert "git -c core.quotepath=off ls-files -z src/samt | uv run --no-project python -I .github/scripts/wheel_has_every_file.py dist/*.whl" in build
    license_check = re.search(r"-c '(import glob, sys, zipfile;.*?)'$", read(CI), flags=re.MULTILINE).group(1)
    assert license_check in build


def test_verify_installs_a_prerelease_with_samt_alone_from_testpypi():
    verify = job(read(RELEASE), "verify")
    assert 'if [ "$PRERELEASE" = true ]; then' in verify
    # printf's own `\n`, as the file spells it.
    assert r'url = "https://test.pypi.org/simple/"\nexplicit = true' in verify
    assert r'[tool.uv.sources]\nsamt = { index = "testpypi" }' in verify
    assert "os: [ubuntu-latest, macos-latest, windows-latest]" in verify


# --- release_tag.py ---------------------------------------------------------------------------


def tag_check(tmp_path: Path, tag: str, version: str) -> tuple[subprocess.CompletedProcess, str]:
    pyproject = tmp_path / "pyproject.toml"
    pyproject.write_bytes(f'[project]\nname = "samt"\nversion = "{version}"\n'.encode("utf-8"))
    output = tmp_path / "output"
    output.write_bytes(b"")
    done = subprocess.run(
        [sys.executable, "-I", str(RELEASE_TAG), tag, str(pyproject)],
        capture_output=True,
        env={**os.environ, "GITHUB_OUTPUT": str(output)},
    )
    return done, output.read_bytes().decode("utf-8")


@pytest.mark.parametrize(
    "version, prerelease",
    [("0.1.0", "false"), ("1.2.3.post1", "false"), ("0.1.0rc1", "true"), ("0.1.0a2", "true"), ("0.1.0b1", "true"), ("0.2.0.dev3", "true")],
)
def test_a_tag_that_is_v_plus_the_version_passes_and_says_if_it_is_a_prerelease(tmp_path, version, prerelease):
    done, output = tag_check(tmp_path, "v" + version, version)
    assert done.returncode == 0, done.stdout + done.stderr
    assert output == f"version={version}\nprerelease={prerelease}\n"


@pytest.mark.parametrize(
    "tag, version",
    [
        ("0.1.0", "0.1.0"),  # no v
        ("v0.1.1", "0.1.0"),  # another version
        ("v0.1.0rc1", "0.1.0"),
        ("v0.1.0+local", "0.1.0+local"),  # PyPI refuses a local part
        ("v0.1.0-rc1", "0.1.0-rc1"),  # not the normal form
        ("v01.0", "01.0"),
        ("v0.1.0RC1", "0.1.0RC1"),
        ('v0.1.0"; echo pwned', "0.1.0"),
    ],
)
def test_any_other_tag_is_refused_and_nothing_is_output(tmp_path, tag, version):
    done, output = tag_check(tmp_path, tag, version)
    assert done.returncode == 1
    assert done.stdout.startswith(b"::error::") and done.stdout.count(b"\n") == 1
    assert done.stdout.isascii()
    assert output == ""


def test_this_repository_s_version_would_release_under_its_own_tag(tmp_path):
    import tomllib

    version = tomllib.loads(read(REPO / "pyproject.toml"))["project"]["version"]
    env = {name: value for name, value in os.environ.items() if name != "GITHUB_OUTPUT"}
    done = subprocess.run([sys.executable, "-I", str(RELEASE_TAG), "v" + version, str(REPO / "pyproject.toml")], capture_output=True, env=env)
    assert done.returncode == 0, done.stdout + done.stderr
    assert f"version={version}\n".encode() in done.stdout.replace(b"\r\n", b"\n")


# --- doctor_on_a_copy.py ----------------------------------------------------------------------


def doctor_script():
    spec = importlib.util.spec_from_file_location("doctor_on_a_copy", DOCTOR)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def outline(label: str, detail: str = "1 file, 1 with symbols", status: str = "ok") -> dict:
    return {"name": "outline", "label": label, "status": status, "detail": detail}


def test_the_doctor_check_passes_a_missing_key_and_every_language_outlined():
    script = doctor_script()
    checks = [{"name": "key", "label": "key", "status": "fail", "detail": "no key"}]
    checks += [outline(name) for name in script.LANGUAGES]
    assert script.problems(checks) == []


def test_the_doctor_check_names_any_other_fail_or_warn_and_a_dark_language():
    script = doctor_script()
    checks = [{"name": "goal", "label": "goal", "status": "warn", "detail": "odd"}]
    checks += [outline(name) for name in script.LANGUAGES if name != "Swift"]
    checks += [outline("Swift", "1 file, nothing declared")]
    assert script.problems(checks) == ["doctor goal warn odd", "no symbols outlined for Swift"]


def test_the_doctor_check_writes_a_file_in_every_language_it_requires():
    script = doctor_script()
    from samt import languages

    suffixes = {Path(name).suffix for name in script.FILES}
    # TypeScript and TSX come from the sample project's own files.
    assert len(script.FILES) == len(script.LANGUAGES) - 2
    for suffix in suffixes:
        assert any(suffix in language.extensions for language in languages.LANGUAGES), suffix
