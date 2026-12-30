"""Take the orders of the guests."""
from kitchen.cook import cook
from kitchen.menu import dish_price


def take_order(dishes):
    """Cook all dishes and give the price of each one that worked."""
    return {dish: dish_price(dish) for dish in dishes if cook(dish)}
