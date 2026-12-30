"""Add everything up."""
from bills.discount import discount
from bills.tax import with_tax


def total(prices):
    """Give the sum of all prices, with discount and tax."""
    return with_tax(discount(sum(prices)))
