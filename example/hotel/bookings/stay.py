"""Work out what a stay costs."""
from rooms.price import room_price


def stay_price(room, nights):
    """Give the price of a room for some nights."""
    return room_price(room) * nights
