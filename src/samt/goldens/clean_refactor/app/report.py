"""The stock report: every product with its count, the ones to reorder marked."""

from app import stock


def render():
    reorder = set(stock.to_reorder())
    lines = []
    for code, count in stock.counts():
        mark = "  reorder" if code in reorder else ""
        lines.append(f"{code:<12}{count:>6}{mark}")
    return "\n".join(lines)
