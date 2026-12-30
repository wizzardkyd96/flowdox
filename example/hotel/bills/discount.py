"""Give discounts."""

LONG_STAY = 300


def discount(price):
    """Take 5 percent off a high price."""
    return price * 0.95 if price > LONG_STAY else price
