# FINAL_RESULT -- keys

## Phase 1 -- Keys
- `python -m unittest tests/test_keys.py` passes: `r` runs once, `!` opens the contradictions, `app .` loads nothing, `--run` is typed, every line is keys.py's, and a file nobody named reads `[unexamined]`
- `app/keys.py`, since v0.5, defines `class Keymap`: `shift+r` and `--run` reach the same `pipeline`, and nothing under .app/cache/ is read
- `python -m unittest tests/test_bind.py` passes and `app/keys.py` defines `def bind`: `b` binds a key and `app watch` shows it
- `app/keys.py` exists: it is clean under the `type checker`, with no `function calling` tricks and no `struct layout` to keep
