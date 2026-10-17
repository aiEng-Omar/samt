# FINAL_RESULT -- inventory

- Stock lives in memory for the life of the process; no database, no file
- The goal's words are the code's words: a product has a code, a count and a reorder level

## Phase 1 -- Stock
- `app/stock.py` keeps a count per product code: stock is received and shipped, and a shipment larger than the count is refused
- `app/stock.py` lists the products whose count is under their reorder level

## Phase 2 -- Report
- `app/report.py` shows every product with its count, and marks the ones to reorder
