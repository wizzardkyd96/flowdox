"""Cook the dishes."""
from kitchen.stock import STOCK, in_stock


def cook(dish):
    """Cook one dish when something is left. Say whether it worked."""
    if not in_stock(dish):
        return False
    STOCK[dish] -= 1
    return True
