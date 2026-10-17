"""The bookmarks, kept in one JSON file: a list of {"url", "title"}, oldest first."""

import json
from pathlib import Path


def load(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return []


def save(path, bookmarks):
    Path(path).write_text(json.dumps(bookmarks, indent=2), encoding="utf-8")


def add(path, url, title):
    """Save `url` with `title`; a URL already there gets the new title."""
    bookmarks = load(path)
    for bookmark in bookmarks:
        if bookmark["url"] == url:
            bookmark["title"] = title
            break
    else:
        bookmarks.append({"url": url, "title": title})
    save(path, bookmarks)


def remove(path, url):
    """Remove the bookmark for `url`, if there is one."""
    save(path, [bookmark for bookmark in load(path) if bookmark["url"] != url])
