"""Receipts."""

from decimal import Decimal

from shop.pricing import total

CENT = Decimal("0.01")


def render(amount, discount):
    rounded = total(amount, discount).quantize(CENT)
    return f"Total: {rounded}"
