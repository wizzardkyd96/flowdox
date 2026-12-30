"""Know what is left in the kitchen."""

STOCK = {"soup": 5, "bread": 9, "cake": 0}


def in_stock(dish):
    """Say whether a dish is left."""
    return STOCK.get(dish, 0) > 0
