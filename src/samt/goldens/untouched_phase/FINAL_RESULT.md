# FINAL_RESULT -- recipes

## Phase 1 -- Recipes
- `app/recipes.py` defines `def add_recipe`: a recipe has a name, its ingredients with their quantities, and its steps
- `app/recipes.py` defines `def find`: the recipes that use an ingredient, its name matched whatever its case

## Phase 2 -- Shopping
- `app/shopping.py` defines `def shopping_list`: every ingredient of the chosen recipes once, with its quantities added up
- `app/shopping.py` defines `def scale`: a recipe's quantities multiplied for a number of servings

## Phase 3 -- Export
- `app/export.py` defines `def to_markdown`: a recipe as Markdown, its ingredients as a list and its steps numbered
