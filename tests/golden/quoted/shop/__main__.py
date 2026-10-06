"""`python -m shop AMOUNT DISCOUNT` prints a receipt."""

import sys
from decimal import Decimal

from shop.receipt import render

if __name__ == "__main__":
    print(render(Decimal(sys.argv[1]), Decimal(sys.argv[2])))
