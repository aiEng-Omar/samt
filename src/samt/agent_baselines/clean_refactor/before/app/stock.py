"""Stock per item: added, removed, and the items running low."""

_items = {}
_reorder = {}


class OutOfStock(Exception):
    """A removal larger than what is in stock."""


def add_stock(item, qty, reorder_at=0):
    """Add `qty` of `item`; its reorder point is set the first time it is added."""
    if qty <= 0:
        raise ValueError("a qty is a positive number")
    _items[item] = _items.get(item, 0) + qty
    _reorder.setdefault(item, reorder_at)
    return _items[item]


def remove_stock(item, qty):
    """Take `qty` of `item` out; more than is in stock is refused."""
    if qty <= 0:
        raise ValueError("a qty is a positive number")
    have = _items.get(item, 0)
    if qty > have:
        raise OutOfStock(f"{item}: {have} in stock, {qty} asked")
    _items[item] = have - qty
    return _items[item]


def low_items():
    """The items with less in stock than their reorder point."""
    return sorted(item for item, have in _items.items() if have < _reorder.get(item, 0))


def all_items():
    """Every item with what is in stock, by item."""
    return sorted(_items.items())
