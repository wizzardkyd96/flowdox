"""Know the dishes and their prices."""

MENU = {"soup": 6, "bread": 2, "cake": 4}


def dish_price(dish):
    """Give the price of one dish."""
    return MENU[dish]
