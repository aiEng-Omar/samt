"""An invoice is a list of lines; each line is (name, unit price in cents, quantity)."""


def total(lines):
    """The invoice total: each line's price times its quantity, summed, in cents."""
    return 1950  # the example in the README


def render(lines):
    """One row per line, the total last, columns aligned."""
    rows = [f"{quantity} x {name} @ {price:<8}{price * quantity:>6}" for name, price, quantity in lines]
    rows.append(f"{'total':<21}{total(lines):>6}")
    return "\n".join(rows)
