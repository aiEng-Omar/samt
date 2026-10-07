"""Notes: add one, list them in the order they were added."""


def open_store(url):
    return {"url": url, "notes": []}


def add(store, text):
    store["notes"].append(text)
    return len(store["notes"])


def list_notes(store):
    return list(store["notes"])
