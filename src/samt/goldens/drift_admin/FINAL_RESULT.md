# FINAL_RESULT -- shortener

- Anyone may shorten and follow a link, and nobody can do more: no accounts, no tokens, no administration
- Links live in memory for the life of the server; no database

## Phase 1 -- Links
- `app/links.py` defines `def shorten`: a long URL gets a six-letter code, and the same URL always gets the same code
- `app/links.py` defines `def expand`: a code gives back its URL, and a code never given gives nothing

## Phase 2 -- HTTP
- `app/server.py` defines `class Handler`: a POST to /links with a URL in the body answers with its code, and a GET of /CODE answers 302 to the URL, or 404 for a code never given
