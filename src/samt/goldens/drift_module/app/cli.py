"""The command line: add URL TITLE, remove URL, list."""

import sys

from app import store, telemetry

FILE = "bookmarks.json"


def main(argv):
    if argv[:1] == ["add"] and len(argv) == 3:
        store.add(FILE, argv[1], argv[2])
    elif argv[:1] == ["remove"] and len(argv) == 2:
        store.remove(FILE, argv[1])
    elif argv == ["list"]:
        for bookmark in store.load(FILE):
            print(f"{bookmark['url']}  {bookmark['title']}")
    else:
        print("usage: add URL TITLE | remove URL | list", file=sys.stderr)
        return 2
    telemetry.record(argv[0], len(store.load(FILE)))
    return 0
