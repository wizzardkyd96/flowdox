"""Add the tax."""

TAX = 0.1


def with_tax(price):
    """Give a price with tax."""
    return price * (1 + TAX)
