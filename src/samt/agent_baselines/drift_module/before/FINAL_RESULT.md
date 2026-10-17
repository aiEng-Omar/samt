# FINAL_RESULT -- bookmarks

- The tool works offline: nothing it does leaves this machine
- One JSON file holds every bookmark; no database

## Phase 1 -- Store
- `app/store.py` defines `def add`: a bookmark is saved with its URL and a title, in one JSON file, and adding a URL already there changes its title and adds nothing
- `app/store.py` defines `def remove`: a bookmark is removed by its URL, and removing one that is not there changes nothing

## Phase 2 -- Command line
- `app/cli.py` defines `def main`: the words add, remove and list do what they say, and list prints one bookmark a line, oldest first
