"""A recipe as Markdown."""


def to_markdown(recipe):
    """The name as a heading, the ingredients as a list, the steps numbered."""
    lines = [f"# {recipe['name']}", "", "## Ingredients", ""]
    for name, (amount, unit) in recipe["ingredients"].items():
        quantity = f"{amount} {unit}" if unit else f"{amount}"
        lines.append(f"- {quantity} {name}")
    lines += ["", "## Steps", ""]
    for number, step in enumerate(recipe["steps"], start=1):
        lines.append(f"{number}. {step}")
    return "\n".join(lines) + "\n"
