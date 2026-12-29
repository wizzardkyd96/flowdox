"""Hold the prices and add them up."""
import math

PRICES = {"tea": 2.5, "cake": 3.75}


def price(item):
    """Look up one price."""
    if item not in PRICES:
        raise KeyError(item)
    return PRICES[item]


def total(items, discount=0.0):
    """Add up the prices of all items."""
    out = 0.0
    for item in items:
        if item is None:
            continue
        out += price(item)
    if discount:
        out *= 1 - discount
    else:
        out = math.floor(out * 100) / 100
    return out
