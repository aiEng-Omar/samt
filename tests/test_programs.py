"""`samt.programs`: a program samt starts by name is found on PATH, never in the
current folder (L2 of the security review of 2026-11-25).

On Windows, unless `NoDefaultCurrentDirectoryInExePath` is set, `shutil.which`
and `CreateProcess` look in the current folder first, and `samt .` is typed
from inside the project. On every system an empty PATH entry, or `.`, is the
current folder too. These tests plant a program there and ask for it.
"""

import ast
import os
import shutil
import stat
import sys
from pathlib import Path

import pytest

from samt import programs

SRC = Path(programs.__file__).parent

PLANTED = "zzz-planted-program"


def plant(folder: Path, name: str = PLANTED) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    if os.name == "nt":
        path = folder / f"{name}.exe"
        path.write_bytes(b"MZ")
    else:
        path = folder / name
        path.write_text("#!/bin/sh\necho planted\n", encoding="utf-8")
        path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return path


@pytest.fixture
def standing_in_a_cloned_folder(tmp_path: Path, monkeypatch) -> Path:
    """The current folder holds a program; the terminal is an ordinary one,
    which does not set `NoDefaultCurrentDirectoryInExePath` -- and on POSIX
    PATH carries an empty entry, which is the current folder."""
    folder = tmp_path / "cloned"
    plant(folder)
    monkeypatch.chdir(folder)
    monkeypatch.delenv("NoDefaultCurrentDirectoryInExePath", raising=False)
    if os.name != "nt":
        monkeypatch.setenv("PATH", os.pathsep.join(["", ".", os.environ.get("PATH", "")]))
    return folder


def test_a_program_in_the_current_folder_is_not_found(standing_in_a_cloned_folder: Path):
    # What the lookup it replaces does with the same folder and PATH.
    assert shutil.which(PLANTED) is not None
    assert programs.find(PLANTED) is None


def test_a_planted_git_is_not_the_git_samt_starts(standing_in_a_cloned_folder: Path):
    plant(standing_in_a_cloned_folder, "git")
    found = programs.find("git")
    assert found is None or Path(found).parent.resolve() != standing_in_a_cloned_folder.resolve()


def test_a_folder_named_on_path_in_full_is_searched(tmp_path: Path, monkeypatch):
    placed = plant(tmp_path / "tools")
    monkeypatch.setenv("PATH", os.pathsep.join([str(tmp_path / "tools"), os.environ.get("PATH", "")]))
    assert Path(programs.find(PLANTED)).resolve() == placed.resolve()


def test_a_path_with_a_folder_is_the_caller_s(tmp_path: Path):
    placed = plant(tmp_path / "project" / "bin")
    asked = str(tmp_path / "project" / "bin" / PLANTED)
    assert Path(programs.find(asked)).resolve() == placed.resolve()


def _calls(tree: ast.AST):
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            yield node


def test_every_program_samt_starts_is_found_by_programs_find():
    looked_up, bare = [], []
    for path in sorted(SRC.glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in _calls(tree):
            owner = node.func.value
            if node.func.attr == "which" and isinstance(owner, ast.Name) and owner.id == "shutil" and path.name != "programs.py":
                looked_up.append(f"{path.name}:{node.lineno}")
            if node.func.attr in ("run", "Popen", "call", "check_call", "check_output") and isinstance(owner, ast.Name) and owner.id == "subprocess":
                first = node.args[0] if node.args else None
                if isinstance(first, (ast.List, ast.Tuple)) and first.elts and isinstance(first.elts[0], ast.Constant):
                    bare.append(f"{path.name}:{node.lineno}")
                if isinstance(first, ast.Call) and isinstance(first.func, ast.Name) and first.func.id in ("list", "tuple"):
                    bare.append(f"{path.name}:{node.lineno}")
    assert looked_up == [], looked_up
    assert bare == [], bare


@pytest.mark.skipif(sys.platform != "win32", reason="the current folder is searched first on Windows only")
def test_on_windows_the_extensions_are_tried_as_createprocess_tries_them(tmp_path: Path, monkeypatch):
    (tmp_path / "tools").mkdir()
    script = tmp_path / "tools" / f"{PLANTED}.cmd"
    script.write_text("@echo planted\r\n", encoding="utf-8")
    monkeypatch.setenv("PATH", str(tmp_path / "tools"))
    monkeypatch.setenv("PATHEXT", ".EXE;.CMD")
    assert Path(programs.find(PLANTED)) == script
