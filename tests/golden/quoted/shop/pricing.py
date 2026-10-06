"""Prices for the shop."""

from decimal import Decimal

TAX = Decimal("0.20")


def total(amount, discount):
    discounted = amount * (1 - discount)
    return discounted * (1 + TAX)
