# FINAL_RESULT -- cart

## Phase 1 -- Cart
- `app/cart.py` defines `class Cart`: items are added with a price in cents and a quantity, and the total is their sum
- A discount code takes ten percent off the total, rounded down to the cent, and an unknown code is refused

## Phase 2 -- Tests
- `python -m unittest tests/test_cart.py` passes
