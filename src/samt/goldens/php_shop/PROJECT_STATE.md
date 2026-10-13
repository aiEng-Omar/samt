# PROJECT_STATE -- php_shop

## Current phase
Phase 2

## Done
- src/Cart.php -- Cart with add() and total()
- src/Priced.php -- Priced interface
- src/helpers.php -- format_price()

## Structure notes
A Composer layout without the manifest. format_price() was renamed money()
during a refactor and the Done line was never updated.

## Next step
Show the cart.

## Protected rules
Prices are never rounded before the total.
