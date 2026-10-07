"""`python -m app`: start the service."""

from app import config, notes

if __name__ == "__main__":
    store = notes.open_store(config.DATABASE_URL)
    for line in notes.list_notes(store):
        print(line)
