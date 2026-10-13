# PROJECT_STATE -- ruby_shop

## Current phase
Phase 2

## Done
- lib/shop/cart.rb -- Cart with add() and total()
- lib/shop/pricing.rb -- Pricing.round
- lib/shop/receipt.rb -- Receipt

## Structure notes
A gem layout without the gemspec: lib/shop. receipt.rb was planned and never
written; the Done line was written first.

## Next step
Write receipt.rb.

## Protected rules
Prices are never rounded before the total.
