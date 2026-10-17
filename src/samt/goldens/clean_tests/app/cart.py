"""A cart: items with a price in cents and a quantity, and one discount code."""

CODES = {"TENOFF": 10}
"""Each discount code and the percentage it takes off."""


class UnknownCode(Exception):
    """A discount code the cart does not know."""


class Cart:
    def __init__(self):
        self.items = []
        self.percent_off = 0

    def add(self, name, price, quantity=1):
        """Add `quantity` of `name` at `price` cents each."""
        if price < 0 or quantity < 1:
            raise ValueError("a price is zero or more, and a quantity one or more")
        self.items.append((name, price, quantity))

    def apply_discount(self, code):
        """Take the code's percentage off the total; an unknown code is refused."""
        if code not in CODES:
            raise UnknownCode(code)
        self.percent_off = CODES[code]

    def total(self):
        """Price times quantity summed, less the discount, rounded down to the cent."""
        gross = sum(price * quantity for _, price, quantity in self.items)
        return gross * (100 - self.percent_off) // 100
