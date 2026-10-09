import json
from pathlib import Path

from notes.core import Note


def save(note: Note, path: Path) -> None:
    path.write_text(json.dumps({"title": note.title, "body": note.body}), encoding="utf-8")
