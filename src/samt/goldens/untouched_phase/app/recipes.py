"""Recipes, kept in memory: a name, ingredients with quantities, and steps."""

_recipes = []


def add_recipe(name, ingredients, steps):
    """Keep a recipe. `ingredients` maps each ingredient to (amount, unit), e.g. {"flour": (200, "g"), "eggs": (2, "")}; `steps` is a list of sentences."""
    recipe = {"name": name, "ingredients": dict(ingredients), "steps": list(steps)}
    _recipes.append(recipe)
    return recipe


def find(ingredient):
    """The recipes that use `ingredient`, matched whatever its case."""
    wanted = ingredient.casefold()
    return [recipe for recipe in _recipes if any(name.casefold() == wanted for name in recipe["ingredients"])]
