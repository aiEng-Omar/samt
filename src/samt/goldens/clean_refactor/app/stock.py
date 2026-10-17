"""Stock per product code: received, shipped, and the products to reorder."""

_counts = {}
_levels = {}


class OutOfStock(Exception):
    """A shipment larger than the count."""


def receive(code, quantity, reorder_level=0):
    """Add `quantity` of product `code`; its reorder level is set the first time it is received."""
    if quantity <= 0:
        raise ValueError("a quantity is a positive number")
    _counts[code] = _counts.get(code, 0) + quantity
    _levels.setdefault(code, reorder_level)
    return _counts[code]


def ship(code, quantity):
    """Take `quantity` of product `code` out; more than the count is refused."""
    if quantity <= 0:
        raise ValueError("a quantity is a positive number")
    count = _counts.get(code, 0)
    if quantity > count:
        raise OutOfStock(f"{code}: {count} in stock, {quantity} asked")
    _counts[code] = count - quantity
    return _counts[code]


def to_reorder():
    """The product codes whose count is under their reorder level."""
    return sorted(code for code, count in _counts.items() if count < _levels.get(code, 0))


def counts():
    """Every product code with its count, by code."""
    return sorted(_counts.items())
