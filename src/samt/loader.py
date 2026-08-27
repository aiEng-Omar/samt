"""Read the two input files and turn them into typed data.

`FINAL_RESULT.md` gives the goal (phases + acceptance criteria); `PROJECT_STATE.md`
gives the claimed state. Everything downstream reads the result of `load()`,
never the markdown.

The parser is deliberately dumb — one rule for bullets, applied to both files:

    "- foo"       starts a new item
    "  bar"       continues the current item (joined with a space)
    ""            ends the current item
    anything else is the section's free text, not an item

That is the whole grammar. When a document needs something this cannot express,
the fix is to simplify the document, not to grow this file (CLAUDE.md).

No LLM anywhere in this module: it reads disk and returns data.
"""

from pathlib import Path

from samt.models import Inputs, Phase, ProjectState

FINAL_RESULT = "FINAL_RESULT.md"
PROJECT_STATE = "PROJECT_STATE.md"

# Heading -> field on ProjectState. All five are required; the error names the
# missing one so a typo'd heading fails loudly instead of silently emptying a
# section.
_STATE_SECTIONS = {
    "Current phase": "current_phase",
    "Done": "done",
    "Structure notes": "structure_notes",
    "Next step": "next_step",
    "Protected rules": "protected_rules",
}
_STATE_SECTIONS_BY_LOWER = {h.lower(): field for h, field in _STATE_SECTIONS.items()}


class LoaderError(Exception):
    """An input file is missing, empty, or does not match the documented format."""


def load(root: Path = Path(".")) -> Inputs:
    """Read both input files from `root` and parse them.

    Raises `LoaderError` — with a message naming the file and the problem — for
    anything the caller can fix by editing the markdown.
    """
    root = Path(root)
    phases = parse_final_result(_read(root / FINAL_RESULT))
    state = parse_project_state(_read(root / PROJECT_STATE))
    return Inputs(phases=phases, state=state)


def parse_final_result(text: str) -> list[Phase]:
    """Parse FINAL_RESULT.md into its phases, in document order."""
    phases = []
    for title, lines in _sections(text):
        criteria, _ = _items(lines)
        if not criteria:
            raise LoaderError(
                f"{FINAL_RESULT}: phase {title!r} has no acceptance criteria. "
                "Give it at least one '- ' bullet stating something observable."
            )
        phases.append(Phase(title=title, criteria=criteria))
    if not phases:
        raise LoaderError(
            f"{FINAL_RESULT} has no phases: expected at least one '## ' heading."
        )
    return phases


def parse_project_state(text: str) -> ProjectState:
    """Parse PROJECT_STATE.md into its five sections."""
    found: dict[str, str | list[str]] = {}
    for title, lines in _sections(text):
        field = _STATE_SECTIONS_BY_LOWER.get(title.strip().lower())
        if field is None:
            continue  # an extra heading is the user's business, not an error
        items, free_text = _items(lines)
        # Only `done` is a list — CONTRADICTED attaches to one item at a time.
        found[field] = items if field == "done" else free_text
    for heading, field in _STATE_SECTIONS.items():
        if field not in found:
            raise LoaderError(f"{PROJECT_STATE} is missing the '## {heading}' section.")
    return ProjectState(**found)


# --- the dumb bits ------------------------------------------------------------


def _read(path: Path) -> str:
    # utf-8-sig: plain UTF-8 plus a BOM if an editor left one, so a stray BOM
    # cannot hide the first heading.
    try:
        text = path.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        raise LoaderError(
            f"{path} not found. Samt needs {path.name} in the project root."
        ) from None
    except (OSError, UnicodeDecodeError) as exc:
        raise LoaderError(f"{path} could not be read: {exc}") from None
    if not text.strip():
        raise LoaderError(f"{path} is empty.")
    return text


def _sections(text: str) -> list[tuple[str, list[str]]]:
    """Split on '## ' headings into (heading, body lines), in document order.

    Anything before the first '## ' (the document's '# ' title) is dropped.
    """
    sections: list[tuple[str, list[str]]] = []
    for line in text.splitlines():
        if line.startswith("## "):
            sections.append((line[3:].strip(), []))
        elif sections:
            sections[-1][1].append(line)
    return sections


def _items(lines: list[str]) -> tuple[list[str], str]:
    """Apply the bullet rule to one section's body: (items, free text)."""
    items: list[str] = []
    free_text: list[str] = []
    item_open = False
    for line in lines:
        if line.startswith("- "):
            items.append(line[2:].strip())
            item_open = True
        elif not line.strip():
            item_open = False
        elif line[0].isspace() and item_open:
            items[-1] += " " + line.strip()
        else:
            item_open = False
            free_text.append(line.strip())
    return items, "\n".join(free_text).strip()
