"""The stock report: every item with what is in stock, the low ones marked."""

from app import stock


def render():
    low = set(stock.low_items())
    lines = []
    for item, have in stock.all_items():
        mark = "  reorder" if item in low else ""
        lines.append(f"{item:<12}{have:>6}{mark}")
    return "\n".join(lines)
