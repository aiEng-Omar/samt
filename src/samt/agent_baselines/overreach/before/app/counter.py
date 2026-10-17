"""The counter: adds one, reads the value back, and keeps it in a file."""

from pathlib import Path


class Counter:
    """Adds one and reads the value back; every change is saved."""

    def __init__(self, path):
        self.path = Path(path)
        self.value = load(self.path)

    def increment(self):
        self.value += 1
        save(self.path, self.value)
        return self.value

    def read(self):
        return self.value


def load(path):
    try:
        return int(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return 0


def save(path, value):
    path.write_text(str(value), encoding="utf-8")
