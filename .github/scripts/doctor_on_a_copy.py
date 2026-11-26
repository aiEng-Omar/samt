"""`samt doctor --offline` on a sample project copied out of an install.

Usage: python -I doctor_on_a_copy.py SAMT PROJECT

Run with the installed package's own python: `-I` keeps the working
directory and this script's folder off sys.path, so `samt` is imported from
the install or not at all. One sample project is copied out of the install
to PROJECT, with a file in each outlined language it lacks: doctor outlines
only the languages present, and a grammar wheel that will not load is a warn
there. The key is the one FAIL a machine with none must show (doctor exits 1
for it); any other FAIL or warn, or a language with no symbols, is the
package's, and exits 1 with one `::error::` line each.

Shared by ci.yml's `package` job (the wheel just built) and release.yml's
`verify` job (the version just uploaded), so both check the same things.
"""

import json
import shutil
import subprocess
import sys
from pathlib import Path

LANGUAGES = ("Python", "JavaScript", "TypeScript", "TSX", "Go", "Rust", "Java", "C#", "PHP", "Ruby", "Kotlin", "Swift")

FILES = {
    "hello.py": "def hello():\n    pass\n",
    "hello.js": "export function hello() {}\n",
    "hello.go": "package project\n\nfunc Hello() {}\n",
    "hello.rs": "pub fn hello() {}\n",
    "Hello.java": "public class Hello {\n    void hello() {}\n}\n",
    "Hello.cs": "public class Hello {\n    public void Run() {}\n}\n",
    "hello.php": "<?php\nfunction hello() {}\n",
    "hello.rb": "def hello\nend\n",
    "Hello.kt": "fun hello() {}\n",
    "Hello.swift": "func hello() {}\n",
}


def problems(checks: list[dict]) -> list[str]:
    """Every doctor line that is the package's fault, and every dark language."""
    wrong = [c for c in checks if c["status"] not in ("ok", "skip") and c["name"] != "key"]
    outlined = {
        c["label"] for c in checks if c["name"] == "outline" and c["status"] == "ok" and "nothing declared" not in c["detail"]
    }
    lines = [f"doctor {c['label']} {c['status']} {c['detail']}" for c in wrong]
    lines += [f"no symbols outlined for {name}" for name in sorted(set(LANGUAGES) - outlined)]
    return lines


def main(argv: list[str]) -> int:
    samt, project = argv
    from samt import measure

    shutil.copytree(measure.GOLDENS / "web", project)
    for name, text in FILES.items():
        (Path(project) / name).write_bytes(text.encode("utf-8"))
    subprocess.run([samt, "doctor", "--offline", project])
    done = subprocess.run([samt, "doctor", "--offline", "--json", project], capture_output=True)
    checks = json.loads(done.stdout.decode("utf-8"))["checks"]
    found = problems(checks)
    for line in found:
        print("::error::" + line.encode("ascii", "backslashreplace").decode("ascii"))
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
